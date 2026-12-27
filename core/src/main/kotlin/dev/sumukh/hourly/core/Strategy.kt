package dev.sumukh.hourly.core

/**
 * EDITABLE SOLUTION MODULE.
 *
 * The research loop changes this file (and helpers it adds in core/) only.
 * Tests in core/src/test and the harness are fixed and read-only.
 *
 * Experiment E1 (H1 + H4): one periodic wake source.
 * The alarm chain drives the check-ins. The foreground service only holds the
 * process and the Doze-exempt context; it does not run a second check-in loop.
 * WorkManager and push stub are dropped: in B2 they mostly duplicated the alarm.
 */
object Strategy {

    /** Decide which wake sources to use, and how, for this platform state. */
    fun plan(state: PlatformState, duty: Duty): Plan {
        val fgs = Baselines.fgsAllowed(state)
        val layers = buildSet {
            add(Layer.BOOT_RECEIVER)
            add(Layer.ALARM)
            add(Layer.WORKMANAGER)
            if (fgs) add(Layer.FOREGROUND_SERVICE)
        }
        return Plan(
            layers = layers,
            alarmMode = Baselines.alarmMode(state),
            alarmIntervalMs = duty.intervalMs,
            workIntervalMs = duty.intervalMs + 5_000L,
            fgsAllowed = fgs,
            pushIntervalMs = 0L,
            fgsLoopCheckin = false,
            reason = "E5: alarm + WorkManager fallback at 65 s; FGS holds process (fgs=$fgs)",
        )
    }

    /**
     * Report the truth about protection. PROTECTED only when no protection is lost.
     * UNKNOWN when the app cannot know (force stop, untested version).
     */
    fun assess(state: PlatformState, duty: Duty): Assessment {
        if (!VersionRules.isSupportedApi(state.apiLevel)) {
            return if (state.apiLevel < 34) {
                Assessment(Health.UNSUPPORTED, listOf("Android 13 or older is unsupported (API ${state.apiLevel})"))
            } else {
                Assessment(Health.DEGRADED, listOf("untested Android version (API ${state.apiLevel})"))
            }
        }
        if (state.forceStopped) {
            return Assessment(
                Health.UNKNOWN,
                listOf("force stopped: the app cannot recover; only outside detection can report it"),
            )
        }
        val reasons = mutableListOf<String>()
        if (state.backgroundRestricted) reasons += "background restricted by user"
        if (state.bucket == Bucket.RESTRICTED) reasons += "restricted standby bucket"
        if (state.dozing) reasons += "device is in Doze"
        if (!state.batteryExempt) reasons += "battery optimization exemption is missing"
        if (VersionRules.exactAlarmOffByDefault(state.apiLevel) && !state.exactAlarmAllowed) {
            reasons += "exact alarms are not allowed; inexact fallback only"
        }
        if (VersionRules.dataSyncFgsCapped(state.apiLevel) && state.fgsTimedOut) {
            reasons += "dataSync foreground-service time limit reached"
        }
        if (state.fingerprintChanged) reasons += "system update detected (Build.FINGERPRINT changed)"
        if (state.lastCheckinAgeMs > duty.intervalMs + duty.toleranceMs) {
            reasons += "last check-in is overdue"
        }
        return if (reasons.isEmpty()) {
            Assessment(Health.PROTECTED, emptyList())
        } else {
            Assessment(Health.DEGRADED, reasons)
        }
    }
}
