package dev.sumukh.hourly

import dev.sumukh.hourly.core.Baseline
import dev.sumukh.hourly.core.Duty

/** Fixed build configuration. The evaluator sets the duty timing; the strategy does not. */
object AppConfig {
    val duty = Duty(
        intervalMs = BuildConfig.DUTY_INTERVAL_MS,
        toleranceMs = BuildConfig.DUTY_TOLERANCE_MS,
        detectionLimitMs = BuildConfig.DUTY_DETECTION_MS,
    )

    const val PACKAGE = "dev.sumukh.hourly"
    const val PUSH_ACTION = "dev.sumukh.hourly.action.PUSH_STUB"

    /** Local observer on the harness host, reached through adb reverse. Debug benchmark only. */
    const val OBSERVER_BASE = "http://127.0.0.1:8787"

    /** null means CURRENT: the strategy in core is used. Set by -Pbaseline=B0|B1|B2. */
    val baseline: Baseline? =
        BuildConfig.BENCH_BASELINE.takeIf { it != "CURRENT" }?.let {
            runCatching { Baseline.valueOf(it) }.getOrNull()
        }
}
