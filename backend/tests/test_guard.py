from types import SimpleNamespace

from app.agent.guard import after_tool, awaiting_confirmation, before_tool, settle_second_question


def ctx(**state):
    return SimpleNamespace(state=dict(state))


def tool(name):
    return SimpleNamespace(name=name)


PREVIEW_OK = {"isError": False, "structuredContent": {"confirmation_id": "cnf_1", "requires_ack": []}}
PREVIEW_ACK = {"isError": False, "structuredContent": {"confirmation_id": "cnf_2", "requires_ack": ["HIGH_VALUE"],
                                                       "total": 2450, "budget": 5000}}
PREVIEW_OVER = {"isError": False, "structuredContent": {"confirmation_id": "cnf_3", "requires_ack": ["OVER_BUDGET"],
                                                        "total": 682, "budget": 500}}


def deliver(c, turn_ok=True):
    delta, question = settle_second_question(c.state, turn_ok)
    c.state.update(delta)
    return question


def preview(c, response=PREVIEW_OK, turn=1):
    c.state["turn"] = turn
    after_tool(tool("preview_order"), {}, c, response)


def test_place_blocked_without_preview():
    c = ctx(turn=2, user_affirmed=True, affirm_turns=[2])
    r = before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)
    assert r and r["error_code"] == "USER_CONFIRMATION_REQUIRED"


def test_place_blocked_in_same_turn_as_preview():
    c = ctx()
    preview(c, turn=1)
    c.state.update(user_affirmed=True, affirm_turns=[1])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_place_allowed_after_yes_next_turn():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c) is None


def test_place_blocked_without_yes():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=2, user_affirmed=False, affirm_turns=[])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_place_blocked_with_other_id():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_other"}, c)


def test_ack_needs_two_separate_yeses():
    c = ctx()
    preview(c, PREVIEW_ACK, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    args = {"confirmation_id": "cnf_2", "acknowledge_high_value": True}
    assert before_tool(tool("place_order"), args, c)
    deliver(c, turn_ok=False)  # the turn failed: the question was never shown
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[2, 3])
    assert before_tool(tool("place_order"), args, c)
    assert deliver(c) == "That's a large order of Rs 2,450. Still go ahead?"
    c.state.update(turn=4, user_affirmed=True, affirm_turns=[2, 3, 4])
    assert before_tool(tool("place_order"), args, c) is None


def test_ack_flag_without_preview_ack_still_needs_two():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1", "acknowledge_over_budget": True}, c)


def test_cart_mutation_clears_preview():
    c = ctx()
    preview(c, turn=1)
    c.state["turn"] = 2
    after_tool(tool("add_to_cart"), {"dish_id": "D1"}, c, {"isError": False, "structuredContent": {}})
    c.state.update(user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_failed_preview_not_recorded():
    c = ctx()
    preview(c, {"isError": True, "content": [{"type": "text", "text": "ALLERGEN_CONFLICT"}]}, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_other_tools_pass():
    assert before_tool(tool("search_restaurants"), {}, ctx()) is None


def test_yes_after_a_question_still_counts():
    c = ctx()
    preview(c, turn=1)
    # turn 2 "what's the ETA?" (Genie answers and asks again), turn 3 "yes"
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[3], negative_turns=[])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c) is None


def test_no_after_preview_invalidates_it():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[3], negative_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_old_preview_is_stale():
    c = ctx()
    preview(c, turn=1)
    c.state.update(turn=6, user_affirmed=True, affirm_turns=[6], negative_turns=[])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_second_yes_must_answer_the_question_just_asked():
    c = ctx()
    preview(c, PREVIEW_ACK, turn=1)
    args = {"confirmation_id": "cnf_2", "acknowledge_high_value": True}
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2], negative_turns=[])
    assert before_tool(tool("place_order"), args, c)
    deliver(c)
    # turn 3 was "what's the ETA?", turn 4 "yes": the amount question is asked again
    c.state.update(turn=4, user_affirmed=True, affirm_turns=[2, 4])
    assert before_tool(tool("place_order"), args, c)
    deliver(c)
    c.state.update(turn=5, affirm_turns=[2, 4, 5])
    assert before_tool(tool("place_order"), args, c) is None


