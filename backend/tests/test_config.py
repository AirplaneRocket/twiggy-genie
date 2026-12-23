from app.config import Settings


def test_database_url_driver_normalised():
    for raw in ("postgresql://u:p@h:5432/db", "postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"):
        assert Settings(DATABASE_URL=raw).DATABASE_URL == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(DATABASE_URL="sqlite://").DATABASE_URL == "sqlite://"
