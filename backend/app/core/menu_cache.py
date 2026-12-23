"""In-memory snapshot of the (static) restaurant and dish catalogue: no DB round trip per read.

Refreshed every CACHE_TTL seconds so an operator change (e.g. closing a restaurant) still takes effect.
"""

import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant

CACHE_TTL = 60.0


@dataclass(frozen=True)
class RestaurantRec:
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    dishes: tuple["DishRec", ...] = field(default=(), compare=False, repr=False)


@dataclass(frozen=True)
class DishRec:
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: tuple[str, ...]
    price: int
    prep_minutes: int
    rating: float
    restaurant: RestaurantRec = field(compare=False, repr=False)


@dataclass
class Catalog:
    restaurants: dict[str, RestaurantRec]
    dishes: dict[str, DishRec]
    by_city: dict[str, list[RestaurantRec]]
    loaded_at: float


_lock = threading.Lock()
_cache: Catalog | None = None


def _load(db: Session) -> Catalog:
    rows = db.scalars(select(Restaurant)).all()
    dish_rows = db.scalars(select(Dish).order_by(Dish.id)).all()
    by_rest: dict[str, list[Dish]] = {}
    for d in dish_rows:
        by_rest.setdefault(d.restaurant_id, []).append(d)
    restaurants: dict[str, RestaurantRec] = {}
    dishes: dict[str, DishRec] = {}
    by_city: dict[str, list[RestaurantRec]] = {}
    for r in rows:
        base = RestaurantRec(r.id, r.name, r.city, r.cuisine, r.description, r.lat, r.lng, r.rating, r.open_hours,
                             r.is_open, r.price_band)
        recs = tuple(
            DishRec(d.id, d.restaurant_id, d.name, d.veg_type, d.jain_friendly, d.spice_level, tuple(d.allergens),
                    d.price, d.prep_minutes, d.rating, base)
            for d in by_rest.get(r.id, [])
        )
        object.__setattr__(base, "dishes", recs)
        restaurants[r.id] = base
        by_city.setdefault(r.city, []).append(base)
        for dr in recs:
            dishes[dr.id] = dr
    return Catalog(restaurants, dishes, by_city, time.monotonic())


def get_catalog(db: Session) -> Catalog:
    global _cache
    c = _cache
    if c is not None and time.monotonic() - c.loaded_at < CACHE_TTL:
        return c
    with _lock:
        if _cache is None or time.monotonic() - _cache.loaded_at >= CACHE_TTL:
            _cache = _load(db)
        return _cache


def invalidate_catalog() -> None:
    global _cache
    _cache = None
