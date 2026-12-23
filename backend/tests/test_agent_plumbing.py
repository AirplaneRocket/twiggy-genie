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
    assert d == {"turn": 3, "user_affirmed": True, "affirm_turns": [2, 3]}
    d = turn_state_delta({}, "make it two")
    assert d == {"turn": 1, "user_affirmed": False, "affirm_turns": []}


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
    assert _summary(ack) == (True, "₹2,400, needs a second yes (high value)")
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
