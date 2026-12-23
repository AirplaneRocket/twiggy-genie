import hashlib
import secrets
from datetime import datetime

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.schemas import CITY_CENTRES, ProfileIn, ProfileOut, UserOut
from app.models import ApiToken, Profile, User, utcnow

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def _sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def apply_profile(profile: Profile, data: ProfileIn) -> None:
    lat, lng = CITY_CENTRES[data.city]
    profile.diet = data.diet
    profile.allergens = list(data.allergens)
    profile.city = data.city
    profile.budget = data.budget
    profile.address_line = data.address_line or f"{data.city} city centre"
    profile.lat = data.lat if data.lat is not None else lat
    profile.lng = data.lng if data.lng is not None else lng


def create_user(
    db: Session, email: str, password: str | None, profile: ProfileIn, is_eval: bool = False,
    name: str | None = None,
) -> User:
    user = User(
        email=email.strip().lower(),
        password_hash=hash_password(password) if password else None,
        is_eval=is_eval,
        name=name,
    )
    p = Profile()
    apply_profile(p, profile)
    user.profile = p
    db.add(user)
    db.flush()
    return user


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def issue_token(db: Session, user_id: int, label: str = "web") -> str:
    raw = secrets.token_urlsafe(32)
    db.add(ApiToken(user_id=user_id, token_hash=_sha256(raw), label=label))
    db.flush()
    return raw


def resolve_token(db: Session, raw: str) -> User | None:
    if not raw:
        return None
    tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == _sha256(raw)))
    if tok is None or tok.revoked_at is not None:
        return None
    if tok.expires_at is not None and _aware(tok.expires_at) < utcnow():
        return None
    return db.get(User, tok.user_id)


def _aware(dt: datetime) -> datetime:
    from datetime import UTC

    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def profile_out(p: Profile) -> ProfileOut:
    return ProfileOut(
        diet=p.diet, allergens=p.allergens or [], city=p.city, budget=p.budget,
        address_line=p.address_line, lat=p.lat, lng=p.lng,
    )


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, profile=profile_out(u.profile))
