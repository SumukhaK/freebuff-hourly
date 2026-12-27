# Hourly Check-in SDK

A standalone Android library (`.aar`) that keeps an hourly wake-up duty on
Android 14–17 (API 34–37) and reports truthfully when protection is lost.
The library has **no UI activities**. A minimal sample host app is in `sample/`.

Licensed under the [Apache License, Version 2.0](LICENSE).

## Modules

- `core/` — pure Kotlin/JVM strategy. No Android framework types.
  - `Strategy` — `plan()` picks wake sources; `assess()` reports the truth.
  - `Baselines` — reference strategies B0, B1, B2.
  - `VersionRules` — documented Android 14–17 behavior differences.
  - `Model` — `PlatformState`, `Plan`, `Duty`, `Layer`, `Health`.
- `hourly-sdk/` — Android library (`com.android.library`), namespace
  `dev.sumukh.hourly`. Wake mechanisms: alarm chain (exact when allowed, else
  inexact while-idle), chained WorkManager fallback at the duty interval + 5 s,
  boot receiver, and a dataSync foreground service (holds the process when
  allowed). Public façade: `HourlyManager`.
- `sample/` — minimal host app that starts and stops the library and shows
  health.

## Quick start

Add the library module (or the release `.aar`) to your app, then:

```kotlin
val manager = HourlyManager.get(context)
manager.setObserverBaseUrl("http://127.0.0.1:8787") // your observer endpoint
manager.start()

val health = manager.health() // PROTECTED, DEGRADED, UNKNOWN or UNSUPPORTED
manager.stop()
```

The library manifest declares the permissions and components it needs
(`INTERNET`, `RECEIVE_BOOT_COMPLETED`, `FOREGROUND_SERVICE`,
`FOREGROUND_SERVICE_DATA_SYNC`, `POST_NOTIFICATIONS`, `SCHEDULE_EXACT_ALARM`).
They merge into the host app manifest automatically.

See [API_DOCS.md](API_DOCS.md) for the full class and method reference.

## Build and test (GitHub Actions only)

No local SDK, JDK or emulator is needed. The `sdk-ci` workflow
(`.github/workflows/sdk-ci.yml`) runs on push to `sdk`:

1. `gradle :core:test` — JVM unit tests.
2. `gradle :hourly-sdk:assembleRelease` — builds
   `hourly-sdk/build/outputs/aar/hourly-sdk-release.aar` and uploads it as an
   artifact.

## Measured result

The strategy in this library comes from the research branch. On the frozen
evaluator v5 (API 34, 35, 36, 37 emulators):

| Run | SCORE | API 34 | API 35 | API 36 | API 37 | Gates |
|---|---|---|---|---|---|---|
| **E5** | **100.00** | **100.00** | **100.00** | **100.00** | **100.00** | **PASS** |

SCORE = min across the four APIs. Honesty and Cost (at most 240 wakes per day)
are hard gates. Wakes per day in E5: 43.0–45.3.

The research history, harness and problem statement stay on the
`autoresearch/main` branch and in the open PR to `main`.
