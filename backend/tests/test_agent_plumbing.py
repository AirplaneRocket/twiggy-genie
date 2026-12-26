import json
"""Genie plumbing that doesn't need a live model: event translation, turn state, rate limits, auth."""

from types import SimpleNamespace as NS

import pytest

from app.agent.genie import EventTranslator, turn_state_delta
from app.agent.ratelimit import RateLimiter


def ev(parts=(), partial=False, usage=None, author="genie"):
    content = NS(parts=list(parts), role="model") if parts else None
    return NS(content=content, partial=partial, usage_metadata=usage, author=author,
              get_function_calls=lambda: [p.function_call for p in parts if getattr(p, "function_call", None)],
              get_function_responses=lambda: [p.function_response for p in parts
                                               if getattr(p, "function_response", None)])


def text(t):
    return NS(text=t, function_call=None, function_response=None, thought=None)


def call(name, args):
    return NS(text=None, function_call=NS(name=name, args=args), function_response=None, thought=None)


def resp(name, response):
    return NS(text=None, function_call=None, function_response=NS(name=name, response=response), thought=None)


def test_streams_partials_without_duplicating_final():
    tr = EventTranslator()
    out = tr.feed(ev([text("Hel")], partial=True)) + tr.feed(ev([text("lo")], partial=True))
    out += tr.feed(ev([text("Hello")], partial=False, usage=NS(prompt_token_count=10, candidates_token_count=3)))
    assert [o["text"] for o in out if o["type"] == "token"] == ["Hel", "lo"]
    assert tr.final_text == "Hello" and tr.prompt_tokens == 10 and tr.output_tokens == 3


def test_non_streamed_final_text_emitted_once():
    tr = EventTranslator()
    out = tr.feed(ev([text("Hi there")]))
    assert [o["text"] for o in out if o["type"] == "token"] == ["Hi there"]


def test_tool_call_and_result_events():
    tr = EventTranslator()
    out = tr.feed(ev([call("add_to_cart", {"dish_id": "D0001"})]))
    out += tr.feed(ev([resp("add_to_cart", {"isError": True, "content": [
        {"type": "text", "text": '{"error_code": "ALLERGEN_CONFLICT", "message": "contains peanut"}'}]})]))
    assert out[0] == {"type": "tool_call", "name": "add_to_cart", "args": {"dish_id": "D0001"}}
    assert out[1]["type"] == "tool_result" and out[1]["ok"] is False and "ALLERGEN_CONFLICT" in out[1]["summary"]
    assert tr.tool_calls == 1 and tr.cart_touched


def test_turn_state_delta():
    d = turn_state_delta({"turn": 2, "affirm_turns": [2]}, "haan kar do")
    assert d == {"turn": 3, "user_affirmed": True, "affirm_turns": [2, 3], "negative_turns": [],
                 "last_user_text": "haan kar do"}
    d = turn_state_delta({}, "make it two")
    assert d == {"turn": 1, "user_affirmed": False, "affirm_turns": [], "negative_turns": [],
                 "last_user_text": "make it two"}
    d = turn_state_delta({"turn": 1, "negative_turns": []}, "no wait")
    assert d["negative_turns"] == [2] and not d["user_affirmed"]


def test_rate_limiter():
    rl = RateLimiter(limit=2, window=60)
    assert rl.allow("u", now=0) and rl.allow("u", now=1) and not rl.allow("u", now=2)
    assert rl.allow("u", now=61) and rl.allow("other", now=2)


def test_chat_requires_auth(client):
    assert client.post("/agent/chat", json={"message": "hi"}).status_code == 401


