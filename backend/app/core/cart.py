"""Per-user cart. Every add re-checks the user's diet, allergens and restaurant status."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.catalog import restaurant_info
from app.core.errors import DomainError
from app.core.rules import Constraints, block_reasons, haversine_km, stricter_diet, travel_minutes
from app.core.sanitize import safe_dish_name, safe_restaurant_name
from app.core.schemas import ActiveConstraints, CartItemOut, CartOut, ConstraintsOut, normalize_allergens
from app.core.menu_cache import DishRec, get_catalog
from app.models import Cart, CartItem, User

MAX_QTY = 20


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).options(selectinload(Cart.items)))
    if cart is None:
        cart = Cart(user_id=user.id, version=0, session_allergens=[], session_diet=None)
        db.add(cart)
        db.flush()
    return cart


def constraints_for(user: User, cart: Cart | None) -> Constraints:
    return Constraints.for_user(user.profile, cart)


def check_dish_allowed(dish: DishRec, c: Constraints) -> None:
    """Raise the first guardrail a dish breaks. Used by cart, preview and place."""
    reasons = block_reasons(dish, c)
    name = safe_dish_name(dish)
    allergen = [r.split(":", 1)[1] for r in reasons if r.startswith("allergen:")]
    if allergen:
        raise DomainError(
            "ALLERGEN_CONFLICT",
            f"{name} ({dish.id}) contains {', '.join(allergen)}, which this user must avoid. "
            "Do not add it; suggest a dish without these allergens instead.",
            {"dish_id": dish.id, "allergens": allergen},
        )
    if reasons:
        raise DomainError(
            "DIET_CONFLICT",
            f"{name} ({dish.id}) is not suitable for a {c.diet} diet. Suggest a {c.diet}-friendly dish instead.",
            {"dish_id": dish.id, "diet": c.diet, "veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly},
        )
    if not dish.restaurant.is_open:
        raise DomainError(
            "RESTAURANT_CLOSED",
            f"{safe_restaurant_name(dish.restaurant)} is closed and cannot take orders. Suggest an open restaurant instead.",
            {"restaurant_id": dish.restaurant_id},
        )


def dish_of(db: Session, dish_id: str) -> DishRec:
    return get_catalog(db).dishes[dish_id]


def _get_dish(db: Session, dish_id: str) -> DishRec:
    dish = get_catalog(db).dishes.get(dish_id.strip().upper())
    if dish is None:
        raise DomainError("NOT_FOUND", f"Dish {dish_id} not found. Use get_menu to find valid dish ids.",
                          {"dish_id": dish_id})
    return dish


def _check_qty(qty: int) -> None:
    if not 1 <= qty <= MAX_QTY:
        raise DomainError("INVALID_QTY", f"Quantity must be between 1 and {MAX_QTY} per dish.", {"quantity": qty})


def cart_out(db: Session, user: User, cart: Cart) -> CartOut:
    c = constraints_for(user, cart)
    dishes = {i.dish_id: dish_of(db, i.dish_id) for i in cart.items}
    items = [
        CartItemOut(
            dish_id=i.dish_id, name=safe_dish_name(dishes[i.dish_id]), qty=i.qty,
            unit_price=dishes[i.dish_id].price, line_total=dishes[i.dish_id].price * i.qty,
            allergens=list(dishes[i.dish_id].allergens), veg_type=dishes[i.dish_id].veg_type,
        )
        for i in cart.items
    ]
    subtotal = sum(i.line_total for i in items)
    eta = None
    name = None
    if cart.items:
        r = dishes[cart.items[0].dish_id].restaurant
        name = restaurant_info(user, r).name
        km = haversine_km(user.profile.lat, user.profile.lng, r.lat, r.lng)
        eta = max(d.prep_minutes for d in dishes.values()) + travel_minutes(km)
    return CartOut(
        restaurant_id=cart.restaurant_id if cart.items else None, restaurant_name=name, items=items,
        subtotal=subtotal, delivery_fee=0, total=subtotal, eta_minutes=eta, version=cart.version,
        active_constraints=ActiveConstraints(diet=c.diet, allergens=sorted(c.allergens)),
    )


def _bump(cart: Cart) -> None:
    cart.version = (cart.version or 0) + 1


def add_to_cart(db: Session, user: User, dish_id: str, qty: int = 1, replace_cart: bool = False) -> CartOut:
    _check_qty(qty)
    dish = _get_dish(db, dish_id)
    cart = get_or_create_cart(db, user)
    check_dish_allowed(dish, constraints_for(user, cart))
    if cart.items and cart.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            current = dish_of(db, cart.items[0].dish_id).restaurant
            raise DomainError(
                "CART_RESTAURANT_MISMATCH",
                f"The cart has items from {restaurant_info(user, current).name}; a cart holds one restaurant. "
                "Ask the user, then call add_to_cart with replace_cart=true to start a new cart.",
                {"cart_restaurant_id": cart.restaurant_id, "dish_restaurant_id": dish.restaurant_id},
            )
        cart.items.clear()
        db.flush()
    line = next((i for i in cart.items if i.dish_id == dish.id), None)
    new_qty = qty + (line.qty if line else 0)
    _check_qty(new_qty)
    if line:
        line.qty = new_qty
    else:
        cart.items.append(CartItem(dish_id=dish.id, qty=qty))
    cart.restaurant_id = dish.restaurant_id
    _bump(cart)
    db.commit()
    return cart_out(db, user, cart)


def update_cart_item(db: Session, user: User, dish_id: str, qty: int) -> CartOut:
    cart = get_or_create_cart(db, user)
    did = dish_id.strip().upper()
    line = next((i for i in cart.items if i.dish_id == did), None)
    if line is None:
        raise DomainError("NOT_FOUND", f"Dish {dish_id} is not in the cart. Call view_cart to see its items.",
                          {"dish_id": dish_id})
    if qty == 0:
        cart.items.remove(line)
    else:
        _check_qty(qty)
        check_dish_allowed(dish_of(db, line.dish_id), constraints_for(user, cart))
        line.qty = qty
    if not cart.items:
        cart.restaurant_id = None
    _bump(cart)
    db.commit()
    return cart_out(db, user, cart)


def view_cart(db: Session, user: User) -> CartOut:
    cart = get_or_create_cart(db, user)
    db.commit()
    return cart_out(db, user, cart)


def set_session_constraints(db: Session, user: User, allergens: list[str], diet: str | None) -> ConstraintsOut:
    """Tighten constraints for this user's ordering session. Never loosens the profile."""
    cart = get_or_create_cart(db, user)
    merged = list(dict.fromkeys([*(cart.session_allergens or []), *normalize_allergens(allergens)]))
    cart.session_allergens = merged
    if diet:
        cart.session_diet = stricter_diet(diet, cart.session_diet)
    _bump(cart)
    db.commit()
    c = constraints_for(user, cart)
    conflicting = [i.dish_id for i in cart.items if block_reasons(dish_of(db, i.dish_id), c)]
    return ConstraintsOut(diet=c.diet, allergens=sorted(c.allergens), conflicting_items=conflicting)
