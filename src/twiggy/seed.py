"""Load the supplied dataset. Safe to run any number of times.

    python -m twiggy.seed

Rows are upserted by id and written only when a value differs, so a second run changes nothing.
"""

import asyncio
import json
from pathlib import Path

from sqlalchemy import text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy import config, db
from twiggy.models import Dish, Restaurant

CHUNK = 500  # keeps each statement under asyncpg's 32,767 parameter limit


def load(data_dir: Path) -> tuple[list[dict], list[dict]]:
    """Read and check the files. Raises ValueError rather than half-loading a bad dataset."""
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    if [r["id"] for r in restaurants] != [f"R{i:03d}" for i in range(1, 121)]:
        raise ValueError("restaurants must be exactly R001 to R120, in order")
    if [d["id"] for d in dishes] != [f"D{i:04d}" for i in range(1, 3001)]:
        raise ValueError("dishes must be exactly D0001 to D3000, in order")
    known = {r["id"] for r in restaurants}
    if any(d["restaurant_id"] not in known for d in dishes):
        raise ValueError("a dish points at an unknown restaurant")
    return restaurants, dishes


async def _upsert(session: AsyncSession, model, rows: list[dict]) -> int:
    columns = [c.name for c in model.__table__.columns if c.name != "id"]
    changed = 0
    for start in range(0, len(rows), CHUNK):
        stmt = insert(model).values(rows[start : start + CHUNK])
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={c: stmt.excluded[c] for c in columns},
            where=tuple_(*(getattr(model, c) for c in columns)).is_distinct_from(
                tuple_(*(stmt.excluded[c] for c in columns))
            ),
        )
        changed += (await session.execute(stmt)).rowcount
    return changed


async def seed(session: AsyncSession, data_dir: Path | None = None) -> int:
    """Insert or update the catalogue. Returns how many rows were written (0 on a repeat)."""
    restaurants, dishes = load(data_dir or config.DATA_DIR)
    # two instances starting together wait for each other instead of deadlocking
    await session.execute(text("SELECT pg_advisory_xact_lock(20261226)"))
    # restaurants first: dishes point at them
    changed = await _upsert(session, Restaurant, restaurants)
    changed += await _upsert(session, Dish, dishes)
    await session.commit()
    return changed


async def main() -> None:
    async with db.sessionmaker()() as session:
        changed = await seed(session)
    print(f"seed done: {changed} rows written")
    await db.engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
