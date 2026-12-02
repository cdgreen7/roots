# Roots

Roots is a smart plant monitoring system. It uses an ESP32 with sensors in the pot that measure temperature, humidity, soil moisture, and light. Actuators can be added to the board to water the plant, run a grow light, and switch on a fan by itself. A companion iOS app shows how each plant is doing, lets you control the board, and keeps track of watering schedules.

## Features

- **Live plant data:** temperature, humidity, soil moisture, light, and hours of sunlight, updated every 10 seconds, plus past-day averages.
- **Health alerts:** the app flags plants that need care (dry soil, too hot or humid, board offline, sensor faults) and says why.
- **Automatic care:** the board waters, lights, and ventilates the plant by itself based on rules set in the app. The rules run on the board, so they keep working when Wi-Fi or the server is down.
- **Manual control:** water now, or turn the grow light and fan on or off from the app, no matter where you are.
- **No-code board setup:** a new board opens its own Wi-Fi network with a setup page for Wi-Fi, board type, and time zone.
- **Soil sensor calibration** from the app.
- **Watering schedules:** reminders for plants you water by hand, saved per account on the phone.
- **Accounts:** sign up, stay signed in, link and remove boards.
- *Planned (stretch goal):* a social feed to follow friends' plants and share updates. The backend for this already exists (`/friends`, `/posts`).

## How it works
1. The **board** publishes readings and its state to the **MQTT broker** (Mosquitto) every 10 s.
2. The **API** listens to the broker, stores the data in **PostgreSQL**, and sends commands back to boards.
3. The **app** talks to the API over HTTPS (through **Caddy**, which handles the certificate).

## Tech stack

| Part | Technologies |
|---|---|
| App ([`app/`](app/README.md)) | React Native, Expo, Expo Router, TypeScript |
| Backend ([`server/`](server/README.md)) | Python(FastAPI), PostgreSQL, Mosquitto (MQTT), Caddy, Docker, hosted on AWS EC2 |
| Firmware ([`firmware/`](firmware/README.md)) | C++, PlatformIO, WiFiManager, PubSubClient, ArduinoJson |

## Hardware
All hardware can be found [here](https://www.amazon.com/hz/wishlist/ls/BVZ7CYX9DUMJ?ref_=wl_share)

| Part | Used for |
|---|---|
| ESP32 DevKit V1 | The board's microcontroller  |
| Capacitive soil moisture sensor (TLC555I based) | Soil moisture |
| AHT20 | Temperature and humidity |
| TSL2591 | Light level |
| 5 V USB water pump | Watering *(optional)* |
| USB grow light strip | Extra light *(optional)* |
| 5 V fan | Airflow *(optional)* |
| Logic-level MOSFET modules | Switching the actuators |

A board can be **sensors only** or **sensors + actuators**. This is handled at board setup. The wiring configuration for a board can be found in the [firmware README](firmware/README.md#wiring).


## Repo layout

- **`app/`** – the iOS app (Expo / React Native). See the [app README](app/README.md).
- **`server/`** – the backend: API, database, MQTT broker, and HTTPS proxy, all run with Docker Compose. See the [server README](server/README.md).
- **`firmware/`** – the ESP32 board firmware (PlatformIO). See the [firmware README](firmware/README.md).

## Getting started

### install dependencies
1. **Node.js**
   ```bash
   brew install node               # or install from nodejs.org
   ```
2. **Expo Go** from the App Store, or **Xcode** from the Mac App Store for the iOS Simulator
3. **PlatformIO**
   ```bash
   brew install platformio         # or the "PlatformIO IDE" VS Code extension
   ```
### Run the app
The app uses the hosted backend at `https://roots-plants.duckdns.org` by default.

```bash
cd app
npm install
npx expo start        # then press i for the iOS simulator, or scan the QR code with Expo Go
```
Details found in [app/README.md](app/README.md)

### Set up a board
1. Wire the sensors (and actuators, if any) as shown in [firmware/README.md](firmware/README.md#wiring).
2. Copy `firmware/include/secrets.h.example` to `firmware/include/secrets.h` and add the board's MQTT login (must ask for MQTT login).
3. Flash it with PlatformIO: `cd firmware && pio run -t upload `/`build->upload->serial` in VSCode with pio extension 
4. On your phone, join the board's Wi-Fi network (`roots-xxxxxx`) and fill in the setup page.
5. In the app, open **Profile → Add device** and enter the device ID shown on the setup page.

further can be found in [firmware/README.md](firmware/README.md)

### Run or deploy the backend
```bash
cd server
cp .env.example .env    # then fill it in
docker compose up -d --build
```
Details, including deploying to AWS and database changes can be found in [server/README.md](server/README.md)
