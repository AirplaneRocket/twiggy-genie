import asyncio

import anyio
from fastapi import APIRouter, HTTPException, Request
from sse_starlette.sse import EventSourceResponse

from app.auth.deps import bearer_token
from app.auth.service import resolve_token
from app.core.errors import DomainError
from app.core.orders import TERMINAL, track_order
from app.core.schemas import OrderOut
from app.core.simulator import broker
from app.db import sessions

router = APIRouter(prefix="/api", tags=["events"])
PING_SECONDS = 15.0


def _snapshot(raw_token: str, order_id: int) -> OrderOut | None:
    """Short-lived session: re-validates the token each time. None = token no longer valid."""
    with sessions.factory() as db:
        user = resolve_token(db, raw_token)
        if user is None:
            return None
        return track_order(db, user, order_id)


@router.get("/orders/{order_id}/events")
async def order_events(order_id: int, request: Request):
    raw = bearer_token(request) or ""
    try:
        first = await anyio.to_thread.run_sync(_snapshot, raw, order_id)
    except DomainError as e:
        raise HTTPException(404, e.to_dict()) from None
    if first is None:
        raise HTTPException(401, "Missing or invalid bearer token", headers={"WWW-Authenticate": "Bearer"})

    async def stream():
        yield {"event": "status", "data": first.model_dump_json()}
        if first.status in TERMINAL:
            return
        q = broker.subscribe(first.id)
        try:
            while True:
                try:
                    await asyncio.wait_for(q.get(), timeout=PING_SECONDS)
                    changed = True
                except TimeoutError:
                    changed = False
                snap = await anyio.to_thread.run_sync(_snapshot, raw, first.id)
                if snap is None:
                    yield {"event": "error", "data": '{"error":"token revoked or expired"}'}
                    return
                if changed or snap.status in TERMINAL:
                    yield {"event": "status", "data": snap.model_dump_json()}
                else:
                    yield {"event": "ping", "data": "{}"}
                if snap.status in TERMINAL:
                    return
        finally:
            broker.unsubscribe(first.id, q)

    return EventSourceResponse(stream())
