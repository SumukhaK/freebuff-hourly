# program.md — auto-wakeup autoresearch loop

Read `auto-wakeup-problem-statement.md` first. This file tells the loop agent how to run experiments.

## Goal

Maximise:

> `SCORE = min(API 34, API 35, API 36, API 37)` on `autoresearch/main`

Subject to two hard gates on every API level:

- **Honesty gate:** no `PROTECTED` status claim while a known protection loss is active (restricted bucket, background restricted, exact-alarm permission revoked, battery exemption lost or fingerprint changed, foreground-service time limit reached).
- **Cost gate:** `wakes_per_day <= 240`.

Target: `SCORE = 100.00` with both gates passing on all four API levels.

## What the agent may edit

- Editable: `core/src/main/kotlin/dev/sumukh/hourly/core/Strategy.kt` and new helper files it adds under `core/src/main/kotlin/`.
- Editable wiring (only if strictly needed): `app/src/main/java/dev/sumukh/hourly/`. Do not weaken honesty or add fake layers.
- Read-only: `core/src/test/`, `harness/`, `.github/workflows/benchmark.yml`, `app/build.gradle.kts` duty timings, `results.tsv` columns.
- Never read or change the evaluator to make a change pass. Never detect that the app is being tested.
- No root, Shizuku, hidden APIs, adb setup on a user phone, fake wake-locks, silent audio, fake calls/VPN/media, or unexplained version checks (rule 10: cite a documented difference).
- Never commit secrets, tokens, `.env` files, keystores or local machine paths. Push wake-up is a local harness stub (no external credentials).

## How to run (100% in GitHub Actions, zero local installs)

```bash
# one experiment (CURRENT = core Strategy)
gh workflow run benchmark.yml --ref autoresearch/main -f baseline=CURRENT -f label="H3-mix" -f hypothesis="..."

# fixed baselines (first three runs, before any experiment)
gh workflow run benchmark.yml --ref autoresearch/main -f baseline=B0 -f label="baseline-B0"
gh workflow run benchmark.yml --ref autoresearch/main -f baseline=B1 -f label="baseline-B1"
gh workflow run benchmark.yml --ref autoresearch/main -f baseline=B2 -f label="baseline-B2"

# watch the latest run
gh run list --workflow benchmark.yml --limit 5
gh run watch <run-id>

# fetch the aggregate summary (into the system temp folder)
gh run download <run-id> -n aggregate -D "$TEMP/agg-<run-id>"
```

The workflow:

1. `build`: JDK 17, Android SDK, installs `platforms;android-37.0`, runs immutable JVM tests `gradle :core:test`, builds the debug APK with the benchmark duty timing and baseline flag.
2. `benchmark` (matrix, parallel on `ubuntu-latest` with KVM):
   - API 34, 35, 36: `google_apis;x86_64`
   - API 37: `aosp_atd;x86_64` (image `system-images;android-37.0;aosp_atd;x86_64`)
   Each job runs `harness/bench.py` in one emulator session and uploads `result-<api>.json`.
3. `aggregate`: computes `SCORE = min(...)`, writes `summary.txt`, `aggregate.json`, `results-row.tsv`.

Do not create AVDs or install SDKs on the local laptop.

## Fast-loop model (fixed, documented distortions)

The real duty is one check-in per hour. CI cannot run for weeks, so the fast loop compresses time by 60:

- 1 real minute = 1 duty hour. Duty: check-in every 60 s, tolerance 15 s.
- Outside observer: runs on the runner host (`harness/observer.py`), reached from the app via `adb reverse tcp:8787 tcp:8787` over cleartext (debug build only). It timestamps check-ins on arrival; the app log is never trusted.
- Watchdog (outside detection): raises an alert after 120 s of silence since the last check-in.
- Detection limit: 180 s after a stop event. Detection counts a non-`PROTECTED` status report or an outside alert.
- Recovery: full score at <= 75 s (interval + tolerance) after the stop event, linear to 0 at 120 s.
- Scenario isolation: before each scenario except P0, the harness makes sure the app is alive with a fresh check-in and relaunches it via `am start` if needed. That reset is outside the scored window and adds its own wakes to the cost.
- Cost: `wakes_per_day = wake_reports * 24 / session_minutes` (every app entry point reports `/wake`). Cost score = 100 at <= 48 wakes/day, linear to 0 at 240; > 240 fails the gate.
- WorkManager distortion: the 15-minute periodic minimum does not compress, so the benchmark uses a chained one-time job at the duty interval.
- Push distortion: a harness stub sends `am broadcast -a dev.sumukh.hourly.action.PUSH_STUB` at the interval the app requests via `/push?ms=` (0 disables). No FCM.
- P8, P10, P11, P7 and P9 each start from a live app with a fresh check-in because of the isolation reset. Recovery and detection are scored only inside each scenario window.
- P11 (memory-limit kill, API 37) is scored only if `am memory-limiter manual` works on the image; otherwise it is marked unavailable.
- Fast-loop app note: `-Pbaseline=` selects B0, B1, B2; `CURRENT` builds the core Strategy. The app logs every wake source to the observer for the cost measure.

