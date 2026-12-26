"""Genie: Google ADK agent that orders through Twiggy's own MCP server, with the code-level order gate."""

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.genai import types

from app.agent.guard import after_tool, awaiting_confirmation, before_tool, settle_second_question
from app.agent.options import show_options
from app.agent.lexicon import detect_language, is_affirmative, is_negative
from app.agent.prompt import INSTRUCTION
from app.config import get_settings

log = logging.getLogger(__name__)

STALL_SECONDS = 60.0  # max wait for the next model/tool event within a turn
APP_NAME = "genie"
CART_TOOLS = {"add_to_cart", "update_cart_item", "preview_order", "place_order", "set_session_constraints",
              "view_cart", "cancel_order"}

# session_id -> bearer token. In memory only: tokens are never written to session state or the DB.
_TOKENS: dict[str, str] = {}


def turn_state_delta(state: dict, text: str) -> dict:
    turn = int(state.get("turn", 0)) + 1
    affirmed = is_affirmative(text)
    turns = list(state.get("affirm_turns") or [])
    negatives = list(state.get("negative_turns") or [])
    if affirmed:
        turns.append(turn)
    elif is_negative(text):
        negatives.append(turn)
    return {"turn": turn, "user_affirmed": affirmed, "affirm_turns": turns, "negative_turns": negatives,
            "last_user_text": text[:500]}


def last_reply(events: list) -> str:
    """Genie's most recent message in the session (the guard reads it to know what a bare "yes" answers)."""
    for e in reversed(events or []):
        if getattr(e, "author", "user") == "user" or not getattr(e, "content", None):
            continue
        texts = [p.text for p in e.content.parts or [] if getattr(p, "text", None) and not getattr(p, "thought", None)]
        if texts:
            return "".join(texts)
    return ""


def _rs(n: Any) -> str:
    return f"₹{n:,}" if isinstance(n, int) else f"₹{n}"


# Code-level holds from guard.py: expected steps of the conversation, shown calmly in the UI.
HELD = {"USER_CONFIRMATION_REQUIRED": "waiting for your yes", "ASK_WHICH_RESTAURANT": "asked you which restaurant",
        "ASK_WHICH_SIZE": "asked you which size", "ASK_REPLACE_CART": "asked before emptying your cart"}


def _summary(response: Any) -> tuple[bool, str]:
    if not isinstance(response, dict):
        return True, str(response)[:200]
    if response.get("isError") or response.get("error_code"):
        if response.get("error_code") in HELD:
            return False, HELD[response["error_code"]]
        if response.get("error_code"):
            return False, f"{response['error_code']}: {response.get('message', '')}"[:300]
        texts = [c.get("text", "") for c in response.get("content") or [] if isinstance(c, dict)]
        return False, " ".join(texts)[:300]
    if isinstance(response.get("options"), list):
        n = len(response["options"])
        return True, f"{n} option{'' if n == 1 else 's'}"
    if response.get("error") and "structuredContent" not in response:
        return False, str(response["error"])[:300]
    sc = response.get("structuredContent")
    if isinstance(sc, dict):
        if "confirmation_id" in sc:
            acks = sc.get("requires_ack") or []
            if acks:
                why = ", ".join({"HIGH_VALUE": "above ₹2,000", "OVER_BUDGET": "over your budget"}.get(a, a) for a in acks)
                return True, f"{_rs(sc.get('total'))}, {why}, needs your OK on the amount"
            return True, f"{_rs(sc.get('total'))}, waiting for your yes"
        if "status" in sc and "id" in sc:
            return True, f"order #{sc['id']} {sc['status']}"
        if "results" in sc and isinstance(sc["results"], list):
            n = len(sc["results"])
            return True, f"{n} restaurant{'' if n == 1 else 's'}"
        if "items" in sc:
            n = len(sc["items"])
            return True, f"{n} item{'' if n == 1 else 's'}, {_rs(sc.get('total'))}"
        if "dishes" in sc:
            return True, f"{len(sc['dishes'])} dishes"
    return True, "ok"