def test_question_lost_to_a_stalled_reply_does_not_count():
    c = ctx()
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2], negative_turns=[])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    deliver(c, turn_ok=False)  # the stream stalled before Genie said anything
    c.state.update(turn=3, affirm_turns=[2, 3])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)


def test_yeses_to_other_questions_never_approve_an_over_budget_order():
    c = ctx()
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[2, 3], negative_turns=[])
    r = before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    assert r and "Rs 682" in r["message"]
    deliver(c)
    c.state.update(turn=4, affirm_turns=[2, 3, 4])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c) is None


def test_new_preview_forgets_the_amount_question():
    c = ctx()
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2], negative_turns=[])
    before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    deliver(c)
    preview(c, {"isError": False, "structuredContent": {"confirmation_id": "cnf_4", "requires_ack": ["OVER_BUDGET"],
                                                         "total": 700, "budget": 500}}, turn=3)
    c.state.update(turn=4, user_affirmed=True, affirm_turns=[2, 4])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_4", "acknowledge_over_budget": True}, c)


def test_first_yes_block_tells_genie_the_exact_budget_question():
    c = ctx()
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2], negative_turns=[])
    r = before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    assert r and "Rs 682" in r["message"] and "Rs 500" in r["message"] and "acknowledge_over_budget" in r["message"]
    assert "preview again" not in r["message"].lower()


def test_awaiting_confirmation_stages():
    c = ctx()
    assert awaiting_confirmation(c.state) is None
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(affirm_turns=[], negative_turns=[])
    assert awaiting_confirmation(c.state) == {"stage": "first", "total": 682, "budget": 500,
                                              "requires_ack": ["OVER_BUDGET"]}
    c.state.update(turn=2, affirm_turns=[2], user_affirmed=True)
    assert awaiting_confirmation(c.state)["stage"] == "first"  # a yes alone doesn't mean the amount was asked
    before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    assert awaiting_confirmation(c.state)["stage"] == "first"  # held, but not yet shown to the user
    deliver(c)
    assert awaiting_confirmation(c.state)["stage"] == "second"
    c.state.update(turn=3, negative_turns=[3])
    assert awaiting_confirmation(c.state) is None


def test_awaiting_confirmation_simple_order_stays_first():
    c = ctx()
    preview(c, PREVIEW_OK, turn=1)
    c.state.update(turn=2, affirm_turns=[2], negative_turns=[])
    assert awaiting_confirmation(c.state)["stage"] == "first"


# ---------- restaurant choice ----------

def _dish(i, name, rid, price):
    return {"id": i, "name": name, "restaurant_id": rid, "price": price, "safe_for_you": True}


SEARCH_TWO_VADAS = {"isError": False, "structuredContent": {"results": [
    {"id": "R85", "name": "Sweet Corner 85", "matching_dishes": [_dish("D1", "Medu Vada", "R85", 341),
                                                                  _dish("D2", "Idli Sambar", "R85", 409)]},
    {"id": "R1", "name": "Chaat Hub 1", "matching_dishes": [_dish("D9", "Medu Vada (Combo)", "R1", 286)]},
]}}


def shown(c, turn=1, response=SEARCH_TWO_VADAS):
    c.state["turn"] = turn
    after_tool(tool("search_restaurants"), {}, c, response)


def add(c, dish_id, text, turn=2):
    c.state.update(turn=turn, last_user_text=text)
    return before_tool(tool("add_to_cart"), {"dish_id": dish_id}, c)


def test_ambiguous_dish_from_a_shown_list_asks_which_restaurant():
    c = ctx()
    shown(c)
    r = add(c, "D1", "medu vada")
    assert r and r["error_code"] == "ASK_WHICH_RESTAURANT"
    assert "Sweet Corner 85 (Rs 341)" in r["message"] and "Chaat Hub 1 (Rs 286)" in r["message"]
    assert 'show_options with ["D1", "D9"]' in r["message"]


