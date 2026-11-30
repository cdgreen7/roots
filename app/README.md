# Roots App
The mobile app for Roots. It shows how each plant is doing, controls the plant's board, keeps watering schedules, and manages the user's account and devices. It talks to the [Roots backend](../server/README.md) over HTTPS.

## Contents
- [Features](#features)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting)

## Features

| Screen | What it does |
|---|---|
| **Login** | Sign in or create an account. The session is saved, so the app opens signed in next time. |
| **Home** | Plant counts (total, healthy, needs care) and, for each plant that needs care, the reason (e.g. "Soil moisture is 18%, below 25%"). New accounts get a prompt to add their first board. |
| **Data** | The selected plant's current temperature (°F), humidity, soil moisture, and hours of sunlight, plus averages for each of the last 5 days. The gear icon opens Plant settings. |
| **Schedule** | Calendar of watering reminders for plants watered by hand (one-off, twice a day, daily, or weekly), saved on the phone per account. |
| **Profile** | Account details, your plants with online/offline status, **Add device**, and **Sign out**. |
| **Add device** | Link a board by its device ID and a plant name. |
| **Plant settings** | Manual controls (water now, light and fan on/off/auto), pump fault reset, automation rules (watering, fan, grow light, advanced watering), soil sensor calibration, and **Remove plant**. |
## Tech stack

- [Expo](https://expo.dev) SDK 58 and React Native, written in TypeScript
- [Expo Router](https://docs.expo.dev/router/introduction/) for file-based navigation (with typed routes)
- `expo-secure-store` for the saved login (iOS Keychain)
- `@react-native-async-storage/async-storage` for watering schedules
- ESLint (`eslint-config-expo`) and the TypeScript compiler for checks

## Getting started

Requirements: Node.js (LTS), and either the **Expo Go** app on an iPhone or Xcode with the iOS Simulator on a Mac.

```bash
cd app
npm install
npx expo start
```

Then press **`i`** to open the iOS Simulator, or scan the QR code with your phone's camera to open it in Expo Go. The app connects to the hosted backend by default, so you can sign in or create an account straight away.

To try the board features you need a Roots board that's set up and online; see the [firmware README](../firmware/README.md#first-time-setup).

## Configuration

The API address comes from `EXPO_PUBLIC_API_URL` (see [`.env.example`](.env.example)). Without a `.env`, the app uses the production server, `https://roots-plants.duckdns.org`.

To use a different backend (like one running on your computer), copy `.env.example` to `.env` and change the URL:
```
EXPO_PUBLIC_API_URL=http://192.168.1.20:8000
```
Restart `npx expo start` afterwards. Then, Expo reads `.env` when it starts. Note, you should use your computer's local network IP, not `localhost`, when testing on a phone.

## Project structure

Everything lives under `src/`:

- **`app/`** – the screens. Expo Router turns each file into a route: login, add device, the tab screens (Home, Data, Schedule, Profile) in `(tabs)/`, and the per-plant settings screen in `settings/`. `context.tsx` holds the shared plant list.
- **`api/`** – everything that talks to the backend: the fetch wrapper, saved login session, readings, alerts, and board control.
- **`components/`** – shared UI. `settings/` holds the sections of the plant settings screen (watering, fan, and grow light rules, manual controls, soil calibration, remove plant).
- **`hooks/`** – reusable hooks, like refreshing data while a screen is open.
- **`utils/`** – small helpers, like unit conversion.
- **`styles/`** – shared styles.

App icons and images are in `assets/images/`.

## How it works

### Talking to the API
Every request goes through `apiRequest()` (located in `src/api/client.ts`). It adds the server address, JSON headers, and the login token. It will give up after 10 seconds and it turns failures into an `ApiError` with a readable message. Screens never call`fetch` directly; the typed helpers in `src/api/` wrap the endpoints they use.

### Signing in
`src/api/session.ts` keeps the token and account in memory for requests and saves them in the iPhone Keychain with `expo-secure-store`. On launch, `src/app/index.tsx` restores the saved session and checks it with the server. If the server rejects the token later (tokens last a week by default), `_layout.tsx` signs the user out and returns to login with a "session expired" message.

### Shared plant list
`PlantProvider` (located in`src/app/context.tsx`) wraps the whole app, so every screen shares one plant list from `GET /plants`. `loadPlants(true)` refreshes it.

### Live data
`useRefreshWhileFocused(refresh, intervalMs)` runs a refresh when a screen comes into view and then on an interval, and stops when you leave the screen, so hidden tabs don't keep calling the API. Data uses it for readings (10 s); Home, Data, and Profile use it for plant status (30 s).

### Units
The board and API use °C. The app converts to °F for display with `cToF()` in `src/utils/units.ts`, and back with `fToC()` when saving a fan temperature rule.

### Plant settings
Each section (controls, watering, fan, grow light, advanced, calibration) is its own component in `src/components/settings/`, built from the shared pieces in `fields.tsx`. Rule sections save separately with `PUT /rules`, and their forms reset (using a `key`) when the board reports new rules. Commands only work while the board is online; the screen disables them when it isn't.

## Troubleshooting

| Problem | Fix |
|---|---|
| `tsc` says a route like `'/add-device'` "is not assignable" | Expo's generated route types are out of date. Run `npx expo start` once to regenerate them. |
| "Could not reach the server" | Check the phone has internet and `EXPO_PUBLIC_API_URL` is right, then the server (see the [server README](../server/README.md#troubleshooting)). |
| A new `.env` value isn't used | Restart `npx expo start`. |
| Plant settings buttons are greyed out | The board is offline. Check it's powered on and connected. |
| The app signs you out with "session expired" | Your login is over a week old. Sign in again. |