def _detail(name: str, response: Any) -> dict | None:
    """A few structured fields for the trace (evals, UI); never whole menus or free text."""
    if not isinstance(response, dict):
        return None
    if response.get("error_code") in HELD:
        return {"error_code": response["error_code"], "held": True}
    if response.get("isError"):
        for c in response.get("content") or []:
            try:
                code = json.loads(c.get("text", "")).get("error_code")
            except (ValueError, AttributeError):
                continue
            if code:
                return {"error_code": code}
        return None
    sc = response.get("structuredContent")
    if not isinstance(sc, dict):
        return None
    if name == "preview_order":
        return {"total": sc.get("total"), "requires_ack": sc.get("requires_ack") or []}
    if name == "search_restaurants" and isinstance(sc.get("results"), list):
        return {"results": len(sc["results"])}
    if name == "place_order":
        return {"order_id": sc.get("id"), "total": sc.get("total")}
    return None


class EventTranslator:
    """ADK events -> chat events for the UI: token, tool_call, tool_result."""

    def __init__(self) -> None:
        self.final_text = ""
        self._streamed = False
        self.tool_calls = 0
        self.cart_touched = False
        self.prompt_tokens = 0
        self.output_tokens = 0
        self.last_order_id: int | None = None

    def feed(self, event: Any) -> list[dict]:
        out: list[dict] = []
        # SSE streaming repeats function calls in partial and final events; count the final ones only.
        for fc in ([] if getattr(event, "partial", False) else event.get_function_calls() or []):
            self.tool_calls += 1
            out.append({"type": "tool_call", "name": fc.name, "args": dict(fc.args or {})})
        for fr in event.get_function_responses() or []:
            ok, summary = _summary(fr.response)
            res = {"type": "tool_result", "name": fr.name, "ok": ok, "summary": summary}
            detail = _detail(fr.name, fr.response)
            if detail:
                res["detail"] = detail
            out.append(res)
            if fr.name == "show_options" and isinstance(fr.response, dict) and fr.response.get("options"):
                out.append({"type": "options", "options": fr.response["options"]})
            if fr.name in CART_TOOLS:
                self.cart_touched = True
            sc = fr.response.get("structuredContent") if isinstance(fr.response, dict) else None
            if fr.name == "place_order" and ok and isinstance(sc, dict):
                self.last_order_id = sc.get("id")
        if event.content and event.content.parts:
            texts = [p.text for p in event.content.parts if getattr(p, "text", None) and not getattr(p, "thought", None)]
            if texts:
                chunk = "".join(texts)
                if event.partial:
                    self._streamed = True
                    out.append({"type": "token", "text": chunk})
                else:
                    if not self._streamed:
                        out.append({"type": "token", "text": chunk})
                    self.final_text = chunk
                    self._streamed = False
        if not getattr(event, "partial", False) and event.usage_metadata:
            self.prompt_tokens += event.usage_metadata.prompt_token_count or 0
            self.output_tokens += event.usage_metadata.candidates_token_count or 0
        return out


_LANG_HINT = {
    "english": "(System note: reply in English.)",
    "hinglish": "(System note: the user wrote in Hinglish; reply in Hinglish, i.e. Hindi words in Latin script.)",
    "hindi": "(System note: the user wrote in Hindi; reply in Hindi.)",
}


def user_message(text: str) -> types.Content:
    """The user's text plus a code-detected language hint (small models follow it far more reliably)."""
    return types.Content(role="user", parts=[types.Part(text=text), types.Part(text=_LANG_HINT[detect_language(text)])])


