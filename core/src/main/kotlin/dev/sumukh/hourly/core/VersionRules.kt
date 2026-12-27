package dev.sumukh.hourly.core

/**
 * Documented platform differences used by the strategy.
 * Rule 10 of the problem statement: every version check cites a documented difference.
 */
object VersionRules {

    /** Scope of the run. Android 13 (API 33) and older are unsupported and must be told so. */
    fun isSupportedApi(api: Int): Boolean = api in AndroidVersion.supportedApis

    /**
     * Android 14: exact-alarm permission is off by default for most new installs
     * (apps targeting Android 13+). https://developer.android.com/about/versions/14/behavior-changes-all
     */
    fun exactAlarmOffByDefault(api: Int): Boolean = api >= 34

    /**
     * Android 15: force stop cancels pending intents; only user action brings the app back
     * (all apps). https://developer.android.com/about/versions/15/behavior-changes-all
     */
    fun forceStopCancelsPendingIntents(api: Int): Boolean = api >= 35

    /**
     * Android 15: dataSync foreground services get 6 hours per 24 hours
     * (apps targeting Android 15+). https://developer.android.com/about/versions/15/behavior-changes-15
     */
    fun dataSyncFgsCapped(api: Int): Boolean = api >= 35

    /** The documented dataSync foreground-service cap: 6 hours per 24 hours. */
    const val DATA_SYNC_FGS_LIMIT_HOURS: Double = 6.0

    /**
     * Android 15: boot receivers cannot start several foreground-service types, including dataSync
     * (apps targeting Android 15+). https://developer.android.com/about/versions/15/behavior-changes-15
     */
    fun bootReceiverCannotStartDataSyncFgs(api: Int): Boolean = api >= 35

    /**
     * Android 16: jobs running alongside a foreground service now count against the job quota;
     * the Active bucket also gets a job quota. https://developer.android.com/about/versions/16/behavior-changes-all
     */
    fun jobsShareQuotaWithFgs(api: Int): Boolean = api >= 36

    /**
     * Android 17: apps can be killed for exceeding a memory limit.
     * https://developer.android.com/about/versions/17/behavior-changes-all
     */
    fun memoryLimitKillPossible(api: Int): Boolean = api >= 37

    /**
     * Android 17: background audio is restricted (all apps; stricter when targeting 17).
     * The strategy therefore does not use audio playback as a keep-alive.
     * https://developer.android.com/about/versions/17/behavior-changes-all
     */
    fun backgroundAudioRestricted(api: Int): Boolean = api >= 37
}
