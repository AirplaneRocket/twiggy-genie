from app.db import _make_engine


def test_postgres_pool_checks_connections_before_reuse():
    # A pooled connection the server dropped while idle crashed the next request (eval #9).
    engine = _make_engine("postgresql+psycopg://u:p@localhost:5432/db")
    assert engine.pool._pre_ping is True
