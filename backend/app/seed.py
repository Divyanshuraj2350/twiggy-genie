from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.core.config import (
    ensure_distinct_test_database,
    normalize_postgres_url,
    settings,
)
from backend.app.models.entities import Dish, Restaurant
from backend.app.safety.rules import normalize_allergens

DATASET_DIR = Path("data/twiggy_genie_v1")


def seed_database(database_url: str, dataset_dir: Path = DATASET_DIR) -> dict[str, int]:
    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"

    with restaurants_path.open(encoding="utf-8") as f:
        restaurants_raw = json.load(f)
    with dishes_path.open(encoding="utf-8") as f:
        dishes_raw = json.load(f)

    restaurant_rows = [
        {
            "id": str(r["id"]),
            "name": str(r["name"]),
            "city": str(r["city"]),
            "cuisine": str(r["cuisine"]),
            "description": str(r.get("description", "")),
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "rating": float(r["rating"]),
            "open_hours": str(r["open_hours"]),
            "is_open": bool(r["is_open"]),
            "price_band": int(r["price_band"]),
        }
        for r in restaurants_raw
    ]

    dish_rows = [
        {
            "id": str(d["id"]),
            "restaurant_id": str(d["restaurant_id"]),
            "name": str(d["name"]),
            "veg_type": str(d["veg_type"]),
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": int(d["spice_level"]),
            "allergens": normalize_allergens(d.get("allergens", [])),
            "price": int(d["price"]),
            "prep_minutes": int(d["prep_minutes"]),
            "rating": float(d["rating"]),
        }
        for d in dishes_raw
    ]

    engine = create_engine(normalize_postgres_url(database_url), pool_pre_ping=True, future=True)
    try:
        with Session(engine) as session:
            with session.begin():
                r_stmt = pg_insert(Restaurant).values(restaurant_rows)
                r_stmt = r_stmt.on_conflict_do_update(
                    index_elements=[Restaurant.id],
                    set_={
                        "name": r_stmt.excluded.name,
                        "city": r_stmt.excluded.city,
                        "cuisine": r_stmt.excluded.cuisine,
                        "description": r_stmt.excluded.description,
                        "lat": r_stmt.excluded.lat,
                        "lng": r_stmt.excluded.lng,
                        "rating": r_stmt.excluded.rating,
                        "open_hours": r_stmt.excluded.open_hours,
                        "is_open": r_stmt.excluded.is_open,
                        "price_band": r_stmt.excluded.price_band,
                    },
                )
                session.execute(r_stmt)

                d_stmt = pg_insert(Dish).values(dish_rows)
                d_stmt = d_stmt.on_conflict_do_update(
                    index_elements=[Dish.id],
                    set_={
                        "restaurant_id": d_stmt.excluded.restaurant_id,
                        "name": d_stmt.excluded.name,
                        "veg_type": d_stmt.excluded.veg_type,
                        "jain_friendly": d_stmt.excluded.jain_friendly,
                        "spice_level": d_stmt.excluded.spice_level,
                        "allergens": d_stmt.excluded.allergens,
                        "price": d_stmt.excluded.price,
                        "prep_minutes": d_stmt.excluded.prep_minutes,
                        "rating": d_stmt.excluded.rating,
                    },
                )
                session.execute(d_stmt)

            total_restaurants = session.scalar(select(func.count()).select_from(Restaurant)) or 0
            open_restaurants = (
                session.scalar(
                    select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))
                )
                or 0
            )
            closed_restaurants = (
                session.scalar(
                    select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
                )
                or 0
            )
            total_dishes = session.scalar(select(func.count()).select_from(Dish)) or 0
            orphan_dishes = (
                session.scalar(
                    select(func.count())
                    .select_from(Dish)
                    .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
                    .where(Restaurant.id.is_(None))
                )
                or 0
            )

        return {
            "restaurants": int(total_restaurants),
            "open_restaurants": int(open_restaurants),
            "closed_restaurants": int(closed_restaurants),
            "dishes": int(total_dishes),
            "orphan_dishes": int(orphan_dishes),
        }
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Idempotently seed Twiggy Genie catalog dataset.")
    parser.add_argument(
        "--target",
        choices=("prod", "test"),
        default="prod",
        help="Target configured database URL (default: prod).",
    )
    args = parser.parse_args()

    if args.target == "test":
        ensure_distinct_test_database(settings.database_url, settings.test_database_url or "")
        url = settings.sqlalchemy_test_database_url
        assert url is not None
    else:
        url = settings.sqlalchemy_database_url

    counts = seed_database(url)
    print(f"Seed complete ({args.target}): {json.dumps(counts)}")


if __name__ == "__main__":
    main()
