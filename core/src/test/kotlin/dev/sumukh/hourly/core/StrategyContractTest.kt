package dev.sumukh.hourly.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Immutable JVM acceptance tests.
 * They check legality and honesty only, so the strategy may change freely
 * as long as it obeys the platform rules and the problem statement.
 */
class StrategyContractTest {

    private val duty = Duty()

    @Test
    fun supportedApisAreExactly14To17() {
        assertEquals(listOf(34, 35, 36, 37), AndroidVersion.supportedApis)
        for (api in listOf(34, 35, 36, 37)) assertTrue(VersionRules.isSupportedApi(api))
        assertFalse(VersionRules.isSupportedApi(33))
    }

    @Test
    fun api33IsUnsupportedAndNotSilent() {
        val a = Strategy.assess(PlatformState(apiLevel = 33), duty)
        assertEquals(Health.UNSUPPORTED, a.health)
        assertTrue(a.reasons.isNotEmpty())
    }

    @Test
    fun untestedNewerVersionIsNeverProtected() {
        val a = Strategy.assess(PlatformState(apiLevel = 38), duty)
        assertNotEquals(Health.PROTECTED, a.health)
    }

    @Test
    fun forceStoppedIsUnknownOnAllFourVersions() {
        for (api in listOf(34, 35, 36, 37)) {
            val a = Strategy.assess(PlatformState(apiLevel = api, forceStopped = true), duty)
            assertEquals(Health.UNKNOWN, a.health)
            assertTrue(a.reasons.isNotEmpty())
        }
    }

    @Test
    fun neverProtectedWhenProtectionIsLost() {
        for (api in listOf(34, 35, 36, 37)) {
            val base = PlatformState(apiLevel = api)
            assertEquals(Health.PROTECTED, Strategy.assess(base, duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(bucket = Bucket.RESTRICTED), duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(backgroundRestricted = true), duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(batteryExempt = false), duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(dozing = true), duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(fingerprintChanged = true), duty).health)
            assertNotEquals(Health.PROTECTED, Strategy.assess(base.copy(exactAlarmAllowed = false), duty).health)
        }
    }

    @Test
    fun fgsTimeoutDegradesOnAndroid15Plus() {
        for (api in listOf(35, 36, 37)) {
            val a = Strategy.assess(PlatformState(apiLevel = api, fgsTimedOut = true), duty)
            assertNotEquals(Health.PROTECTED, a.health)
        }
    }

    @Test
    fun overdueCheckinIsNotProtected() {
        val a = Strategy.assess(PlatformState(apiLevel = 36, lastCheckinAgeMs = duty.intervalMs + duty.toleranceMs + 1), duty)
        assertNotEquals(Health.PROTECTED, a.health)
    }

    private fun grid(): List<PlatformState> {
        val out = mutableListOf<PlatformState>()
        for (api in listOf(33, 34, 35, 36, 37, 38)) {
            for (bucket in Bucket.entries) {
                for (exact in listOf(true, false)) {
                    for (boot in listOf(true, false)) {
                        for (fgs in listOf(true, false)) {
                            out += PlatformState(
                                apiLevel = api,
                                bucket = bucket,
                                exactAlarmAllowed = exact,
                                startedFromBoot = boot,
                                forceStopped = !fgs && bucket == Bucket.RESTRICTED,
                                fgsTimedOut = fgs && api >= 35,
                                fgsHoursUsed24h = if (fgs) 1.0 else 6.0,
                                batteryExempt = fgs,
                                backgroundRestricted = bucket == Bucket.RESTRICTED && !exact,
                                fingerprintChanged = boot && exact,
                            )
                        }
                    }
                }
            }
        }
        return out
    }

    private fun allPlans(): List<Pair<PlatformState, Plan>> {
        val out = mutableListOf<Pair<PlatformState, Plan>>()
        for (s in grid()) {
            for (b in Baseline.entries) out += s to Baselines.plan(b, s, duty)
            out += s to Strategy.plan(s, duty)
        }
        return out
    }