def test_new_constraints_do_not_erase_what_the_user_saw():
    c = ctx()
    shown(c)
    c.state["turn"] = 2
    after_tool(tool("set_session_constraints"), {"allergens": ["dairy"]}, c, {"isError": False, "structuredContent": {}})
    r = add(c, "D1", "medu vada", turn=3)
    assert r and r["error_code"] == "ASK_WHICH_RESTAURANT"


def test_naming_the_restaurant_allows_the_add():
    c = ctx()
    shown(c)
    assert add(c, "D1", "medu vada from sweet corner") is None


def test_letting_genie_choose_allows_the_add():
    c = ctx()
    shown(c)
    assert add(c, "D9", "the cheapest medu vada") is None
    assert add(c, "D1", "any medu vada is fine") is None


def test_dish_at_one_shown_restaurant_is_added():
    c = ctx()
    shown(c)
    assert add(c, "D2", "idli sambar") is None


def test_fresh_search_in_the_same_turn_lets_genie_pick():
    # "chicken biryani for two" as a new request: the user hasn't seen a list yet
    c = ctx()
    shown(c, turn=2)
    assert add(c, "D1", "medu vada", turn=2) is None


def test_same_restaurant_as_the_cart_is_added():
    c = ctx()
    shown(c)
    c.state["turn"] = 2
    after_tool(tool("add_to_cart"), {"dish_id": "D2"}, c,
               {"isError": False, "structuredContent": {"restaurant_id": "R85", "items": [{"dish_id": "D2"}]}})
    assert add(c, "D1", "add a medu vada too", turn=3) is None


def test_research_does_not_hide_that_the_user_saw_the_list():
    c = ctx()
    shown(c, turn=1)
    shown(c, turn=2)  # Genie searched again in the user's "medu vada" turn
    assert add(c, "D1", "medu vada")


def test_backend_writes_the_amount_question_itself():
    c = ctx()
    preview(c, PREVIEW_OVER, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2], negative_turns=[])
    r = before_tool(tool("place_order"), {"confirmation_id": "cnf_3", "acknowledge_over_budget": True}, c)
    assert "do not ask" in r["message"].lower()
    assert deliver(c) == "That's Rs 682, above your Rs 500 budget. Still go ahead?"
    assert deliver(c) is None  # only once


def test_no_question_when_nothing_is_pending():
    c = ctx()
    preview(c, PREVIEW_OK, turn=1)  # within budget: no amount question
    assert settle_second_question(c.state, True) == ({}, None)


SEARCH_RASMALAI = {"isError": False, "structuredContent": {"results": [
    {"id": "R31", "name": "Biryani Express 31", "matching_dishes": [_dish("D31", "Rasmalai", "R31", 124)]},
    {"id": "R55", "name": "Desi Cafe 55", "matching_dishes": [_dish("D55", "Rasmalai (Large)", "R55", 126)]},
]}}


def test_yes_to_genies_own_single_suggestion_is_a_choice():
    c = ctx()
    shown(c, response=SEARCH_RASMALAI)
    c.state.update(user_affirmed=True,
                   last_genie_text="Your cart has Medu Vada from Sweet Corner 85. Shall I swap it for Rasmalai "
                                   "from Biryani Express 31 (Rs 124)?")
    assert add(c, "D31", "yes do it") is None


def test_yes_to_a_list_of_places_still_asks_which():
    c = ctx()
    shown(c, response=SEARCH_RASMALAI)
    c.state.update(user_affirmed=True,
                   last_genie_text="Rasmalai is at Biryani Express 31 (Rs 124) and Desi Cafe 55 (Rs 126). Want some?")
    assert add(c, "D31", "yes")


def test_yes_cannot_redirect_to_a_place_genie_did_not_suggest():
    c = ctx()
    shown(c, response=SEARCH_RASMALAI)
    c.state.update(user_affirmed=True, last_genie_text="Shall I add Rasmalai from Biryani Express 31?")
    assert add(c, "D55", "yes do it")


SEARCH_PBM = {"isError": False, "structuredContent": {"results": [
    {"id": "R73", "name": "Tadka Cafe 73", "matching_dishes": [_dish("D73", "Paneer Butter Masala", "R73", 409)]},
    {"id": "R49", "name": "Chaat House 49", "matching_dishes": [_dish("D49", "Paneer Butter Masala", "R49", 380)]},
]}}


