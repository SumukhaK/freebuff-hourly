plugins {
    id("com.android.application")
}

fun longProp(name: String, default: Long): Long =
    (project.findProperty(name) as String?)?.toLong() ?: default

fun strProp(name: String, default: String): String =
    (project.findProperty(name) as String?) ?: default

android {
    namespace = "dev.sumukh.hourly"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "dev.sumukh.hourly"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"

        // Duty and benchmark scale are fixed by the evaluator (CI workflow), not by the strategy.
        buildConfigField("long", "DUTY_INTERVAL_MS", "${longProp("dutyIntervalMs", 3_600_000L)}L")
        buildConfigField("long", "DUTY_TOLERANCE_MS", "${longProp("dutyToleranceMs", 900_000L)}L")
        buildConfigField("long", "DUTY_DETECTION_MS", "${longProp("dutyDetectionMs", 10_800_000L)}L")
        buildConfigField("String", "BENCH_BASELINE", "\"${strProp("baseline", "CURRENT")}\"")
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
        }
    }

    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
}

dependencies {
    implementation(project(":core"))
    implementation("androidx.work:work-runtime-ktx:2.12.0")
}
