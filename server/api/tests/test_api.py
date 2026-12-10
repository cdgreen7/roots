"""
REST API: requests go through FastAPI the way the app sends them: login tokens, request validation,
error-to-status-code mapping, and JSON responses (app/main.py and app/routes).
The database functions are stubbed and the MQTT bridge is a FakePublisher; the server's startup
(which connects to Postgres and the broker) doesn't run.
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.data import boards, device_state, users
from app.data import plants as plant_data
from app.main import app
from app.services import auth
from tests.conftest import FakePublisher
from tests.helpers import DEVICE_ID, OWNER, PLANT_ID, STRANGER, plant_row, rules_row

@pytest.fixture
def client(publisher):
    """
    client sends HTTP requests to the API in-process. Created without "with", so the startup that
    opens the database pool and MQTT connection never runs; the test supplies stand-ins instead.
    """
    app.state.pool = object()
    app.state.bridge = publisher
    return TestClient(app)


def login_as(user_id=OWNER) -> dict:
    return {"Authorization": f"Bearer {auth.issue_token(user_id)}"}


# ---------- public endpoints ----------

def test_root(client):
    assert client.get("/").json()["status"] == "ok"


def test_health_reports_broker_connection(client, publisher):
    assert client.get("/health").json() == {"mqtt_connected": False}
    publisher.client = object()
    assert client.get("/health").json() == {"mqtt_connected": True}


# ---------- login required (NFR5) ----------

PROTECTED = [
    ("GET", "/plants", None),
    ("DELETE", f"/plants/{PLANT_ID}", None),
    ("POST", "/link", {"device_id": DEVICE_ID, "plant_name": "Basil"}),
    ("GET", f"/plant_readings?plant_id={PLANT_ID}", None),
    ("GET", f"/alerts?plant_id={PLANT_ID}", None),
    ("POST", "/actuators", {"plant_id": str(PLANT_ID), "actuator": "fan", "state": "on"}),
    ("GET", f"/actuators?plant_id={PLANT_ID}", None),
    ("PUT", "/rules", {"plant_id": str(PLANT_ID), "rules": {"temp_max": 30}}),
    ("GET", f"/rules?plant_id={PLANT_ID}", None),
    ("POST", "/pump_reset", {"plant_id": str(PLANT_ID)}),
    ("POST", "/calibrate_soil", {"plant_id": str(PLANT_ID), "point": "dry"}),
]


@pytest.mark.parametrize("method, path, body", PROTECTED, ids=[f"{m} {p.split('?')[0]}" for m, p, _ in PROTECTED])
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-real-token"},
                                     {"Authorization": "Basic dXNlcjpwYXNz"}], ids=["no token", "bad token", "not bearer"])
def test_endpoints_need_a_valid_token(client, publisher, method, path, body, headers):
    response = client.request(method, path, json=body, headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert publisher.sent == []


# ---------- accounts ----------

def _user_row(**changes):
    row = {"id": OWNER, "username": "cat", "name": "Cat", "email": "cat@example.com",
           "created_at": datetime.now(timezone.utc), "pw_hash": auth.hash_password("hunter22!")}
    row.update(changes)
    return row


def test_register_then_use_token(client, stub):
    stub(users, "create_user", _user_row())
    stub(plant_data, "list_plants", [])

    response = client.post("/register", json={"username": "cat", "name": "Cat", "email": "cat@example.com",
                                              "password": "hunter22!"})

    assert response.status_code == 201
    token = response.json()["token"]
    assert "pw_hash" not in response.json()["user"]
    assert client.get("/plants", headers={"Authorization": f"Bearer {token}"}).json() == []


def test_login(client, stub):
    stub(users, "get_user_by_email", _user_row())
    response = client.post("/login", json={"email": "cat@example.com", "password": "hunter22!"})
    assert response.status_code == 200
    assert auth.user_id_from_token(response.json()["token"]) == OWNER


def test_login_wrong_password(client, stub):
    stub(users, "get_user_by_email", _user_row())
    response = client.post("/login", json={"email": "cat@example.com", "password": "nope-nope"})
    assert response.status_code == 401


@pytest.mark.parametrize("field, value", [
    ("username", "a"), ("username", "has space"), ("email", "not-an-email"), ("password", "short"), ("name", ""),
])
def test_register_validation(client, field, value):
    body = {"username": "cat", "name": "Cat", "email": "cat@example.com", "password": "hunter22!", field: value}
    assert client.post("/register", json=body).status_code == 422


# ---------- plants ----------

def test_link_board(client, stub, publisher):
    stub(boards, "exists", True)
    stub(plant_data, "create_plant", {"id": PLANT_ID})
    response = client.post("/link", json={"device_id": DEVICE_ID, "plant_name": "Basil"}, headers=login_as())
    assert response.status_code == 201
    assert response.json() == {"plant_id": str(PLANT_ID), "linked": True}
    assert publisher.sent == [(DEVICE_ID, {"cmd": "actuators"})]


@pytest.mark.parametrize("device_id", ["roots/abc", "roots+", "roots#", "", "x" * 65])
def test_link_rejects_ids_that_would_break_mqtt_topics(client, device_id):
    response = client.post("/link", json={"device_id": device_id, "plant_name": "Basil"}, headers=login_as())
    assert response.status_code == 422


def test_link_unknown_board_is_404(client, stub):
    stub(boards, "exists", False)
    response = client.post("/link", json={"device_id": DEVICE_ID, "plant_name": "Basil"}, headers=login_as())
    assert response.status_code == 404


def test_other_users_plant_is_404(client, stub):
    stub(plant_data, "get_plant", plant_row())
    stub(users, "are_friends", False)
    assert client.get(f"/alerts?plant_id={PLANT_ID}", headers=login_as(STRANGER)).status_code == 404
    assert client.delete(f"/plants/{PLANT_ID}", headers=login_as(STRANGER)).status_code == 404


@pytest.mark.parametrize("query", ["plant_id=not-a-uuid", f"plant_id={PLANT_ID}&limit=0",
                                   f"plant_id={PLANT_ID}&limit=5001", f"plant_id={PLANT_ID}&since=yesterday"])
def test_plant_readings_query_validation(client, query):
    assert client.get(f"/plant_readings?{query}", headers=login_as()).status_code == 422


# ---------- control ----------

def test_set_actuator(client, stub, publisher):
    stub(plant_data, "get_plant", plant_row())
    response = client.post("/actuators", headers=login_as(),
                           json={"plant_id": str(PLANT_ID), "actuator": "water_pump", "state": "on", "duration_s": 10})
    assert response.status_code == 200
    assert publisher.sent == [(DEVICE_ID, {"cmd": "actuator", "target": "water_pump", "state": "on",
                                           "duration_s": 10})]


@pytest.mark.parametrize("changes", [{"actuator": "heater"}, {"state": "blink"}, {"duration_s": 0},
                                     {"duration_s": 86401}, {"plant_id": "nope"}])
def test_set_actuator_validation(client, publisher, changes):
    body = {"plant_id": str(PLANT_ID), "actuator": "fan", "state": "on", **changes}
    assert client.post("/actuators", json=body, headers=login_as()).status_code == 422
    assert publisher.sent == []


def test_offline_board_is_409(client, stub):
    stub(plant_data, "get_plant", plant_row(online=False))
    response = client.post("/actuators", json={"plant_id": str(PLANT_ID), "actuator": "fan", "state": "on"},
                           headers=login_as())
    assert response.status_code == 409
    assert response.json() == {"detail": "Device is offline"}


def test_broker_down_is_503(client, stub):
    app.state.bridge = FakePublisher(ConnectionError("MQTT broker not connected"))
    stub(plant_data, "get_plant", plant_row())
    response = client.post("/pump_reset", json={"plant_id": str(PLANT_ID)}, headers=login_as())
    assert response.status_code == 503


def test_update_rules_sends_only_fields_given(client, stub, publisher):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", rules_row())
    response = client.put("/rules", json={"plant_id": str(PLANT_ID), "rules": {"fan_auto": True, "temp_max": 30}},
                          headers=login_as())
    assert response.status_code == 200
    assert publisher.sent == [(DEVICE_ID, {"cmd": "rules", "fan_auto": True, "temp_max": 30.0})]


@pytest.mark.parametrize("rules", [{"pulse_s": 31}, {"soak_s": 5}, {"soil_min": 101}, {"light_on_hour": 24},
                                   {"temp_max": -1}])
def test_rules_outside_firmware_ranges_are_422(client, publisher, rules):
    response = client.put("/rules", json={"plant_id": str(PLANT_ID), "rules": rules}, headers=login_as())
    assert response.status_code == 422
    assert publisher.sent == []


def test_soil_target_below_soil_min_is_422(client, stub, publisher):
    stub(plant_data, "get_plant", plant_row())
    stub(device_state, "get_rules", rules_row())
    response = client.put("/rules", json={"plant_id": str(PLANT_ID), "rules": {"soil_target": 20}},
                          headers=login_as())
    assert response.status_code == 422
    assert publisher.sent == []


def test_calibrate_soil_point_must_be_known(client):
    response = client.post("/calibrate_soil", json={"plant_id": str(PLANT_ID), "point": "moist"}, headers=login_as())
    assert response.status_code == 422