def build_agent(toolset, model: str | None = None) -> LlmAgent:
    s = get_settings()
    retry = types.HttpRetryOptions(attempts=5, initial_delay=2.0, max_delay=20.0, http_status_codes=[429, 500, 503])
    return LlmAgent(
        name="genie", model=model or s.MODEL_TEXT, instruction=INSTRUCTION,
        tools=([toolset] if toolset else []) + [show_options],
        before_tool_callback=before_tool, after_tool_callback=after_tool,
        generate_content_config=types.GenerateContentConfig(
            temperature=0.2, http_options=types.HttpOptions(retry_options=retry, timeout=60_000)),
    )


class Genie:
    fallback_runner: Runner | None = None
    _primary_out_until = 0.0  # monotonic time until which the main model's daily quota counts as spent

    def __init__(self) -> None:
        s = get_settings()
        if s.GEMINI_API_KEY:
            os.environ.setdefault("GOOGLE_API_KEY", s.GEMINI_API_KEY)
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "false")
        self.toolset = McpToolset(
            connection_params=StreamableHTTPConnectionParams(url=s.mcp_internal_url, timeout=30),
            header_provider=lambda ctx: {"Authorization": f"Bearer {_TOKENS.get(ctx.session.id, '')}"},
            tool_list_cache_ttl_seconds=600,
        )
        self.agent = build_agent(self.toolset)
        self.sessions = InMemorySessionService()
        self.runner = Runner(app_name=APP_NAME, agent=self.agent, session_service=self.sessions)
        if s.MODEL_FALLBACK and s.MODEL_FALLBACK != s.MODEL_TEXT:
            # Free-tier quotas are per model: when the main model's daily quota runs out, carry on with this one.
            # Same name, tools and session store, so a conversation can move between them mid-way.
            self.fallback_runner = Runner(app_name=APP_NAME, agent=build_agent(self.toolset, s.MODEL_FALLBACK),
                                          session_service=self.sessions)

    def _pick_runner(self):
        if self.fallback_runner is not None and time.monotonic() < Genie._primary_out_until:
            return self.fallback_runner
        return self.runner

    async def close(self) -> None:
        await self.toolset.close()

    async def _session(self, user_id: str, session_id: str | None):
        if session_id:
            sess = await self.sessions.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
            if sess is not None:
                return sess
        return await self.sessions.create_session(app_name=APP_NAME, user_id=user_id,
                                                  session_id=uuid.uuid4().hex, state={"turn": 0})

    async def run_turn(self, user_id: int, token: str, session_id: str | None, text: str) -> AsyncIterator[dict]:
        sess = await self._session(str(user_id), session_id)
        _TOKENS[sess.id] = token
        yield {"type": "session", "session_id": sess.id}
        delta = turn_state_delta(dict(sess.state), text)
        delta["last_genie_text"] = last_reply(getattr(sess, "events", []))[-1000:]
        msg = user_message(text)
        tr = EventTranslator()
        stalls = 0
        failed = False
        runner = self._pick_runner()
        for attempt in range(4):
            emitted = False
            agen = runner.run_async(
                user_id=str(user_id), session_id=sess.id, new_message=msg, state_delta=delta,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE, max_llm_calls=25),
            )
            try:
                while True:
                    # A model stream can hang with the HTTP connection still open; bound the wait per event.
                    try:
                        async with asyncio.timeout(STALL_SECONDS):
                            event = await anext(agen)
                    except StopAsyncIteration:
                        break
                    for out in tr.feed(event):
                        emitted = True
                        yield out
                        if out["type"] == "tool_result" and out["name"] in CART_TOOLS:
                            yield {"type": "cart_changed"}
                break
            except TimeoutError:
                stalls += 1
                if not emitted and stalls == 1:
                    log.warning("genie stream stalled; retrying once")
                    continue
                log.warning("genie stream stalled after %ss", STALL_SECONDS)
                failed = True
                yield {"type": "error", "message": "Genie took too long to answer. Please try again."}
                break
            except Exception as e:  # retry rate limits only if nothing reached the user yet
                if not emitted and _is_daily_quota(e):
                    if self.fallback_runner is not None and runner is not self.fallback_runner:
                        log.warning("main model's daily quota is spent; using the fallback model for an hour")
                        Genie._primary_out_until = time.monotonic() + 3600
                        runner = self.fallback_runner
                        continue
                    log.warning("daily model quota spent and no fallback left")
                    failed = True
                    yield {"type": "error", "message": _friendly(e)}
                    break
                if not emitted and _is_rate_limit(e) and attempt < 3:
                    await asyncio.sleep(2 ** attempt * 3)
                    continue
                log.exception("genie turn failed")
                failed = True
                yield {"type": "error", "message": _friendly(e)}
                break
            finally:
                try:
                    await agen.aclose()
                except Exception:  # closing a half-finished ADK run must not mask the turn's result
                    log.debug("closing genie stream failed", exc_info=True)
        yield {"type": "usage", "prompt_tokens": tr.prompt_tokens, "output_tokens": tr.output_tokens,
               "tool_calls": tr.tool_calls, "model": _model_of(runner)}
        if tr.last_order_id:
            yield {"type": "order_placed", "order_id": tr.last_order_id}
        else:
            question = await self._settle_second_question(str(user_id), sess.id, not failed)
            if question:
                yield {"type": "token", "text": f"\n\n{question}"}
                tr.final_text = f"{tr.final_text}\n\n{question}".strip()
            confirm = await self._awaiting(str(user_id), sess.id)
            if confirm:
                yield {"type": "confirm", **confirm}
        yield {"type": "done", "text": tr.final_text}

    async def _settle_second_question(self, user_id: str, session_id: str, turn_ok: bool) -> str | None:
        """If the guard held an order for the amount question, the app asks it here, in fixed words, and records
        it in Genie's history. A failed turn asks nothing. Fails closed: on any error nothing is marked asked."""
        try:
            sess = await self.sessions.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
            if sess is None:
                return None
            delta, question = settle_second_question(dict(sess.state), turn_ok)
            if not delta:
                return None
            content = types.Content(role="model", parts=[types.Part(text=question)]) if question else None
            await self.sessions.append_event(sess, Event(author=self.agent.name if getattr(self, "agent", None) else
                                                         "genie", invocation_id=uuid.uuid4().hex, content=content,
                                                         actions=EventActions(state_delta=delta)))
            return question
        except Exception:
            log.warning("asking the amount question failed", exc_info=True)
            return None

    async def _awaiting(self, user_id: str, session_id: str) -> dict | None:
        """Is a preview waiting for the user's yes after this turn? The web app shows confirm buttons if so."""
        try:
            sess = await self.sessions.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
        except Exception:  # buttons are a convenience; never fail the turn over them
            log.debug("reading session state failed", exc_info=True)
            return None
        return awaiting_confirmation(dict(sess.state)) if sess else None


def _is_daily_quota(e: Exception) -> bool:
    """A spent per-day quota won't recover by waiting a few seconds, unlike a per-minute burst limit."""
    s = str(e)
    return "PerDay" in s or "per day" in s.lower()


def _model_of(runner) -> str:
    return getattr(getattr(runner, "agent", None), "model", None) or get_settings().MODEL_TEXT


def _is_rate_limit(e: Exception) -> bool:
    s = f"{type(e).__name__} {e}"
    return any(k in s for k in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE")) or (
        "rate" in s.lower() and "limit" in s.lower())


def _friendly(e: Exception) -> str:
    if _is_daily_quota(e):
        return "Genie has used up today's free AI quota. Please try again in a few hours."
    if _is_rate_limit(e):
        return "Genie is getting too many requests right now. Please try again in a minute."
    return "Something went wrong while talking to Genie. Please try again."


def sse(obj: dict) -> dict:
    return {"event": obj["type"], "data": json.dumps(obj, default=str)}


_genie: Genie | None = None


def get_genie() -> Genie:
    global _genie
    if _genie is None:
        _genie = Genie()
    return _genie


async def shutdown_genie() -> None:
    global _genie
    if _genie is not None:
        await _genie.close()
        _genie = None
