#!/usr/bin/env python3
"""
Roots load test: simulate N ESP32 boards talking to the Mosquitto broker at once.

Each fake board does what firmware/src/main.cpp does:
  - connects with its device ID as the client ID (the broker ACL only lets it use roots/<deviceId>/#)
  - logs in as roots-board over TLS on 8883
  - sets a Last Will of retained "offline" on roots/<deviceId>/status, then publishes retained "online"
  - subscribes to roots/<deviceId>/cmd
  - publishes sensordata JSON (same fields as sendData()) every --interval seconds

Latency: each board also subscribes to its own sensordata topic (allowed by the ACL), so every reading
comes back through the broker and the round trip is timed. Payloads carry an extra "sent_at" field
for this; the API ignores unknown fields.

Fake device IDs are roots-lt0001..roots-ltNNNN. By default they aren't linked to a plant, so the API records
them in the boards table but drops their readings (tests the broker and the API's message handling only).

With --store, the script also logs in to a test account through the REST API (registering it the first
time), links every fake board to its own plant with POST /link, and so the API writes every reading to
Postgres. After the run it counts the stored readings per plant (GET /plant_readings) and compares them
with what was sent, then removes the test plants (DELETE /plants/<id>, which deletes their readings too).
Add --keep to leave the plants and readings in place, e.g. to look at them in the app.

Either way the fake boards stay in the boards table. Clean up afterwards with:
  docker compose exec db psql -U <user> -d <db> -c "DELETE FROM boards WHERE device_id LIKE 'roots-lt%';"

Usage (from the repo root):
  pip install "paho-mqtt>=2.0"
  python server/tools/loadtest_devices.py                     # 50 boards, 10 s interval, 60 s
  python server/tools/loadtest_devices.py --interval 1 --duration 120 --csv loadtest.csv
  python server/tools/loadtest_devices.py --store --test-password '<pick one>'   # also write to Postgres
The board password is read from firmware/include/secrets.h unless --password or MQTT_PASS is set.
"""

import argparse
import csv
import json
import os
import random
import re
import ssl
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

REPO_ROOT = Path(__file__).resolve().parents[2]
SECRETS_H = REPO_ROOT / "firmware" / "include" / "secrets.h"


def password_from_secrets():
    try:
        m = re.search(r'#define\s+MQTT_PASS\s+"([^"]*)"', SECRETS_H.read_text())
        return m.group(1) if m else None
    except OSError:
        return None


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.connected = 0
        self.connect_fail = 0
        self.disconnects = 0
        self.sent = 0
        self.acked = 0
        self.publish_errors = 0
        self.received = 0
        self.cmds_received = 0
        self.latencies_ms = []
        self.connect_times_ms = []

    def inc(self, field, n=1):
        with self.lock:
            setattr(self, field, getattr(self, field) + n)