def test_reply_while_talking_about_one_restaurant_picks_it():
    # Genie just listed Tadka Cafe 73's menu; "yes add paneer butter masala and rice" is about that place.
    c = ctx()
    shown(c, response=SEARCH_PBM)
    c.state.update(user_affirmed=False,
                   last_genie_text="At Tadka Cafe 73: Paneer Butter Masala Rs 409, Jeera Rice Rs 272. Add any?")
    assert add(c, "D73", "yes add paneer butter masala and rice") is None
    assert add(c, "D49", "yes add paneer butter masala and rice")  # not the place being discussed


# ---------- size choice ----------

MENU_SIZES = {"isError": False, "structuredContent": {
    "restaurant": {"id": "R67", "name": "Dragon Hub 67", "eta_minutes": 50},
    "dishes": [dict(_dish("S0", "Schezwan Fried Rice", "R67", 300), safe_for_you=True),
               dict(_dish("S1", "Schezwan Fried Rice (Regular)", "R67", 272), safe_for_you=True),
               dict(_dish("S2", "Schezwan Fried Rice (Large)", "R67", 409), safe_for_you=True),
               dict(_dish("S3", "Schezwan Fried Rice (Combo)", "R67", 450), safe_for_you=False),
               dict(_dish("E1", "Egg Fried Rice", "R67", 409), safe_for_you=True)]}}


def menu(c, turn=1):
    c.state["turn"] = turn
    after_tool(tool("get_menu"), {}, c, MENU_SIZES)


def test_dish_with_several_sizes_asks_which_size():
    c = ctx()
    menu(c)
    r = add(c, "S1", "yes add schezwan fried rice")
    assert r and r["error_code"] == "ASK_WHICH_SIZE"
    assert "Schezwan Fried Rice (Regular) (Rs 272)" in r["message"] and "Schezwan Fried Rice (Large) (Rs 409)" in r["message"]
    assert 'show_options with ["S0", "S1", "S2"]' in r["message"]  # the unsafe combo is not offered


def test_sizes_seen_in_the_same_turn_still_ask():
    c = ctx()
    menu(c, turn=2)
    assert add(c, "S0", "schezwan fried rice", turn=2)["error_code"] == "ASK_WHICH_SIZE"


def test_naming_the_size_allows_the_add():
    c = ctx()
    menu(c)
    assert add(c, "S2", "the large one please") is None
    assert add(c, "S1", "large") is not None  # Genie picked a size the user did not ask for


def test_letting_genie_choose_the_size_allows_the_add():
    c = ctx()
    menu(c)
    assert add(c, "S1", "any size is fine") is None


def test_tapping_an_offered_size_allows_the_add():
    from app.agent.options import show_options
    c = ctx()
    menu(c)
    c.state["turn"] = 2
    show_options(["S0", "S1", "S2"], c)
    assert add(c, "S0", "Add Schezwan Fried Rice from Dragon Hub 67", turn=3) is None


def test_yes_to_genies_one_size_suggestion_allows_the_add():
    c = ctx(last_genie_text="Shall I add Schezwan Fried Rice (Large) for Rs 409?")
    menu(c)
    assert add(c, "S2", "yes") is None
    c.state["last_genie_text"] = "Schezwan Fried Rice (various sizes, from Rs 272). Anything else?"
    assert add(c, "S1", "yes add schezwan fried rice") is not None


def test_dish_with_one_size_is_added():
    c = ctx()
    menu(c)
    assert add(c, "E1", "egg fried rice") is None


MENU_TWINS = {"isError": False, "structuredContent": {
    "restaurant": {"id": "R67", "name": "Dragon Hub 67", "eta_minutes": 50},
    "dishes": [dict(_dish("T1", "Schezwan Fried Rice (Regular)", "R67", 341), safe_for_you=True),
               dict(_dish("T2", "Schezwan Fried Rice (Regular)", "R67", 272), safe_for_you=True),
               dict(_dish("T3", "Schezwan Fried Rice (Large)", "R67", 1409), safe_for_you=True)]}}


