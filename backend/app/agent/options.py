"""show_options: a Genie-only tool (not on the MCP server) that turns dishes the user has been shown into
tappable choices in the web app. It accepts only dish ids that came back from search or a menu in this chat,
and only ones the server marked safe_for_you under the current diet and allergies, so every option is a real,
safe dish with its real price."""

from typing import Any

MAX_OPTIONS = 4


def show_options(dish_ids: list[str], tool_context: Any) -> dict:
    """Show the user 2-4 dishes as buttons to choose from. Use for open requests ("something sweet under 200",
    "suggest dinner") after searching; don't add anything to the cart. dish_ids must come from your search or
    menu results in this chat. Then ask in one short line which one they'd like."""
    seen = tool_context.state.get("seen_dishes") or {}
    options, used = [], set()
    for i in dish_ids or []:
        if i in seen and seen[i].get("safe") is True and i not in used and len(options) < MAX_OPTIONS:
            used.add(i)
            d = seen[i]
            options.append({"dish_id": i, "name": d.get("name", ""), "restaurant": d.get("restaurant", ""),
                            "price": d.get("price"), "eta_minutes": d.get("eta"), "rating": d.get("rating"),
                            "spice_level": d.get("spice_level")})
    if not options:
        return {"error": "None of those dishes came from a search or menu in this chat, or they are not safe for the user "
                         "now. Search first, then show options using safe dish ids from the results."}
    tool_context.state["offered_dishes"] = {o["dish_id"]: tool_context.state.get("turn", 0) for o in options}
    return {"options": options}
