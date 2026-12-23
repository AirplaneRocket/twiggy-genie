from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.deps import current_user
from app.core import catalog
from app.core.schemas import MenuOut, SearchParams, SearchResult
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