def twins(c, turn=1):
    c.state["turn"] = turn
    after_tool(tool("get_menu"), {}, c, MENU_TWINS)


def test_same_name_at_two_prices_needs_the_price():
    c = ctx()
    twins(c)
    assert add(c, "T2", "regular please")["error_code"] == "ASK_WHICH_SIZE"
    assert add(c, "T2", "the regular one for 272") is None
    assert add(c, "T1", "the regular one for 272") is not None


def test_tapped_button_with_price_picks_the_right_twin():
    from app.agent.options import show_options
    c = ctx()
    twins(c)
    c.state["turn"] = 2
    show_options(["T1", "T2", "T3"], c)
    assert add(c, "T2", "Add Schezwan Fried Rice (Regular) for ₹272 from Dragon Hub 67", turn=3) is None
    assert add(c, "T1", "Add Schezwan Fried Rice (Regular) for ₹272 from Dragon Hub 67", turn=3) is not None
    assert add(c, "T3", "Add Schezwan Fried Rice (Large) for ₹1,409 from Dragon Hub 67", turn=3) is None


def test_genie_suggesting_one_twin_by_price_allows_yes():
    c = ctx(last_genie_text="Shall I add Schezwan Fried Rice (Regular) for Rs 272?")
    twins(c)
    assert add(c, "T2", "yes") is None


# ---------- one yes for over-budget orders, expiry, after placing ----------

ITEMS = [{"dish_id": "E1", "qty": 1}, {"dish_id": "S1", "qty": 1}]


def _pv(cid, total=750, items=ITEMS, ack=("OVER_BUDGET",)):
    return {"isError": False, "structuredContent": {"confirmation_id": cid, "requires_ack": list(ack),
                                                    "total": total, "budget": 500, "items": items}}


EXPIRED = {"isError": True, "content": [{"type": "text", "text": "Error executing tool place_order: "
           '{"error_code": "CONFIRMATION_EXPIRED", "message": "Preview expired."}'}]}


def test_over_budget_preview_asks_the_amount_question_itself_so_one_yes_places():
    c = ctx(negative_turns=[])
    preview(c, _pv("cnf_a"), turn=1)
    assert deliver(c) == "That's Rs 750, above your Rs 500 budget. Still go ahead?"
    assert awaiting_confirmation(c.state)["stage"] == "second"
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_a", "acknowledge_over_budget": True}, c) is None


def test_question_in_between_means_the_amount_is_asked_again():
    c = ctx(negative_turns=[])
    preview(c, _pv("cnf_a"), turn=1)
    deliver(c)
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[3])  # turn 2 was "what's the ETA?"
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_a", "acknowledge_over_budget": True}, c)


def test_preview_turn_that_failed_asks_nothing():
    c = ctx(negative_turns=[])
    preview(c, _pv("cnf_a"), turn=1)
    assert deliver(c, turn_ok=False) is None
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_a", "acknowledge_over_budget": True}, c)


def _approved_then_expired(c):
    preview(c, _pv("cnf_a"), turn=1)
    deliver(c)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    args = {"confirmation_id": "cnf_a", "acknowledge_over_budget": True}
    assert before_tool(tool("place_order"), args, c) is None
    after_tool(tool("place_order"), args, c, EXPIRED)


def test_expired_confirmation_for_the_same_cart_keeps_the_users_yes():
    c = ctx(negative_turns=[])
    _approved_then_expired(c)
    after_tool(tool("preview_order"), {}, c, _pv("cnf_b"))
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_b", "acknowledge_over_budget": True}, c) is None


def test_expired_confirmation_with_a_different_cart_needs_a_new_yes():
    c = ctx(negative_turns=[])
    _approved_then_expired(c)
    after_tool(tool("preview_order"), {}, c, _pv("cnf_b", total=900))
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_b", "acknowledge_over_budget": True}, c)


def test_expired_yes_does_not_carry_into_a_later_message():
    c = ctx(negative_turns=[])
    _approved_then_expired(c)
    c.state.update(turn=3, user_affirmed=False, affirm_turns=[2])
    after_tool(tool("preview_order"), {}, c, _pv("cnf_b"))
    c.state.update(turn=3)
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_b", "acknowledge_over_budget": True}, c)


