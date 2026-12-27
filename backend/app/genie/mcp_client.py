from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from backend.app.core.config import settings
from backend.app.genie.tool_adapter import ALLOWED_MCP_TOOLS

logger = logging.getLogger(__name__)

STATE_CHANGING_TOOLS: frozenset[str] = frozenset(
    {
        "add_to_cart",
        "update_cart_item",
        "remove_from_cart",
        "swap_cart_item",
        "clear_cart",
        "preview_order",
        "place_order",
        "cancel_order",
    }
)

_MCP_ERROR_PREFIX = "Error executing tool "


def sanitize_tool_payload(value: Any) -> Any:
    """Recursively strip any raw 'description' keys as defense-in-depth against injection."""
    if isinstance(value, dict):
        return {
            k: sanitize_tool_payload(v)
            for k, v in value.items()
            if k != "description"
        }
    if isinstance(value, list):
        return [sanitize_tool_payload(item) for item in value]
    return value


def _extract_mcp_result(result: Any) -> tuple[bool, Any, str | None, str | None]:
    """Parse an MCP CallToolResult into (is_error, payload, error_code, error_message)."""
    is_error = bool(getattr(result, "is_error", getattr(result, "isError", False)))
    content = getattr(result, "content", None) or []
    raw_text = ""
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text:
            raw_text = text
            break

    if is_error:
        cleaned = raw_text
        if cleaned.startswith(_MCP_ERROR_PREFIX) and ": " in cleaned:
            cleaned = cleaned.split(": ", 1)[1]
        try:
            err_obj = json.loads(cleaned)
            if isinstance(err_obj, dict):
                return (
                    True,
                    sanitize_tool_payload(err_obj),
                    str(err_obj.get("code", "TOOL_ERROR")),
                    str(err_obj.get("message", cleaned)),
                )
        except (ValueError, TypeError):
            pass
        return True, {"message": cleaned or "Tool execution failed."}, "TOOL_ERROR", cleaned or "Tool execution failed."

    structured = getattr(result, "structured_content", getattr(result, "structuredContent", None))
    if isinstance(structured, dict):
        payload = structured["result"] if list(structured.keys()) == ["result"] else structured
        return False, sanitize_tool_payload(payload), None, None

    if raw_text:
        try:
            return False, sanitize_tool_payload(json.loads(raw_text)), None, None
        except (ValueError, TypeError):
            return False, {"text": raw_text}, None, None

    return False, {}, None, None


@dataclass
class MCPCallOutcome:
    tool_name: str
    is_error: bool
    payload: Any
    latency_ms: float
    error_code: str | None = None
    error_message: str | None = None
    ambiguous_network_error: bool = False
    reconciled_state: dict[str, Any] | None = None


