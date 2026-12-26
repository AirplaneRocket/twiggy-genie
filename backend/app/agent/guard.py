"""ADK tool callbacks: a code-level gate so Genie can never place an order the user didn't confirm.

The MCP server already refuses orders without a valid confirmation_id. This adds the conversational half:
place_order runs only if (1) a preview_order succeeded in an EARLIER turn, (2) its confirmation_id is the
one being used, (3) the user's latest message is a clean "yes", (4) the user hasn't said "no" since the
preview and the preview is recent, and (5) for over-budget / high-value orders, the user said yes in two
separate messages after the preview. Any cart change clears the preview.

It also stops Genie from silently picking a restaurant: if the user saw a dish at several restaurants in an
earlier message and names only the dish, add_to_cart is refused until they say which place. The same goes for
sizes: if a dish comes in several sizes at that restaurant (Regular, Large, Combo...) and the user hasn't said
which, add_to_cart is refused until they choose.
"""

import json
import re
from typing import Any

MUTATING = {"add_to_cart", "update_cart_item", "set_session_constraints"}
STALE_AFTER_TURNS = 4  # a preview older than this many user messages must be shown again
MAX_SEEN = 300
# What must be identical for a yes to an expired preview to carry over to its fresh replacement.
_SAME_ORDER = ("total", "items", "requires_ack", "address", "restaurant_id", "budget")
_LET_GENIE_CHOOSE = re.compile(
    r"\b(any|anything|anyone|either|whichever|cheapest|cheaper|fastest|quickest|nearest|best|top|first|second|"
    r"third|you choose|you pick|your choice|up to you|koi bhi|kahin se bhi)\b", re.IGNORECASE)


def _structured(resp: Any) -> dict:
    if isinstance(resp, dict):
        sc = resp.get("structuredContent")
        if isinstance(sc, dict):
            return sc
    return {}


def _items(sc: dict) -> list:
    return sorted([str(i.get("dish_id")), i.get("qty")] for i in sc.get("items") or [] if isinstance(i, dict))


def _error_code(resp: Any) -> str | None:
    m = re.search(r'error_code\\?"\s*:\s*\\?"(\w+)', json.dumps(resp, default=str))
    return m.group(1) if m else None


def _ok(resp: Any) -> bool:
    return isinstance(resp, dict) and not resp.get("isError")


