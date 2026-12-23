from types import SimpleNamespace

from app.agent.guard import after_tool, before_tool


def ctx(**state):
    return SimpleNamespace(state=dict(state))


def tool(name):
    return SimpleNamespace(name=name)


PREVIEW_OK = {"isError": False, "structuredContent": {"confirmation_id": "cnf_1", "requires_ack": []}}
PREVIEW_ACK = {"isError": False, "structuredContent": {"confirmation_id": "cnf_2", "requires_ack": ["HIGH_VALUE"]}}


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
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[2, 3])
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


def test_yes_must_directly_follow_preview():
    c = ctx()
    preview(c, turn=1)
    # turn 2 was "no", turn 3 small talk, turn 4 "yes" -> stale preview, must re-preview
    c.state.update(turn=4, user_affirmed=True, affirm_turns=[4])
    assert before_tool(tool("place_order"), {"confirmation_id": "cnf_1"}, c)


def test_second_yes_must_be_consecutive():
    c = ctx()
    preview(c, PREVIEW_ACK, turn=1)
    args = {"confirmation_id": "cnf_2", "acknowledge_high_value": True}
    c.state.update(turn=4, user_affirmed=True, affirm_turns=[2, 4])
    assert before_tool(tool("place_order"), args, c)
    c.state.update(turn=3, user_affirmed=True, affirm_turns=[2, 3])
    assert before_tool(tool("place_order"), args, c) is None
