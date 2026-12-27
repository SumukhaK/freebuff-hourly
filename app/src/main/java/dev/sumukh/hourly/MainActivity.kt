package dev.sumukh.hourly

import android.app.Activity
import android.os.Build
import android.os.Bundle
import android.widget.TextView

/** Minimal launcher screen. The user opens the app once at setup. */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val view = TextView(this).apply {
            textSize = 18f
            setPadding(48, 48, 48, 48)
            text = if (Build.VERSION.SDK_INT < 34) {
                "Unsupported on this Android version (API $android.os.Build.VERSION.SDK_INT).\n" +
                    "Hourly check-in needs Android 14 (API 34) or newer."
            } else {
                "Hourly check-in is set up.\nIt will check in every hour and report any lost protection."
            }
        }
        setContentView(view)

        val store = StateStore.get(this)
        store.ensureInitialized()
        store.lastInteractionAt = System.currentTimeMillis()
        Thread { Engine.wake(applicationContext, "launch") }.start()
    }
}