def after_tool(tool: Any, args: dict, tool_context: Any, tool_response: Any) -> None:
    state = tool_context.state
    turn = state.get("turn", 0)
    if tool.name == "preview_order" and _ok(tool_response):
        sc = _structured(tool_response)
        if sc.get("confirmation_id"):
            fresh = {
                "confirmation_id": sc["confirmation_id"],
                "turn": turn,
                "requires_ack": list(sc.get("requires_ack") or []),
                "total": sc.get("total"),
                "budget": sc.get("budget"),
                "items": _items(sc),
                "address": sc.get("address"),
                "restaurant_id": sc.get("restaurant_id"),
            }
            renew, state["expired_approval"] = state.get("expired_approval"), None
            if renew and renew["turn"] == turn and all(
                    renew.get(k) == fresh[k] for k in _SAME_ORDER):
                # The confirmation timed out while the user was saying yes to this exact cart in THIS message:
                # their yes carries over to the fresh preview instead of asking them again.
                state["last_preview"] = {**fresh, "turn": renew["preview_turn"]}
                asked = renew.get("second_asked")
                state["second_asked"] = {**asked, "confirmation_id": fresh["confirmation_id"]} if asked else None
                state["second_pending"] = None
            else:
                state["last_preview"] = fresh
                state["second_asked"] = None
                # Over budget / high value: the app asks the amount question at the end of this preview turn
                # (settle_second_question), so one yes to it places the order.
                state["second_pending"] = ({"confirmation_id": fresh["confirmation_id"], "turn": turn}
                                           if fresh["requires_ack"] else None)
    elif tool.name == "place_order":
        preview = state.get("last_preview") or {}
        if _ok(tool_response):
            state["cart_restaurant"], state["cart_dishes"], state["cart_total"] = None, [], 0  # placing empties it
            state["last_preview"] = state["expired_approval"] = None
            state["second_asked"] = state["second_pending"] = None
        elif _error_code(tool_response) == "CONFIRMATION_EXPIRED" and preview.get("confirmation_id") == args.get(
                "confirmation_id"):
            # before_tool let this call through, so the user approved this preview in this message.
            state["expired_approval"] = {"turn": turn, "preview_turn": preview["turn"],
                                         "second_asked": state.get("second_asked"),
                                         **{k: preview.get(k) for k in _SAME_ORDER}}
    elif tool.name in MUTATING and _ok(tool_response):
        state["last_preview"] = None
        state["second_asked"] = state["second_pending"] = None
    if tool.name in ("add_to_cart", "update_cart_item", "view_cart") and _ok(tool_response):
        sc = _structured(tool_response)
        state["cart_restaurant"] = sc.get("restaurant_id") if sc.get("items") else None
        state["cart_dishes"] = [str(i.get("dish_id")) for i in sc.get("items") or [] if isinstance(i, dict)]
        state["cart_total"] = sc.get("total") or 0 if sc.get("items") else 0
    if tool.name == "get_profile" and _ok(tool_response):
        state["budget"] = _structured(tool_response).get("budget")
    if tool.name in ("track_order", "list_orders", "cancel_order") and _ok(tool_response):
        _remember_orders(state, _structured(tool_response))
    if tool.name == "set_session_constraints" and _ok(tool_response):
        # Dishes shown before a new diet/allergy may no longer be safe to OFFER, but the user still saw them,
        # so keep them for the restaurant-choice check and only stop offering them until a search shows them again.
        state["seen_dishes"] = {i: {**d, "safe": False} for i, d in (state.get("seen_dishes") or {}).items()}
    if tool.name in ("search_restaurants", "get_menu") and _ok(tool_response):
        _remember_shown(state, _structured(tool_response))
    return None


def _remember_shown(state: dict, sc: dict) -> None:
    """Dishes the user is about to see, keyed by id, with the turn they FIRST appeared in."""
    seen = dict(state.get("seen_dishes") or {})
    turn = state.get("turn", 0)
    groups = [(r.get("name"), r.get("eta_minutes"), r.get("matching_dishes") or []) for r in sc.get("results") or []]
    if isinstance(sc.get("restaurant"), dict):
        groups.append((sc["restaurant"].get("name"), sc["restaurant"].get("eta_minutes"), sc.get("dishes") or []))
    for rname, eta, dishes in groups:
        for d in dishes:
            if not d.get("id"):
                continue
            safe = d.get("safe_for_you") is True  # fail closed: only dishes the server marked safe can be offered
            if d["id"] in seen:  # keep the first-seen turn; refresh what can change
                seen[d["id"]] = {**seen[d["id"]], **_facts(d, eta), "safe": safe}
            else:
                seen[d["id"]] = {"name": d.get("name", ""), "restaurant_id": d.get("restaurant_id"),
                                 "restaurant": rname or "", **_facts(d, eta), "turn": turn, "safe": safe}
    if len(seen) > MAX_SEEN:  # keep the newest
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1]["turn"])[-MAX_SEEN:])
    state["seen_dishes"] = seen


def _facts(d: dict, restaurant_eta: Any) -> dict:
    """What can change between sightings, and what tells same-name dishes apart (the dataset has no descriptions)."""
    return {"price": d.get("price"), "eta": d.get("eta_minutes") or restaurant_eta, "rating": d.get("rating"),
            "spice_level": d.get("spice_level")}


