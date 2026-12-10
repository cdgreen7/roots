"""
Test data shared by the test modules: fixed user and plant ids, and rows shaped like what the data layer returns.
"""
from datetime import datetime, timezone
from uuid import uuid4

from app.data import device_state

OWNER = uuid4()
STRANGER = uuid4()
PLANT_ID = uuid4()
DEVICE_ID = "roots-abc123"


def plant_row(**changes) -> dict:
    """
    plant_row returns a plants row owned by OWNER whose board is linked and online.
    """
    row = {"id": PLANT_ID, "owner_id": OWNER, "name": "Basil", "device_id": DEVICE_ID, "online": True,
           "last_seen_at": datetime.now(timezone.utc)}
    row.update(changes)
    return row


def reading_row(**changes) -> dict:
    """
    reading_row returns a readings row recorded just now, with every sensor working and nothing out of range.
    """
    row = {"recorded_at": datetime.now(timezone.utc), "temp": 22.0, "humidity": 50.0, "soil_moisture": 40.0,
           "light": 300.0}
    row.update(changes)
    return row


def rules_row(**changes) -> dict:
    """
    rules_row returns a plant_rules row with the firmware's default rules.
    """
    row = dict(zip(device_state.RULE_COLUMNS, (
        False, False, False,  # pump / light / fan auto
        30.0, 45.0, 5, 300, 6,  # soil_min, soil_target, pulse_s, soak_s, max_pulses
        28.0, 75.0, 7, 14,  # temp_max, humidity_max, light_on_hour, light_on_hours
    )))
    row.update(changes)
    return row
