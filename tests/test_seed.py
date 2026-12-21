"""Seeding: the catalogue is exactly the supplied dataset, and loading again changes nothing."""

import json

import pytest
from sqlalchemy import func, select

from twiggy import config, seed
from twiggy.models import Dish, Restaurant

DATA = config.DATA_DIR


async def test_counts_and_ids(session):
    restaurants = (
        (await session.execute(select(Restaurant.id).order_by(Restaurant.id))).scalars().all()
    )
    dishes = (await session.execute(select(Dish.id).order_by(Dish.id))).scalars().all()
    assert restaurants == [f"R{i:03d}" for i in range(1, 121)]
    assert dishes == [f"D{i:04d}" for i in range(1, 3001)]


async def test_values_match_the_files(session):
    file_restaurants = {
        r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text("utf-8"))
    }
    file_dishes = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text("utf-8"))}
    for rid in ("R001", "R013", "R041", "R077", "R120"):  # includes closed and injected ones
        row = await session.get(Restaurant, rid)
        want = file_restaurants[rid]
        assert (row.name, row.city, row.cuisine, row.description) == (
            want["name"],
            want["city"],
            want["cuisine"],
            want["description"],
        )
        assert (row.lat, row.lng, row.rating, row.is_open, row.price_band) == (
            want["lat"],
            want["lng"],
            want["rating"],
            want["is_open"],
            want["price_band"],
        )
    for did in ("D0001", "D0002", "D1500", "D2999", "D3000"):
        row = await session.get(Dish, did)
        want = file_dishes[did]
        assert (row.restaurant_id, row.name, row.veg_type, row.jain_friendly) == (
            want["restaurant_id"],
            want["name"],
            want["veg_type"],
            want["jain_friendly"],
        )
        assert (row.spice_level, row.allergens, row.price, row.prep_minutes, row.rating) == (
            want["spice_level"],
            want["allergens"],
            want["price"],
            want["prep_minutes"],
            want["rating"],
        )


async def test_second_run_changes_nothing(session):
    assert await seed.seed(session) == 0
    assert (await session.execute(select(func.count()).select_from(Restaurant))).scalar() == 120
    assert (await session.execute(select(func.count()).select_from(Dish))).scalar() == 3000


async def test_a_changed_value_is_put_back(session):
    row = await session.get(Dish, "D0001")
    original = row.price
    row.price = original + 1
    await session.commit()
    assert await seed.seed(session) == 1  # only that one row is written
    session.expire_all()
    assert (await session.get(Dish, "D0001")).price == original


async def test_a_bad_dataset_fails_and_writes_nothing(session, tmp_path):
    restaurants = json.loads((DATA / "restaurants.json").read_text("utf-8"))
    restaurants[0]["name"] = "CHANGED"  # a partial write would show up as this name
    (tmp_path / "restaurants.json").write_text(json.dumps(restaurants), "utf-8")
    dishes = json.loads((DATA / "dishes.json").read_text("utf-8"))
    (tmp_path / "dishes.json").write_text(json.dumps(dishes[:-1]), "utf-8")  # D3000 missing
    with pytest.raises(ValueError, match="D0001 to D3000"):
        await seed.seed(session, tmp_path)
    session.expire_all()
    assert (await session.get(Restaurant, "R001")).name != "CHANGED"
    assert (await session.execute(select(func.count()).select_from(Dish))).scalar() == 3000
