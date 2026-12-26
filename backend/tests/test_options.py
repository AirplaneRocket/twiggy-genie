from types import SimpleNamespace

from app.agent.guard import after_tool
from app.agent.options import show_options

SEEN = {
    "D1": {"name": "Medu Vada", "restaurant_id": "R85", "restaurant": "Sweet Corner 85", "price": 341, "eta": 28, "turn": 1, "safe": True},
    "D9": {"name": "Medu Vada (Combo)", "restaurant_id": "R1", "restaurant": "Chaat Hub 1", "price": 286, "eta": 40, "turn": 1, "safe": True},
    "D2": {"name": "Idli Sambar", "restaurant_id": "R85", "restaurant": "Sweet Corner 85", "price": 409, "eta": 28, "turn": 1, "safe": True},
    "D3": {"name": "Rasmalai", "restaurant_id": "R31", "restaurant": "Biryani Express 31", "price": 124, "eta": 42, "turn": 1, "safe": True},
    "D4": {"name": "Gulab Jamun", "restaurant_id": "R7", "restaurant": "Dosa Junction 7", "price": 99, "eta": 30, "turn": 1, "safe": True},
}


def ctx(seen=None):
    return SimpleNamespace(state={"seen_dishes": dict(SEEN if seen is None else seen)})


def test_options_are_real_dishes_the_user_was_shown():
    r = show_options(["D1", "D_FAKE", "D9"], ctx())
    assert r["options"] == [
        {"dish_id": "D1", "name": "Medu Vada", "restaurant": "Sweet Corner 85", "price": 341, "eta_minutes": 28,
         "rating": None, "spice_level": None, "over_budget_by": None},
        {"dish_id": "D9", "name": "Medu Vada (Combo)", "restaurant": "Chaat Hub 1", "price": 286, "eta_minutes": 40,
         "rating": None, "spice_level": None, "over_budget_by": None},
    ]


def test_options_are_capped_at_four_and_deduplicated():
    r = show_options(["D1", "D1", "D9", "D2", "D3", "D4"], ctx())
    assert [o["dish_id"] for o in r["options"]] == ["D1", "D9", "D2", "D3"]


def test_no_known_dish_is_an_error_genie_can_read():
    r = show_options(["D_FAKE"], ctx({}))
    assert "options" not in r and "search" in r["error"].lower()


def _constraints(c):
    after_tool(SimpleNamespace(name="set_session_constraints"), {"allergens": ["dairy"]}, c,
               {"isError": False, "structuredContent": {}})


def test_new_diet_or_allergy_stops_offering_previously_shown_dishes():
    c = ctx()
    _constraints(c)
    assert show_options(["D3"], c).get("error")


def test_dish_seen_again_after_new_constraints_is_offered_again():
    c = ctx()
    _constraints(c)
    c.state["turn"] = 3
    after_tool(SimpleNamespace(name="search_restaurants"), {}, c, {"isError": False, "structuredContent": {"results": [
        {"name": "Dosa Junction 7", "eta_minutes": 30, "matching_dishes": [
            {"id": "D4", "name": "Gulab Jamun", "restaurant_id": "R7", "price": 99, "safe_for_you": True}]}]}})
    assert [o["dish_id"] for o in show_options(["D3", "D4"], c)["options"]] == ["D4"]
    assert c.state["seen_dishes"]["D4"]["turn"] == 1  # first-seen turn kept for the restaurant-choice check


def test_unsafe_dish_from_a_menu_is_never_an_option():
    c = SimpleNamespace(state={"turn": 1})
    after_tool(SimpleNamespace(name="get_menu"), {}, c, {"isError": False, "structuredContent": {
        "restaurant": {"name": "Sweet Corner 85", "eta_minutes": 28},
        "dishes": [{"id": "M1", "name": "Kheer", "restaurant_id": "R85", "price": 120, "safe_for_you": False},
                   {"id": "M2", "name": "Fruit Bowl", "restaurant_id": "R85", "price": 90, "safe_for_you": True}]}})
    assert [o["dish_id"] for o in show_options(["M1", "M2"], c)["options"]] == ["M2"]
    assert show_options(["M1"], c).get("error")


def test_options_remember_what_the_user_was_offered_and_when():
    c = ctx()
    c.state["turn"] = 2
    show_options(["D3", "D_FAKE"], c)
    assert c.state["offered_dishes"] == {"D3": 2}


def test_options_carry_what_tells_same_name_dishes_apart():
    c = SimpleNamespace(state={"turn": 1})
    after_tool(SimpleNamespace(name="get_menu"), {}, c, {"isError": False, "structuredContent": {
        "restaurant": {"name": "Dragon Hub 67", "eta_minutes": 50},
        "dishes": [{"id": "T1", "name": "Schezwan Fried Rice (Regular)", "restaurant_id": "R67", "price": 341,
                    "rating": 4.4, "spice_level": 5, "eta_minutes": 38, "safe_for_you": True}]}})
    o = show_options(["T1"], c)["options"][0]
    assert (o["rating"], o["spice_level"], o["eta_minutes"]) == (4.4, 5, 38)  # the dish's own ETA, not the place's


def _ctx_with_budget(cart_total=0, cart_restaurant=None):
    c = ctx()
    after_tool(SimpleNamespace(name="get_profile"), {}, c, {"isError": False, "structuredContent": {"budget": 300}})
    if cart_restaurant:
        after_tool(SimpleNamespace(name="view_cart"), {}, c, {"isError": False, "structuredContent": {
            "restaurant_id": cart_restaurant, "items": [{"dish_id": "X1", "qty": 1}], "total": cart_total}})
    return c


def test_options_that_fit_the_budget_come_first_and_say_so():
    r = show_options(["D2", "D1", "D3"], _ctx_with_budget())  # Rs 409, 341, 124 against a Rs 300 budget
    assert [(o["dish_id"], o["over_budget_by"]) for o in r["options"]] == [("D3", 0), ("D2", 109), ("D1", 41)]


def test_budget_counts_what_is_already_in_the_cart_at_that_restaurant():
    r = show_options(["D3", "D4"], _ctx_with_budget(cart_total=250, cart_restaurant="R31"))
    by = {o["dish_id"]: o["over_budget_by"] for o in r["options"]}
    assert by == {"D3": 74, "D4": 0}  # D3 joins the Rs 250 cart; D4 is another restaurant, a fresh cart


def test_no_budget_known_means_no_budget_note():
    assert show_options(["D3"], ctx())["options"][0]["over_budget_by"] is None
