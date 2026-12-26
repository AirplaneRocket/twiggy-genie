import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.ratelimit import eval_token_global_limiter, eval_token_limiter
from app.auth.deps import bearer_token, current_user
from app.auth.service import (
    apply_profile, create_user, revoke_token, get_user_by_email, issue_token, profile_out, user_out, verify_password,
)
from app.config import get_settings
from app.core.schemas import ProfileIn, ProfileOut, TokenOut, UserOut
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api", tags=["auth"])


def client_ip(request, hops: int | None = None, header: str | None = None) -> str:
    """The caller's IP for rate limiting, from a source clients can't forge.

    CLIENT_IP_HEADER names a header the edge overwrites (Render: Cloudflare's cf-connecting-ip); without it,
    the X-Forwarded-For entry our own proxies appended, `hops` from the right."""
    settings = get_settings()
    hops = settings.TRUSTED_PROXY_HOPS if hops is None else hops
    header = settings.CLIENT_IP_HEADER if header is None else header
    if header and (edge := request.headers.get(header, "").strip()):
        return edge
    xff = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if xff:
        return xff[-min(max(hops, 1), len(xff))]
    return request.client.host if request.client else "?"


class SignupIn(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)
    name: str | None = None
    profile: ProfileIn


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/signup", response_model=TokenOut)
def signup(body: SignupIn, db: Session = Depends(get_db)) -> TokenOut:
    if get_user_by_email(db, body.email):
        raise HTTPException(409, "Email already registered")
    user = create_user(db, body.email, body.password, body.profile, name=body.name)
    token = issue_token(db, user.id, "web")
    db.commit()
    return TokenOut(token=token)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = get_user_by_email(db, body.email)
    password_ok = verify_password(user.password_hash if user else None, body.password)
    if user is None or not password_ok:
        raise HTTPException(401, "Invalid email or password")
    token = issue_token(db, user.id, "web")
    db.commit()
    return TokenOut(token=token)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    revoke_token(db, bearer_token(request) or "")
    db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return user_out(user)


@router.put("/profile", response_model=ProfileOut)
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProfileOut:
    user = db.merge(user)
    apply_profile(user.profile, body)
    db.commit()
    return profile_out(user.profile)


@router.post("/eval/token", response_model=TokenOut)
def eval_token(body: ProfileIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    if not get_settings().EVAL_TOKEN_ENABLED:
        raise HTTPException(404, "Not found")
    if not eval_token_limiter.allow(client_ip(request)) or not eval_token_global_limiter.allow("all"):
        raise HTTPException(429, "Too many test tokens from this address; wait a minute.")
    user = create_user(db, f"eval-{uuid.uuid4().hex}@eval.twiggy", None, body, is_eval=True)
    token = issue_token(db, user.id, "eval")
    db.commit()
    return TokenOut(token=token)