class FakeBoard:
    def __init__(self, idx, args, stats):
        self.args = args
        self.stats = stats
        self.device_id = f"{args.prefix}{idx:04d}"
        base = f"roots/{self.device_id}"
        self.t_data, self.t_status, self.t_cmd = f"{base}/sensordata", f"{base}/status", f"{base}/cmd"
        self.connected = threading.Event()
        self._t_connect = 0.0
        self._t_start = time.time()
        self._data_mids = set()
        self._mid_lock = threading.Lock()

        self.temp = random.uniform(19, 26)
        self.hum = random.uniform(35, 65)
        self.soil = random.uniform(30, 80)
        self.lux = random.uniform(200, 900)
        self.rssi = random.randint(-75, -45)

        c = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=self.device_id, clean_session=True)
        c.username_pw_set(args.username, args.password)
        if args.tls:
            c.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        c.will_set(self.t_status, "offline", qos=1, retain=True)
        c.on_connect = self._on_connect
        c.on_disconnect = self._on_disconnect
        c.on_publish = self._on_publish
        c.on_message = self._on_message
        self.client = c

    def _on_connect(self, client, userdata, flags, rc, props):
        if rc.is_failure:
            self.stats.inc("connect_fail")
            print(f"[{self.device_id}] connect failed: {rc}", file=sys.stderr)
            return
        with self.stats.lock:
            self.stats.connected += 1
            self.stats.connect_times_ms.append((time.time() - self._t_connect) * 1000)
        client.publish(self.t_status, "online", qos=1, retain=True)
        client.subscribe([(self.t_cmd, 1), (self.t_data, 1)])
        self.connected.set()

    def _on_disconnect(self, client, userdata, flags, rc, props):
        if rc.value != 0:
            self.stats.inc("disconnects")
            print(f"[{self.device_id}] unexpected disconnect: {rc}", file=sys.stderr)
        self.connected.clear()

    def _on_publish(self, client, userdata, mid, rc, props):
        with self._mid_lock:
            if mid not in self._data_mids:
                return  # status publish, not a reading
            self._data_mids.discard(mid)
        self.stats.inc("acked")

    def _on_message(self, client, userdata, msg):
        if msg.topic == self.t_cmd:
            self.stats.inc("cmds_received")
            return
        if msg.retain:
            return
        try:
            sent_at = json.loads(msg.payload)["sent_at"]
        except Exception:
            return
        with self.stats.lock:
            self.stats.received += 1
            self.stats.latencies_ms.append((time.time() - sent_at) * 1000)

    def start(self):
        self._t_connect = time.time()
        try:
            self.client.connect_async(self.args.host, self.args.port, keepalive=15)
            self.client.loop_start()
        except Exception as e:
            self.stats.inc("connect_fail")
            print(f"[{self.device_id}] connect error: {e}", file=sys.stderr)

    def stop(self):
        # Clear the retained status so fake boards don't linger as "online" on the broker.
        if self.connected.is_set():
            self.client.publish(self.t_status, b"", qos=1, retain=True).wait_for_publish(2)
        self.client.disconnect()
        self.client.loop_stop()

    def reading(self):
        self.temp += random.uniform(-0.2, 0.2)
        self.hum = min(100, max(0, self.hum + random.uniform(-0.5, 0.5)))
        self.soil = min(100, max(0, self.soil + random.uniform(-0.5, 0.3)))
        self.lux = max(0, self.lux + random.uniform(-20, 20))
        # Same fields as sendData() in firmware/src/main.cpp, plus sent_at for timing.
        return {
            "device_id": self.device_id,
            "uptime_s": int(time.time() - self._t_start),
            "temp_c": round(self.temp, 1),
            "humidity": round(self.hum, 1),
            "soil_pct": round(self.soil, 1),
            "soil_raw": int(4095 - self.soil * 25),
            "light_lux": round(self.lux, 1),
            "rssi": self.rssi,
            "has_actuators": self.args.actuators,
            "sent_at": time.time(),
        }

    def publish_once(self):
        if not self.connected.is_set():
            return
        with self._mid_lock:  # hold the lock so on_publish can't fire before the mid is recorded
            info = self.client.publish(self.t_data, json.dumps(self.reading()), qos=self.args.qos)
            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                self._data_mids.add(info.mid)
        self.stats.inc("sent" if info.rc == mqtt.MQTT_ERR_SUCCESS else "publish_errors")


class Api:
    """
    Minimal REST client for --store: logs in the test account, links the fake boards to plants,
    counts their stored readings, and removes the plants afterwards. Uses only the standard library.
    """
    def __init__(self, base_url):
        self.base = base_url.rstrip("/")
        self.token = None

    def call(self, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except ValueError:
                return e.code, None

    def login(self, email, password):
        status, body = self.call("POST", "/login", {"email": email, "password": password})
        if status == 401:  # first run: create the test account
            status, body = self.call("POST", "/register", {"username": "loadtest", "name": "Load Test",
                                                           "email": email, "password": password})
        if status not in (200, 201):
            sys.exit(f"Test account login/register failed ({status}): {body}")
        self.token = body["token"]

    def link(self, device_id):
        for _ in range(10):
            status, body = self.call("POST", "/link", {"device_id": device_id,
                                                       "plant_name": f"Load test {device_id[-4:]}"})
            if status == 201:
                return body["plant_id"]
            if status != 404:
                break
            time.sleep(1)  # the API hasn't seen this board's "online" message yet
        hint = " (left over from a --keep run? remove those plants first)" if status == 409 else ""
        print(f"[{device_id}] link failed ({status}): {body}{hint}", file=sys.stderr)
        return None

    def stored_readings(self, plant_id):
        status, body = self.call("GET", f"/plant_readings?plant_id={plant_id}&limit=1")
        return body["ranges"]["count"] if status == 200 else 0

    def remove(self, plant_id):
        return self.call("DELETE", f"/plants/{plant_id}")[0] == 200


def pct(data, p):
    if not data:
        return None
    s = sorted(data)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 1)


