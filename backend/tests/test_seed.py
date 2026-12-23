from app.models import Dish, Restaurant
from app.seed import DATA_DIR, seed


def test_seed_counts(db):
    assert db.query(Restaurant).count() == 120
    assert db.query(Dish).count() == 3000


def test_seed_ids_and_types(db):
    d = db.get(Dish, "D0001")
    assert d.restaurant_id == "R001" and isinstance(d.allergens, list)
    assert db.query(Restaurant).filter_by(is_open=False).count() == 9


def test_seed_idempotent(db):
    seed(db, DATA_DIR)
    assert db.query(Dish).count() == 3000


def test_healthz(client):
    assert client.get("/healthz").json() == {"ok": True}
