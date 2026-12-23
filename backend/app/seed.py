"""Load the Twiggy dataset into the database. Idempotent: `python -m app.seed`."""

import json
from pathlib import Path

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant

DATA_DIR = Path(__file__).parent / "data"
DISH_COUNT = 3000


def seed(session: Session, data_dir: Path = DATA_DIR) -> None:
    if session.scalar(select(func.count()).select_from(Dish)) == DISH_COUNT:
        return
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    session.query(Dish).delete()
    session.query(Restaurant).delete()
    session.execute(insert(Restaurant), restaurants)
    session.execute(insert(Dish), dishes)
    session.commit()


if __name__ == "__main__":
    from app.db import SessionLocal, engine
    from app.models import Base

    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed(s)
    print("seeded")
