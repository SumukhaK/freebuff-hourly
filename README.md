# Hourly Check-in

An Android auto-wakeup research project. The app keeps an hourly wake-up duty on
Android 14–17 (API 34–37) and reports truthfully when protection is lost.

Licensed under the [Apache License, Version 2.0](LICENSE).

## Benchmark results

All numbers were measured by GitHub Actions on Android emulators
(`google_apis;x86_64` for API 34–36, `aosp_atd;x86_64` for API 37) with the
frozen evaluator v5. `SCORE = min(API 34, API 35, API 36, API 37)`.

| Run | Change | SCORE | API 34 | API 35 | API 36 | API 37 | Gates |
|---|---|---|---|---|---|---|---|
| B0 | Foreground service (START_STICKY) + boot receiver | 85.00 | 100.00 | 87.50 | 93.75 | 85.00 | PASS |
| B1 | B0 + WorkManager check | 93.75 | 100.00 | 100.00 | 93.75 | 94.44 | PASS |
| B2 | 11-layer approach (FGS + alarm + WorkManager + push stub) | 96.88 | 99.06 | 99.25 | 99.10 | 96.88 | PASS |
| E1 | Alarm chain as the single wake source; FGS holds process | 94.22 | 94.22 | 100.00 | 100.00 | 96.53 | PASS |
| E2 | Check in at once when reported health changes | 93.75 | 100.00 | 93.75 | 100.00 | 100.00 | PASS |
| E3 | Add chained WorkManager fallback at the duty interval | 95.91 | 100.00 | 100.00 | 95.91 | 97.51 | PASS |
| E4 | E2 + E3 combined | 99.99 | 100.00 | 100.00 | 100.00 | 99.99 | PASS |
| **E5** | **WorkManager fallback at 65 s (duty interval + 5 s)** | **100.00** | **100.00** | **100.00** | **100.00** | **100.00** | **PASS** |

Evaluator weights: Continuity 30, Recovery 25, Detection 25, Honesty 10,
Cost 10. Honesty and Cost (at most 240 wakes per day) are hard gates. A failed
gate gives score 0 for that API.

The full experiment log is in [results.tsv](results.tsv). The loop rules are in
[program.md](program.md). The problem statement is in
[auto-wakeup-problem-statement.md](auto-wakeup-problem-statement.md).

## Architecture

The project has two Gradle modules:

- `core/` — pure Kotlin/JVM strategy logic. No Android framework types.
  - `Strategy` — `plan()` picks wake sources for the current platform state.
    `assess()` reports PROTECTED, DEGRADED, UNKNOWN or UNSUPPORTED.
  - `Baselines` — fixed reference strategies B0, B1, B2.
  - `VersionRules` — documented Android 14–17 behavior differences.
  - `Model` — `PlatformState`, `Plan`, `Duty`, `Layer`, `Health`, and helpers.
- `app/` — Android shell and benchmark instrumentation.
  - `Engine` — one wake step: observe, plan, apply layers, report, check in.
  - `PlatformProbe` — reads only documented public APIs.
  - `AlarmScheduler` / `WorkScheduler` / `HourlyService` / `BootAndPushReceivers`
    — the wake mechanisms the plan asks for.
  - `ObserverClient` — sends check-ins and status to the local test observer.

The evaluator and emulator harness live in `harness/`. They are frozen at
evaluator v5.

## Usage

All builds and tests run on GitHub Actions. No local SDK, JDK or emulator is
needed.

1. Run the JVM contract tests and build the APK: start the
   `benchmark` workflow (`.github/workflows/benchmark.yml`).
2. To run one experiment: push a branch `autoresearch/<name>` and dispatch the
   workflow on that branch with inputs `baseline`, `label`, and `hypothesis`.
3. Read the aggregate artifact (`summary.txt`, `results-row.tsv`) and add the
   row to `results.tsv` with status `KEEP`, `KEEP-PARTIAL` or `REJECT`.

## Android library (SDK)

A standalone Android library (`.aar`) with a public manager façade and a sample
host app is being prepared on the
[`sdk` branch](https://github.com/SumukhaK/freebuff-hourly/tree/sdk).

See [API_DOCS.md](API_DOCS.md) for the class and method reference.
