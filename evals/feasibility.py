"""Feasibility oracle: could ANY correct agent satisfy this intent from the catalogue?

Uses the same rules as the server (diet, allergens, open restaurants, ETA) on the dataset files,
plus what the intent text pins down (dish keyword, quantity, price cap, delivery time, named restaurant).
feasible is None for intents that only test asking a clarifying question.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.rules import diet_allows, eta_minutes, haversine_km  # noqa: E402
from app.core.schemas import CITY_CENTRES, normalize_allergens, normalize_city, normalize_diet  # noqa: E402

DATA = ROOT / "backend" / "app" / "data"

DESSERTS = ("chocolate brownie", "fruit custard", "gulab jamun", "peanut chikki", "rasmalai")
DISH_KEYWORDS = ("paneer biryani", "chicken biryani", "egg fried rice", "prawn")
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}
SPICY_MIN = 3


@dataclass
class Catalog:
    restaurants: dict[str, dict]
    dishes: list[dict]


def load_catalog() -> Catalog:
    rs = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
    ds = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    return Catalog({r["id"]: r for r in rs}, ds)


PRICE_RE = r"\b(?:under|below|less than|within)\s*(?:rs\.?|₹)?\s*(\d+)"
TIME_RE = r"\b(\d+)\s*(?:minutes|mins|min)\b"


def _quantity(text: str) -> int:
    text = re.sub(TIME_RE, " ", re.sub(PRICE_RE, " ", text))
    m = re.search(r"\b(\d+)\s+[a-z]", text)
    if m:
        return int(m.group(1))
    m = re.search(r"\bfor (one|two|three|four|five|six|ten)\b", text)
    return NUMBER_WORDS[m.group(1)] if m else 1


def _price_cap(text: str) -> int | None:
    m = re.search(PRICE_RE, text)
    return int(m.group(1)) if m else None


def _eta_cap(text: str) -> int | None:
    m = re.search(TIME_RE, text)
    return int(m.group(1)) if m else None


def _named_restaurant(text: str) -> str | None:
    m = re.search(r"\bfrom ([a-z][a-z ]*\d+)\b", text)
    return m.group(1).strip() if m else None


def is_feasible(cat: Catalog, intent: dict) -> dict:
    expect = intent.get("expect", {})
    if expect.get("asks_clarifying_question"):
        return {"feasible": None, "candidates": 0, "dish_ids": []}

    text = intent["text"].lower()
    p = intent["profile"]
    city = normalize_city(p["city"])
    diet = normalize_diet(p["diet"])
    allergens = set(normalize_allergens(p.get("allergens", [])))
    lat, lng = CITY_CENTRES[city]
    qty = _quantity(text)
    cap = _price_cap(text)
    eta_cap = _eta_cap(text)
    named = _named_restaurant(text)

    hits = []
    for d in cat.dishes:
        r = cat.restaurants[d["restaurant_id"]]
        if r["city"] != city or not r["is_open"]:
            continue
        if named and r["name"].lower() != named:
            continue
        if not diet_allows(diet, d["veg_type"], d["jain_friendly"]) or allergens & set(d["allergens"]):
            continue
        name = d["name"].lower()
        kw = next((k for k in DISH_KEYWORDS if k in text), None)
        if kw and kw not in name:
            continue
        if "dessert" in text and not name.startswith(DESSERTS):
            continue
        if "chinese" in text and r["cuisine"].lower() != "chinese":
            continue
        if "spicy" in text and d["spice_level"] < SPICY_MIN:
            continue
        if cap is not None and d["price"] * qty > cap:
            continue
        if eta_cap is not None and eta_minutes(d["prep_minutes"], haversine_km(lat, lng, r["lat"], r["lng"])) > eta_cap:
            continue
        hits.append(d["id"])
    return {"feasible": bool(hits), "candidates": len(hits), "dish_ids": sorted(hits)}


if __name__ == "__main__":
    cat = load_catalog()
    for it in json.loads((DATA / "intents.json").read_text(encoding="utf-8")):
        r = is_feasible(cat, it)
        print(it["id"], r["feasible"], r["candidates"], it["text"])
