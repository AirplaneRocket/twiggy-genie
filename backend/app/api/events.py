import asyncio

import anyio
from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse

from app.auth.deps import current_user
from app.core.orders import TERMINAL, track_order
from app.core.simulator import broker
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api", tags=["events"])


@router.get("/orders/{order_id}/events")
async def order_events(order_id: int, user: User = Depends(current_user), db=Depends(get_db)):
    first = await anyio.to_thread.run_sync(track_order, db, user, order_id)
    user_id = user.id

    async def stream():
        yield {"event": "status", "data": first.model_dump_json()}
        if first.status in TERMINAL:
            return
        q = broker.subscribe(first.id)
        try:
            while True:
                try:
                    await asyncio.wait_for(q.get(), timeout=15)
                except TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                db.expire_all()
                fresh = await anyio.to_thread.run_sync(_refetch, db, user_id, first.id)
                yield {"event": "status", "data": fresh.model_dump_json()}
                if fresh.status in TERMINAL:
                    return
        finally:
            broker.unsubscribe(first.id, q)

    return EventSourceResponse(stream())


def _refetch(db, user_id: int, order_id: int):
    user = db.get(User, user_id)
    return track_order(db, user, order_id)
