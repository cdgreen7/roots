"""
Plants: access checks, linking a board, removing a plant, the plant list, and readings (services/plants.py).
"""
import asyncpg
import pytest

from app.data import boards, readings, users
from app.data import plants as plant_data
from app.services import alerts, plants
from app.services.errors import Conflict, NotFound
from tests.conftest import FakePublisher
from tests.helpers import DEVICE_ID, OWNER, PLANT_ID, STRANGER, plant_row, reading_row


# ---------- who may see or change a plant ----------

async def test_owner_owns_plant(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    assert (await plants.owned_plant(pool, OWNER, PLANT_ID))["id"] == PLANT_ID


async def test_other_users_plant_is_not_found(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    with pytest.raises(NotFound):
        await plants.owned_plant(pool, STRANGER, PLANT_ID)


async def test_missing_plant_is_not_found(stub, pool):
    stub(plant_data, "get_plant", None)
    with pytest.raises(NotFound):
        await plants.owned_plant(pool, OWNER, PLANT_ID)



async def test_stranger_cannot_view(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(users, "are_friends", False)
    with pytest.raises(NotFound):
        await plants.viewable_plant(pool, STRANGER, PLANT_ID)


# ---------- linking a board (POST /link) ----------

async def test_link_normalizes_input_and_asks_board_to_republish(stub, pool, publisher):
    stub(boards, "exists", True)
    create = stub(plant_data, "create_plant", {"id": PLANT_ID})

    result = await plants.link_device(pool, publisher, OWNER, "  ROOTS-ABC123 ", " Basil ")

    assert result == {"plant_id": PLANT_ID, "linked": True}
    assert create.calls[0][0][1:] == (OWNER, "Basil", DEVICE_ID)
    assert publisher.sent == [(DEVICE_ID, {"cmd": "actuators"})]


async def test_link_unknown_board_is_not_found(stub, pool, publisher):
    stub(boards, "exists", False)
    create = stub(plant_data, "create_plant", {"id": PLANT_ID})
    with pytest.raises(NotFound):
        await plants.link_device(pool, publisher, OWNER, DEVICE_ID, "Basil")
    assert create.calls == []


async def test_link_board_already_linked_is_conflict(stub, pool, publisher):
    stub(boards, "exists", True)
    stub(plant_data, "create_plant", asyncpg.UniqueViolationError("duplicate device_id"))
    with pytest.raises(Conflict):
        await plants.link_device(pool, publisher, OWNER, DEVICE_ID, "Basil")


async def test_link_still_works_when_broker_is_down(stub, pool):
    stub(boards, "exists", True)
    stub(plant_data, "create_plant", {"id": PLANT_ID})
    result = await plants.link_device(pool, FakePublisher(ConnectionError("down")), OWNER, DEVICE_ID, "Basil")
    assert result["linked"] is True


# ---------- removing a plant ----------

async def test_owner_can_remove_plant(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    delete = stub(plant_data, "delete_plant", None)
    assert await plants.remove_plant(pool, OWNER, PLANT_ID) == {"plant_id": PLANT_ID, "removed": True}
    assert delete.calls[0][0][1] == PLANT_ID


async def test_stranger_cannot_remove_plant(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    delete = stub(plant_data, "delete_plant", None)
    with pytest.raises(NotFound):
        await plants.remove_plant(pool, STRANGER, PLANT_ID)
    assert delete.calls == []


# ---------- plant list (GET /plants) ----------

async def test_list_marks_plants_with_alerts_unhealthy(stub, pool):
    healthy, sick = plant_row(name="Basil"), plant_row(id="sick-plant", name="Fern")
    stub(plant_data, "list_plants", [healthy, sick])
    stub(alerts, "plant_alerts", lambda _pool, _user, plant_id: [{"type": "low_soil"}] if plant_id == "sick-plant" else [])

    result = await plants.list_plants(pool, OWNER)

    assert [(p["name"], p["health"]) for p in result] == [("Basil", "healthy"), ("Fern", "unhealthy")]


# ---------- readings (GET /plant_readings) ----------

def _ranges_row(count=2) -> dict:
    row = {"count": count}
    for metric in readings.METRICS:
        row[f"{metric}_min"], row[f"{metric}_max"], row[f"{metric}_avg"] = 10.0, 30.0, 21.26
    row["light_avg"] = None  # no light readings in the window
    return row


async def test_plant_readings_shape(stub, pool):
    newest, older = reading_row(temp=23.0), reading_row(temp=21.0)
    stub(plant_data, "get_plant", plant_row())
    stub(readings, "get_readings",
         lambda _pool, _plant, since, until, limit: [newest] if limit == 1 else [newest, older])
    stub(readings, "get_ranges", _ranges_row())
    stub(readings, "sunlight_hours", 3.5)

    result = await plants.plant_readings(pool, OWNER, PLANT_ID, None, None, 100)

    assert result["current"]["temp"] == 23.0
    assert [r["temp"] for r in result["history"]] == [23.0, 21.0]
    assert result["ranges"]["temp"] == {"min": 10.0, "max": 30.0, "avg": 21.3}  # rounded to one decimal
    assert result["ranges"]["light"]["avg"] is None
    assert result["ranges"]["count"] == 2
    assert result["sunlight_hours"] == 3.5


async def test_plant_readings_before_first_reading(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(readings, "get_readings", [])
    stub(readings, "get_ranges", _ranges_row(count=0))
    stub(readings, "sunlight_hours", 0)

    result = await plants.plant_readings(pool, OWNER, PLANT_ID, None, None, 100)

    assert result["current"] is None
    assert result["history"] == []


async def test_stranger_cannot_read_readings(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(users, "are_friends", False)
    get = stub(readings, "get_readings", [])
    with pytest.raises(NotFound):
        await plants.plant_readings(pool, STRANGER, PLANT_ID, None, None, 100)
    assert get.calls == []
