import os

os.environ.setdefault("INIT_DB", "false")
os.environ.setdefault("RUN_BACKGROUND", "false")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import DATA_DIR, seed  # noqa: E402


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng)() as s:
        seed(s, DATA_DIR)
    return eng


@pytest.fixture
def SessionTest(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def db(SessionTest):
    with SessionTest() as s:
        yield s


@pytest.fixture(autouse=True)
def _session_factory(SessionTest, monkeypatch):
    from app.core.menu_cache import invalidate_catalog
    from app.db import sessions

    from app.auth.service import REVOKED
    from app.mcp_server import _TOKEN_CACHE

    REVOKED.clear()
    from app.agent.ratelimit import reset_all

    reset_all()
    monkeypatch.setattr(sessions, "factory", SessionTest)
    invalidate_catalog()
    _TOKEN_CACHE.clear()
    yield
    invalidate_catalog()


@pytest.fixture
def client(SessionTest):
    def _get_db():
        with SessionTest() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(db):
    from app.auth.service import create_user
    from app.core.schemas import ProfileIn

    counter = {"n": 0}

    def _make(diet="veg", allergens=(), city="Bengaluru", budget=500):
        counter["n"] += 1
        u = create_user(db, f"u{counter['n']}@test.dev", None,
                        ProfileIn(diet=diet, allergens=list(allergens), city=city, budget=budget))
        db.commit()
        return u

    return _make


@pytest.fixture
def token_for(client):
    def _tok(**profile):
        profile.setdefault("diet", "veg")
        profile.setdefault("city", "Bengaluru")
        return client.post("/api/eval/token", json=profile).json()["token"]

    return _tok
