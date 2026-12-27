# API Documentation

Reference for all classes, interfaces, and methods in this repository.

## Module `core` (package `dev.sumukh.hourly.core`)

Pure Kotlin/JVM. No Android framework types.

### `enum class AndroidVersion(val api: Int)`

The Android versions in scope: `V14(34)`, `V15(35)`, `V16(36)`, `V17(37)`.

- `AndroidVersion.supportedApis: List<Int>` — API levels in scope.
- `AndroidVersion.fromApi(api: Int): AndroidVersion?` — lookup by API level.

### `enum class Bucket`

App standby bucket: `ACTIVE`, `WORKING_SET`, `FREQUENT`, `RARE`, `RESTRICTED`.

### `enum class Layer`

Recovery mechanism: `FOREGROUND_SERVICE`, `ALARM`, `WORKMANAGER`, `PUSH_STUB`,
`BOOT_RECEIVER`.

### `enum class AlarmMode`

`EXACT_ALLOW_WHILE_IDLE`, `INEXACT_ALLOW_WHILE_IDLE`, `NONE`.

### `data class Duty(intervalMs, toleranceMs, detectionLimitMs)`

The duty the app must keep. Defaults: 1 hour interval, 15 minutes tolerance,
3 hours detection limit.

### `data class PlatformState(...)`

Snapshot of state observable from documented public APIs.

| Field | Type | Meaning |
|---|---|---|
| `apiLevel` | `Int` | Android API level |
| `bucket` | `Bucket` | App standby bucket |
| `dozing` | `Boolean` | Device is in Doze |
| `backgroundRestricted` | `Boolean` | Background restricted by user |
| `exactAlarmAllowed` | `Boolean` | Exact alarms allowed |
| `batteryExempt` | `Boolean` | Battery optimization exempt |
| `forceStopped` | `Boolean` | Force-stopped (always false: no public API) |
| `fgsTimedOut` | `Boolean` | dataSync FGS time limit reached |
| `fgsHoursUsed24h` | `Double` | FGS hours used today |
| `startedFromBoot` | `Boolean` | Wake came from boot broadcast |
| `fingerprintChanged` | `Boolean` | System update detected |
| `lastCheckinAgeMs` | `Long` | Age of last check-in |

### `data class Plan(...)`

The plan the strategy asks the Android shell to apply: `layers: Set<Layer>`,
`alarmMode`, `alarmIntervalMs`, `workIntervalMs`, `fgsAllowed`,
`pushIntervalMs`, `fgsLoopCheckin`, `reason: String`.

### `enum class Health`

`PROTECTED`, `DEGRADED`, `UNKNOWN`, `UNSUPPORTED`.

### `data class Assessment(health: Health, reasons: List<String>)`

Result of `Strategy.assess()`. `status: String` returns `health.name`.

### `enum class Baseline`

`B0`, `B1`, `B2`.

### `object Strategy`

- `plan(state: PlatformState, duty: Duty): Plan` — E5 plan: alarm chain at the
  duty interval, WorkManager fallback at the duty interval + 5 s, boot receiver,
  foreground service when allowed (holds process, no loop check-in), no push.
- `assess(state: PlatformState, duty: Duty): Assessment` — reports the truth.
  PROTECTED only when no protection is lost. UNKNOWN on force stop. UNSUPPORTED
  below API 34.

### `object Baselines`

- `FGS_CAP_SAFETY_HOURS: Double` — 5.5 h safety margin under the 6 h cap.
- `fgsAllowed(state: PlatformState): Boolean` — can the app keep a dataSync FGS?
- `alarmMode(state: PlatformState): AlarmMode` — exact when allowed, else inexact.
- `b0(state, duty): Plan` — FGS (START_STICKY) + boot receiver.
- `b1(state, duty): Plan` — B0 + WorkManager check.
- `b2(state, duty): Plan` — B1 + alarm chain + push stub.
- `plan(baseline: Baseline, state: PlatformState, duty: Duty): Plan` — dispatch.

### `object VersionRules`

All version checks cite a documented platform difference.

