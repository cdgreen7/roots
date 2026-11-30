# Roots Backend

The backend for Roots. It receives data from the boards over MQTT, stores it in PostgreSQL, sends commands back to the boards, and serves the REST API the app uses. Everything runs in Docker, with the live deployment being on an AWS EC2 instance at `roots-plants.duckdns.org`.

## Contents
- [Architecture](#architecture)
- [Folder structure](#folder-structure)
- [How the API is organized](#how-the-api-is-organized)
- [API endpoints](#api-endpoints)
- [Running it](#running-it)
- [Configuration](#configuration)
- [MQTT broker](#mqtt-broker)
- [Troubleshooting](#troubleshooting)

## Architecture

Four containers, defined in [`docker-compose.yml`](docker-compose.yml):

| Service | Image | Role | Ports |
|---|---|---|---|
| `db` | `postgres:18` | Stores users, plants, readings, rules, posts | `127.0.0.1:5432` (local only) |
| `mqtt` | `eclipse-mosquitto:2` | MQTT broker the boards connect to | `8883` (TLS, for boards); `1883` internal only |
| `api` | built from [`api/`](api/) | FastAPI app: REST API + MQTT bridge |  none (reached through Caddy) |
| `caddy` | `caddy:2` | HTTPS reverse proxy with automatic Let's Encrypt certificates | `80`, `443` |

```
 board ──MQTT/TLS:8883──> mqtt ──1883──> api ──> db
 app   ──HTTPS:443──────> caddy ───────> api
```

- **Boards** publish readings and state to `roots/<deviceId>/...` and receive commands on `roots/<deviceId>/cmd`.
- **The API** subscribes to the boards' topics in the background (the MQTT bridge), stores what they send, and publishes commands when the app asks for them.
- **Caddy** gets and renews the HTTPS certificate for `roots-plants.duckdns.org`. Mosquitto reuses the same certificate for MQTT over TLS.

Data volumes (`roots_pgdata`, `roots_mqtt_data`, `roots_uploads`, `caddy_data`) persist across restarts and rebuilds.

## Folder structure

- **`api/`** – the FastAPI app and its Dockerfile. The code in `api/app/` is split into routes, services, and data layers (see below), plus the MQTT bridge.
- **`db/`** – the SQL that creates the database tables. Postgres runs it the first time the database volume is created.
- **`mosquitto/`** – the MQTT broker config and access rules (ACL). The password file is generated on the server and isn't committed.
- **`Caddyfile`** – the HTTPS reverse proxy config.
- **`docker-compose.yml`** – defines and connects all four containers.

## How the API is organized

The app code is split into three layers, and each request goes down through them:

```
routes/plants.py  →  services/plants.py  →  data/plants.py  →  PostgreSQL
```

- **`routes/`** defines the endpoints and validates input with Pydantic models. Routes contain no logic.
- **`services/`** holds the logic: who may see or change a plant, building alerts, turning app requests into board commands. Services raise errors from `services/errors.py` (`NotFound`, `Conflict`, etc), which `main.py` turns into the proper HTTP status.
- **`data/`** runs the SQL.

Other things worth knowing:

- **Auth:** passwords are hashed with scrypt; login returns a JWT (valid for `TOKEN_LIFETIME_HOURS`, one week by default). Protected endpoints read it from `Authorization: Bearer <token>` (`routes/deps.py`).
- **Ownership:** only a plant's owner can control it or change its settings. In the future, accepted friends can view its readings and alerts.
- **Linking boards:** a board appears in the `boards` table the first time it connects. `POST /link` only accepts device IDs from that table, and data from boards that aren't linked to a plant is ignored.
- **Online status:** a board counts as online if its last status was "online" and it sent something in the last 60 seconds.
- **Alerts** (`services/alerts.py`) are worked out on request from the latest data: board offline, no or stale data, sensor errors, pump fault, and readings outside the plant's rules.
- **Rules live on the board.** The server sends rule changes and keeps a copy of whatever the board reports, so the app can display it.

## API endpoints

Interactive docs with request/response details found at **https://roots-plants.duckdns.org/docs** (sign in with `POST /login`, then click **Authorize** and paste the token).

| Method | Path | What it does |
|---|---|---|
| POST | `/register` | Create an account and sign in. Returns `{token, user}` |
| POST | `/login` | Sign in. Returns `{token, user}` |
| GET | `/plants` | Your plants, with board online status and `health` |
| POST | `/link` | Link a board to your account as a new plant |
| DELETE | `/plants/{plant_id}` | Remove a plant and its history; frees the board |
| GET | `/plant_readings` | Current reading, history, min/max/avg `ranges`, and `sunlight_hours` for a time window (`since`, `until`, `limit`) |
| GET | `/alerts` | Current problems with a plant |
| GET / POST | `/actuators` | Read actuator state / turn an actuator on, off, or back to auto |
| GET / PUT | `/rules` | Read / change the board's automation rules |
| POST | `/pump_reset` | Clear a pump fault |
| POST | `/calibrate_soil` | Save the soil sensor's current reading as dry (0%) or wet (100%), or reset |
| GET / POST | `/friends`, `/friends/accept` | List friends, send and accept requests |
| GET / POST | `/posts` | Friends' posts / share a plant update (with optional image) |
| GET | `/health` | Whether the API is connected to the MQTT broker (no login) |
## Running it

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose.

```bash
cd server
cp .env.example .env              # fill in passwords and JWT_SECRET (see below)
# create the broker users (see "MQTT broker")
docker compose up -d --build
docker compose ps                 # all four should be "Up"
docker compose logs -f api        # watch the API
```

When attempting to run locally, Caddy will try to get a certificate for `roots-plants.duckdns.org`, (which only works on the real server). To test the API locally without HTTPS, temporarily add `ports: ["8000:8000"]` to the `api` service and use `http://localhost:8000/docs`. Point the app at it with `EXPO_PUBLIC_API_URL` (see the [app README](../app/README.md#configuration)).

## Configuration

Settings come from `server/.env` (template: [`.env.example`](.env.example)). 

| Variable | Used by | Purpose |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | db, api | Database login |
| `POSTGRES_HOST` | api | Database host (`db` in Docker) |
| `MQTT_HOST`, `MQTT_PORT` | api | Broker address (`mqtt`, `1883` in Docker) |
| `MQTT_USER`, `MQTT_PASS` | api | The API's broker login |
| `JWT_SECRET` | api | Signs login tokens. |
| `TOKEN_LIFETIME_HOURS` | api | How long a login lasts (default `168`, which is one week) |
| `SUNLIGHT_LUX` | api | Light level that counts toward `sunlight_hours` (default `1000`) |

If `JWT_SECRET` is empty, a random one is used and everyone is signed out whenever the API restarts.
## MQTT broker

Mosquitto requires a login for every client ([`mosquitto/mosquitto.conf`](mosquitto/mosquitto.conf)). Two users are used: one shared by the **boards** (`roots-board`, compiled into the firmware's `secrets.h`) and one for the **API** (`MQTT_USER` in `.env`).

Access is limited by [`mosquitto/acl`](mosquitto/acl): the API's user can use every `roots/...` topic, and each board can only use its own topics, `roots/<deviceId>/...`, matched by its client ID (boards connect with their device ID as the client ID). This stops anyone with the shared board password from casually controlling other boards. It isn't airtight, since a client can claim another board's ID; separate logins per board would be the full fix. If you rename the API's MQTT user, update `acl` too.

Create or change a user (then restart the broker):
```bash
docker run --rm -it -v "$PWD/mosquitto:/m" eclipse-mosquitto:2 mosquitto_passwd /m/passwd <user>
docker compose restart mqtt
```

Listeners:
- `1883`: plain MQTT, only inside Docker (for the API)
- `8883`: MQTT over TLS for the boards, using Caddy's Let's Encrypt certificate
- `9001`: MQTT over WebSockets

**Certificate renewals:** Caddy renews the certificate automatically, but Mosquitto only loads it at startup. After a renewal (every couple of months), restart the broker: `docker compose restart mqtt`. If boards suddenly can't connect but the app works, this is the first thing to check.

Board topics and commands are documented in the [firmware README](../firmware/README.md#mqtt).

## Troubleshooting

| Problem | Check |
|---|---|
| App says it can't reach the server | `docker compose ps`; `docker compose logs caddy api` |
| `/health` shows `mqtt_connected: false` | Broker running? API's `MQTT_USER`/`MQTT_PASS` in the `passwd` file? |
| Boards can't connect, app is fine | Restart `mqtt` (certificate renewal); port 8883 open; board's MQTT login |
| A board never shows up for `/link` | It has to connect at least once; watch `docker compose logs api` and the board's serial output |
| "dropped (no plant has this device_id)" in logs | Normal for boards that aren't linked to an account |
| Everyone got signed out after a restart | `JWT_SECRET` isn't set in `.env` |
