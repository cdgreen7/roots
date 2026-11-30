"""
Plants: who may see or change them, linking a board to an account, and the sensor data summary.
"""
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

import asyncpg

from .. import config
from ..data import boards, plants, readings, users
from .errors import Conflict, NotFound

if TYPE_CHECKING:  # only for the type hint; importing control at runtime would be circular
    from .control import CommandPublisher


async def owned_plant(pool: asyncpg.Pool, user_id: UUID, plant_id: UUID) -> asyncpg.Record:
    """
    owned_plant returns the plant if user_id owns it. Only the owner may control a plant or change its settings.
    Raises NotFound otherwise (not a "forbidden" error, so other people's plant ids aren't confirmed to exist).
    """
    plant = await plants.get_plant(pool, plant_id)
    if plant is None or plant["owner_id"] != user_id:
        raise NotFound("Plant not found")
    return plant


async def viewable_plant(pool: asyncpg.Pool, user_id: UUID, plant_id: UUID) -> asyncpg.Record:
    """
    viewable_plant returns the plant if user_id owns it or is an accepted friend of the owner,
    who may view its readings and alerts. Raises NotFound otherwise.
    """
    plant = await plants.get_plant(pool, plant_id)
    if plant is None or (plant["owner_id"] != user_id and not await users.are_friends(pool, user_id, plant["owner_id"])):
        raise NotFound("Plant not found")
    return plant


async def link_device(pool: asyncpg.Pool, publisher: "CommandPublisher", user_id: UUID, device_id: str,
                      plant_name: str) -> dict:
    """
    link_device creates a plant for the user linked to the board device_id (the "roots-xxxxxx" id
    the board prints at boot), so the server starts storing that board's data. Then it asks the board to
    republish its rules and actuator state, which the server ignored while the board wasn't linked
    (for example after the plant was removed and the board was added to another account).
    Raises NotFound if the board has never connected, and Conflict if it is already linked to a plant.
    """
    device_id = device_id.strip().lower()  # the board prints its ID in lowercase; users may type uppercase
    if not await boards.exists(pool, device_id):
        raise NotFound("Device not found. Make sure it's powered on and connected to Wi-Fi, then try again.")
    try:
        plant = await plants.create_plant(pool, user_id, plant_name.strip(), device_id)
    except asyncpg.UniqueViolationError as e:
        raise Conflict("That device is already linked to a plant") from e

    # Best effort: if the board is offline, it publishes everything anyway when it next connects.
    try:
        await publisher.publish_command(device_id, {"cmd": "actuators"})
    except ConnectionError:
        pass
    return {"plant_id": plant["id"], "linked": True}


async def remove_plant(pool: asyncpg.Pool, user_id: UUID, plant_id: UUID) -> dict:
    """
    remove_plant deletes one of the user's plants and its history, and frees its board so it can be linked again.
    The board keeps running its saved rules; the server just stops storing its data.
    Raises NotFound if the user doesn't own the plant.
    """
    await owned_plant(pool, user_id, plant_id)
    await plants.delete_plant(pool, plant_id)
    return {"plant_id": plant_id, "removed": True}


async def list_plants(pool: asyncpg.Pool, user_id: UUID) -> list[dict]:
    """
    list_plants returns the user's own plants, each with health: "healthy" if it has no alerts,
    otherwise "unhealthy" (GET /alerts says what's wrong).
    """
    from . import alerts  # imported here because alerts imports this module

    result = []
    for row in await plants.list_plants(pool, user_id):
        plant = dict(row)
        plant_alerts = await alerts.plant_alerts(pool, user_id, plant["id"])
        plant["health"] = "unhealthy" if plant_alerts else "healthy"
        result.append(plant)
    return result


def _ranges(row: asyncpg.Record) -> dict:
    """
    _ranges reshapes get_ranges' flat columns into {"temp": {"min": ..., "max": ..., "avg": ...}, ..., "count": n}.
    Averages are rounded to one decimal place, the precision the board sends.
    """
    shaped = {}
    for metric in readings.METRICS:
        average = row[f"{metric}_avg"]
        shaped[metric] = {
            "min": row[f"{metric}_min"],
            "max": row[f"{metric}_max"],
            "avg": round(average, 1) if average is not None else None,
        }
    shaped["count"] = row["count"]
    return shaped


async def plant_readings(pool: asyncpg.Pool, user_id: UUID, plant_id: UUID, since: datetime | None,
                         until: datetime | None, limit: int) -> dict:
    """
    plant_readings returns what the app's data screen shows:
      current - the newest reading (None if the board hasn't sent one)
      history - readings in the since/until window, newest first, up to limit
      ranges  - the minimum, maximum, and average of each metric over the whole window
      sunlight_hours - hours in the window with at least config.SUNLIGHT_LUX lux
    """
    await viewable_plant(pool, user_id, plant_id)
    latest = await readings.get_readings(pool, plant_id, None, None, 1)
    history = await readings.get_readings(pool, plant_id, since, until, limit)
    ranges = await readings.get_ranges(pool, plant_id, since, until)
    sunlight = await readings.sunlight_hours(pool, plant_id, since, until, config.SUNLIGHT_LUX)
    return {
        "plant_id": plant_id,
        "current": dict(latest[0]) if latest else None,
        "history": [dict(r) for r in history],
        "ranges": _ranges(ranges),
        "sunlight_hours": sunlight,
    }
