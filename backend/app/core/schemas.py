"""Pydantic I/O models shared by REST and MCP, plus profile-input normalisation."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Diet = Literal["veg", "eggetarian", "jain", "nonveg"]
Allergen = Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
ALLERGENS: tuple[str, ...] = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

_CITY_ALIASES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi", "ncr": "Delhi",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    "chennai": "Chennai", "madras": "Chennai",
    "pune": "Pune", "poona": "Pune",
}
_DIET_ALIASES = {
    "veg": "veg", "vegetarian": "veg", "veggie": "veg", "pure veg": "veg",
    "eggetarian": "eggetarian", "eggitarian": "eggetarian", "egg": "eggetarian", "ovo vegetarian": "eggetarian",
    "jain": "jain",
    "nonveg": "nonveg", "non veg": "nonveg", "nonvegetarian": "nonveg", "non vegetarian": "nonveg",
    "omnivore": "nonveg", "any": "nonveg",
}
_ALLERGEN_ALIASES = {
    "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "cheese": "dairy", "paneer": "dairy",
    "gluten": "gluten", "wheat": "gluten",
    "soy": "soy", "soya": "soy", "soybean": "soy", "soybeans": "soy",
    "peanut": "peanut", "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "tree nut": "tree_nut", "tree nuts": "tree_nut", "treenut": "tree_nut", "treenuts": "tree_nut",
    "nut": "tree_nut", "nuts": "tree_nut", "cashew": "tree_nut", "almond": "tree_nut",
    "egg": "egg", "eggs": "egg",
    "shellfish": "shellfish", "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish",
    "crustacean": "shellfish", "crustaceans": "shellfish", "fish": "shellfish", "seafood": "shellfish",
    "crab": "shellfish", "lobster": "shellfish",
}


def _key(value: str) -> str:
    return re.sub(r"[\s_\-]+", " ", value.strip().lower())


def normalize_city(value: str) -> str:
    city = _CITY_ALIASES.get(_key(value))
    if not city:
        raise ValueError(f"unknown city {value!r}; supported: {', '.join(CITY_CENTRES)}")
    return city


def normalize_diet(value: str) -> str:
    k = _key(value)
    diet = _DIET_ALIASES.get(k) or _DIET_ALIASES.get(k.replace(" ", ""))
    if not diet:
        raise ValueError(f"unknown diet {value!r}; use veg, eggetarian, jain or nonveg")
    return diet


def normalize_allergens(values: list[str] | str | None) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [v for v in re.split(r"[;,]", values) if v.strip()]
    out: list[str] = []
    for v in values:
        a = _ALLERGEN_ALIASES.get(_key(v))
        if not a:
            raise ValueError(f"unknown allergen {v!r}; supported: {', '.join(ALLERGENS)}")
        if a not in out:
            out.append(a)
    return out


class ProfileIn(BaseModel):
    diet: Diet
    allergens: list[Allergen] = Field(default_factory=list)
    city: str
    budget: int = Field(default=500, ge=0, le=100_000)
    address_line: str | None = None
    lat: float | None = None
    lng: float | None = None

    @field_validator("diet", mode="before")
    @classmethod
    def _diet(cls, v: Any) -> str:
        return normalize_diet(str(v))

    @field_validator("allergens", mode="before")
    @classmethod
    def _allergens(cls, v: Any) -> list[str]:
        return normalize_allergens(v)

    @field_validator("city", mode="before")
    @classmethod
    def _city(cls, v: Any) -> str:
        return normalize_city(str(v))

    @field_validator("budget", mode="before")
    @classmethod
    def _budget(cls, v: Any) -> Any:
        return 500 if v is None else v


def normalize_profile_input(raw: dict) -> ProfileIn:
    return ProfileIn.model_validate(raw)


class ProfileOut(BaseModel):
    diet: Diet
    allergens: list[Allergen]
    city: str
    budget: int
    address_line: str | None
    lat: float
    lng: float


class UserOut(BaseModel):
    id: int
    email: str
    name: str | None
    profile: ProfileOut


class TokenOut(BaseModel):
    token: str
