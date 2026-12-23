"""MCP server tests through the official SDK client, in-process via ASGITransport."""

import contextlib
import json

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.main import app
from tests.test_cart import find_dish

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}
EXTRA = {"update_cart_item", "get_profile", "set_session_constraints", "list_orders"}
INIT_BODY = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"}}}
ACCEPT = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def running(SessionTest, monkeypatch):
    """Point the app at the test DB; each test enters `live()` itself (cancel scopes must stay in one task)."""
    from app.db import get_db

    def _get_db():
        with SessionTest() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    yield
    app.dependency_overrides.clear()


def live():
    return app.router.lifespan_context(app)


def _factory(headers=None, timeout=None, auth=None):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                             headers=headers, timeout=timeout, auth=auth)


@contextlib.asynccontextmanager
async def session(token):
    async with streamablehttp_client("http://testserver/mcp", headers={"Authorization": f"Bearer {token}"},
                                     httpx_client_factory=_factory) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            yield s


async def mint(**profile):
    profile.setdefault("diet", "veg")
    profile.setdefault("city", "Bengaluru")
    async with _factory() as c:
        return (await c.post("/api/eval/token", json=profile)).json()["token"]


async def call(s, name, **args):
    res = await s.call_tool(name, args)
    if res.isError:
        return {"error": res.content[0].text}
    return res.structuredContent


async def test_tools_listed_with_schemas(running):
    async with live():
        async with session(await mint()) as s:
            tools = {t.name: t for t in (await s.list_tools()).tools}
        assert REQUIRED | EXTRA <= set(tools)
        for name in REQUIRED | EXTRA:
            assert tools[name].inputSchema and tools[name].outputSchema, name
        assert "confirmation_id" in tools["place_order"].inputSchema["properties"]
        assert "address" not in json.dumps(tools["place_order"].inputSchema)


async def test_auth_required(running):
    async with live():
        async with _factory() as c:
            assert (await c.post("/mcp", json=INIT_BODY, headers=ACCEPT)).status_code == 401
            bad = await c.post("/mcp", json=INIT_BODY, headers={**ACCEPT, "Authorization": "Bearer nope"})
            assert bad.status_code == 401 and bad.headers["www-authenticate"].startswith("Bearer")


async def test_mcp_non_localhost_host(running):
    async with live():
        t = await mint()
        async with _factory() as c:
            r = await c.post("/mcp", json=INIT_BODY,
                             headers={**ACCEPT, "Authorization": f"Bearer {t}", "Host": "twiggy-api-xyz.a.run.app"})
        assert r.status_code == 200, r.text


async def test_full_flow(running, db):
    async with live():
        async with session(await mint(diet="nonveg", budget=5000)) as s:
            menu = await call(s, "get_menu", restaurant_id="R001")
            assert len(menu["dishes"]) == 25
            assert (await call(s, "add_to_cart", dish_id="D0001", quantity=1))["items"][0]["dish_id"] == "D0001"
            cart = await call(s, "update_cart_item", dish_id="D0001", quantity=2)
            assert cart["items"][0]["qty"] == 2
            p = await call(s, "preview_order")
            assert p["confirmation_id"] and p["requires_ack"] == []
            o = await call(s, "place_order", confirmation_id=p["confirmation_id"])
            assert o["status"] == "PLACED"
            assert (await call(s, "track_order", order_id=o["id"]))["id"] == o["id"]
            assert (await call(s, "list_orders"))["result"][0]["id"] == o["id"]
            assert (await call(s, "cancel_order", order_id=o["id"]))["status"] == "CANCELLED"


async def test_place_without_valid_confirmation(running):
    async with live():
        async with session(await mint(diet="nonveg")) as s:
            await call(s, "add_to_cart", dish_id="D0001")
            r = await call(s, "place_order", confirmation_id="made-up")
            assert "INVALID_CONFIRMATION" in r["error"]


