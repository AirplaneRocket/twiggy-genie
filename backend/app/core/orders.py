"""Preview -> confirm -> place, order tracking and cancellation."""

import hashlib
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.cart import cart_out, check_dish_allowed, constraints_for, dish_of, get_or_create_cart
from app.core.menu_cache import get_catalog
from app.core.errors import DomainError
from app.core.rules import haversine_km, travel_minutes
from app.core.sanitize import safe_restaurant_name
from app.core.schemas import AddressOut, OrderItemOut, OrderOut, PreviewOut, TimelineEntry
from app.models import Order, OrderPreview, User, aware, utcnow

PREVIEW_TTL = timedelta(minutes=10)
IST = ZoneInfo("Asia/Kolkata")  # every city in the dataset is in India
HIGH_VALUE_THRESHOLD = 2000
CANCELLABLE = ("PLACED", "ACCEPTED", "PREPARING")
TERMINAL = ("DELIVERED", "CANCELLED")


def clock() -> datetime:
    return utcnow()


def _cart_hash(cart) -> str:
    key = ",".join(f"{i.dish_id}x{i.qty}" for i in sorted(cart.items, key=lambda i: i.dish_id))
    return hashlib.sha256(key.encode()).hexdigest()


def _address(user: User) -> AddressOut:
    p = user.profile
    return AddressOut(address_line=p.address_line, city=p.city, lat=p.lat, lng=p.lng)


def _validated_cart(db: Session, user: User):
    cart = get_or_create_cart(db, user)
    if not cart.items:
        raise DomainError("CART_EMPTY", "The cart is empty. Add dishes with add_to_cart first.")
    c = constraints_for(user, cart)
    for item in cart.items:
        check_dish_allowed(dish_of(db, item.dish_id), c)
    return cart


def required_acks(total: int, budget: int) -> list[str]:
    acks = []
    if total > budget:
        acks.append("OVER_BUDGET")
    if total > HIGH_VALUE_THRESHOLD:
        acks.append("HIGH_VALUE")
    return acks


def preview_order(db: Session, user: User) -> PreviewOut:
    cart = _validated_cart(db, user)
    co = cart_out(db, user, cart)
    budget = user.profile.budget
    requires_ack: list[str] = []
    warnings: list[str] = []
    steps = [f"Show these items, the total Rs {co.total} and the delivery address to the user and get an "
             "explicit yes before calling place_order with this confirmation_id."]
    if co.total > budget:
        requires_ack.append("OVER_BUDGET")
        warnings.append(f"OVER_BUDGET: total Rs {co.total} exceeds the user's budget of Rs {budget}.")
        steps.append(f"Then ask separately: the total Rs {co.total} exceeds your Rs {budget} budget, proceed? "
                     "Only if they agree, pass acknowledge_over_budget=true.")
    if co.total > HIGH_VALUE_THRESHOLD:
        requires_ack.append("HIGH_VALUE")
        warnings.append(f"HIGH_VALUE: total Rs {co.total} is above Rs {HIGH_VALUE_THRESHOLD}.")
        steps.append(f"Then ask separately: this is a large order of Rs {co.total}, are you sure? "
                     "Only if they agree, pass acknowledge_high_value=true.")
    now = clock()
    preview = OrderPreview(
        confirmation_id="cnf_" + secrets.token_urlsafe(18), user_id=user.id, cart_version=cart.version,
        cart_hash=_cart_hash(cart), total=co.total, requires_ack=requires_ack, expires_at=now + PREVIEW_TTL,
        address=_address(user).model_dump(),
    )
    db.add(preview)
    db.commit()
    return PreviewOut(
        confirmation_id=preview.confirmation_id, expires_at=preview.expires_at, restaurant_id=co.restaurant_id,
        restaurant_name=co.restaurant_name, items=co.items, subtotal=co.subtotal, delivery_fee=0, total=co.total,
        eta_minutes=co.eta_minutes, address=_address(user), budget=budget, warnings=warnings,
        requires_ack=requires_ack, next_step=" ".join(steps),
    )


