package dev.sumukh.hourly.core

/**
 * EDITABLE SOLUTION MODULE.
 *
 * The research loop changes this file (and helpers it adds in core/) only.
 * Tests in core/src/test and the harness are fixed and read-only.
 *
 * Initial state: the current strategy is the B2 baseline. Each experiment
 * should test one hypothesis (H1..H8 in the problem statement) with one change.
 */
object Strategy {

    /** Decide which wake sources to use, and how, for this platform state. */
    fun plan(state: PlatformState, duty: Duty): Plan {
        // Experiment 0: start from B2.
        return Baselines.b2(state, duty)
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
