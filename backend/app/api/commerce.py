from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.core import cart as cart_svc
from app.core import catalog
from app.core import orders as order_svc
from app.core.schemas import (
    AddItemIn, CartOut, ConstraintsIn, ConstraintsOut, MenuOut, OrderOut, PlaceOrderIn, PreviewOut, SearchParams,
    SearchResult, UpdateItemIn,
)
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants", response_model=SearchResult)
def search(
    params: Annotated[SearchParams, Query()],
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> SearchResult:
    return catalog.search_restaurants(db, user, params)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def menu(restaurant_id: str, safe_only: bool = False, user: User = Depends(current_user),
         db: Session = Depends(get_db)) -> MenuOut:
    return catalog.get_menu(db, user, restaurant_id, safe_only)


# ---------- cart ----------


@router.get("/cart", response_model=CartOut)
def get_cart(user: User = Depends(current_user), db: Session = Depends(get_db)) -> CartOut:
    return cart_svc.view_cart(db, user)


@router.post("/cart/items", response_model=CartOut)
def add_item(body: AddItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> CartOut:
    return cart_svc.add_to_cart(db, user, body.dish_id, body.quantity, body.replace_cart)


@router.patch("/cart/items/{dish_id}", response_model=CartOut)
def update_item(dish_id: str, body: UpdateItemIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> CartOut:
    return cart_svc.update_cart_item(db, user, dish_id, body.quantity)


@router.post("/cart/constraints", response_model=ConstraintsOut)
def set_constraints(body: ConstraintsIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> ConstraintsOut:
    return cart_svc.set_session_constraints(db, user, list(body.allergens), body.diet)


# ---------- orders ----------


@router.post("/orders/preview", response_model=PreviewOut)
def preview(user: User = Depends(current_user), db: Session = Depends(get_db)) -> PreviewOut:
    return order_svc.preview_order(db, user)


@router.post("/orders", response_model=OrderOut)
def place(body: PlaceOrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> OrderOut:
    return order_svc.place_order(db, user, body.confirmation_id, body.acknowledge_high_value,
                                 body.acknowledge_over_budget)


@router.get("/orders", response_model=list[OrderOut])
def list_orders(limit: int = 5, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[OrderOut]:
    return order_svc.list_orders(db, user, min(max(limit, 1), 50))


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> OrderOut:
    return order_svc.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> OrderOut:
    return order_svc.cancel_order(db, user, order_id)
