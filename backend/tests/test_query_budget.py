"""Round trips matter: the DB can be 150 ms away. Pin the number of queries per operation."""

import pytest
from sqlalchemy import event

from app.auth.service import issue_token, resolve_token
from app.core import cart, catalog, orders
from app.core.schemas import SearchParams
from app.db import load_user


@pytest.fixture
def counter(engine):
    n = {"q": 0}
    event.listen(engine, "before_cursor_execute", lambda *a: n.__setitem__("q", n["q"] + 1))
    return n


def run(SessionTest, counter, uid, fn):
    with SessionTest() as db:
        catalog.get_catalog(db)
        counter["q"] = 0
        user = load_user(db, uid)
        fn(db, user)
        return counter["q"]


def _q(SessionTest, counter, uid, fn):
    return run(SessionTest, counter, uid, fn)


def test_query_budgets(SessionTest, make_user, counter):
    u = make_user("nonveg", [], "Bengaluru", 5000)
    with SessionTest() as db:
        tok = issue_token(db, u.id)
        db.commit()
        counter["q"] = 0
        assert resolve_token(db, tok).profile.city == "Bengaluru"
        assert counter["q"] <= 1
    assert run(SessionTest, counter, u.id, lambda db, x: catalog.search_restaurants(db, x, SearchParams())) <= 2
    assert run(SessionTest, counter, u.id, lambda db, x: catalog.get_menu(db, x, "R001")) <= 2
    assert run(SessionTest, counter, u.id, lambda db, x: cart.add_to_cart(db, x, "D0001", 1)) <= 6
    assert run(SessionTest, counter, u.id, lambda db, x: cart.view_cart(db, x)) <= 3
    assert run(SessionTest, counter, u.id, lambda db, x: orders.preview_order(db, x)) <= 4