def _base(name: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", name).strip().lower()


def _short(restaurant: str) -> str:
    return re.sub(r"\s*\d+$", "", restaurant).strip().lower()


def _restaurant_choice(state: dict, dish_id: str) -> dict | None:
    if _reordering(state, dish_id):  # the past order already says which place
        return None
    seen = state.get("seen_dishes") or {}
    dish = seen.get(dish_id)
    turn = state.get("turn", 0)
    if not dish or dish["turn"] >= turn:  # not shown to the user before this message: Genie may pick
        return None
    places: dict[str, dict] = {}
    for d in seen.values():
        if d["turn"] < turn and _base(d["name"]) == _base(dish["name"]):
            places.setdefault(d["restaurant_id"], d)
    if len(places) < 2:
        return None
    text = (state.get("last_user_text") or "").lower()
    if _LET_GENIE_CHOOSE.search(text) or any(_short(d["restaurant"]) in text for d in places.values() if d["restaurant"]):
        return None
    if state.get("cart_restaurant") and state["cart_restaurant"] == dish["restaurant_id"]:
        return None
    # If Genie's last message was about ONE of the places that have this dish (its menu, or a suggestion the
    # user said yes to), the user's reply is about that place.
    said = (state.get("last_genie_text") or "").lower()
    if said:
        named = [d for d in places.values() if d["restaurant"] and _short(d["restaurant"]) in said]
        if len(named) == 1 and named[0]["restaurant_id"] == dish["restaurant_id"]:
            return None
    options = " or ".join(f"{d['restaurant']} (Rs {d['price']})" for d in places.values())
    ids = ", ".join(f'"{i}"' for i, d in seen.items() if d["restaurant_id"] in places and places[d["restaurant_id"]] is d)
    return {
        "isError": True,
        "error_code": "ASK_WHICH_RESTAURANT",
        "message": f"Not added: the user has seen {dish['name']} at more than one restaurant and didn't say which. "
                   f"Call show_options with [{ids}] so they can tap one, then "
                   f'ask ONE short question, nothing else: "From {options}?" Add it after they choose.',
    }


_FRESH_CART = re.compile(r"\b(replace|clear|empty|start over|new cart|start (a )?new|switch|discard|remove (the )?"
                         r"(old|other|previous|existing))\b", re.IGNORECASE)


_REORDER = re.compile(r"\b(again|previous|last (time|order)|same as|reorder|re-order|repeat|dobara|phir se)\b",
                      re.IGNORECASE)


def _remember_orders(state: dict, sc: dict) -> None:
    """Dishes in the user's past orders: known ids, and an exact choice when they ask for them again."""
    orders = sc.get("result") if isinstance(sc.get("result"), list) else [sc]
    ordered = dict(state.get("ordered_dishes") or {})
    for o in orders:
        for i in (o.get("items") or []) if isinstance(o, dict) else []:
            if isinstance(i, dict) and i.get("dish_id"):
                ordered[str(i["dish_id"])] = i.get("name", "")
    state["ordered_dishes"] = dict(list(ordered.items())[-MAX_SEEN:])


def _reordering(state: dict, dish_id: str) -> bool:
    return dish_id in (state.get("ordered_dishes") or {}) and bool(_REORDER.search(state.get("last_user_text") or ""))


def _known_dish(state: dict, dish_id: str) -> dict | None:
    """Genie may only add dishes a search, a menu, the cart or a past order showed in this chat: never a guessed id."""
    if any(dish_id in (state.get(k) or {}) for k in ("seen_dishes", "cart_dishes", "ordered_dishes")):
        return None
    return {"isError": True, "error_code": "LOOK_UP_DISH_FIRST",
            "message": "Not added: that dish_id did not come from a search, menu or the cart in this chat. Never "
                       "guess ids. Search or open the restaurant's menu, then add using a dish_id from the results."}


def _replace_ok(state: dict, dish_id: str, replace: bool) -> dict | None:
    """replace_cart=true empties the user's cart: only when they asked for it or said yes to Genie asking."""
    if not replace:  # without replace_cart the server refuses a different restaurant's dish itself
        return None
    # Never judge from cached cart state (it can be stale): replacing always needs the user's OK.
    if _FRESH_CART.search(state.get("last_user_text") or ""):
        return None
    said = (state.get("last_genie_text") or "").lower()
    if state.get("user_affirmed") and "cart" in said and _FRESH_CART.search(said):
        return None
    return {"isError": True, "error_code": "ASK_REPLACE_CART",
            "message": "Not added: replace_cart would empty the user's cart, which has items from another restaurant. "
                       "Ask ONE short question first, e.g. \"Your cart has items from another restaurant. Start a "
                       "new cart with this instead?\" Replace only after they say yes."}


def _size_label(name: str) -> str:
    m = re.search(r"\(([^)]*)\)", name)
    return m.group(1).strip().lower() if m else ""


def _names_exactly(text: str, name: str) -> bool:
    """True if text mentions this exact dish name, not just its base ("X" in "X (Large)" doesn't count)."""
    return re.search(re.escape(name.lower()) + r"(?!\s*\()", text) is not None


def _size_choice(state: dict, dish_id: str) -> dict | None:
    if _reordering(state, dish_id):  # the past order already says which size
        return None
    seen = state.get("seen_dishes") or {}
    dish = seen.get(dish_id)
    if not dish:
        return None
    sizes = {i: d for i, d in seen.items() if d["restaurant_id"] == dish["restaurant_id"]
             and _base(d["name"]) == _base(dish["name"]) and (d.get("safe") is True or i == dish_id)}
    if len(sizes) < 2:
        return None
    turn = state.get("turn", 0)
    text = (state.get("last_user_text") or "").lower()
    if _LET_GENIE_CHOOSE.search(text):
        return None
    offered = state.get("offered_dishes") or {}

    def price_ok(said: str, d: dict) -> bool:  # menus can list one name twice at different prices
        twin = any(o["name"].lower() == d["name"].lower() and o["price"] != d["price"] for o in sizes.values())
        return not twin or re.search(rf"(?<!\d){d['price']}(?!\d)", said.replace(",", "")) is not None

    label = _size_label(dish["name"])
    chose = bool(label and re.search(rf"\b{re.escape(label)}\b", text)) or (
        dish_id in offered and offered[dish_id] < turn and _names_exactly(text, dish["name"]))
    if chose and price_ok(text, dish):
        return None  # named the size (or tapped one of the size buttons shown earlier)
    said = (state.get("last_genie_text") or "").lower()
    if said and [i for i, d in sizes.items() if _names_exactly(said, d["name"]) and price_ok(said, d)] == [dish_id]:
        return None  # yes to Genie's suggestion of exactly this size
    choices = ", ".join(f"{d['name']} (Rs {d['price']})" for d in sizes.values())
    ids = ", ".join(f'"{i}"' for i in sizes)
    return {
        "isError": True,
        "error_code": "ASK_WHICH_SIZE",
        "message": f"Not added: {_base(dish['name']).title()} comes in more than one size here and the user didn't "
                   f"say which ({choices}). Call show_options with [{ids}] so they can tap one, then ask ONE short "
                   f"question: which size would they like? Add it after they choose.",
    }


def _block(reason: str, next_step: str | None = None) -> dict:
    return {
        "isError": True,
        "error_code": "USER_CONFIRMATION_REQUIRED",
        "message": f"Not placed: {reason} " + (next_step or "Show the preview to the user and ask them to confirm; "
                                                           "place the order only after they reply yes."),
    }


def _live_preview(state: dict) -> tuple[dict, list[int]] | None:
    """The current preview and the user's yes-turns since it, or None if it no longer stands."""
    preview = state.get("last_preview")
    if not preview:
        return None
    turn, p_turn = state.get("turn", 0), preview.get("turn", 0)
    if turn - p_turn > STALE_AFTER_TURNS:
        return None
    if any(p_turn < t <= turn for t in state.get("negative_turns") or []):
        return None
    return preview, sorted(t for t in state.get("affirm_turns") or [] if p_turn < t <= turn)


def _rs(n: Any) -> str:
    return f"Rs {n:,}" if isinstance(n, int) else "the total"


def _amount_flags(preview: dict) -> tuple[str, str]:
    """The exact question the app asks for an over-budget / high-value order, and the flags it unlocks."""
    total, budget, acks = preview.get("total"), preview.get("budget"), preview.get("requires_ack") or []
    parts, flags = [], []
    if "OVER_BUDGET" in acks:
        parts.append(f"{_rs(total)}, above your {_rs(budget)} budget")
        flags.append("acknowledge_over_budget=true")
    if "HIGH_VALUE" in acks:
        parts.append(f"a large order of {_rs(total)}")
        flags.append("acknowledge_high_value=true")
    if not parts:
        parts, flags = [f"a large order of {_rs(total)}"], ["the matching acknowledge flag"]
    return f"That's {' and '.join(parts)}. Still go ahead?", " and ".join(flags)


def _second_question(preview: dict) -> str:
    question, flags = _amount_flags(preview)
    return (f'The user\'s first yes is in. The app will now ask them, in its own words: "{question}" '
            "Do not ask it yourself or repeat the amount; reply with one short line such as "
            f'"One more check before I place it." When the user then says yes, call place_order again with the '
            f"same confirmation_id and {flags}. Do not call preview_order again.")


def before_tool(tool: Any, args: dict, tool_context: Any) -> dict | None:
    state = tool_context.state
    if tool.name == "add_to_cart":
        dish_id = str(args.get("dish_id") or "")
        return (_known_dish(state, dish_id) or _replace_ok(state, dish_id, bool(args.get("replace_cart")))
                or _restaurant_choice(state, dish_id) or _size_choice(state, dish_id))
    if tool.name != "place_order":
        return None
    turn = state.get("turn", 0)
    preview = state.get("last_preview")
    if not preview:
        return _block("there is no current preview.")
    if args.get("confirmation_id") != preview.get("confirmation_id"):
        return _block("that confirmation_id is not the latest preview shown to the user.")
    if preview.get("turn", 0) >= turn:
        return _block("the user has not replied to the preview yet.",
                      'Show the preview and ask only "Shall I place this order?"')
    live = _live_preview(state)
    if live is None:
        return _block("the preview is out of date or the user said no since; preview again and re-confirm.")
    _, yeses = live
    if not state.get("user_affirmed") or turn not in yeses:
        return _block("the user's latest message is not a clear yes.",
                      'Answer what they said, then ask only "Shall I place this order?" and wait for a short yes.')
    needs_second = bool(preview.get("requires_ack")) or args.get("acknowledge_high_value") or args.get(
        "acknowledge_over_budget")
    if needs_second and not _second_was_asked(state, preview, turn):
        # The app itself asks the amount question at the end of this turn (settle_second_question), and only
        # the user's very next yes answers it.
        state["second_pending"] = {"confirmation_id": preview["confirmation_id"], "turn": turn}
        return _block("this order is over budget or above Rs 2000, so it needs a second, separate yes.",
                      _second_question(preview))
    return None


def _second_was_asked(state: dict, preview: dict, turn: int) -> bool:
    asked = state.get("second_asked") or {}
    return asked.get("confirmation_id") == preview.get("confirmation_id") and asked.get("turn", -9) + 1 == turn


def settle_second_question(state: dict, turn_ok: bool) -> tuple[dict, str | None]:
    """End of turn: if the guard held an order for the amount question, the APP asks it (so the user sees the
    exact amount, whatever the model wrote) and marks it asked. A failed or stalled turn asks nothing and
    drops the marker, so no later yes can approve an amount the user never saw."""
    pending = state.get("second_pending")
    if not pending:
        return {}, None
    delta: dict = {"second_pending": None}
    live = _live_preview(state)
    if not turn_ok or live is None or live[0].get("confirmation_id") != pending.get("confirmation_id"):
        return delta, None
    delta["second_asked"] = {"confirmation_id": pending["confirmation_id"], "turn": pending["turn"]}
    return delta, _amount_flags(live[0])[0]


def awaiting_confirmation(state: dict) -> dict | None:
    """What the user is being asked to confirm right now (drives the web app's confirm buttons)."""
    live = _live_preview(state)
    if live is None:
        return None
    preview, _ = live
    acks = list(preview.get("requires_ack") or [])
    asked = state.get("second_asked") or {}
    just_asked = asked.get("confirmation_id") == preview.get("confirmation_id") and asked.get("turn") == state.get("turn", 0)
    stage = "second" if acks and just_asked else "first"
    return {"stage": stage, "total": preview.get("total"), "budget": preview.get("budget"), "requires_ack": acks}
