"""Order-status ticker: status is computed from timestamps; this only pushes changes to subscribers."""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta

import anyio
from sqlalchemy import select

from app.core.orders import TERMINAL, clock, status_at
from app.models import Order

log = logging.getLogger(__name__)


class Broker:
    def __init__(self) -> None:
        self._subs: dict[int, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, order_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=32)
        self._subs[order_id].add(q)
        return q

    def unsubscribe(self, order_id: int, q: asyncio.Queue) -> None:
        self._subs.get(order_id, set()).discard(q)
        if not self._subs.get(order_id):
            self._subs.pop(order_id, None)

    def publish(self, order_id: int, status: str) -> None:
        for q in list(self._subs.get(order_id, ())):
            if not q.full():
                q.put_nowait(status)

    def watched(self) -> set[int]:
        return set(self._subs)


broker = Broker()


def tick(session_factory, b: Broker, seen: dict[int, str], now: datetime | None = None) -> None:
    """Publish status changes for recent, unfinished orders."""
    now = now or clock()
    with session_factory() as db:
        rows = db.scalars(
            select(Order).where(Order.cancelled_at.is_(None), Order.placed_at >= now - timedelta(hours=3))
        ).all()
        for o in rows:
            s = status_at(o, now)
            if seen.get(o.id) != s:
                seen[o.id] = s
                b.publish(o.id, s)
    for oid in [k for k, v in seen.items() if v in TERMINAL]:
        seen.pop(oid, None)


async def run_ticker(session_factory, b: Broker = broker, interval: float = 2.0) -> None:
    seen: dict[int, str] = {}
    while True:
        try:
            await anyio.to_thread.run_sync(tick, session_factory, b, seen)
        except Exception:  # keep ticking on transient DB errors
            log.exception("ticker failed")
        await asyncio.sleep(interval)