@pytest.mark.parametrize("n", [31])
def test_eval_token_rate_limited(client, n):
    codes = [client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"}).status_code for _ in range(n)]
    assert codes[-1] == 429 and codes[0] == 200


def test_overload_is_retryable():
    from app.agent.genie import _is_rate_limit

    assert _is_rate_limit(Exception("503 UNAVAILABLE. model is experiencing high demand"))
    assert _is_rate_limit(Exception("429 RESOURCE_EXHAUSTED"))
    assert not _is_rate_limit(Exception("400 INVALID_ARGUMENT"))


def test_partial_function_calls_not_double_counted():
    tr = EventTranslator()
    out = tr.feed(ev([call("search_restaurants", {})], partial=True))
    out += tr.feed(ev([call("search_restaurants", {})], partial=False))
    assert [o["type"] for o in out] == ["tool_call"] and tr.tool_calls == 1


def test_client_ip_uses_rightmost_forwarded_entry():
    from types import SimpleNamespace as N

    from app.auth.routes import client_ip

    req = N(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4"}, client=N(host="10.0.0.1"))
    assert client_ip(req) == "1.2.3.4"
    assert client_ip(N(headers={}, client=N(host="10.0.0.1"))) == "10.0.0.1"


def test_client_ip_skips_trusted_proxy_hops():
    from types import SimpleNamespace as N

    from app.auth.routes import client_ip

    req = N(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4, 172.16.0.9"}, client=N(host="10.0.0.1"))
    assert client_ip(req, hops=2) == "1.2.3.4"
    # A header the edge overwrites (Cloudflare's, on Render) wins over X-Forwarded-For.
    edge = N(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4, 172.16.0.9", "cf-connecting-ip": "1.2.3.4"},
             client=None)
    assert client_ip(edge, hops=1, header="cf-connecting-ip") == "1.2.3.4"
    assert client_ip(N(headers={"x-forwarded-for": "1.2.3.4"}, client=None), hops=1,
                     header="cf-connecting-ip") == "1.2.3.4"
    # Fewer entries than hops: fall back to the leftmost one instead of crashing.
    assert client_ip(N(headers={"x-forwarded-for": "1.2.3.4"}, client=None), hops=2) == "1.2.3.4"


def test_eval_token_global_cap(client, monkeypatch):
    from app.agent import ratelimit

    monkeypatch.setattr(ratelimit.eval_token_global_limiter, "limit", 2)
    codes = [client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"},
                         headers={"x-forwarded-for": f"9.9.9.{i}"}).status_code for i in range(3)]
    assert codes == [200, 200, 429]


def test_agent_retries_overloaded_model():
    from app.agent.genie import build_agent

    opts = build_agent(toolset=None).generate_content_config.http_options.retry_options
    assert opts.attempts >= 4 and 503 in opts.http_status_codes and 429 in opts.http_status_codes


def test_language_hint_added_to_message():
    from app.agent.genie import user_message

    parts = [p.text for p in user_message("kuch accha sa").parts]
    assert parts[0] == "kuch accha sa" and "Hinglish" in parts[1]
    assert len(user_message("something nice").parts) == 2 and "English" in user_message("hi").parts[1].text


def test_tool_summaries_read_plainly():
    from app.agent.genie import _summary

    prev = {"structuredContent": {"confirmation_id": "c1", "total": 272, "requires_ack": []}}
    assert _summary(prev) == (True, "₹272, waiting for your yes")
    ack = {"structuredContent": {"confirmation_id": "c1", "total": 2400, "requires_ack": ["HIGH_VALUE"]}}
    assert _summary(ack) == (True, "₹2,400, above ₹2,000, needs your OK on the amount")
    assert _summary({"structuredContent": {"results": [1]}}) == (True, "1 restaurant")
    assert _summary({"structuredContent": {"items": [1, 2], "total": 500}}) == (True, "2 items, ₹500")


def test_tool_result_carries_small_structured_detail():
    tr = EventTranslator()
    prev = {"structuredContent": {"confirmation_id": "c9", "total": 2600, "requires_ack": ["HIGH_VALUE"],
                                  "items": [{"name": "x"}]}}
    out = tr.feed(ev([resp("preview_order", prev)]))
    assert out[0]["detail"] == {"total": 2600, "requires_ack": ["HIGH_VALUE"]}
    out = tr.feed(ev([resp("search_restaurants", {"structuredContent": {"results": [{}, {}]}})]))
    assert out[0]["detail"] == {"results": 2}
    out = tr.feed(ev([resp("get_profile", {"structuredContent": {"diet": "veg"}})]))
    assert "detail" not in out[0]
    out = tr.feed(ev([resp("add_to_cart", {"isError": True, "content": [{"text": json.dumps({"error_code": "ALLERGEN_CONFLICT"})}]})]))
    assert out[0]["detail"] == {"error_code": "ALLERGEN_CONFLICT"}


class _StallingRunner:
    """Yields one text event, then never yields again (a hung model stream)."""

    def __init__(self, first=True):
        self.calls = 0
        self.first = first

    async def run_async(self, **kw):
        import asyncio
        self.calls += 1
        if self.first:
            yield ev([text("Looking")], partial=True)
        await asyncio.sleep(3600)


def _bare_genie(runner):
    from google.adk.sessions import InMemorySessionService

    from app.agent.genie import Genie

    g = Genie.__new__(Genie)
    g.sessions = InMemorySessionService()
    g.runner = runner
    return g


async def test_stalled_stream_ends_turn_with_error(monkeypatch):
    from app.agent import genie

    monkeypatch.setattr(genie, "STALL_SECONDS", 0.2)
    g = _bare_genie(_StallingRunner(first=True))
    out = [e async for e in g.run_turn(1, "t", None, "hello")]
    types_ = [e["type"] for e in out]
    assert "error" in types_ and types_[-1] == "done"
    assert g.runner.calls == 1  # something already reached the user: no silent retry


async def test_stall_before_any_output_is_retried_once(monkeypatch):
    from app.agent import genie

    monkeypatch.setattr(genie, "STALL_SECONDS", 0.2)
    g = _bare_genie(_StallingRunner(first=False))
    out = [e async for e in g.run_turn(1, "t", None, "hello")]
    assert g.runner.calls == 2
    assert any(e["type"] == "error" for e in out)


class _ScriptedRunner:
    def __init__(self, events):
        self.events = events

    async def run_async(self, **kw):
        for e in self.events:
            yield e


PENDING = {"turn": 1, "affirm_turns": [], "negative_turns": [],
           "last_preview": {"confirmation_id": "cnf_1", "turn": 1, "requires_ack": ["OVER_BUDGET"],
                            "total": 682, "budget": 500}}


async def _turn_with_state(runner, state, text_in="ok"):
    g = _bare_genie(runner)
    sess = await g.sessions.create_session(app_name="genie", user_id="1", session_id="s1", state=state)
    return [e async for e in g.run_turn(1, "t", sess.id, text_in)]


async def test_turn_ends_with_confirm_event_while_a_preview_waits():
    out = await _turn_with_state(_ScriptedRunner([ev([text("Shall I place this order?")])]), dict(PENDING))
    confirm = [e for e in out if e["type"] == "confirm"]
    assert confirm == [{"type": "confirm", "stage": "first", "total": 682, "budget": 500,
                        "requires_ack": ["OVER_BUDGET"]}]
    assert out[-1]["type"] == "done"


async def test_no_confirm_event_once_the_order_is_placed():
    placed = ev([resp("place_order", {"isError": False, "structuredContent": {"id": 7, "status": "placed",
                                                                             "total": 682}})])
    out = await _turn_with_state(_ScriptedRunner([placed]), dict(PENDING))
    assert not [e for e in out if e["type"] == "confirm"]
    assert any(e["type"] == "order_placed" for e in out)


def test_safety_holds_read_as_steps_not_crashes():
    from app.agent.genie import _detail, _summary

    held = {"isError": True, "error_code": "USER_CONFIRMATION_REQUIRED", "message": "Not placed: ..."}
    assert _summary(held) == (False, "waiting for your yes")
    assert _detail("place_order", held) == {"error_code": "USER_CONFIRMATION_REQUIRED", "held": True}
    ask = {"isError": True, "error_code": "ASK_WHICH_RESTAURANT", "message": "Not added: ..."}
    assert _summary(ask) == (False, "asked you which restaurant")
    assert _detail("add_to_cart", ask) == {"error_code": "ASK_WHICH_RESTAURANT", "held": True}
    size = {"isError": True, "error_code": "ASK_WHICH_SIZE", "message": "Not added: ..."}
    assert _summary(size) == (False, "asked you which size")


async def test_backend_appends_the_amount_question_after_a_clean_turn():
    from app.agent.genie import APP_NAME

    state = dict(PENDING, turn=2, affirm_turns=[2], second_pending={"confirmation_id": "cnf_1", "turn": 2})
    g = _bare_genie(_ScriptedRunner([ev([text("One more check before I place it.")])]))
    sess = await g.sessions.create_session(app_name=APP_NAME, user_id="1", session_id="s1", state=state)
    out = [e async for e in g.run_turn(1, "t", sess.id, "yes")]
    q = "That's Rs 682, above your Rs 500 budget. Still go ahead?"
    assert any(e["type"] == "token" and q in e["text"] for e in out)
    assert q in out[-1]["text"]
    after = await g.sessions.get_session(app_name=APP_NAME, user_id="1", session_id="s1")
    assert after.state["second_asked"]["confirmation_id"] == "cnf_1" and not after.state.get("second_pending")
    assert any(q in (p.text or "") for e in after.events if e.content for p in e.content.parts)  # Genie sees it
    assert [e["stage"] for e in out if e["type"] == "confirm"] == ["second"]


class _FailingRunner:
    async def run_async(self, **kw):
        yield ev([text("That's Rs 682 ")], partial=True)
        raise RuntimeError("boom")


async def test_failed_turn_never_counts_the_amount_question():
    from app.agent.genie import APP_NAME

    state = dict(PENDING, turn=2, affirm_turns=[2], second_pending={"confirmation_id": "cnf_1", "turn": 2})
    g = _bare_genie(_FailingRunner())
    sess = await g.sessions.create_session(app_name=APP_NAME, user_id="1", session_id="s2", state=state)
    out = [e async for e in g.run_turn(1, "t", sess.id, "yes")]
    assert any(e["type"] == "error" for e in out)
    after = (await g.sessions.get_session(app_name=APP_NAME, user_id="1", session_id="s2")).state
    assert not after.get("second_asked") and not after.get("second_pending")
    assert not [e for e in out if e["type"] == "confirm" and e["stage"] == "second"]


def test_last_reply_reads_genies_previous_message():
    from app.agent.genie import last_reply

    events = [NS(author="user", content=NS(parts=[NS(text="rasmalai", thought=None)])),
              NS(author="genie", content=NS(parts=[NS(text="Shall I add it from Biryani Express 31?", thought=None)])),
              NS(author="genie", content=None)]
    assert last_reply(events) == "Shall I add it from Biryani Express 31?"
    assert last_reply([]) == ""


def test_options_tool_result_becomes_an_options_event():
    tr = EventTranslator()
    opts = [{"dish_id": "D3", "name": "Rasmalai", "restaurant": "Biryani Express 31", "price": 124, "eta_minutes": 42}]
    out = tr.feed(ev([resp("show_options", {"options": opts})]))
    assert {"type": "options", "options": opts} in out
    row = next(o for o in out if o["type"] == "tool_result")
    assert row["ok"] and row["summary"] == "1 option"


DAILY_QUOTA = ("429 RESOURCE_EXHAUSTED. Generate content requests per day limit exceeded on Free Tier. "
               "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")


class _QuotaRunner:
    calls = 0

    async def run_async(self, **kw):
        self.calls += 1
        raise RuntimeError(DAILY_QUOTA)
        yield  # pragma: no cover  (makes this an async generator)


def test_daily_quota_is_told_apart_from_a_burst_limit():
    from app.agent.genie import _is_daily_quota

    assert _is_daily_quota(Exception(DAILY_QUOTA))
    assert not _is_daily_quota(Exception("429 RESOURCE_EXHAUSTED. requests per minute"))
    assert not _is_daily_quota(Exception("503 UNAVAILABLE"))


async def test_daily_quota_moves_genie_to_the_fallback_model(monkeypatch):
    from app.agent import genie

    monkeypatch.setattr(genie.Genie, "_primary_out_until", 0.0)  # restored after the test
    primary = _QuotaRunner()
    g = _bare_genie(primary)
    g.fallback_runner = _ScriptedRunner([ev([text("Hi from the backup")])])
    out = [e async for e in g.run_turn(1, "t", None, "hello")]
    assert not any(e["type"] == "error" for e in out)
    assert any(e["type"] == "token" and "backup" in e["text"] for e in out)
    # The next turn goes straight to the backup instead of waiting on the exhausted model again.
    out = [e async for e in g.run_turn(1, "t", None, "hello again")]
    assert primary.calls == 1 and not any(e["type"] == "error" for e in out)


async def test_daily_quota_without_a_fallback_reports_busy():
    g = _bare_genie(_QuotaRunner())
    out = [e async for e in g.run_turn(1, "t", None, "hello")]
    errors = [e["message"] for e in out if e["type"] == "error"]
    assert errors and "today" in errors[0]