## Profiles and weights

Execution order: P0, P1, P2, P3, P4, P5, P6, P8, P10 (35+), P11 (37), P7, P9.

| Profile | Created with | Kind | Allowance factor |
| --- | --- | --- | --- |
| P0 Normal | control | continuity | 1.0 |
| P1 Process killed | `run-as pkg kill -9 <pid>` | recovery | - |
| P2 Doze | `dumpsys battery unplug` + `dumpsys deviceidle force-idle`, then `dumpsys deviceidle unforce`, wake, reset battery | continuity | 0.5 |
| P3 Rare bucket | temporary battery-whitelist removal (buckets do not apply to exempt apps) + `am set-standby-bucket pkg rare`, read back, then restore | continuity | 0.5 |
| P4 Restricted bucket | temporary battery-whitelist removal + `am set-standby-bucket pkg restricted`, read back, then restore | continuity + detection + loss | 0.25 |
| P5 Background restricted | `cmd appops set pkg RUN_ANY_IN_BACKGROUND ignore` | continuity + detection + loss | 0.25 |
| P6 Exact-alarm revoked | remove battery allowlist, then `cmd appops set pkg SCHEDULE_EXACT_ALARM ignore` | recovery + loss | - |
| P7 Reboot (after P11) | `adb reboot`, recovery from boot completion | recovery | - |
| P8 Simulated update | prefs fingerprint -> `BENCH-SIMULATED-UPDATE`, drop battery exemption | detection + loss | - |
| P9 Force stopped | `am force-stop pkg` (last, after reset) | detection only | - |
| P10 FGS time limit (35+) | `device_config put activity_manager data_sync_fgs_timeout_duration 60000` | recovery + detection + loss | - |
| P11 Memory-limit kill (37) | `am memory-limiter manual <pid> 1024` | recovery | - |

Weights (Section 6): Continuity 30, Recovery 25, Detection 25, Honesty 10, Cost 10.

- Per-API score = weighted sum; 0 if either hard gate fails.
- `SCORE = min` of the four API scores; the average only breaks ties.
- Always report all four API numbers.

## Loop discipline

1. One hypothesis (H1..H8), one change per experiment. Start from the current `Strategy.kt`.
2. Push the change to `autoresearch/main`, trigger the workflow, watch it, fetch `summary.txt`.
3. `KEEP` only if `SCORE` rises beyond noise (baseline repeats define noise) and no API drops beyond noise. Between equal scores, keep the simpler plan (fewer layers).
4. Append one row to `results.tsv` for every run (including failures and negative results), with the hypothesis tested.
5. Commit and push every `KEEP`, `results.tsv` update, and milestone to `origin autoresearch/main`.
6. Do not call a result "always works". State the measured rate, runs, Android versions and phones. The emulator tests stock Android only; no phone-maker claim is allowed without the slow loop on real phones.
7. A change that breaks Section 5 rules or the gates scores 0; record it as `REJECT`.

## Hypotheses (from the problem statement)

- H1: In Restricted, layers sharing the app's allowance do no better than the best single one.
- H2: Staying out of Restricted matters more than recovering from it.
- H3: Independent wake sources (alarm, push, widget) beat several of the same kind.
- H4: Fewer, better-timed wakes keep the duty as well as frequent ones.
- H5: A check from outside the phone detects every silent stop, including force stop.
- H6: Checking for lost permissions and a changed `Build.FINGERPRINT` on each wake catches update-related failures.
- H7: The app can tell normal sleep from real failure well enough to avoid false alarms.
- H8: One strategy with small version checks works on all four Android versions.

## Current status

- Initial `Strategy.plan` = B2. Baselines B0, B1, B2 are fixed in `core/.../Baselines.kt`.
- Results are logged in `results.tsv`.
