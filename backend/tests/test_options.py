from types import SimpleNamespace

from app.agent.guard import after_tool
from app.agent.options import show_options

SEEN = {
    "D1": {"name": "Medu Vada", "restaurant_id": "R85", "restaurant": "Sweet Corner 85", "price": 341, "eta": 28, "turn": 1},
    "D9": {"name": "Medu Vada (Combo)", "restaurant_id": "R1", "restaurant": "Chaat Hub 1", "price": 286, "eta": 40, "turn": 1},
    "D2": {"name": "Idli Sambar", "restaurant_id": "R85", "restaurant": "Sweet Corner 85", "price": 409, "eta": 28, "turn": 1},
    "D3": {"name": "Rasmalai", "restaurant_id": "R31", "restaurant": "Biryani Express 31", "price": 124, "eta": 42, "turn": 1},
    "D4": {"name": "Gulab Jamun", "restaurant_id": "R7", "restaurant": "Dosa Junction 7", "price": 99, "eta": 30, "turn": 1},
}


def ctx(seen=None):
    return SimpleNamespace(state={"seen_dishes": dict(SEEN if seen is None else seen)})


def test_options_are_real_dishes_the_user_was_shown():
    r = show_options(["D1", "D_FAKE", "D9"], ctx())
    assert r["options"] == [
        {"dish_id": "D1", "name": "Medu Vada", "restaurant": "Sweet Corner 85", "price": 341, "eta_minutes": 28},
        {"dish_id": "D9", "name": "Medu Vada (Combo)", "restaurant": "Chaat Hub 1", "price": 286, "eta_minutes": 40},
    ]


def test_options_are_capped_at_four_and_deduplicated():
    r = show_options(["D1", "D1", "D9", "D2", "D3", "D4"], ctx())
    assert [o["dish_id"] for o in r["options"]] == ["D1", "D9", "D2", "D3"]


def test_no_known_dish_is_an_error_genie_can_read():
    r = show_options(["D_FAKE"], ctx({}))
    assert "options" not in r and "search" in r["error"].lower()


def test_new_diet_or_allergy_forgets_previously_shown_dishes():
    c = ctx()
    after_tool(SimpleNamespace(name="set_session_constraints"), {"allergens": ["dairy"]}, c,
               {"isError": False, "structuredContent": {}})
    assert show_options(["D3"], c).get("error")
