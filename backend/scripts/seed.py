"""Apply migrations and (re)seed restaurants + dishes from dataset/*.json. Idempotent.
Usage:  python -m scripts.seed [--database-url URL]"""
import argparse
import csv
import json
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.db import make_engine
from app.models import Dish, Restaurant

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"
BACKEND = ROOT / "backend"


def migrate(url: str | None):
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    if url:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def seed(url: str | None = None) -> dict:
    migrate(url)
    eng = make_engine(url)
    rests = json.loads((DATA / "restaurants.json").read_text(encoding="utf8"))
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf8"))
    r_rows = [{k: r[k] for k in ("id", "name", "city", "cuisine", "description", "lat", "lng", "rating",
                                 "open_hours", "is_open", "price_band")} for r in rests]
    d_rows = [{"id": d["id"], "restaurant_id": d["restaurant_id"], "name": d["name"], "veg_type": d["veg_type"],
               "jain_friendly": d["jain_friendly"], "spice_level": d["spice_level"], "allergens": d["allergens"],
               "price": d["price"], "prep_minutes": d["prep_minutes"], "rating": d["rating"]} for d in dishes]
    with Session(eng) as db:
        # Idempotent bulk load: one query for existing ids, then batched INSERTs of only the missing rows
        # (avoids a network round trip per row, which made session.merge() take 20+ min against Neon).
        for model, rows in ((Restaurant, r_rows), (Dish, d_rows)):
            have = set(db.scalars(select(model.id)))
            missing = [r for r in rows if r["id"] not in have]
            for i in range(0, len(missing), 500):
                db.execute(insert(model), missing[i:i + 500])
            db.flush()  # restaurants must exist before dishes (FK)
        db.commit()
        n_r = db.scalar(select(func.count()).select_from(Restaurant))
        n_d = db.scalar(select(func.count()).select_from(Dish))
        orphans = db.scalar(select(func.count()).select_from(Dish).outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
                            .where(Restaurant.id.is_(None)))
        per_rest = db.execute(select(Dish.restaurant_id, func.count()).group_by(Dish.restaurant_id)).all()
    csv_r = len(list(csv.DictReader((DATA / "restaurants.csv").open(encoding="utf8"))))
    csv_d = len(list(csv.DictReader((DATA / "dishes.csv").open(encoding="utf8"))))
    report = {"restaurants": n_r, "dishes": n_d, "orphan_dishes": orphans, "csv_restaurants": csv_r, "csv_dishes": csv_d,
              "dishes_per_restaurant_all_25": all(c == 25 for _, c in per_rest)}
    assert (n_r, n_d, orphans) == (120, 3000, 0), report
    assert csv_r == 120 and csv_d == 3000, report
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url")
    print(seed(ap.parse_args().database_url))
