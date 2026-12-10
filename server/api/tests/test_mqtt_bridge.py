"""
MQTT bridge: publishing commands to boards and routing incoming messages (app/mqtt_bridge.py).
The broker connection is replaced with a fake client.
"""
import json
from types import SimpleNamespace

import aiomqtt
import pytest

from app import mqtt_bridge
from app.mqtt_bridge import MqttBridge
from app.services import devices


class FakeClient:
    def __init__(self, error=None):
        self.published = []
        self.error = error

    async def publish(self, topic, payload, qos=0):
        if self.error:
            raise self.error
        self.published.append((topic, payload, qos))


def message(topic: str, payload=b"{}", retain=False):
    return SimpleNamespace(topic=SimpleNamespace(value=topic), payload=payload, retain=retain)


async def test_publish_command_topic_and_payload(pool):
    bridge = MqttBridge(pool)
    bridge.client = FakeClient()

    await bridge.publish_command("roots-abc123", {"cmd": "actuator", "target": "fan", "state": "on"})

    [(topic, payload, qos)] = bridge.client.published
    assert topic == f"{mqtt_bridge.TOPIC_ROOT}/roots-abc123/cmd"
    assert json.loads(payload) == {"cmd": "actuator", "target": "fan", "state": "on"}
    assert qos == 1


async def test_publish_while_disconnected_raises_connection_error(pool):
    with pytest.raises(ConnectionError, match="not connected"):
        await MqttBridge(pool).publish_command("roots-abc123", {"cmd": "actuators"})


async def test_failed_publish_raises_connection_error(pool):
    bridge = MqttBridge(pool)
    bridge.client = FakeClient(error=aiomqtt.MqttError("broken pipe"))
    with pytest.raises(ConnectionError, match="publish failed"):
        await bridge.publish_command("roots-abc123", {"cmd": "actuators"})


async def test_incoming_message_is_passed_to_service_layer(stub, pool):
    handle = stub(devices, "handle_message", None)
    await MqttBridge(pool)._handle(message("roots/roots-abc123/sensordata", b'{"temp_c": 21}', retain=True))
    assert handle.calls[0][0] == (pool, "roots-abc123", "sensordata", '{"temp_c": 21}', True)


@pytest.mark.parametrize("topic", ["roots/roots-abc123", "roots/roots-abc123/sensordata/extra", "other"])
async def test_unexpected_topic_shape_is_ignored(stub, pool, topic):
    handle = stub(devices, "handle_message", None)
    await MqttBridge(pool)._handle(message(topic))
    assert handle.calls == []


async def test_invalid_utf8_payload_does_not_crash(stub, pool):
    handle = stub(devices, "handle_message", None)
    await MqttBridge(pool)._handle(message("roots/roots-abc123/status", b"\xffonline"))
    assert handle.calls[0][0][3].endswith("online")
