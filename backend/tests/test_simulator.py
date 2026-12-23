import asyncio
from datetime import timedelta

from app.core import cart as cart_svc
from app.core import orders
from app.core.simulator import Broker, tick
from app.models import Order, utcnow
from tests.test_orders import _ready, cheap_dish  # noqa: F401


async def test_broker_pubsub():
    b = Broker()
    q = b.subscribe(7)
    b.publish(7, "ACCEPTED")
    assert await asyncio.wait_for(q.get(), 1) == "ACCEPTED"
    b.unsubscribe(7, q)
    b.publish(7, "PREPARING")
    assert q.empty()


def test_tick_publishes_changes(db, make_user, cheap_dish, SessionTest):  # noqa: F811
    u = _ready(db, make_user, cheap_dish)
    o = orders.place_order(db, u, orders.preview_order(db, u).confirmation_id)
    b = Broker()
    q = b.subscribe(o.id)
    seen: dict[int, str] = {}
    tick(SessionTest, b, seen, now=utcnow())
    assert q.get_nowait() == "PLACED"
    tick(SessionTest, b, seen, now=utcnow())
    assert q.empty()
    tick(SessionTest, b, seen, now=utcnow() + timedelta(seconds=40))
    assert q.get_nowait() == "ACCEPTED"


def test_sse_streams_until_terminal(client, token_for, db, cheap_dish):  # noqa: F811
    t = token_for(diet="veg", city="Bengaluru", budget=5000)
    h = {"Authorization": f"Bearer {t}"}
    client.post("/api/cart/items", json={"dish_id": cheap_dish.id}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    o = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()
    row = db.get(Order, o["id"])
    row.placed_at = utcnow() - timedelta(hours=2)
    db.commit()
    with client.stream("GET", f"/api/orders/{o['id']}/events", headers=h) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())
    assert "DELIVERED" in body
    assert client.get(f"/api/orders/{o['id']}/events").status_code == 401


def test_sse_closes_when_token_revoked(client, token_for, db, cheap_dish, monkeypatch):  # noqa: F811
    from app.api import events

    monkeypatch.setattr(events, "PING_SECONDS", 0.05)
    t = token_for(diet="veg", city="Bengaluru", budget=5000)
    h = {"Authorization": f"Bearer {t}"}
    client.post("/api/cart/items", json={"dish_id": cheap_dish.id}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    o = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()
    with client.stream("GET", f"/api/orders/{o['id']}/events", headers=h) as r:
        lines = r.iter_lines()
        assert any("PLACED" in line for line in [next(lines), next(lines)])
        client.post("/api/auth/logout", headers=h)
        rest = list(lines)  # stream must end on its own once the token is revoked
    assert not any("DELIVERED" in x for x in rest)