def place_order(db: Session, user: User, confirmation_id: str, acknowledge_high_value: bool = False,
                acknowledge_over_budget: bool = False) -> OrderOut:
    pv = db.get(OrderPreview, (confirmation_id or "").strip())
    if pv is None or pv.user_id != user.id:
        raise DomainError("INVALID_CONFIRMATION",
                          "Unknown confirmation_id. Call preview_order, show the preview to the user and get their yes.")
    if pv.used_at is not None:
        raise DomainError("CONFIRMATION_USED", "This confirmation_id was already used. Call preview_order again.")
    now = clock()
    if aware(pv.expires_at) <= now:
        raise DomainError("CONFIRMATION_EXPIRED",
                          "The preview expired. Call preview_order again and re-confirm with the user.")
    cart = get_or_create_cart(db, user)
    if not cart.items or cart.version != pv.cart_version or _cart_hash(cart) != pv.cart_hash:
        raise DomainError("CART_CHANGED",
                          "The cart changed after the preview. Call preview_order again and re-confirm with the user.")
    if pv.address != _address(user).model_dump():
        raise DomainError("CART_CHANGED", "The delivery address changed after the preview. Call preview_order "
                          "again and re-confirm with the user.")
    cart = _validated_cart(db, user)
    co = cart_out(db, user, cart)
    acks = set(pv.requires_ack) | set(required_acks(co.total, user.profile.budget))
    if "OVER_BUDGET" in acks and not acknowledge_over_budget:
        raise DomainError("BUDGET_ACK_REQUIRED",
                          f"Total Rs {pv.total} exceeds the user's Rs {user.profile.budget} budget. Ask the user to "
                          "approve it, then call place_order again with acknowledge_over_budget=true.",
                          {"total": pv.total, "budget": user.profile.budget})
    if "HIGH_VALUE" in acks and not acknowledge_high_value:
        raise DomainError("HIGH_VALUE_ACK_REQUIRED",
                          f"Total Rs {pv.total} is above Rs {HIGH_VALUE_THRESHOLD}. Ask the user to confirm again, "
                          "then call place_order with acknowledge_high_value=true.", {"total": pv.total})

    dishes = [dish_of(db, i.dish_id) for i in cart.items]
    r = dishes[0].restaurant
    km = haversine_km(user.profile.lat, user.profile.lng, r.lat, r.lng)
    order = Order(
        user_id=user.id, restaurant_id=r.id, confirmation_id=pv.confirmation_id,
        items=[OrderItemOut(dish_id=i.dish_id, name=i.name, qty=i.qty, unit_price=i.unit_price,
                            line_total=i.line_total).model_dump() for i in co.items],
        subtotal=co.subtotal, delivery_fee=0, total=co.total, address=_address(user).model_dump(),
        eta_minutes=co.eta_minutes, prep_minutes=max(d.prep_minutes for d in dishes),
        travel_minutes=travel_minutes(km), placed_at=now, status_times={},
    )
    db.add(order)
    pv.used_at = now
    cart.items.clear()
    cart.restaurant_id = None
    cart.version += 1
    db.commit()
    return order_out(order, now, r)


# ---------- lifecycle ----------


def _offsets(order, scale: float) -> list[tuple[str, float]]:
    ofd = 90 + 60 * (order.prep_minutes / 10)
    delivered = ofd + 60 * (order.travel_minutes / 10)
    return [("ACCEPTED", 30 * scale), ("PREPARING", 90 * scale), ("OUT_FOR_DELIVERY", ofd * scale),
            ("DELIVERED", delivered * scale)]


def _scale(scale: float | None) -> float:
    return get_settings().SIM_SCALE if scale is None else scale


def status_at(order, now: datetime, scale: float | None = None) -> str:
    if order.cancelled_at is not None:
        return "CANCELLED"
    elapsed = (now - aware(order.placed_at)).total_seconds()
    status = "PLACED"
    for name, at in _offsets(order, _scale(scale)):
        if elapsed >= at:
            status = name
    return status


def _timeline(order, now: datetime) -> list[TimelineEntry]:
    placed = aware(order.placed_at)
    out = [TimelineEntry(status="PLACED", at=placed)]
    cutoff = aware(order.cancelled_at) if order.cancelled_at else now
    for name, secs in _offsets(order, _scale(None)):
        at = placed + timedelta(seconds=secs)
        if at <= cutoff:
            out.append(TimelineEntry(status=name, at=at))
    if order.cancelled_at:
        out.append(TimelineEntry(status="CANCELLED", at=aware(order.cancelled_at)))
    return out


def order_out(order: Order, now: datetime | None = None, restaurant=None) -> OrderOut:
    now = now or clock()
    restaurant = restaurant or order.restaurant
    status = status_at(order, now)
    delivered_secs = _offsets(order, _scale(None))[-1][1]
    arrives = aware(order.placed_at) + timedelta(seconds=delivered_secs)
    return OrderOut(
        id=order.id, status=status, restaurant_id=order.restaurant_id, restaurant_name=safe_restaurant_name(restaurant),
        items=[OrderItemOut(**i) for i in order.items], subtotal=order.subtotal, delivery_fee=order.delivery_fee,
        total=order.total, eta_minutes=order.eta_minutes, placed_at=aware(order.placed_at),
        estimated_delivery_at=arrives,
        arrives_by=arrives.astimezone(IST).strftime("%I:%M %p IST").lstrip("0"),
        timeline=_timeline(order, now), address=AddressOut(**order.address), can_cancel=status in CANCELLABLE,
    )


def _get_order(db: Session, user: User, order_id: int | str) -> Order:
    try:
        oid = int(str(order_id).strip().lstrip("#"))
    except ValueError:
        oid = -1
    order = db.get(Order, oid)
    if order is None or order.user_id != user.id:
        raise DomainError("NOT_FOUND", f"Order {order_id} not found for this user. Use list_orders to see orders.",
                          {"order_id": order_id})
    return order


def _rest(db: Session, order: Order):
    return get_catalog(db).restaurants.get(order.restaurant_id) or order.restaurant


def track_order(db: Session, user: User, order_id: int | str) -> OrderOut:
    order = _get_order(db, user, order_id)
    return order_out(order, None, _rest(db, order))


def cancel_order(db: Session, user: User, order_id: int | str) -> OrderOut:
    order = _get_order(db, user, order_id)
    now = clock()
    status = status_at(order, now)
    if status not in CANCELLABLE:
        raise DomainError("CANNOT_CANCEL", f"Order {order.id} is {status} and can no longer be cancelled.",
                          {"status": status})
    order.cancelled_at = now
    db.commit()
    return order_out(order, now, _rest(db, order))


def list_orders(db: Session, user: User, limit: int = 5) -> list[OrderOut]:
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(limit)).all()
    now = clock()
    return [order_out(o, now, _rest(db, o)) for o in rows]