class MCPToolClient:
    """Real authenticated MCP Streamable HTTP client using the official Python MCP SDK."""

    def __init__(
        self,
        bearer_token: str,
        *,
        mcp_url: str | None = None,
        timeout_seconds: float | None = None,
        allowlist: frozenset[str] = ALLOWED_MCP_TOOLS,
    ) -> None:
        if not bearer_token or not bearer_token.strip():
            raise ValueError("Bearer token is required for MCP client authentication.")
        # Never allow the model to choose an arbitrary MCP server URL.
        self._mcp_url = mcp_url or settings.genie_mcp_url
        self._bearer_token = bearer_token.strip()
        self._timeout = float(timeout_seconds or settings.gemini_timeout_seconds)
        self._allowlist = allowlist
        self._http_client: Any = None
        self._transport_cm: Any = None
        self._session_cm: Any = None
        self._session: ClientSession | None = None
        self._tools: list[Any] = []

    async def __aenter__(self) -> MCPToolClient:
        self._http_client = create_mcp_http_client(
            headers={"Authorization": f"Bearer {self._bearer_token}"},
            timeout=httpx2.Timeout(self._timeout),
        )
        await self._http_client.__aenter__()
        try:
            self._transport_cm = streamable_http_client(
                self._mcp_url, http_client=self._http_client
            )
            read_stream, write_stream = await self._transport_cm.__aenter__()
            self._session_cm = ClientSession(read_stream, write_stream)
            self._session = await self._session_cm.__aenter__()
            await self._session.initialize()
            listed = await self._session.list_tools()
            self._tools = list(getattr(listed, "tools", []) or [])
            return self
        except Exception:
            await self.close()
            raise

    async def __aexit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        await self.close()

    async def close(self) -> None:
        for cm_attr in ("_session_cm", "_transport_cm", "_http_client"):
            cm = getattr(self, cm_attr, None)
            if cm is not None:
                setattr(self, cm_attr, None)
                try:
                    await cm.__aexit__(None, None, None)
                except Exception:
                    logger.debug("Ignoring error while closing MCP client resource %s", cm_attr)
        self._session = None

    @property
    def tools(self) -> list[Any]:
        return list(self._tools)

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> MCPCallOutcome:
        if self._session is None:
            raise RuntimeError("MCPToolClient is not connected.")
        if tool_name not in self._allowlist:
            return MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                payload={"code": "TOOL_NOT_ALLOWED", "message": f"Tool '{tool_name}' is not allowlisted."},
                latency_ms=0.0,
                error_code="TOOL_NOT_ALLOWED",
                error_message=f"Tool '{tool_name}' is not allowlisted.",
            )

        clean_args = dict(arguments or {})
        if "user_id" in clean_args:
            return MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                payload={
                    "code": "FORBIDDEN_ARGUMENT",
                    "message": "Tool callers may never supply user_id; identity is enforced via JWT.",
                },
                latency_ms=0.0,
                error_code="FORBIDDEN_ARGUMENT",
                error_message="Tool callers may never supply user_id.",
            )

        started = time.perf_counter()
        try:
            result = await self._session.call_tool(tool_name, clean_args)
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            is_error, payload, err_code, err_msg = _extract_mcp_result(result)
            return MCPCallOutcome(
                tool_name=tool_name,
                is_error=is_error,
                payload=payload,
                latency_ms=latency_ms,
                error_code=err_code,
                error_message=err_msg,
            )
        except (httpx2.TimeoutException, httpx2.NetworkError, TimeoutError, ConnectionError) as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            reconciled = None
            if tool_name in STATE_CHANGING_TOOLS:
                # NEVER blindly replay state-changing MCP calls; reconcile actual cart state instead.
                reconciled = await self._reconcile_after_failure(tool_name, clean_args)
            logger.warning(
                "MCP tool '%s' encountered ambiguous transport error (%s); replay suppressed.",
                tool_name,
                type(exc).__name__,
            )
            return MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                payload={
                    "code": "MCP_TRANSPORT_ERROR",
                    "message": (
                        f"Network error while executing '{tool_name}'. "
                        "Action was not blindly replayed; please verify current cart/order state."
                    ),
                    "reconciled_state": reconciled,
                },
                latency_ms=latency_ms,
                error_code="MCP_TRANSPORT_ERROR",
                error_message=f"Transport error executing '{tool_name}'.",
                ambiguous_network_error=True,
                reconciled_state=reconciled,
            )

    async def _reconcile_after_failure(
        self, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any] | None:
        if self._session is None:
            return None
        try:
            if tool_name in ("track_order", "cancel_order") and arguments.get("order_id"):
                res = await self._session.call_tool("track_order", {"order_id": arguments["order_id"]})
                is_err, payload, _, _ = _extract_mcp_result(res)
                if not is_err and isinstance(payload, dict):
                    return {"order": payload}
            res = await self._session.call_tool("view_cart", {})
            is_err, payload, _, _ = _extract_mcp_result(res)
            if not is_err and isinstance(payload, dict):
                return {"cart": payload}
        except Exception:
            logger.debug("Reconciliation check failed after ambiguous MCP error.")
        return None
