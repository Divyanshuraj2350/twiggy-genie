from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.security import decode_access_token


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_order_tracking_sse_auth_ownership_and_terminal_close(
    client: TestClient,
    db_session: Session,
    cleanup_users: list[uuid.UUID],
) -> None:
    _ = db_session
    # Create two isolated users
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    r2 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Delhi", "budget": 500},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    tok1 = r1.json()["token"]
    tok2 = r2.json()["token"]
    cleanup_users.extend([decode_access_token(tok1), decode_access_token(tok2)])
    hdr1 = {"Authorization": f"Bearer {tok1}"}
    hdr2 = {"Authorization": f"Bearer {tok2}"}

    # Unauthenticated rejected
    assert client.get(f"/api/orders/{uuid.uuid4()}/stream").status_code == 401

    # Place a real order for user1
    search = client.get("/api/restaurants?city=Bengaluru&max_total_budget=400&top_k=1", headers=hdr1).json()
    dish_id = search["top_recommendations"][0]["dish_id"]
    assert client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 1}, headers=hdr1).status_code == 201
    preview = client.post("/api/orders/preview", json={}, headers=hdr1).json()
    order = client.post("/api/orders/place", json={"confirmation_id": preview["confirmation_id"]}, headers=hdr1).json()
    order_id = order["id"]

    # Cross-user stream access rejected with 404
    assert client.get(f"/api/orders/{order_id}/stream", headers=hdr2).status_code == 404

    # Cancel order so stream hits terminal state immediately and closes cleanly
    cancel = client.post(f"/api/orders/{order_id}/cancel", headers=hdr1)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    resp = client.get(f"/api/orders/{order_id}/stream", headers=hdr1)
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    parsed = _parse_sse(resp.text)
    assert parsed[0][0] == "order_status"
    assert parsed[0][1]["id"] == order_id
    assert parsed[0][1]["status"] == "CANCELLED"
    assert parsed[0][1]["cancellable"] is False
    assert parsed[-1][0] == "done"
    assert parsed[-1][1]["status"] == "CANCELLED"


def test_order_tracking_sse_full_lifecycle_transitions_without_duplicates(
    client: TestClient,
    db_session: Session,
    cleanup_users: list[uuid.UUID],
    monkeypatch,
) -> None:
    from backend.app.commerce import router as commerce_router
    from backend.app.core.config import settings

    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert r1.status_code == 200
    tok1 = r1.json()["token"]
    cleanup_users.append(decode_access_token(tok1))
    hdr1 = {"Authorization": f"Bearer {tok1}"}

    search = client.get("/api/restaurants?city=Bengaluru&max_total_budget=400&top_k=1", headers=hdr1).json()
    dish_id = search["top_recommendations"][0]["dish_id"]
    assert client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 1}, headers=hdr1).status_code == 201
    preview = client.post("/api/orders/preview", json={}, headers=hdr1).json()
    order = client.post("/api/orders/place", json={"confirmation_id": preview["confirmation_id"]}, headers=hdr1).json()
    order_id = order["id"]

    # Drive deterministic lifecycle clock quickly: PLACED -> PLACED (dup suppressed) -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    statuses = ["PLACED", "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    seq = iter(statuses)
    orig_track = commerce_router.service.track_order

    def _fake_track(db, user, oid):
        res = orig_track(db, user, oid)
        st = next(seq, "DELIVERED")
        return res.model_copy(
            update={"status": st, "cancellable": st in ("PLACED", "ACCEPTED")}
        )

    monkeypatch.setattr(commerce_router.service, "track_order", _fake_track)
    monkeypatch.setattr(settings, "order_stream_poll_seconds", 0.2)

    with client.stream("GET", f"/api/orders/{order_id}/stream", headers=hdr1) as resp:
        assert resp.status_code == 200
        raw_text = "".join(resp.iter_text())
    parsed = _parse_sse(raw_text)
    emitted_statuses = [data["status"] for ev, data in parsed if ev == "order_status"]
    assert emitted_statuses == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert parsed[-1][0] == "done"
    assert parsed[-1][1]["status"] == "DELIVERED"
