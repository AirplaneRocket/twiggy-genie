from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.service import resolve_token
from app.db import get_db
from app.models import User


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = resolve_token(db, bearer_token(request) or "")
    if user is None:
        raise HTTPException(
            status_code=401, detail="Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