def main():
    ap = argparse.ArgumentParser(description="Simulate N Roots boards over MQTT")
    ap.add_argument("--host", default="roots-plants.duckdns.org")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--no-tls", dest="tls", action="store_false", help="plain MQTT (local broker)")
    ap.add_argument("--username", default=os.getenv("MQTT_USER", "roots-board"))
    ap.add_argument("--password", default=os.getenv("MQTT_PASS"))
    ap.add_argument("--devices", type=int, default=50)
    ap.add_argument("--interval", type=float, default=10.0,
                    help="seconds between readings per board (firmware default: 10)")
    ap.add_argument("--duration", type=float, default=60.0, help="test length in seconds")
    ap.add_argument("--ramp", type=float, default=5.0, help="seconds to spread connections over")
    ap.add_argument("--qos", type=int, default=1, choices=[0, 1, 2])
    ap.add_argument("--prefix", default="roots-lt", help="fake device ID prefix")
    ap.add_argument("--actuators", action="store_true", help="report has_actuators=true")
    ap.add_argument("--csv", help="append a summary row to this CSV")
    ap.add_argument("--store", action="store_true",
                    help="link the fake boards to plants on a test account so readings are written to Postgres")
    ap.add_argument("--api-url", default="https://roots-plants.duckdns.org", help="REST API for --store")
    ap.add_argument("--test-email", default="loadtest@roots.test", help="test account for --store")
    ap.add_argument("--test-password", default=os.getenv("ROOTS_TEST_PASSWORD"),
                    help="test account password for --store (8+ characters)")
    ap.add_argument("--keep", action="store_true", help="with --store: don't remove the test plants afterwards")
    args = ap.parse_args()

    if args.password is None:
        args.password = password_from_secrets()
    if not args.password:
        sys.exit(f"No board password: pass --password, set MQTT_PASS, or create {SECRETS_H}")
    if args.store and not args.test_password:
        sys.exit("--store needs --test-password (or ROOTS_TEST_PASSWORD) for the test account")

    stats = Stats()
    print(f"Simulating {args.devices} boards -> {args.host}:{args.port} "
          f"({'TLS' if args.tls else 'plain'}) every {args.interval}s for {args.duration}s")

    boards = [FakeBoard(i + 1, args, stats) for i in range(args.devices)]
    for b in boards:
        b.start()
        time.sleep(args.ramp / max(1, args.devices))
    deadline = time.time() + 15
    for b in boards:
        b.connected.wait(max(0, deadline - time.time()))
    print(f"Connected: {stats.connected}/{args.devices}  (failed: {stats.connect_fail})")
    time.sleep(1)  # let subscriptions settle

    api, plant_ids = None, {}
    if args.store:
        api = Api(args.api_url)
        api.login(args.test_email, args.test_password)
        for b in boards:
            plant_id = api.link(b.device_id)
            if plant_id:
                plant_ids[b.device_id] = plant_id
        print(f"Linked to plants on {args.test_email}: {len(plant_ids)}/{args.devices}")

    # Stagger first publishes across one interval, like boards powered on at different times.
    start = time.time()
    next_due = {b.device_id: start + random.uniform(0, args.interval) for b in boards}
    t_end = start + args.duration
    last_report = start
    try:
        while time.time() < t_end:
            now = time.time()
            for b in boards:
                if now >= next_due[b.device_id]:
                    b.publish_once()
                    next_due[b.device_id] += args.interval
            if now - last_report >= 5:
                with stats.lock:
                    print(f"  t+{int(now - start)}s  sent={stats.sent} acked={stats.acked} "
                          f"echoed={stats.received} "
                          f"connected={sum(b.connected.is_set() for b in boards)}")
                last_report = now
            time.sleep(0.01)
    except KeyboardInterrupt:
        print("Interrupted, shutting down...")

    time.sleep(2)  # let in-flight acks and echoes land
    for b in boards:
        b.stop()

    stored = None
    if api:
        time.sleep(2)  # let the API finish writing the last readings
        stored = sum(api.stored_readings(pid) for pid in plant_ids.values())
        if args.keep:
            print(f"Kept {len(plant_ids)} test plants on {args.test_email} (--keep)")
        else:
            removed = sum(api.remove(pid) for pid in plant_ids.values())
            print(f"Removed {removed}/{len(plant_ids)} test plants and their readings")

    lat, ct = stats.latencies_ms, stats.connect_times_ms
    loss = 100 * (1 - stats.received / stats.sent) if stats.sent else 0.0
    summary = {
        "host": args.host,
        "devices": args.devices,
        "interval_s": args.interval,
        "duration_s": args.duration,
        "connected": stats.connected,
        "connect_fail": stats.connect_fail,
        "disconnects": stats.disconnects,
        "sent": stats.sent,
        "acked": stats.acked,
        "publish_errors": stats.publish_errors,
        "echoed": stats.received,
        "loss_pct": round(loss, 2),
        "msgs_per_sec": round(stats.sent / args.duration, 2),
        "connect_ms_avg": round(statistics.mean(ct), 1) if ct else None,
        "latency_ms_p50": pct(lat, 50),
        "latency_ms_p95": pct(lat, 95),
        "latency_ms_p99": pct(lat, 99),
        "latency_ms_max": round(max(lat), 1) if lat else None,
    }
    if stored is not None:
        summary["linked"] = len(plant_ids)
        summary["stored_in_db"] = stored
        summary["stored_pct"] = round(100 * stored / stats.sent, 2) if stats.sent else 0.0
    print("\n=== RESULTS ===")
    for k, v in summary.items():
        print(f"{k:>16}: {v}")

    passed = (stats.connected == args.devices and stats.disconnects == 0
              and stats.sent > 0 and stats.acked == stats.sent and loss < 1.0)
    if stored is not None:
        passed = passed and len(plant_ids) == args.devices and stored >= stats.sent * 0.99
    print(f"\n{'PASS' if passed else 'FAIL'}")

    if args.csv:
        new = not Path(args.csv).exists()
        with open(args.csv, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["timestamp", *summary], extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow({"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), **summary})

    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
