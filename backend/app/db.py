from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.config import get_settings


def _make_engine(url: str):
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # Pre-ping: Supabase can drop an idle pooled connection before pool_recycle; a dead one crashed a request.
    return create_engine(url, pool_size=5, max_overflow=2, pool_recycle=270, pool_pre_ping=True)


engine = _make_engine(get_settings().DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


class _Holder:
    """Session factory used outside FastAPI dependencies (MCP tools, SSE streams); tests swap `factory`."""

    factory = SessionLocal


sessions = _Holder()


def load_user(db: Session, user_id: int):
    """User with profile in one query."""
    from app.models import User

    return db.scalar(select(User).where(User.id == user_id).options(joinedload(User.profile)))