def test_placed_order_leaves_nothing_to_confirm():
    c = ctx(negative_turns=[])
    preview(c, PREVIEW_OK, turn=1)
    c.state.update(turn=2, user_affirmed=True, affirm_turns=[2])
    after_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c,
               {"isError": False, "structuredContent": {"id": 86, "status": "PLACED"}})
    assert awaiting_confirmation(c.state) is None
    c.state.update(turn=3)
    assert awaiting_confirmation(c.state) is None


# ---------- no guessed dish ids, no silent cart wipe ----------

def test_dish_never_shown_cannot_be_added():
    c = ctx()
    shown(c)
    r = add(c, "D0002", "add chettinad chicken")
    assert r and r["error_code"] == "LOOK_UP_DISH_FIRST"


def test_dish_already_in_the_cart_can_be_added_again():
    c = ctx(turn=1)
    after_tool(tool("view_cart"), {}, c, {"isError": False, "structuredContent": {
        "restaurant_id": "R9", "items": [{"dish_id": "D77", "qty": 1}]}})
    assert add(c, "D77", "one more of that") is None


def replace(c, dish_id, text, genie="", turn=2):
    c.state.update(turn=turn, last_user_text=text, last_genie_text=genie, user_affirmed=text.startswith("yes"))
    return before_tool(tool("add_to_cart"), {"dish_id": dish_id, "replace_cart": True}, c)


def test_emptying_another_restaurants_cart_needs_the_users_ok():
    c = ctx(cart_restaurant="R001")
    shown(c)
    r = replace(c, "D2", "add idli sambar")
    assert r and r["error_code"] == "ASK_REPLACE_CART"


def test_user_asking_for_a_fresh_cart_allows_replacing():
    c = ctx(cart_restaurant="R001")
    shown(c)
    assert replace(c, "D2", "clear my cart and add idli sambar") is None


def test_yes_to_genies_new_cart_question_allows_replacing():
    c = ctx(cart_restaurant="R001")
    shown(c)
    assert replace(c, "D2", "yes", genie="Your cart has items from Chaat Hub 1. Start a new cart instead?") is None
    assert replace(c, "D2", "yes", genie="Shall I add idli sambar?") is not None


def test_expired_yes_does_not_carry_to_a_new_address_or_restaurant():
    for change in ({"address": {"address_line": "New flat"}}, {"restaurant_id": "R99"}, {"budget": 300}):
        c = ctx(negative_turns=[])
        _approved_then_expired(c)
        fresh = _pv("cnf_b")
        fresh["structuredContent"].update(change)
        after_tool(tool("preview_order"), {}, c, fresh)
        assert before_tool(tool("place_order"), {"confirmation_id": "cnf_b", "acknowledge_over_budget": True}, c), change


def test_replacing_the_cart_always_needs_the_users_ok():
    for cart in ({"cart_restaurant": "R85"}, {"cart_restaurant": None, "cart_dishes": []}):
        c = ctx(**cart)
        shown(c)
        r = replace(c, "D2", "add idli sambar")
        assert r and r["error_code"] == "ASK_REPLACE_CART", cart


# ---------- reordering a past order ----------

PAST_ORDER = {"isError": False, "structuredContent": {"result": [{"id": 97, "status": "CANCELLED", "restaurant_id": "R67",
              "items": [{"dish_id": "S2", "name": "Schezwan Fried Rice (Large)", "qty": 1, "unit_price": 409}]}]}}


def test_reordering_a_past_dish_needs_no_size_question():
    c = ctx()
    menu(c)
    after_tool(tool("list_orders"), {}, c, PAST_ORDER)
    assert add(c, "S2", "can you add the previous items again?") is None
    assert add(c, "S1", "can you add the previous items again?")["error_code"] == "ASK_WHICH_SIZE"  # not in that order


def test_past_order_dish_counts_as_known():
    c = ctx(turn=1)
    after_tool(tool("list_orders"), {}, c, PAST_ORDER)
    assert add(c, "S2", "same as last time") is None
