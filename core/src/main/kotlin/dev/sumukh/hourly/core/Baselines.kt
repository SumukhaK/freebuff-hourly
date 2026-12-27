package dev.sumukh.hourly.core

/**
 * Fixed baseline strategies from section 8 of the problem statement.
 *
 * B0: foreground service with START_STICKY + boot receiver.
 * B1: B0 + a WorkManager check.
 * B2: the published 11-layer approach, without the parts that break section 5
 *     (foreground service, alarm chain, WorkManager check, boot receiver, push stub).
 *
 * Fast-loop note: the evaluator compresses one hour of duty into one minute.
 * WorkManager's 15-minute periodic minimum does not compress, so the benchmark
 * uses a chained one-time job at the duty interval for the WorkManager layer.
 */
object Baselines {

    const val FGS_CAP_SAFETY_HOURS: Double = 5.5

    /** Can the app legally keep a dataSync foreground service in this state? */
    fun fgsAllowed(state: PlatformState): Boolean {
        if (state.forceStopped) return false
        if (state.startedFromBoot && VersionRules.bootReceiverCannotStartDataSyncFgs(state.apiLevel)) return false
        if (VersionRules.dataSyncFgsCapped(state.apiLevel)) {
            if (state.fgsTimedOut) return false
            if (state.fgsHoursUsed24h >= FGS_CAP_SAFETY_HOURS) return false
        }
        return true
    }

    /** Exact alarms only when the platform says they are allowed; otherwise while-idle inexact. */
    fun alarmMode(state: PlatformState): AlarmMode =
        if (state.exactAlarmAllowed) AlarmMode.EXACT_ALLOW_WHILE_IDLE else AlarmMode.INEXACT_ALLOW_WHILE_IDLE

    private fun fgsLayers(state: PlatformState): Set<Layer> =
        if (fgsAllowed(state)) setOf(Layer.FOREGROUND_SERVICE, Layer.BOOT_RECEIVER) else setOf(Layer.BOOT_RECEIVER)

    fun b0(state: PlatformState, duty: Duty): Plan = Plan(
        layers = fgsLayers(state),
        alarmMode = AlarmMode.NONE,
        alarmIntervalMs = 0L,
        workIntervalMs = 0L,
        fgsAllowed = fgsAllowed(state),
        pushIntervalMs = 0L,
        reason = "B0: FGS(START_STICKY)+boot",
    )

    fun b1(state: PlatformState, duty: Duty): Plan = b0(state, duty).copy(
        layers = fgsLayers(state) + Layer.WORKMANAGER,
        workIntervalMs = duty.intervalMs,
        reason = "B1: B0+WorkManager check",
    )

    fun b2(state: PlatformState, duty: Duty): Plan = b1(state, duty).copy(
        layers = fgsLayers(state) + setOf(Layer.ALARM, Layer.WORKMANAGER, Layer.PUSH_STUB),
        alarmMode = alarmMode(state),
        alarmIntervalMs = duty.intervalMs,
        pushIntervalMs = duty.intervalMs * 6,
        reason = "B2: FGS+alarm chain+WorkManager+push stub+boot",
    )

    fun plan(baseline: Baseline, state: PlatformState, duty: Duty): Plan = when (baseline) {
        Baseline.B0 -> b0(state, duty)
        Baseline.B1 -> b1(state, duty)
        Baseline.B2 -> b2(state, duty)
    }
}
