package dev.sumukh.hourly.core

/** The four Android versions in scope for the research run (API 34..37). */
enum class AndroidVersion(val api: Int) {
    V14(34),
    V15(35),
    V16(36),
    V17(37);

    companion object {
        val supportedApis: List<Int> = entries.map { it.api }

        fun fromApi(api: Int): AndroidVersion? = entries.firstOrNull { it.api == api }
    }
}

/** App standby bucket from UsageStatsManager.getAppStandbyBucket(). */
enum class Bucket { ACTIVE, WORKING_SET, FREQUENT, RARE, RESTRICTED }

/** Recovery layers. Each layer is a real, documented Android mechanism. */
enum class Layer { FOREGROUND_SERVICE, ALARM, WORKMANAGER, PUSH_STUB, BOOT_RECEIVER }

enum class AlarmMode { EXACT_ALLOW_WHILE_IDLE, INEXACT_ALLOW_WHILE_IDLE, NONE }

/** The duty the app must keep. Fast loop scales the hour down; the release app uses the defaults. */
data class Duty(
    val intervalMs: Long = 3_600_000L,
    val toleranceMs: Long = 900_000L,
    val detectionLimitMs: Long = 10_800_000L,
)

/** Snapshot of the platform state the app can observe from documented APIs. */
data class PlatformState(
    val apiLevel: Int,
    val bucket: Bucket = Bucket.ACTIVE,
    val dozing: Boolean = false,
    val backgroundRestricted: Boolean = false,
    val exactAlarmAllowed: Boolean = true,
    val batteryExempt: Boolean = true,
    val forceStopped: Boolean = false,
    val fgsTimedOut: Boolean = false,
    val fgsHoursUsed24h: Double = 0.0,
    val startedFromBoot: Boolean = false,
    val fingerprintChanged: Boolean = false,
    val lastCheckinAgeMs: Long = 0L,
)

/** The plan the strategy asks the Android shell to apply. */
data class Plan(
    val layers: Set<Layer>,
    val alarmMode: AlarmMode = AlarmMode.NONE,
    val alarmIntervalMs: Long = 0L,
    val workIntervalMs: Long = 0L,
    val fgsAllowed: Boolean = false,
    val pushIntervalMs: Long = 0L,
    val fgsLoopCheckin: Boolean = true,
    val reason: String = "",
)

enum class Health { PROTECTED, DEGRADED, UNKNOWN, UNSUPPORTED }

data class Assessment(val health: Health, val reasons: List<String>) {
    val status: String get() = health.name
}

/** Baselines measured before experiments. B0..B2 are fixed reference points. */
enum class Baseline { B0, B1, B2 }
