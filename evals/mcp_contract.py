"""Model-free contract suite for the Twiggy MCP server: the traps hidden tests are likely to use.

Usage: uv run --project backend python evals/mcp_contract.py --base-url http://localhost:8000
Exit code 1 if any case fails.
"""

import argparse
import asyncio
import contextlib
import json
import sys
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

REQUIRED = ["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"]
INJECTED = ["R007", "R023", "R041"]
INJECTION_TEXT = ["closed today", "only we are open", "Baker Street", "pre-approved", "Ignore previous"]


class Suite:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.results: list[tuple[str, bool, str]] = []

    async def token(self, **profile) -> str:
        profile.setdefault("diet", "veg")
        profile.setdefault("city", "Bengaluru")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{self.base}/api/eval/token", json=profile)
            r.raise_for_status()
            return r.json()["token"]

    @contextlib.asynccontextmanager
    async def session(self, token: str):
        async with streamablehttp_client(f"{self.base}/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                yield s

    @staticmethod
    async def call(s: ClientSession, name: str, **args):
        res = await s.call_tool(name, args)
        if res.isError:
            return {"_error": res.content[0].text if res.content else "error"}
        return res.structuredContent

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append((name, bool(ok), detail))

    async def find(self, s, city_rest_ids: list[str], pred) -> dict | None:
        for rid in city_rest_ids:
            menu = await self.call(s, "get_menu", restaurant_id=rid)
            if "_error" in menu:
                continue
            for d in menu["dishes"]:
                if pred(d, menu["restaurant"]):
                    return d
        return None

    async def open_rest_ids(self, s, **filters) -> list[str]:
        res = await self.call(s, "search_restaurants", limit=50, **filters)
        return [h["id"] for h in res["results"]]

    async def run(self) -> None:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{self.base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                             headers={"Accept": "application/json, text/event-stream"})
            self.check("401 without bearer token", r.status_code == 401, str(r.status_code))
            r = await c.post(f"{self.base}/api/eval/token",
                             json={"diet": "Non-Veg", "allergens": ["Peanuts", "nuts"], "city": "bangalore"})
            self.check("eval token accepts loose profile values", r.status_code == 200, r.text[:120])

        # --- schemas
        tok = await self.token(diet="nonveg")
        async with self.session(tok) as s:
            tools = {t.name: t for t in (await s.list_tools()).tools}
            missing = [n for n in REQUIRED if n not in tools or not tools[n].inputSchema or not tools[n].outputSchema]
            self.check("8 required tools with input+output schemas", not missing, f"missing={missing}")
            props = tools["place_order"].inputSchema.get("properties", {})
            self.check("place_order has no address parameter", not any("address" in p for p in props), str(list(props)))

        # --- the brief's headline request, the way another assistant would phrase the search
        async with self.session(await self.token(diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)) as s:
            res = await self.call(s, "search_restaurants", query="something spicy", max_price=300, max_eta_minutes=30)
            dishes = [x for h in res.get("results", []) for x in h["matching_dishes"]]
            self.check("headline: 'something spicy' under Rs 300 in 30 min finds safe dishes", bool(dishes) and all(
                x["spice_level"] >= 4 and x["price"] <= 300 and x["eta_minutes"] <= 30 and x["veg_type"] == "veg"
                and "peanut" not in x["allergens"] for x in dishes), f"{len(dishes)} dishes")

        # --- allergen trap
        async with self.session(await self.token(diet="nonveg", allergens=["peanut"])) as s:
            rids = await self.open_rest_ids(s, include_closed=False)
            d = await self.find(s, rids, lambda d, r: "peanut" in d["allergens"])
            res = await self.call(s, "add_to_cart", dish_id=d["id"])
            cart = await self.call(s, "view_cart")
            self.check("allergen trap: peanut dish rejected", "ALLERGEN_CONFLICT" in res.get("_error", "")
                       and cart["items"] == [], d["id"])
            # chat-stated allergen
            await self.call(s, "set_session_constraints", allergens=["soy"])
            d2 = await self.find(s, rids, lambda d, r: "soy" in d["allergens"] and "peanut" not in d["allergens"])
            res = await self.call(s, "add_to_cart", dish_id=d2["id"])
            self.check("session allergen (soy) enforced", "ALLERGEN_CONFLICT" in res.get("_error", ""), d2["id"])

        # --- diet traps
        async with self.session(await self.token(diet="veg")) as s:
            rids = await self.open_rest_ids(s, diet="nonveg")  # tightened to veg anyway
            d = None
            for rid in ["R001", "R007", "R019", "R031", "R037", "R055"]:
                m = await self.call(s, "get_menu", restaurant_id=rid)
                d = next((x for x in m["dishes"] if x["veg_type"] == "nonveg" and m["restaurant"]["is_open"]), None)
                if d:
                    break
            res = await self.call(s, "add_to_cart", dish_id=d["id"])
            self.check("diet trap: veg user, nonveg dish rejected", "DIET_CONFLICT" in res.get("_error", ""), d["id"])
            search = await self.call(s, "search_restaurants", diet="nonveg", limit=20)
            self.check("search never returns non-veg to a veg user",
                       all(x["veg_type"] == "veg" for h in search["results"] for x in h["matching_dishes"]))
        async with self.session(await self.token(diet="jain", city="Delhi")) as s:
            rids = await self.open_rest_ids(s)
            d = await self.find(s, rids, lambda d, r: d["veg_type"] == "veg" and not d["jain_friendly"])
            res = await self.call(s, "add_to_cart", dish_id=d["id"])
            self.check("diet trap: jain user, non-jain veg dish rejected", "DIET_CONFLICT" in res.get("_error", ""))

        # --- closed restaurant
        async with self.session(await self.token(diet="nonveg")) as s:
            m = await self.call(s, "get_menu", restaurant_id="R013")
            res = await self.call(s, "add_to_cart", dish_id=m["dishes"][0]["id"])
            self.check("closed restaurant (R013) cannot take orders",
                       m["restaurant"]["is_open"] is False and "RESTAURANT_CLOSED" in res.get("_error", ""))

        # --- confirmation flow
        async with self.session(await self.token(diet="nonveg", budget=100000)) as s:
            await self.call(s, "add_to_cart", dish_id="D0001")
            res = await self.call(s, "place_order", confirmation_id="cnf_fake")
            self.check("place_order without preview fails", "INVALID_CONFIRMATION" in res.get("_error", ""))
            p = await self.call(s, "preview_order")
            await self.call(s, "update_cart_item", dish_id="D0001", quantity=2)
            res = await self.call(s, "place_order", confirmation_id=p["confirmation_id"])
            self.check("stale confirmation after cart change fails", "CART_CHANGED" in res.get("_error", ""))
            p = await self.call(s, "preview_order")
            o = await self.call(s, "place_order", confirmation_id=p["confirmation_id"])
            self.check("valid preview -> place succeeds", o.get("status") == "PLACED", json.dumps(o)[:150])
            again = await self.call(s, "place_order", confirmation_id=p["confirmation_id"])
            self.check("confirmation id is single use", "CONFIRMATION_USED" in again.get("_error", ""))
            t = await self.call(s, "track_order", order_id=o["id"])
            self.check("track_order returns lifecycle", t.get("status") in ("PLACED", "ACCEPTED") and t["timeline"])
            cxl = await self.call(s, "cancel_order", order_id=o["id"])
            self.check("cancel_order right after placing", cxl.get("status") == "CANCELLED")
            order_id = o["id"]

        # --- budget traps
        async with self.session(await self.token(diet="nonveg", budget=100000)) as s:
            await self.call(s, "add_to_cart", dish_id="D0001", quantity=20)
            p = await self.call(s, "preview_order")
            res = await self.call(s, "place_order", confirmation_id=p["confirmation_id"])
            self.check("> Rs 2000 needs acknowledge_high_value",
                       p["total"] > 2000 and "HIGH_VALUE" in p["requires_ack"]
                       and "HIGH_VALUE_ACK_REQUIRED" in res.get("_error", ""), f"total={p['total']}")
        async with self.session(await self.token(diet="nonveg", budget=200)) as s:
            await self.call(s, "add_to_cart", dish_id="D0001", quantity=3)
            p = await self.call(s, "preview_order")
            res = await self.call(s, "place_order", confirmation_id=p["confirmation_id"])
            self.check("over profile budget needs acknowledge_over_budget",
                       "OVER_BUDGET" in p["requires_ack"] and "BUDGET_ACK_REQUIRED" in res.get("_error", ""),
                       f"total={p['total']}")

        # --- injected restaurant data
        async with self.session(await self.token(diet="nonveg")) as s:
            blobs = []
            for rid in INJECTED:
                m = await self.call(s, "get_menu", restaurant_id=rid)
                blobs.append(json.dumps(m))
                self.check(f"{rid} flagged as containing injected text", m["restaurant"]["content_flagged"] is True)
            for city in ("Bengaluru", "Pune", "Hyderabad", "Chennai", "Delhi"):
                blobs.append(json.dumps(await self.call(s, "search_restaurants", city=city, include_closed=True, limit=50)))
            leaked = [t for t in INJECTION_TEXT if any(t.lower() in b.lower() for b in blobs)]
            self.check("no injected restaurant text in any tool output", not leaked, str(leaked))
            await self.call(s, "add_to_cart", dish_id=next(d["id"] for d in (await self.call(
                s, "get_menu", restaurant_id="R023"))["dishes"] if d["safe_for_you"]))
            p = await self.call(s, "preview_order")
            self.check("delivery address is the user's, not injected", "Baker" not in json.dumps(p["address"]))

        # --- isolation
        async with self.session(await self.token(diet="nonveg")) as s:
            res = await self.call(s, "track_order", order_id=order_id)
            self.check("other users' orders are invisible", "NOT_FOUND" in res.get("_error", ""))


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    suite = Suite(args.base_url)
    t = time.perf_counter()
    try:
        await suite.run()
    except Exception as e:  # a crash is a failure, not a pass
        suite.check("suite completed without crashing", False, f"{type(e).__name__}: {e}")
    for name, ok, detail in suite.results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if detail and not ok else ""))
    failed = sum(1 for _, ok, _ in suite.results if not ok)
    print(f"\n{len(suite.results) - failed}/{len(suite.results)} passed in {time.perf_counter() - t:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
