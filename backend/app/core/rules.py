"""Pure business rules: diet compatibility, allergens, distance and ETA."""

import math
from dataclasses import dataclass
from typing import Any, Protocol

TRAVEL_KMPH = 20.0
HANDOVER_MINUTES = 5
DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    raise ValueError(f"unknown diet {diet!r}")


def stricter_diet(a: str, b: str | None) -> str:
    if b is None:
        return a
    return a if DIET_STRICTNESS[a] >= DIET_STRICTNESS[b] else b


class _DishLike(Protocol):
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


@dataclass(frozen=True)
class Constraints:
    diet: str
    allergens: frozenset[str]

    @classmethod
    def for_user(cls, profile: Any, cart: Any | None = None) -> "Constraints":
        allergens = set(profile.allergens or [])
        diet = profile.diet
        if cart is not None:
            allergens |= set(cart.session_allergens or [])
            diet = stricter_diet(diet, cart.session_diet)
        return cls(diet=diet, allergens=frozenset(allergens))


def block_reasons(dish: _DishLike, c: Constraints) -> list[str]:
    reasons = [f"allergen:{a}" for a in dish.allergens if a in c.allergens]
    if not diet_allows(c.diet, dish.veg_type, dish.jain_friendly):
        reasons.append(f"diet:{'not_jain' if dish.veg_type == 'veg' else dish.veg_type}")
    return reasons


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def travel_minutes(km: float) -> int:
    return math.ceil(km / TRAVEL_KMPH * 60) + HANDOVER_MINUTES


def eta_minutes(prep: int, km: float) -> int:
    return prep + travel_minutes(km)
