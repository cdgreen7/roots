# API tests

pytest suite for the FastAPI server. It needs no Postgres and no MQTT broker: data-layer functions (`app/data`) are stubbed per test, and the MQTT bridge is replaced by `FakePublisher` (see `conftest.py`).

```bash
cd server/api
pip install -r requirements-dev.txt
pytest                                      # run everything
pytest --cov=app --cov-report=term-missing  # with coverage
pytest tests/test_control.py -v             # one file, test by test
```

| File | Covers |
|---|---|
| `test_auth.py` | Password hashing, login tokens (expired, wrong secret, malformed), register and login |
| `test_plants.py` | Owner-only access, `/link` (unknown board, already linked, broker down), removing plants, plant health, readings summary |
| `test_control.py` | Commands sent to the board, offline board and broker-down errors, owner-only control, rule merging and `soil_target > soil_min` check |
| `test_devices.py` | Every MQTT message type from the boards: field mapping, bad payloads, retained vs. live messages, unlinked boards, online/offline status |
| `test_alerts.py` | Every alert type, limits, °F messages, access check |
| `test_mqtt_bridge.py` | Command topic and payload, broker-down errors, routing incoming messages |
| `test_api.py` | HTTP layer: a valid token required on every protected endpoint (NFR5), request validation (422), error status codes (401/404/409/422/503), end-to-end request flows |

The friends and posts code (`services/friends.py`, `services/posts.py` and their routes) was never finished in the app, so it is not tested and is left out of coverage (`.coveragerc`).

Not covered here: the SQL in `app/data` (it needs a real Postgres) and the MQTT reconnect loop in `MqttBridge.run()`. Those were tested end-to-end against the Docker stack.
