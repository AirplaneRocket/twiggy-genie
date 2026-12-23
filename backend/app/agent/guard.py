"""ADK tool callbacks: a code-level gate so Genie can never place an order the user didn't confirm.

The MCP server already refuses orders without a valid confirmation_id. This adds the conversational half:
place_order runs only if (1) a preview_order succeeded in an EARLIER turn, (2) its confirmation_id is the
one being used, (3) the user's latest message is a clean "yes", and (4) for over-budget / high-value orders,
the user said yes in two separate turns after the preview.
"""

from typing import Any

MUTATING = {"add_to_cart", "update_cart_item", "set_session_constraints"}


def _structured(resp: Any) -> dict:
    if isinstance(resp, dict):
        sc = resp.get("structuredContent")
        if isinstance(sc, dict):
            return sc
    return {}


def _ok(resp: Any) -> bool:
    return isinstance(resp, dict) and not resp.get("isError")


def after_tool(tool: Any, args: dict, tool_context: Any, tool_response: Any) -> None:
    state = tool_context.state
    if tool.name == "preview_order" and _ok(tool_response):
        sc = _structured(tool_response)
        if sc.get("confirmation_id"):
            state["last_preview"] = {
                "confirmation_id": sc["confirmation_id"],
                "turn": state.get("turn", 0),
                "requires_ack": list(sc.get("requires_ack") or []),
            }
    elif tool.name in MUTATING and _ok(tool_response):
        state["last_preview"] = None
    return None


def _block(reason: str) -> dict:
    return {
        "isError": True,
        "error_code": "USER_CONFIRMATION_REQUIRED",
        "message": f"Not placed: {reason} Show the preview to the user and ask them to confirm; "
                   "place the order only after they reply yes.",
    }


def before_tool(tool: Any, args: dict, tool_context: Any) -> dict | None:
    if tool.name != "place_order":
        return None
    state = tool_context.state
    turn = state.get("turn", 0)
    preview = state.get("last_preview")
    if not preview:
        return _block("there is no current preview.")
    if args.get("confirmation_id") != preview.get("confirmation_id"):
        return _block("that confirmation_id is not the latest preview shown to the user.")
    p_turn = preview.get("turn", 0)
    if p_turn >= turn:
        return _block("the user has not replied to the preview yet.")
    if not state.get("user_affirmed"):
        return _block("the user's latest message is not a clear yes.")
    yeses = set(state.get("affirm_turns") or [])
    if p_turn + 1 not in yeses:
        return _block("the user's reply right after the preview was not a yes; preview again and re-confirm.")
    needs_second = bool(preview.get("requires_ack")) or args.get("acknowledge_high_value") or args.get(
        "acknowledge_over_budget")
    if needs_second:
        if p_turn + 2 not in yeses or turn != p_turn + 2:
            return _block("this order is over budget or above Rs 2000, so it needs a second, separate yes "
                          "in the next message.")
    elif turn != p_turn + 1:
        return _block("the confirmation is stale; preview again and re-confirm.")
    return None