- `isSupportedApi(api: Int): Boolean` — true for API 34–37.
- `exactAlarmOffByDefault(api: Int): Boolean` — API 34+.
- `forceStopCancelsPendingIntents(api: Int): Boolean` — API 35+.
- `dataSyncFgsCapped(api: Int): Boolean` — API 35+.
- `DATA_SYNC_FGS_LIMIT_HOURS: Double` — 6.0.
- `bootReceiverCannotStartDataSyncFgs(api: Int): Boolean` — API 35+.
- `jobsShareQuotaWithFgs(api: Int): Boolean` — API 36+.
- `memoryLimitKillPossible(api: Int): Boolean` — API 37+.
- `backgroundAudioRestricted(api: Int): Boolean` — API 37+.

## Module `app` (package `dev.sumukh.hourly`)

Android shell and benchmark instrumentation.

### `class HourlyApp : Application`

Application entry point.

### `class MainActivity : Activity`

Minimal launcher screen. Marks user interaction and runs one wake with source
`launch`.

### `object Engine`

Runs one wake step.

- `fgsLoopCheckin: Boolean` — whether the FGS loop does periodic check-ins.
- `wake(context: Context, source: String, fromBoot: Boolean = false)` — observe,
  assess, plan, apply layers, report status, check in if due. Never throws.
- Private helpers: `runWake`, `applyPlan`, `reportStatus`, `startFgs`,
  `stopEverything`, `notifyUnsupported`.

### `object AppConfig`

Fixed build configuration.

- `duty: Duty` — from `BuildConfig` (`DUTY_INTERVAL_MS`, `DUTY_TOLERANCE_MS`,
  `DUTY_DETECTION_MS`).
- `PACKAGE`, `PUSH_ACTION`, `OBSERVER_BASE` — constants.
- `baseline: Baseline?` — null means CURRENT strategy.

### `class StateStore`

Local SharedPreferences store. No personal data.

Properties: `installId`, `lastCheckinAt`, `lastStatus`, `fingerprint`, `pushMs`,
`alarmModeStored`, `workScheduled`, `fgsTimeoutAt`, `lastInteractionAt`.

Methods: `ensureInitialized()`, `markFgsTimeout(now)`, `fgsTimedOutNow(now)`,
`fgsStarted(now)`, `fgsStopped(now)`, `fgsHoursUsed24h(now, running)`,
`StateStore.get(ctx)`.

### `object PlatformProbe`

- `read(ctx: Context, fromBoot: Boolean, runningFgs: Boolean): PlatformState` —
  reads only documented public APIs.

### `object ObserverClient`

HTTP client for the local test observer. Never sends personal data.

- `checkin(installId: String, source: String): Boolean`
- `wake(source: String): Boolean`
- `status(state: String, reasons: List<String>): Boolean`
- `configurePush(ms: Long): Boolean`

### `object AlarmScheduler` and `class AlarmReceiver`

- `ensure(ctx, mode: AlarmMode, intervalMs: Long)` — schedules one exact or
  inexact wake. Never uses `setAlarmClock`.
- `cancel(ctx)`
- `onFired(ctx)`
- `AlarmReceiver.onReceive(context, intent)` — wakes Engine with source `alarm`.

### `object WorkScheduler` and `class CheckinWorker`

- `ensure(ctx: Context, intervalMs: Long)` — enqueues one chained one-time job.
- `cancel(ctx)`, `reset(ctx)`
- `CheckinWorker.doWork(): Result` — wakes Engine with source `work`.

### `class HourlyService : Service`

dataSync foreground service. Holds the process. Honors the Android 15+ 6 h/24 h
limit through `onTimeout`.

- `onCreate()`, `onStartCommand(intent, flags, startId)`, `onBind(intent)`,
  `onTimeout(startId, fgsType)`, `onDestroy()`
- Companion: `CHANNEL_ID`, `NOTIF_ID`, `ACTION_STOP`, `isRunning`, `stop(ctx)`.

### `class BootReceiver : BroadcastReceiver`

Re-arms after boot, app update, and clock changes. Wakes Engine with source
`boot`.

### `class PushStubReceiver : BroadcastReceiver`

Local stand-in for a push wake. Wakes Engine with source `push`.

## Module `app` tests (`core/src/test`)

### `class StrategyContractTest`

Immutable contract tests for `Strategy`:
- plan includes alarm and boot layers;
- WorkManager layer requires a positive interval;
- FGS only when allowed;
- boot restrictions are respected;
- assess never reports PROTECTED on loss of protection;
- unsupported API levels are reported.
