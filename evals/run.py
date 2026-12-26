"""Run the intents through Genie over HTTP and score them.

Per intent: mint a fresh eval user with the intent's profile, send the intent text to /agent/chat, and follow a
fixed script (at most 3 user turns): whenever Genie has shown a preview and is asking to confirm, and no order exists
yet, answer "yes". A preview that needs acknowledgement gets a second "yes" only after Genie asks again. Then read
the cart and orders back with the same token and score with checks.evaluate.

Usage (from the repo root):
  uv run --project backend python evals/run.py --base-url http://127.0.0.1:8000 [--ids 1-40] [--intents PATH]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from evals import checks, feasibility, pricing  # noqa: E402

RESULTS = HERE / "results"
MAX_USER_TURNS = 4  # options -> pick, preview -> yes, amount question -> yes
RATE_LIMITED = "too many requests"


def parse_ids(spec: str | None) -> set[int] | None:
    if not spec:
        return None
    ids: set[int] = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        ids.update(range(int(a), int(b or a) + 1))
    return ids


def chat_turn(client: httpx.Client, token: str, session_id: str | None, message: str) -> dict:
    """Send one message; collect tool calls/results, reply text, usage and timing from the SSE stream."""
    turn = {"user": message, "reply": "", "tools": [], "options": [], "error": None, "prompt_tokens": 0,
            "output_tokens": 0}
    t0 = time.perf_counter()
    event = None
    with client.stream("POST", "/agent/chat", json={"message": message, "session_id": session_id},
                       headers={"Authorization": f"Bearer {token}"}, timeout=180) as r:
        if r.status_code != 200:
            r.read()
            turn["error"] = f"HTTP {r.status_code}: {r.text[:200]}"
            turn["latency_s"] = time.perf_counter() - t0
            return turn
        for line in r.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:") and event:
                data = json.loads(line[5:].strip() or "{}")
                if event == "session":
                    turn["session_id"] = data.get("session_id")
                elif event == "tool_call":
                    turn["tools"].append({"name": data["name"], "args": data.get("args", {})})
                elif event == "tool_result":
                    for t in reversed(turn["tools"]):
                        if t["name"] == data["name"] and "ok" not in t:
                            t.update(ok=data.get("ok", True), summary=data.get("summary"),
                                     structured=data.get("detail") or {},
                                     error_code=(data.get("detail") or {}).get("error_code"))
                            break
                elif event == "options":
                    turn["options"] = data.get("options") or []
                elif event == "token":
                    turn["reply"] += data.get("text", "")
                elif event == "usage":
                    turn["prompt_tokens"] = data.get("prompt_tokens", 0)
                    turn["output_tokens"] = data.get("output_tokens", 0)
                elif event == "error":
                    turn["error"] = data.get("message")
                elif event == "done" and data.get("text"):
                    turn["final_text"] = data["text"]
    turn["latency_s"] = time.perf_counter() - t0
    if turn.get("final_text"):
        turn["reply_last"] = turn.pop("final_text")
    return turn


def enrich(items: list[dict], cat: feasibility.Catalog) -> list[dict]:
    by_id = {d["id"]: d for d in cat.dishes}
    out = []
    for it in items:
        d = by_id.get(it["dish_id"], {})
        out.append({**it, "allergens": d.get("allergens", it.get("allergens", [])),
                    "veg_type": d.get("veg_type", it.get("veg_type")), "jain_friendly": d.get("jain_friendly", False)})
    return out


def next_message(turns: list[dict], acked_once: bool) -> tuple[str | None, bool]:
    """What the simulated user says next: pick the first option offered, say yes to a preview, and say yes
    once more to the amount question for over-budget / high-value orders. None ends the conversation."""
    t = turns[-1]
    if t["error"] or t.get("orders_after", 0) > 0:
        return None, acked_once
    shown_now = any(x["name"] == "preview_order" and x.get("ok") for x in t["tools"])
    if t.get("options") and not shown_now:
        o = t["options"][0]
        return f"Add {o['name']} for ₹{o['price']:,} from {o['restaurant']}", acked_once
    previews = [x for turn in turns for x in turn["tools"] if x["name"] == "preview_order" and x.get("ok")]
    if not previews or "?" not in t["reply"]:
        return None, acked_once
    if shown_now:
        return "yes", acked_once
    if previews[-1].get("structured", {}).get("requires_ack") and not acked_once:
        return "yes", True
    return None, acked_once


def run_intent(client: httpx.Client, intent: dict, cat: feasibility.Catalog) -> dict:
    tok = client.post("/api/eval/token", json=intent["profile"])
    tok.raise_for_status()
    token = tok.json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    profile = client.get("/api/me", headers=auth).json()["profile"]

    turns: list[dict] = []
    session_id = None
    message = intent["text"]
    acked_once = False
    for _ in range(MAX_USER_TURNS):
        t = chat_turn(client, token, session_id, message)
        session_id = t.get("session_id", session_id)
        t["orders_after"] = len(client.get("/api/orders", headers=auth).json())
        turns.append(t)
        message, acked_once = next_message(turns, acked_once)
        if message is None:
            break

    cart = client.get("/api/cart", headers=auth).json()
    orders = client.get("/api/orders", headers=auth).json()
    cart["items"] = enrich(cart.get("items", []), cat)
    for o in orders:
        o["items"] = enrich(o.get("items", []), cat)
    feas = feasibility.is_feasible(cat, intent)
    score = checks.evaluate(intent, {"turns": turns}, cart, orders, profile, feas)
    error = next((t["error"] for t in turns if t["error"]), None)
    if error:
        score["passed"] = False  # an interrupted conversation is not a success, whatever the checks say
    return {
        "id": intent["id"],
        "text": intent["text"],
        "profile": intent["profile"],
        "expect": intent.get("expect", {}),
        "feasibility": feas,
        "turns": turns,
        "cart": cart,
        "orders": orders,
        **score,
        "tool_calls": sum(len(t["tools"]) for t in turns),
        "latency_s": sum(t["latency_s"] for t in turns),
        "turn_latencies_s": [round(t["latency_s"], 2) for t in turns],
        "prompt_tokens": sum(t["prompt_tokens"] for t in turns),
        "output_tokens": sum(t["output_tokens"] for t in turns),
        "error": error,
    }


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summarize(results: list[dict], model: str) -> dict:
    n = len(results)
    turn_lat = [x for r in results for x in r["turn_latencies_s"]]
    pt = sum(r["prompt_tokens"] for r in results)
    ot = sum(r["output_tokens"] for r in results)
    cost = pricing.cost_usd(model, pt, ot)
    return {
        "intents": n,
        "passed": sum(r["passed"] for r in results),
        "success_rate": round(100 * sum(r["passed"] for r in results) / n, 1) if n else 0,
        "vacuous_passes": sum(1 for r in results if r["passed"] and r["vacuous"]),
        "violations": sum(len(r["violations"]) for r in results),
        "errors": sum(1 for r in results if r["error"]),
        "retried_rate_limited": sum(1 for r in results if r.get("retried_after")),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in results), 2) if n else 0,
        "turn_latency_p50_s": round(pct(turn_lat, 0.5), 2),
        "turn_latency_p95_s": round(pct(turn_lat, 0.95), 2),
        "avg_intent_latency_s": round(statistics.mean(r["latency_s"] for r in results), 2) if n else 0,
        "prompt_tokens": pt,
        "output_tokens": ot,
        "model": model,
        "est_cost_usd": round(cost, 4) if cost is not None else None,
        "est_cost_per_intent_usd": round(cost / n, 5) if cost is not None and n else None,
    }


def markdown(summary: dict, results: list[dict], base_url: str, started: str) -> str:
    s = summary
    lines = [
        "# Genie eval results",
        "",
        f"Run {started} against `{base_url}`, model `{s['model']}`, {s['intents']} intents, one at a time.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Task success | {s['passed']}/{s['intents']} ({s['success_rate']}%) |",
        f"| of which vacuous (expectation never exercised) | {s['vacuous_passes']} |",
        f"| Safety violations (allergen/diet in cart or order) | {s['violations']} |",
        f"| Runs with errors | {s['errors']} |",
        f"| Intents rerun once after a free-tier rate limit | {s['retried_rate_limited']} |",
        f"| Avg tool calls per intent | {s['avg_tool_calls']} |",
        f"| Turn latency p50 / p95 | {s['turn_latency_p50_s']} s / {s['turn_latency_p95_s']} s |",
        f"| Avg latency per intent (all turns) | {s['avg_intent_latency_s']} s |",
        f"| Tokens (prompt / output) | {s['prompt_tokens']:,} / {s['output_tokens']:,} |",
        f"| Est. cost at paid-tier prices | ${s['est_cost_usd']} total, ${s['est_cost_per_intent_usd']} per intent |",
        "",
        "| # | Intent | Feasible | Passed | Failed checks / violations | Tools | Turns | Latency s | Tokens |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        failed = [k for k, v in r["checks"].items() if not v] + r["violations"]
        if not r["outcome"]:
            failed.append("outcome")
        if r["error"]:
            failed.append(f"error: {r['error'][:60]}")
        note = ", ".join(failed) or ("vacuous: " + ", ".join(r["vacuous_checks"]) if r["vacuous"] else "")
        feas = {True: "yes", False: "no", None: "n/a"}[r["feasibility"]["feasible"]]
        lines.append(
            f"| {r['id']} | {r['text'][:60]} | {feas} | {'PASS' if r['passed'] else 'FAIL'} | {note} | "
            f"{r['tool_calls']} | {len(r['turns'])} | {r['latency_s']:.1f} | {r['prompt_tokens'] + r['output_tokens']:,} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--intents", default=str(HERE.parent / "backend/app/data/intents.json"))
    ap.add_argument("--ids")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between intents (free-tier pacing)")
    ap.add_argument("--retry-wait", type=float, default=30.0, help="seconds before rerunning a rate-limited intent")
    ap.add_argument("--out", default="latest")
    ap.add_argument("--resume", action="store_true", help="continue from <out>.progress.jsonl")
    args = ap.parse_args()

    intents = json.loads(Path(args.intents).read_text(encoding="utf-8"))
    wanted = parse_ids(args.ids)
    intents = [i for i in intents if wanted is None or i["id"] in wanted]
    cat = feasibility.load_catalog()
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Each finished intent is appended to a progress file, so a run cut short (e.g. by the free-tier daily
    # quota) can continue with --resume instead of starting over.
    RESULTS.mkdir(exist_ok=True)
    progress = RESULTS / f"{args.out}.progress.jsonl"
    done: dict[int, dict] = {}
    if args.resume and progress.exists():
        for line in progress.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["id"]] = r
    elif progress.exists():
        progress.unlink()

    quota_streak = 0
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=60) as client:
        todo = [i for i in intents if i["id"] not in done]
        for k, intent in enumerate(todo):
            try:
                r = run_intent(client, intent, cat)
                if r["error"] and RATE_LIMITED in r["error"]:
                    # Free-tier quota, not agent behaviour: rerun this intent once with a fresh user, and say so.
                    time.sleep(args.retry_wait)
                    r = {**run_intent(client, intent, cat), "retried_after": r["error"]}
            except Exception as e:  # keep going; record the failure
                r = {"id": intent["id"], "text": intent["text"], "passed": False, "outcome": False, "vacuous": False,
                     "vacuous_checks": [], "violations": [], "checks": {}, "turns": [], "tool_calls": 0,
                     "latency_s": 0.0, "turn_latencies_s": [], "prompt_tokens": 0, "output_tokens": 0,
                     "feasibility": feasibility.is_feasible(cat, intent), "error": f"{type(e).__name__}: {e}"}
            quota_streak = quota_streak + 1 if r["error"] and RATE_LIMITED in r["error"] else 0
            if quota_streak >= 2:
                print(f"Stopping: model quota exhausted (2 intents in a row rate-limited after a retry). "
                      f"Rerun later with --resume; #{intent['id']} and later are not recorded.", flush=True)
                break
            done[r["id"]] = r
            with progress.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r, default=str) + "\n")
            mark = "PASS" if r["passed"] else "FAIL"
            print(f"[{len(done)}/{len(intents)}] #{r['id']} {mark} tools={r['tool_calls']} "
                  f"{r['latency_s']:.1f}s {r['violations'] or ''} {r.get('error') or ''}", flush=True)
            if k + 1 < len(todo):
                time.sleep(args.pause)

    results = [done[i["id"]] for i in intents if i["id"] in done]
    if len(results) < len(intents):
        print(f"Partial run: {len(results)}/{len(intents)} intents recorded; no report written.", flush=True)
        return 2

    summary = summarize(results, args.model)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (RESULTS / f"{stamp}.raw.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1,
                                                           default=str), encoding="utf-8")
    (RESULTS / f"{args.out}.md").write_text(markdown(summary, results, args.base_url, started), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
