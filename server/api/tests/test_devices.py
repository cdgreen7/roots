"""
Board messages from MQTT: checking each payload and storing it in the right table (services/devices.py).
"""
import json

import pytest

from app.data import boards, device_state, plants, readings
from app.services import devices
from tests.helpers import DEVICE_ID


@pytest.fixture
def db(stub):
    """
    db stubs every data function handle_message can call, as if DEVICE_ID were linked to a plant.
    """
    return {
        "record_seen": stub(boards, "record_seen", None),
        "set_online": stub(plants, "set_online", True),
        "mark_seen": stub(plants, "mark_seen", None),
        "insert_reading": stub(readings, "insert_reading", True),
        "upsert_actuator_state": stub(device_state, "upsert_actuator_state", True),
        "upsert_rules": stub(device_state, "upsert_rules", True),
    }


def called(db) -> set:
    """
    called returns the names of the data functions handle_message called.
    """
    return {name for name, fn in db.items() if fn.calls}


SENSOR_DATA = json.dumps({"temp_c": 22.5, "humidity": 48, "soil_pct": 37.2, "light_lux": 812.0, "has_actuators": True})


# ---------- sensor data ----------

async def test_live_reading_is_stored_with_column_names(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "sensordata", SENSOR_DATA, retained=False)

    _, device, values = db["insert_reading"].calls[0][0]
    assert device == DEVICE_ID
    assert values == {"temp": 22.5, "humidity": 48.0, "soil_moisture": 37.2, "light": 812.0}
    assert db["record_seen"].calls[0][0][1:] == (DEVICE_ID, True)  # also records whether it has actuators
    assert db["mark_seen"].calls


async def test_failed_sensor_values_are_stored_as_null(db, pool):
    payload = json.dumps({"temp_c": None, "humidity": "n/a", "soil_pct": True, "light_lux": 5})
    await devices.handle_message(pool, DEVICE_ID, "sensordata", payload, retained=False)
    assert db["insert_reading"].calls[0][0][2] == {"temp": None, "humidity": None, "soil_moisture": None,
                                                   "light": 5.0}


async def test_retained_reading_is_ignored(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "sensordata", SENSOR_DATA, retained=True)
    assert called(db) == set()


async def test_reading_from_unlinked_board_is_dropped(db, stub, pool):
    stub(readings, "insert_reading", False)  # no plant has this device_id
    await devices.handle_message(pool, DEVICE_ID, "sensordata", SENSOR_DATA, retained=False)
    assert db["record_seen"].calls  # still recorded, so /link can find it
    assert not db["mark_seen"].calls


@pytest.mark.parametrize("payload", ["", "not json", "[1, 2, 3]", "42"], ids=["empty", "garbage", "list", "number"])
async def test_bad_payload_stores_nothing(db, pool, payload):
    await devices.handle_message(pool, DEVICE_ID, "sensordata", payload, retained=False)
    assert called(db) == set()


# ---------- actuator state and rules ----------

async def test_actuator_state_is_stored(db, pool):
    payload = json.dumps({"water_pump": {"on": True, "mode": "manual"}, "grow_light": {"on": False, "mode": "auto"},
                          "fan": "garbage", "pump_fault": True})
    await devices.handle_message(pool, DEVICE_ID, "actuators", payload, retained=False)
    assert db["upsert_actuator_state"].calls[0][0][2] == {"water_pump": True, "grow_light": False, "fan": False,
                                                          "pump_fault": True}


async def test_retained_state_is_stored_but_not_counted_as_sighting(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "actuators", json.dumps({"fan": {"on": True}}), retained=True)
    assert called(db) == {"upsert_actuator_state"}


async def test_rules_are_stored(db, pool):
    rules = {"soil_min": 30, "soil_target": 45, "fan_auto": True}
    await devices.handle_message(pool, DEVICE_ID, "rules", json.dumps(rules), retained=False)
    assert db["upsert_rules"].calls[0][0][2] == rules


async def test_unknown_topic_stores_nothing(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "cmd", json.dumps({"cmd": "actuators"}), retained=False)
    assert called(db) <= {"record_seen"}


# ---------- online / offline status ----------

async def test_online_status_marks_board_seen(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "status", "online", retained=False)
    assert db["record_seen"].calls
    assert db["set_online"].calls[0][0][1:] == (DEVICE_ID, True)
    assert db["set_online"].calls[0][1] == {"seen_now": True}


async def test_offline_status_is_not_a_sighting(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "status", "offline", retained=False)
    assert not db["record_seen"].calls
    assert db["set_online"].calls[0][0][1:] == (DEVICE_ID, False)
    assert db["set_online"].calls[0][1] == {"seen_now": False}


async def test_retained_online_status_is_not_a_sighting(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "status", "online", retained=True)
    assert not db["record_seen"].calls
    assert db["set_online"].calls[0][1] == {"seen_now": False}


async def test_unexpected_status_is_ignored(db, pool):
    await devices.handle_message(pool, DEVICE_ID, "status", "rebooting", retained=False)
    assert called(db) == set()
