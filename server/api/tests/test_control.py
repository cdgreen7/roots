"""
Actuator control: commands sent to the board, and the state and rules it reports back (services/control.py).
"""
import pytest

from app.data import device_state
from app.data import plants as plant_data
from app.services import control
from app.services.errors import Conflict, Invalid, NotFound, Unavailable
from tests.conftest import FakePublisher
from tests.helpers import DEVICE_ID, OWNER, PLANT_ID, STRANGER, plant_row, rules_row


# ---------- manual control (POST /actuators) ----------

async def test_set_actuator_sends_command_to_board(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    result = await control.set_actuator(pool, publisher, OWNER, PLANT_ID, "fan", "on", 60)
    assert result == {"actuator": "fan", "state": "on"}
    assert publisher.sent == [(DEVICE_ID, {"cmd": "actuator", "target": "fan", "state": "on", "duration_s": 60})]


async def test_set_actuator_without_duration_leaves_it_out(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    await control.set_actuator(pool, publisher, OWNER, PLANT_ID, "grow_light", "auto", None)
    assert publisher.sent == [(DEVICE_ID, {"cmd": "actuator", "target": "grow_light", "state": "auto"})]


async def test_only_owner_can_control(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    with pytest.raises(NotFound):
        await control.set_actuator(pool, publisher, STRANGER, PLANT_ID, "water_pump", "on", None)
    assert publisher.sent == []


async def test_offline_board_is_refused(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row(online=False))
    with pytest.raises(Conflict, match="offline"):
        await control.set_actuator(pool, publisher, OWNER, PLANT_ID, "fan", "on", None)
    assert publisher.sent == []


async def test_plant_without_board_is_refused(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row(device_id=None))
    with pytest.raises(Conflict, match="no device"):
        await control.set_actuator(pool, publisher, OWNER, PLANT_ID, "fan", "on", None)


async def test_broker_down_is_unavailable(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    with pytest.raises(Unavailable):
        await control.set_actuator(pool, FakePublisher(ConnectionError("down")), OWNER, PLANT_ID, "fan", "on", None)


async def test_pump_reset_command(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    assert (await control.pump_reset(pool, publisher, OWNER, PLANT_ID))["pump_reset"] is True
    assert publisher.sent == [(DEVICE_ID, {"cmd": "pump_reset"})]


@pytest.mark.parametrize("point", ["dry", "wet", "reset"])
async def test_calibrate_soil_command(stub, pool, publisher, point):
    stub(plant_data, "get_plant", plant_row())
    await control.calibrate_soil(pool, publisher, OWNER, PLANT_ID, point)
    assert publisher.sent == [(DEVICE_ID, {"cmd": "calibrate", "point": point})]


# ---------- rules (PUT /rules) ----------

async def test_update_rules_sends_only_changes_and_returns_full_set(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", rules_row())

    result = await control.update_rules(pool, publisher, OWNER, PLANT_ID, {"temp_max": 30.0, "fan_auto": True})

    assert publisher.sent == [(DEVICE_ID, {"cmd": "rules", "temp_max": 30.0, "fan_auto": True})]
    assert result["rules"] == rules_row(temp_max=30.0, fan_auto=True)


async def test_update_rules_before_board_has_reported(stub, pool, publisher):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", None)
    result = await control.update_rules(pool, publisher, OWNER, PLANT_ID, {"soil_min": 25.0})
    assert result["rules"] == {"soil_min": 25.0}


@pytest.mark.parametrize("changes", [{"soil_target": 25.0}, {"soil_target": 30.0}, {"soil_min": 50.0}])
async def test_update_rules_rejects_target_not_above_min(stub, pool, publisher, changes):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", rules_row())  # soil_min 30, soil_target 45
    with pytest.raises(Invalid, match="soil_target"):
        await control.update_rules(pool, publisher, OWNER, PLANT_ID, changes)
    assert publisher.sent == []


async def test_update_rules_with_nothing_to_change(stub, pool, publisher):
    with pytest.raises(Invalid):
        await control.update_rules(pool, publisher, OWNER, PLANT_ID, {})


# ---------- reported state (GET /actuators, GET /rules) ----------

async def test_get_actuators_returns_reported_state(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    state = {"water_pump": False, "grow_light": True, "fan": False, "pump_fault": False}
    stub(device_state, "get_actuator_state", state)
    assert await control.get_actuators(pool, OWNER, PLANT_ID) == state


async def test_get_actuators_before_board_has_reported(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_actuator_state", None)
    with pytest.raises(NotFound, match="hasn't reported"):
        await control.get_actuators(pool, OWNER, PLANT_ID)


async def test_get_rules(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", rules_row())
    assert await control.get_rules(pool, OWNER, PLANT_ID) == {"plant_id": PLANT_ID, "rules": rules_row()}


async def test_get_rules_before_board_has_reported(stub, pool):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", None)
    with pytest.raises(NotFound):
        await control.get_rules(pool, OWNER, PLANT_ID)