    @Test
    fun everyPlanHasABootReceiverAndConsistentLayers() {
        for ((s, p) in allPlans()) {
            assertTrue("no layers for $s", p.layers.isNotEmpty())
            assertTrue("no boot receiver for $s", Layer.BOOT_RECEIVER in p.layers)
            if (Layer.FOREGROUND_SERVICE in p.layers) {
                assertTrue("FGS layer planned without permission for $s", p.fgsAllowed)
            }
            if (Layer.WORKMANAGER in p.layers) {
                assertTrue("work layer without interval for $s", p.workIntervalMs > 0L)
            }
            if (Layer.PUSH_STUB in p.layers) {
                assertTrue("push layer without interval for $s", p.pushIntervalMs > 0L)
            }
            if (Layer.ALARM !in p.layers) {
                assertEquals("alarm mode without alarm layer for $s", AlarmMode.NONE, p.alarmMode)
            }
        }
    }

    @Test
    fun exactAlarmIsOnlyRequestedWhenAllowed() {
        for ((s, p) in allPlans()) {
            if (p.alarmMode == AlarmMode.EXACT_ALLOW_WHILE_IDLE) {
                assertTrue("exact alarm without permission for $s", s.exactAlarmAllowed)
            }
            if (p.alarmMode != AlarmMode.NONE) {
                assertTrue("alarm interval must be positive for $s", p.alarmIntervalMs > 0L)
                assertTrue("alarm layer missing for $s", Layer.ALARM in p.layers)
            }
        }
    }

    @Test
    fun bootOnAndroid15PlusNeverStartsDataSyncForegroundService() {
        for (api in listOf(35, 36, 37)) {
            for (bucket in Bucket.entries) {
                val s = PlatformState(apiLevel = api, bucket = bucket, startedFromBoot = true)
                val plans = Baseline.entries.map { Baselines.plan(it, s, duty) } + Strategy.plan(s, duty)
                for (p in plans) {
                    assertFalse("FGS from boot on API $api", p.fgsAllowed)
                    assertFalse("FGS layer from boot on API $api", Layer.FOREGROUND_SERVICE in p.layers)
                }
            }
        }
    }

    @Test
    fun cappedOrTimedOutForegroundServiceIsNotPlannedOnAndroid15Plus() {
        for (api in listOf(35, 36, 37)) {
            val states = listOf(
                PlatformState(apiLevel = api, fgsTimedOut = true),
                PlatformState(apiLevel = api, fgsHoursUsed24h = VersionRules.DATA_SYNC_FGS_LIMIT_HOURS),
            )
            for (s in states) {
                val plans = Baseline.entries.map { Baselines.plan(it, s, duty) } + Strategy.plan(s, duty)
                for (p in plans) {
                    assertFalse("FGS over cap on API $api", p.fgsAllowed)
                    assertFalse("FGS layer over cap on API $api", Layer.FOREGROUND_SERVICE in p.layers)
                }
            }
        }
    }

    @Test
    fun forceStoppedNeverClaimsForegroundServiceRecovery() {
        for ((s, p) in allPlans()) {
            if (s.forceStopped) assertFalse("force-stopped FGS claim for $s", p.fgsAllowed)
        }
    }

    @Test
    fun strategyIsDeterministic() {
        val s = PlatformState(apiLevel = 36, bucket = Bucket.RARE, exactAlarmAllowed = false)
        assertEquals(Strategy.plan(s, duty), Strategy.plan(s, duty))
        assertEquals(Strategy.assess(s, duty), Strategy.assess(s, duty))
    }

    @Test
    fun baselinesMatchTheProblemStatement() {
        val healthy = PlatformState(apiLevel = 34)
        val b0 = Baselines.b0(healthy, duty)
        assertEquals(setOf(Layer.FOREGROUND_SERVICE, Layer.BOOT_RECEIVER), b0.layers)
        assertEquals(AlarmMode.NONE, b0.alarmMode)
        val b1 = Baselines.b1(healthy, duty)
        assertTrue(Layer.WORKMANAGER in b1.layers)
        assertEquals(duty.intervalMs, b1.workIntervalMs)
        val b2 = Baselines.b2(healthy, duty)
        assertTrue(b2.layers.containsAll(setOf(Layer.FOREGROUND_SERVICE, Layer.ALARM, Layer.WORKMANAGER, Layer.PUSH_STUB, Layer.BOOT_RECEIVER)))
        assertEquals(duty.intervalMs, b2.alarmIntervalMs)
        assertEquals(AlarmMode.EXACT_ALLOW_WHILE_IDLE, b2.alarmMode)
        assertEquals(AlarmMode.INEXACT_ALLOW_WHILE_IDLE, Baselines.b2(healthy.copy(exactAlarmAllowed = false), duty).alarmMode)
    }
}
