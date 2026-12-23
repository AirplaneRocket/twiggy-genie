import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.schemas import CITY_CENTRES, ProfileIn, ProfileOut, UserOut
from app.models import ApiToken, Profile, User, utcnow

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("twiggy-dummy-password")
TOKEN_TTL = {"web": timedelta(days=30), "eval": timedelta(days=7)}


def hash_password(password: str) -> str:
    return _ph.hash(password)


def _argon_verify(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def verify_password(password_hash: str | None, password: str) -> bool:
    """Always runs exactly one Argon2 verification, so timing doesn't reveal unknown emails."""
    ok = _argon_verify(password_hash or _DUMMY_HASH, password)
    return ok and password_hash is not None


def _sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


token_key = _sha256
# token hash -> (user_id, cached_at); used by the MCP auth layer, evicted on revoke.
TOKEN_CACHE: dict[str, tuple[int, float]] = {}
# token hashes revoked in this process; checked before trusting any lookup (closes the logout race)
REVOKED: set[str] = set()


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
    ttl = TOKEN_TTL.get(label, TOKEN_TTL["web"])
    db.add(ApiToken(user_id=user_id, token_hash=_sha256(raw), label=label, expires_at=utcnow() + ttl))
    db.flush()
    return raw


def resolve_token(db: Session, raw: str) -> User | None:
    if not raw:
        return None
    row = db.execute(
        select(User, ApiToken).join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == _sha256(raw)).options(joinedload(User.profile))
    ).first()
    if row is None:
        return None
    user, tok = row
    if tok.revoked_at is not None or tok.expires_at is None or _aware(tok.expires_at) <= utcnow():
        return None
    return user


def revoke_token(db: Session, raw: str) -> None:
    tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == _sha256(raw)))
    REVOKED.add(_sha256(raw))
    TOKEN_CACHE.pop(_sha256(raw), None)
    if tok is not None and tok.revoked_at is None:
        tok.revoked_at = utcnow()
        db.flush()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def profile_out(p: Profile) -> ProfileOut:
    return ProfileOut(
        diet=p.diet, allergens=p.allergens or [], city=p.city, budget=p.budget,
        address_line=p.address_line, lat=p.lat, lng=p.lng,
    )


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, profile=profile_out(u.profile))
