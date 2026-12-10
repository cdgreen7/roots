"""
Alerts: problems with a plant or its board, worked out from the latest data (services/alerts.py).
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.data import device_state, readings, users
from app.data import plants as plant_data
from app.services import alerts
from app.services.errors import NotFound
from tests.helpers import OWNER, PLANT_ID, STRANGER, plant_row, reading_row, rules_row


@pytest.fixture
def setup(stub):
    """
    setup(plant=..., latest=..., state=..., rules=...) stubs the data alerts reads. Defaults are a healthy plant:
    online, a fresh reading in range, no pump fault, default rules. Pass latest=None for "no readings yet".
    """
    def _setup(plant=None, latest="default", state=None, rules="default"):
        stub(plant_data, "get_plant", plant or plant_row())
        latest = reading_row() if latest == "default" else latest
        stub(readings, "get_readings", [latest] if latest else [])
        stub(device_state, "get_actuator_state", state or {"pump_fault": False})
        stub(device_state, "get_rules", rules_row() if rules == "default" else rules)
    return _setup


async def alert_types(pool, user=OWNER) -> list[str]:
    return [a["type"] for a in await alerts.plant_alerts(pool, user, PLANT_ID)]


async def test_healthy_plant_has_no_alerts(setup, pool):
    setup()
    assert await alert_types(pool) == []


async def test_alert_shape(setup, pool):
    setup(plant=plant_row(online=False))
    assert await alerts.plant_alerts(pool, OWNER, PLANT_ID) == [
        {"plant_id": PLANT_ID, "type": "offline", "message": "The plant's board is offline."}]


async def test_no_readings_yet(setup, pool):
    setup(latest=None)
    assert await alert_types(pool) == ["no_data"]


async def test_online_board_with_old_reading_is_stale(setup, pool):
    setup(latest=reading_row(recorded_at=datetime.now(timezone.utc) - timedelta(minutes=10)))
    assert await alert_types(pool) == ["stale_data"]


async def test_offline_board_is_not_also_stale(setup, pool):
    setup(plant=plant_row(online=False), latest=reading_row(recorded_at=datetime.now(timezone.utc) - timedelta(hours=3)))
    assert await alert_types(pool) == ["offline"]


@pytest.mark.parametrize("missing", ["temp", "humidity"])
async def test_climate_sensor_error(setup, pool, missing):
    setup(latest=reading_row(**{missing: None}))
    assert await alert_types(pool) == ["climate_sensor_error"]


async def test_light_sensor_error(setup, pool):
    setup(latest=reading_row(light=None))
    assert await alert_types(pool) == ["light_sensor_error"]


async def test_pump_fault(setup, pool):
    setup(state={"pump_fault": True})
    assert await alert_types(pool) == ["pump_fault"]


async def test_low_soil(setup, pool):
    setup(latest=reading_row(soil_moisture=20.0))
    result = await alerts.plant_alerts(pool, OWNER, PLANT_ID)
    assert [a["type"] for a in result] == ["low_soil"]
    assert result[0]["message"] == "Soil moisture is 20.0%, below 30.0%."


async def test_high_temperature_message_is_in_fahrenheit(setup, pool):
    setup(latest=reading_row(temp=30.0))  # rule temp_max is 28 C
    result = await alerts.plant_alerts(pool, OWNER, PLANT_ID)
    assert [a["type"] for a in result] == ["high_temperature"]
    assert result[0]["message"] == "Temperature is 86.0 °F, above 82.4 °F."


async def test_high_humidity(setup, pool):
    setup(latest=reading_row(humidity=80.0))
    assert await alert_types(pool) == ["high_humidity"]


async def test_values_at_the_limit_do_not_alert(setup, pool):
    setup(latest=reading_row(soil_moisture=30.0, temp=28.0, humidity=75.0))
    assert await alert_types(pool) == []


async def test_unset_rules_never_alert(setup, pool):
    setup(latest=reading_row(soil_moisture=0.0, temp=50.0), rules=rules_row(soil_min=None, temp_max=None))
    assert await alert_types(pool) == []


async def test_no_rules_reported_yet(setup, pool):
    setup(latest=reading_row(soil_moisture=0.0), rules=None)
    assert await alert_types(pool) == []


async def test_several_problems_at_once(setup, pool):
    setup(latest=reading_row(light=None, soil_moisture=10.0), state={"pump_fault": True})
    assert await alert_types(pool) == ["light_sensor_error", "pump_fault", "low_soil"]



async def test_stranger_cannot_see_alerts(setup, stub, pool):
    setup()
    stub(users, "are_friends", False)
    with pytest.raises(NotFound):
        await alerts.plant_alerts(pool, STRANGER, PLANT_ID)
