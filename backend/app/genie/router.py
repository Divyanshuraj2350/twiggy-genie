from __future__ import annotations

import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.commerce.deps import get_current_user
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.exceptions import AppError
from backend.app.core.rate_limit import enforce_rate_limit, genie_concurrency, RateLimitExceeded
from backend.app.genie import agent
from backend.app.genie.memory import build_preference_summary
from backend.app.genie.schemas import (
    AcceptTradeOffRequest,
    ApproveConfirmationRequest,
    ConfirmOrderRequest,
    ConversationState,
    CreateConversationRequest,
    GenieConversationDetail,
    GenieConversationSummary,
    GenieMessageResponse,
    GenieTurnResponse,
    PendingConsent,
    PreferenceMemorySummary,
    SendMessageRequest,
)
from backend.app.models.entities import GenieConversation, GenieMessage, User

router = APIRouter(prefix="/api/genie", tags=["genie"])


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError("Missing Bearer token.", status_code=401, code="UNAUTHORIZED")
    token = authorization[7:].strip()
    if not token:
        raise AppError("Empty Bearer token.", status_code=401, code="UNAUTHORIZED")
    return token


@router.get("/preferences", response_model=PreferenceMemorySummary)
def get_preferences(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PreferenceMemorySummary:
    return build_preference_summary(db, user.id)


@router.post("/conversations", response_model=GenieConversationDetail, status_code=201)
def create_conversation(
    payload: CreateConversationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenieConversationDetail:
    state = ConversationState()
    conv = GenieConversation(
        user_id=user.id,
        title=(payload.title or "New chat").strip()[:200] or "New chat",
        state_json=state.model_dump(mode="json"),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return GenieConversationDetail(
        id=conv.id,
        title=conv.title,
        state=state,
        pending_confirmation_id=conv.pending_confirmation_id,
        messages=[],
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("/conversations", response_model=list[GenieConversationSummary])
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GenieConversationSummary]:
    rows = list(
        db.scalars(
            select(GenieConversation)
            .where(GenieConversation.user_id == user.id)
            .order_by(GenieConversation.updated_at.desc())
            .limit(50)
        )
    )
    return [
        GenieConversationSummary(
            id=r.id,
            title=r.title,
            pending_confirmation_id=r.pending_confirmation_id,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.get("/conversations/{conversation_id}", response_model=GenieConversationDetail)
def get_conversation(
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenieConversationDetail:
    conv = agent._load_owned_conversation(db, user.id, conversation_id)
    msgs = list(
        db.scalars(
            select(GenieMessage)
            .where(GenieMessage.conversation_id == conv.id, GenieMessage.user_id == user.id)
            .order_by(GenieMessage.created_at.asc())
        )
    )
    return GenieConversationDetail(
        id=conv.id,
        title=conv.title,
        state=ConversationState.model_validate(conv.state_json or {}),
        pending_confirmation_id=conv.pending_confirmation_id,
        messages=[
            GenieMessageResponse(
                id=m.id,
                conversation_id=m.conversation_id,
                role=m.role,  # type: ignore[arg-type]
                content=m.content,
                metadata=m.metadata_json or {},
                created_at=m.created_at,
            )
            for m in msgs
        ],
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    conv = agent._load_owned_conversation(db, user.id, conversation_id)
    db.delete(conv)
    db.commit()
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/messages", response_model=GenieTurnResponse)
async def send_message(
    conversation_id: UUID,
    payload: SendMessageRequest,
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenieTurnResponse:
    token = _extract_bearer_token(authorization)
    enforce_rate_limit("genie", str(user.id), limit=settings.rate_limit_genie_per_min)
    with genie_concurrency.slot(str(user.id), limit=settings.rate_limit_genie_max_concurrent):
        return await agent.run_genie_turn(db, user, token, conversation_id, payload.message)


@router.post("/conversations/{conversation_id}/stream")
async def stream_message(
    conversation_id: UUID,
    payload: SendMessageRequest,
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    token = _extract_bearer_token(authorization)
    enforce_rate_limit("genie", str(user.id), limit=settings.rate_limit_genie_per_min)
    # Validate ownership immediately before acquiring slot or starting SSE stream.
    agent._load_owned_conversation(db, user.id, conversation_id)

    slot_key = str(user.id)
    if not genie_concurrency.acquire(slot_key, limit=settings.rate_limit_genie_max_concurrent):
        raise RateLimitExceeded(
            f"Maximum concurrent Genie generations ({settings.rate_limit_genie_max_concurrent}) reached.",
            retry_after=5,
            code="CONCURRENCY_LIMITED",
        )

    async def _sse_generator() -> AsyncIterator[str]:
        try:
            async for ev in agent.stream_genie_turn(db, user, token, conversation_id, payload.message):
                data_str = json.dumps(ev.data, default=str)
                yield f"event: {ev.event}\ndata: {data_str}\n\n"
        finally:
            genie_concurrency.release(slot_key)

    return StreamingResponse(
        _sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/conversations/{conversation_id}/approve", response_model=PendingConsent)
def approve_confirmation(
    conversation_id: UUID,
    payload: ApproveConfirmationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PendingConsent:
    return agent.approve_conversation_confirmation(
        db,
        user,
        conversation_id,
        payload.confirmation_id,
        approve_high_value=payload.approve_high_value,
        acknowledge_budget_overrun=payload.acknowledge_budget_overrun,
    )


@router.post("/conversations/{conversation_id}/confirm")
async def confirm_order(
    conversation_id: UUID,
    payload: ConfirmOrderRequest,
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    token = _extract_bearer_token(authorization)
    order = await agent.confirm_and_place_order_via_mcp(
        db, user, token, conversation_id, payload.confirmation_id
    )
    return {"order": order}


@router.post("/conversations/{conversation_id}/trade-off/accept", response_model=ConversationState)
def accept_trade_off(
    conversation_id: UUID,
    payload: AcceptTradeOffRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationState:
    return agent.accept_conversation_trade_off(db, user, conversation_id, payload.proposal_index)