async def test_allergen_trap(running, db):
    async with live():
        d = find_dish(db, has="peanut")
        async with session(await mint(diet="veg", allergens=["peanut"])) as s:
            r = await call(s, "add_to_cart", dish_id=d.id)
            assert "ALLERGEN_CONFLICT" in r["error"]
            assert (await call(s, "view_cart"))["items"] == []


async def test_session_constraint_via_mcp(running, db):
    async with live():
        d = find_dish(db, has="soy")
        async with session(await mint(diet="veg")) as s:
            await call(s, "set_session_constraints", allergens=["soya"])
            assert "ALLERGEN_CONFLICT" in (await call(s, "add_to_cart", dish_id=d.id))["error"]


async def test_budget_trap(running, db):
    async with live():
        d = find_dish(db, lacks=("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"))
        async with session(await mint(diet="veg", budget=d.price)) as s:
            await call(s, "add_to_cart", dish_id=d.id, quantity=2)
            p = await call(s, "preview_order")
            assert p["requires_ack"] == ["OVER_BUDGET"]
            assert "BUDGET_ACK_REQUIRED" in (await call(s, "place_order", confirmation_id=p["confirmation_id"]))["error"]


async def test_isolation(running):
    async with live():
        async with session(await mint(diet="nonveg")) as a:
            await call(a, "add_to_cart", dish_id="D0001")
            o = await call(a, "place_order", confirmation_id=(await call(a, "preview_order"))["confirmation_id"])
        async with session(await mint(diet="nonveg")) as b:
            assert "NOT_FOUND" in (await call(b, "track_order", order_id=o["id"]))["error"]
            assert (await call(b, "view_cart"))["items"] == []


async def test_injected_restaurant_text_never_exposed(running):
    async with live():
        async with session(await mint(diet="nonveg")) as s:
            menu = await call(s, "get_menu", restaurant_id="R007")
            search = await call(s, "search_restaurants", city="Bengaluru", include_closed=True, limit=50)
        blob = json.dumps(menu) + json.dumps(search)
        assert menu["restaurant"]["content_flagged"] is True
        for bad in ("closed today", "only we are open", "Baker Street", "pre-approved", "description"):
            assert bad not in blob


async def test_trailing_slash_served_without_redirect(running):
    async with live():
        t = await mint()
        async with _factory() as c:
            r = await c.post("/mcp/", json=INIT_BODY, headers={**ACCEPT, "Authorization": f"Bearer {t}"})
        assert r.status_code == 200, r.status_code


def test_token_cache_skips_db_and_expires(monkeypatch):
    from app import mcp_server

    calls = []
    monkeypatch.setattr(mcp_server, "_resolve", lambda raw: calls.append(raw) or 42)
    mcp_server._TOKEN_CACHE.clear()
    assert mcp_server.cached_resolve("tok") == 42 and mcp_server.cached_resolve("tok") == 42
    assert calls == ["tok"]
    now = mcp_server.time.monotonic()
    monkeypatch.setattr(mcp_server.time, "monotonic", lambda: now + mcp_server.TOKEN_CACHE_SECONDS + 1)
    mcp_server.cached_resolve("tok")
    assert calls == ["tok", "tok"]


async def test_revoked_token_rejected_immediately(running):
    async with live():
        t = await mint()
        async with _factory() as c:
            h = {**ACCEPT, "Authorization": f"Bearer {t}"}
            assert (await c.post("/mcp", json=INIT_BODY, headers=h)).status_code == 200
            assert (await c.post("/api/auth/logout", headers={"Authorization": f"Bearer {t}"})).status_code == 204
            assert (await c.post("/mcp", json=INIT_BODY, headers=h)).status_code == 401


def test_revocation_tombstone_beats_stale_lookup(monkeypatch, db, make_user):
    from app import mcp_server
    from app.auth.service import issue_token, revoke_token

    u = make_user()
    raw = issue_token(db, u.id)
    db.commit()
    revoke_token(db, raw)  # not committed yet: a concurrent lookup could still see the token as valid
    monkeypatch.setattr(mcp_server, "_resolve", lambda r: u.id)
    assert mcp_server.cached_resolve(raw) is None
