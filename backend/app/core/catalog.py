"""Restaurant search and menus. Every result is evaluated against the user's constraints."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.core.rules import Constraints, block_reasons, eta_minutes, haversine_km, stricter_diet
from app.core.sanitize import sanitize_description, sanitize_name
from app.core.schemas import DishOut, ExcludedSummary, MenuOut, RestaurantHit, RestaurantInfo, SearchParams, SearchResult
from app.core.menu_cache import DishRec, RestaurantRec, get_catalog, invalidate_catalog  # noqa: F401
from app.models import Cart, User


def user_constraints(db: Session, user: User) -> Constraints:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    return Constraints.for_user(user.profile, cart)


def _distance(user: User, r: RestaurantRec) -> float:
    return haversine_km(user.profile.lat, user.profile.lng, r.lat, r.lng)


def restaurant_info(user: User, r: RestaurantRec) -> RestaurantInfo:
    name, name_flagged = sanitize_name(r.name, f"Restaurant {r.id}")
    cuisine, cuisine_flagged = sanitize_name(r.cuisine, "Unspecified")
    _, desc_flagged = sanitize_description(r.description)
    return RestaurantInfo(
        id=r.id, name=name, city=r.city, cuisine=cuisine, rating=r.rating, is_open=r.is_open,
        open_hours=r.open_hours, price_band=r.price_band, distance_km=round(_distance(user, r), 1),
        content_flagged=desc_flagged or name_flagged or cuisine_flagged,
    )


def dish_out(d: DishRec, c: Constraints, km: float) -> DishOut:
    reasons = block_reasons(d, c)
    name, flagged = sanitize_name(d.name, f"Dish {d.id}")
    return DishOut(
        id=d.id, restaurant_id=d.restaurant_id, name=name, content_flagged=flagged, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
        spice_level=d.spice_level, allergens=list(d.allergens), price=d.price, prep_minutes=d.prep_minutes,
        rating=d.rating, eta_minutes=eta_minutes(d.prep_minutes, km), safe_for_you=not reasons,
        blocked_reasons=reasons,
    )


def _tokens(query: str | None) -> list[re.Pattern]:
    if not query:
        return []
    return [re.compile(rf"\b{re.escape(_singular(t))}(?:s|es)?\b", re.IGNORECASE) for t in re.findall(r"\w+", query)]


def _singular(word: str) -> str:
    """'desserts' and 'dessert' should find the same dishes ('Desserts' cuisine, 'Chocolate Brownie')."""
    w = word.lower()
    if len(w) > 3 and w.endswith("es") and w[-3] in "sxz":
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def search_restaurants(db: Session, user: User, p: SearchParams) -> SearchResult:
    base = user_constraints(db, user)
    c = Constraints(
        diet=stricter_diet(base.diet, p.diet), allergens=base.allergens | frozenset(p.exclude_allergens)
    )
    city = p.city or user.profile.city
    tokens = _tokens(p.query)
    restaurants = get_catalog(db).by_city.get(city, [])

    excluded = ExcludedSummary()
    hits: list[RestaurantHit] = []
    for r in restaurants:
        if p.cuisine and p.cuisine.strip().lower() not in r.cuisine.lower():
            continue
        if p.min_rating is not None and r.rating < p.min_rating:
            continue
        km = _distance(user, r)
        matching: list[DishOut] = []
        for d in r.dishes:
            if tokens and not all(t.search(f"{r.name} {r.cuisine} {d.name}") for t in tokens):
                continue
            if p.max_price is not None and d.price > p.max_price:
                continue
            if p.max_spice is not None and d.spice_level > p.max_spice:
                continue
            if p.min_spice is not None and d.spice_level < p.min_spice:
                continue
            out = dish_out(d, c, km)
            if p.max_eta_minutes is not None and out.eta_minutes > p.max_eta_minutes:
                continue
            if not out.safe_for_you:
                if any(x.startswith("allergen:") for x in out.blocked_reasons):
                    excluded.by_allergen += 1
                else:
                    excluded.by_diet += 1
                if len(excluded.examples) < 3:
                    excluded.examples.append(
                        {"dish_id": d.id, "name": out.name, "restaurant_id": r.id, "reasons": out.blocked_reasons}
                    )
                continue
            if not r.is_open and not p.include_closed:
                excluded.by_closed += 1
                continue
            matching.append(out)
        if not matching:
            continue
        matching.sort(key=lambda x: (-x.rating, x.eta_minutes))
        info = restaurant_info(user, r)
        hits.append(RestaurantHit(**info.model_dump(), eta_minutes=min(m.eta_minutes for m in matching),
                                  matching_dishes=matching[:3]))

    hits.sort(key=lambda h: (-h.rating, h.eta_minutes))
    applied = p.model_dump(exclude_none=True)
    applied.update(city=city, diet=c.diet, allergens_avoided=sorted(c.allergens))
    return SearchResult(applied_filters=applied, results=hits[: p.limit], excluded=excluded)


def get_menu(db: Session, user: User, restaurant_id: str, safe_only: bool = False) -> MenuOut:
    r = get_catalog(db).restaurants.get(restaurant_id.strip().upper())
    if r is None:
        raise DomainError("NOT_FOUND", f"Restaurant {restaurant_id} not found. Use search_restaurants to find valid ids.",
                          {"restaurant_id": restaurant_id})
    c = user_constraints(db, user)
    km = _distance(user, r)
    dishes = [dish_out(d, c, km) for d in r.dishes]
    if safe_only:
        dishes = [d for d in dishes if d.safe_for_you]
    return MenuOut(restaurant=restaurant_info(user, r), dishes=dishes)
