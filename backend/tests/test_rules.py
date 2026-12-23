from types import SimpleNamespace

import pytest

from app.core.errors import DomainError
from app.core.rules import (
    Constraints, block_reasons, diet_allows, eta_minutes, haversine_km, travel_minutes,
)


@pytest.mark.parametrize(
    "diet,veg_type,jain,ok",
    [
        ("veg", "veg", False, True), ("veg", "egg", False, False), ("veg", "nonveg", False, False),
        ("eggetarian", "veg", False, True), ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
        ("jain", "veg", True, True), ("jain", "veg", False, False), ("jain", "egg", False, False),
        ("nonveg", "veg", False, True), ("nonveg", "egg", False, True), ("nonveg", "nonveg", False, True),
    ],
)
def test_diet_matrix(diet, veg_type, jain, ok):
    assert diet_allows(diet, veg_type, jain) is ok


def _dish(**kw):
    base = dict(veg_type="veg", jain_friendly=False, allergens=[])
    base.update(kw)
    return SimpleNamespace(**base)


def test_block_reasons_allergen_only_matching():
    c = Constraints(diet="nonveg", allergens=frozenset({"peanut"}))
    assert block_reasons(_dish(allergens=["peanut", "dairy"]), c) == ["allergen:peanut"]


def test_block_reasons_diet_and_allergen():
    c = Constraints(diet="veg", allergens=frozenset({"egg"}))
    assert block_reasons(_dish(veg_type="egg", allergens=["egg"]), c) == ["allergen:egg", "diet:egg"]
    assert block_reasons(_dish(), c) == []


def test_eta():
    assert travel_minutes(5.0) == 15 + 5
    assert eta_minutes(20, 5.0) == 20 + 15 + 5
    assert travel_minutes(0.0) == 5


def test_haversine_known_distance():
    # Bengaluru centre to ~1 degree north is ~111 km
    assert 110 < haversine_km(12.0, 77.0, 13.0, 77.0) < 112


def _profile(diet, allergens=()):
    return SimpleNamespace(diet=diet, allergens=list(allergens))


def _cart(diet=None, allergens=()):
    return SimpleNamespace(session_diet=diet, session_allergens=list(allergens))


def test_constraints_merge_strictest():
    assert Constraints.for_user(_profile("veg"), _cart("jain")).diet == "jain"
    assert Constraints.for_user(_profile("jain"), _cart("nonveg")).diet == "jain"
    assert Constraints.for_user(_profile("nonveg"), _cart("eggetarian")).diet == "eggetarian"
    assert Constraints.for_user(_profile("veg"), None).diet == "veg"


def test_constraints_merge_allergens():
    c = Constraints.for_user(_profile("veg", ["dairy"]), _cart(None, ["peanut"]))
    assert c.allergens == frozenset({"dairy", "peanut"})


def test_domain_error_payload():
    e = DomainError("NOT_FOUND", "Dish D9999 not found.", {"dish_id": "D9999"})
    assert e.to_dict() == {"error_code": "NOT_FOUND", "message": "Dish D9999 not found.",
                           "details": {"dish_id": "D9999"}}
