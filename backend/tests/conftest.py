import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.main import app
from app.models import Base
from app.seed import DATA_DIR, seed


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


@pytest.fixture
def client(SessionTest):
    def _get_db():
        with SessionTest() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
