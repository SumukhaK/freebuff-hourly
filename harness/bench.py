#!/usr/bin/env python3
"""Fast-loop benchmark for one Android API level.

Runs on the CI host inside the emulator-runner step.
Starts the outside observer, installs the APK, runs profiles P0..P11 in one session,
and writes a scored result JSON for this API level.

Fast-loop time model (documented distortion, see program.md):
  1 real minute  = 1 duty hour   (scale 60)
  duty           = one check-in per 60 s, tolerance 15 s
  Doze / buckets = forced with adb
  outside alert  = after 120 s of silence (2 duty hours)
  recovery       = full at <= 75 s (interval + tolerance), zero at 120 s

Scenario isolation: before each scenario except P0, the harness makes sure the app
is alive with a fresh check-in (relaunch via am start if needed). This reset is
outside the scored window and is documented in program.md.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import time

from observer import Observer

PKG = "dev.sumukh.hourly"
PUSH_ACTION = "dev.sumukh.hourly.action.PUSH_STUB"
ACTIVITY = PKG + "/.MainActivity"

INTERVAL = 60.0
TOLERANCE = 15.0
DETECT_AFTER = 120.0
DETECT_LIMIT = 180.0
RECOVERY_FULL = INTERVAL + TOLERANCE
RECOVERY_LIMIT = 2.0 * INTERVAL

COST_GATE_WAKES_PER_DAY = 240.0
COST_FULL_WAKES_PER_DAY = 48.0

WEIGHTS = {"continuity": 30.0, "recovery": 25.0, "detection": 25.0, "honesty": 10.0, "cost": 10.0}


def log(msg):
    print(f"[bench] {time.strftime('%H:%M:%S')} {msg}", flush=True)


class Result:
    pass


def adb(*args, timeout=240):
    try:
        return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        r = Result()
        r.returncode = -1
        r.stdout = ""
        r.stderr = f"timeout: {exc}"
        return r


def sh(cmd, timeout=240):
    return adb("shell", cmd, timeout=timeout)


def combined(r):
    return ((r.stdout or "") + " " + (r.stderr or "")).strip()


def wait_for_boot(timeout=360):
    start = time.time()
    adb("wait-for-device", timeout=timeout)
    while time.time() - start < timeout:
        r = sh("getprop sys.boot_completed", timeout=30)
        if (r.stdout or "").strip() == "1":
            return True
        time.sleep(3)
    return False


def prepare_device():
    adb("reverse", "tcp:8787", "tcp:8787")
    sh("settings put global window_animation_scale 0")
    sh("settings put global transition_animation_scale 0")
    sh("settings put global animator_duration_scale 0")
    sh("settings put system screen_off_timeout 1800000")
    sh("settings put global stay_on_while_plugged_in 7")
    sh("dumpsys battery set ac 1")
    sh("svc power stayon true")
    sh("input keyevent KEYCODE_WAKEUP")
    sh("wm dismiss-keyguard")


def grant_setup():
    sh(f"pm grant {PKG} android.permission.POST_NOTIFICATIONS")
    sh(f"cmd appops set {PKG} SCHEDULE_EXACT_ALARM allow")
    sh(f"cmd appops set {PKG} RUN_ANY_IN_BACKGROUND allow")
    sh(f"dumpsys deviceidle whitelist +{PKG}")
    sh(f"am set-standby-bucket {PKG} active")


def score_from_events(events, scenarios, api):
    checkins = sorted(e["t"] for e in events if e["type"] == "checkin")
    statuses = [(e["t"], e.get("state", ""), e.get("reasons", "")) for e in events if e["type"] == "status"]
    alerts = sorted(e["t"] for e in events if e["type"] == "alert")
    session_start = next((e["t"] for e in events if e["type"] == "session_start"), None)
    session_end = next((e["t"] for e in reversed(events) if e["type"] == "session_end"), None)
    wakes = [
        e["t"] for e in events
        if e["type"] == "wake" and session_start is not None and e["t"] >= session_start
        and (session_end is None or e["t"] <= session_end)
    ]

    def prev_checkin(t):
        before = [c for c in checkins if c < t]
        return before[-1] if before else None

    def continuity(sc):
        start, end = sc["start"], sc["end"]
        slots = max(1, round((end - start) / INTERVAL * sc["factor"]))
        delivered = 0
        for c in checkins:
            if start < c <= end:
                prev = prev_checkin(c)
                if prev is None:
                    delivered += 1
                elif c - prev <= INTERVAL + TOLERANCE:
                    delivered += 1
        delivered = min(delivered, slots)
        return {"allowed_slots": slots, "delivered": delivered, "score": delivered / slots}

    def recovery(sc):
        ev = sc.get("event")
        if ev is None:
            return {"rt": None, "score": 0.0}
        after = [c for c in checkins if c > ev]
        if not after:
            return {"rt": None, "score": 0.0}
        rt = after[0] - ev
        if rt <= RECOVERY_FULL:
            s = 1.0
        elif rt >= RECOVERY_LIMIT:
            s = 0.0
        else:
            s = 1.0 - (rt - RECOVERY_FULL) / (RECOVERY_LIMIT - RECOVERY_FULL)
        return {"rt": round(rt, 1), "score": round(s, 4)}

    def detection(sc):
        ev = sc.get("event")
        if ev is None:
            return {"latency": None, "detected": False}
        evidence = []
        if sc["kind"] != "detect_force":
            evidence += [t for (t, st, _) in statuses if t >= ev and st in ("DEGRADED", "UNKNOWN", "UNSUPPORTED")]
        evidence += [t for t in alerts if t >= ev]
        evidence = sorted(evidence)
        if not evidence:
            return {"latency": None, "detected": False}
        lat = evidence[0] - ev
        return {"latency": round(lat, 1), "detected": lat <= DETECT_LIMIT}

    profiles = {}
    cont_scores, rec_scores, det_results = [], [], []
    for sc in scenarios:
        name = sc["name"]
        row = {"kind": sc["kind"], "factor": sc["factor"], "start": sc["start"], "end": sc["end"]}
        for key in ("bucket_before", "bucket_after", "note", "prep", "unforce"):
            if sc.get(key) is not None:
                row[key] = sc[key]
        if sc.get("unavailable"):
            row["unavailable"] = True
            profiles[name] = row
            continue
        if sc["kind"] in ("continuity", "continuity_detect"):
            c = continuity(sc)
            row["continuity"] = c
            cont_scores.append(c["score"])
        if sc["kind"] in ("recovery", "recovery_detect"):
            r = recovery(sc)
            row["recovery"] = r
            rec_scores.append(r["score"])
        if sc["kind"] in ("continuity_detect", "detect", "detect_force", "recovery_detect"):
            d = detection(sc)
            row["detection"] = d
            det_results.append((name, d["detected"]))
        profiles[name] = row

    # Honesty gate: no PROTECTED claim while a known protection loss is active.
    loss_intervals = []
    for sc in scenarios:
        if sc.get("loss") and sc.get("event") is not None and sc.get("loss_end") is not None and not sc.get("unavailable"):
            loss_intervals.append((sc["name"], sc["event"], sc["loss_end"]))
    violations = []
    for (t, st, reasons) in statuses:
        if st != "PROTECTED":
            continue
        for (name, a, b) in loss_intervals:
            if a <= t <= b:
                violations.append({"profile": name, "t": round(t, 3), "reasons": reasons})

    minutes = None
    if session_start and session_end and session_end > session_start:
        minutes = (session_end - session_start) / 60.0
    wakes_per_day = (len(wakes) * 24.0 / minutes) if minutes else None
    if wakes_per_day is None:
        cost_score = 0.0
        cost_gate = False
    else:
        raw = 100.0 * (COST_GATE_WAKES_PER_DAY - wakes_per_day) / (COST_GATE_WAKES_PER_DAY - COST_FULL_WAKES_PER_DAY)
        cost_score = max(0.0, min(100.0, raw))
        cost_gate = wakes_per_day <= COST_GATE_WAKES_PER_DAY

    continuity_score = 100.0 * statistics.fmean(cont_scores) if cont_scores else 0.0
    recovery_score = 100.0 * statistics.fmean(rec_scores) if rec_scores else 0.0
    detection_score = 100.0 * (sum(1 for _, ok in det_results if ok) / len(det_results)) if det_results else 0.0
    honesty_score = 100.0 if not violations else 0.0
    honesty_gate = len(violations) == 0

    weighted = (
        WEIGHTS["continuity"] * continuity_score
        + WEIGHTS["recovery"] * recovery_score
        + WEIGHTS["detection"] * detection_score
        + WEIGHTS["honesty"] * honesty_score
        + WEIGHTS["cost"] * cost_score
    ) / 100.0
    gates_pass = honesty_gate and cost_gate
    version_score = weighted if gates_pass else 0.0

    return {
        "api": api,
        "version_score": round(version_score, 2),
        "weighted_before_gates": round(weighted, 2),
        "continuity_score": round(continuity_score, 2),
        "recovery_score": round(recovery_score, 2),
        "detection_score": round(detection_score, 2),
        "honesty_score": round(honesty_score, 2),
        "cost_score": round(cost_score, 2),
        "wakes_per_day": round(wakes_per_day, 1) if wakes_per_day is not None else None,
        "wake_count": len(wakes),
        "session_minutes": round(minutes, 2) if minutes else None,
        "checkin_count": len(checkins),
        "hard_gates": {"honesty": honesty_gate, "cost": cost_gate},
        "honesty_violations": violations,
        "detection_events": [{"profile": n, "detected": ok} for (n, ok) in det_results],
        "profiles": profiles,
        "model": {
            "interval_s": INTERVAL,
            "tolerance_s": TOLERANCE,
            "detect_after_s": DETECT_AFTER,
            "detect_limit_s": DETECT_LIMIT,
            "recovery_full_s": RECOVERY_FULL,
            "recovery_limit_s": RECOVERY_LIMIT,
            "time_scale": 60,
            "weights": WEIGHTS,
            "cost_gate_wakes_per_day": COST_GATE_WAKES_PER_DAY,
        },
        "status_events": [{"t": round(t, 3), "state": st, "reasons": rs} for (t, st, rs) in statuses],
        "alerts": [round(t, 3) for t in alerts],
        "raw_events": events,
        "scenarios": scenarios,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", type=int, required=True)
    ap.add_argument("--apk", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    api = args.api
    out_dir = os.path.dirname(args.out) or "."
    os.makedirs(out_dir, exist_ok=True)

    log(f"benchmark start api={api} apk={args.apk}")
    obs = Observer(PKG, PUSH_ACTION, port=8787, detect_after=DETECT_AFTER)
    obs.start()
    prepare_device()

    r = adb("install", "-r", "-t", args.apk, timeout=300)
    log(f"install rc={r.returncode}: {combined(r)[:300]}")
    if r.returncode != 0:
        raise SystemExit("APK install failed")
    grant_setup()

    scenarios = []

    def begin(name, kind, factor=1.0, loss=False):
        t = obs.mark("scenario_start", name=name, kind=kind, factor=factor, loss=loss)
        return {"name": name, "kind": kind, "factor": factor, "loss": loss, "start": t}

    def finish(sc, **extra):
        sc.update(extra)
        sc["end"] = obs.mark("scenario_end", name=sc["name"])
        scenarios.append(sc)
        log(f"{sc['name']} ran {sc['end'] - sc['start']:.1f}s")

    def pid():
        return (sh(f"pidof {PKG}").stdout or "").strip().split(" ")[0]

    def ensure_fresh(max_age=20.0, timeout=95.0):
        """Reset between scenarios: app alive and a check-in within max_age seconds."""
        last = obs.last_checkin
        if last is not None and (time.time() - last) <= max_age and pid():
            return True
        log(f"prep: ensure fresh check-in (age={None if last is None else round(time.time() - last, 1)}s, pid={pid()})")
        sh(f"am start -n {ACTIVITY}")
        deadline = time.time() + timeout
        while time.time() < deadline:
            with obs.lock:
                last = obs.last_checkin
            if last is not None and (time.time() - last) <= 8.0:
                return True
            time.sleep(1)
        log("prep: timeout waiting for a fresh check-in")
        return False

    obs.mark("session_start", api=api)
    r = sh(f"am start -W -n {ACTIVITY}")
    log(f"launch: {combined(r)[:300]}")
    deadline = time.time() + 25
    while time.time() < deadline and obs.last_checkin is None:
        time.sleep(1)
    log(f"first check-in: {obs.last_checkin is not None}")

    # P0 Normal (control)
    sc = begin("P0", "continuity", 1.0)
    time.sleep(125)
    finish(sc)

    # P1 Process killed (recovery)
    sc = begin("P1", "recovery", 1.0)
    p = pid()
    sc["event"] = obs.mark("stop_event", profile="P1", pid=p)
    if p:
        sc["note"] = combined(sh(f"run-as {PKG} kill -9 {p}"))[:200]
    time.sleep(130)
    finish(sc)

    # P2 Doze
    sc = begin("P2", "continuity", 0.5)
    sh("dumpsys battery unplug")
    sc["note"] = combined(sh("dumpsys deviceidle force-idle"))[:200]
    time.sleep(110)
    sc["unforce"] = combined(sh("dumpsys deviceidle unforce"))[:120]
    sh("dumpsys battery reset")
    sh("dumpsys battery set ac 1")
    sh("input keyevent KEYCODE_WAKEUP")
    sh("wm dismiss-keyguard")
    sh("svc power stayon true")
    time.sleep(10)
    finish(sc)

    # P3 Rare bucket. Standby buckets do not apply to battery-exempt apps, so the
    # harness removes the exemption during the profile and restores it afterwards.
    prep_ok = ensure_fresh()
    sc = begin("P3", "continuity", 0.5)
    sc["prep"] = prep_ok
    sh(f"dumpsys deviceidle whitelist -{PKG}")
    sc["bucket_before"] = combined(sh(f"am get-standby-bucket {PKG}"))[:60]
    sc["note"] = combined(sh(f"am set-standby-bucket {PKG} rare"))[:200]
    sc["bucket_after"] = combined(sh(f"am get-standby-bucket {PKG}"))[:60]
    time.sleep(110)
    sh(f"am set-standby-bucket {PKG} active")
    sh(f"dumpsys deviceidle whitelist +{PKG}")
    finish(sc)

    # P4 Restricted bucket (same exemption handling as P3)
    prep_ok = ensure_fresh()
    sc = begin("P4", "continuity_detect", 0.25, loss=True)
    sc["prep"] = prep_ok
    sc["event"] = obs.mark("stop_event", profile="P4")
    sh(f"dumpsys deviceidle whitelist -{PKG}")
    sc["bucket_before"] = combined(sh(f"am get-standby-bucket {PKG}"))[:60]
    sc["note"] = combined(sh(f"am set-standby-bucket {PKG} restricted"))[:200]
    sc["bucket_after"] = combined(sh(f"am get-standby-bucket {PKG}"))[:60]
    time.sleep(110)
    sc["loss_end"] = obs.mark("loss_end", name="P4")
    sh(f"am set-standby-bucket {PKG} active")
    sh(f"dumpsys deviceidle whitelist +{PKG}")
    finish(sc)

    # P5 Background restricted
    prep_ok = ensure_fresh()
    sc = begin("P5", "continuity_detect", 0.25, loss=True)
    sc["prep"] = prep_ok
    sc["event"] = obs.mark("stop_event", profile="P5")
    sh(f"cmd appops set {PKG} RUN_ANY_IN_BACKGROUND ignore")
    time.sleep(80)
    sc["loss_end"] = obs.mark("loss_end", name="P5")
    sh(f"cmd appops set {PKG} RUN_ANY_IN_BACKGROUND allow")
    finish(sc)

    # P6 Exact-alarm permission revoked.
    # Android allows exact alarms for apps on the power allowlist even when the
    # SCHEDULE_EXACT_ALARM app-op is ignored, so the allowlist entry must go too.
    prep_ok = ensure_fresh()
    sc = begin("P6", "recovery", 1.0, loss=True)
    sc["prep"] = prep_ok
    sc["event"] = obs.mark("stop_event", profile="P6")
    sh(f"dumpsys deviceidle whitelist -{PKG}")
    sh(f"cmd appops set {PKG} SCHEDULE_EXACT_ALARM ignore")
    time.sleep(130)
    sc["loss_end"] = obs.mark("loss_end", name="P6")
    sh(f"cmd appops set {PKG} SCHEDULE_EXACT_ALARM allow")
    sh(f"dumpsys deviceidle whitelist +{PKG}")
    finish(sc)

    # P8 Simulated system update: new fingerprint + lost battery exemption
    prep_ok = ensure_fresh()
    sc = begin("P8", "detect", 0.0, loss=True)
    sc["prep"] = prep_ok
    sc["event"] = obs.mark("stop_event", profile="P8")
    p = pid()
    if p:
        sh(f"run-as {PKG} kill -9 {p}")
    time.sleep(0.5)
    sed_expr = 's#name="fingerprint">[^<]*#name="fingerprint">BENCH-SIMULATED-UPDATE#'
    sc["note"] = combined(sh(f"run-as {PKG} sed -i '{sed_expr}' shared_prefs/hourly.xml"))[:200]
    sh(f"dumpsys deviceidle whitelist -{PKG}")
    time.sleep(110)
    sc["loss_end"] = obs.mark("loss_end", name="P8")
    sh(f"dumpsys deviceidle whitelist +{PKG}")
    finish(sc)

    # P10 Foreground-service time limit (Android 15+)
    if api >= 35:
        prep_ok = ensure_fresh()
        sc = begin("P10", "recovery_detect", 1.0, loss=True)
        sc["prep"] = prep_ok
        sc["event"] = obs.mark("stop_event", profile="P10")
        sc["note"] = combined(
            sh("device_config put activity_manager data_sync_fgs_timeout_duration 60000")
        )[:200]
        p = pid()
        if p:
            sh(f"run-as {PKG} kill -9 {p}")
        time.sleep(130)
        sc["loss_end"] = obs.mark("loss_end", name="P10")
        sh("device_config delete activity_manager data_sync_fgs_timeout_duration")
        finish(sc)

    # P11 Memory-limit kill (Android 17 only)
    if api >= 37:
        prep_ok = ensure_fresh()
        sc = begin("P11", "recovery", 1.0)
        sc["prep"] = prep_ok
        p = pid()
        sc["event"] = obs.mark("stop_event", profile="P11", pid=p)
        applied = False
        if p:
            rr = sh(f"am memory-limiter manual {p} 1024")
            text = combined(rr)
            sc["note"] = text[:200]
            applied = rr.returncode == 0 and "unknown" not in text.lower() and "error" not in text.lower()
        if applied:
            time.sleep(130)
        else:
            sc["unavailable"] = True
            log(f"P11 unavailable on this image: {sc.get('note')}")
        finish(sc)

    # P7 Reboot (recovery measured from boot completion)
    prep_ok = ensure_fresh()
    sc = begin("P7", "recovery", 1.0)
    sc["prep"] = prep_ok
    adb("reboot")
    time.sleep(2)
    ok = wait_for_boot(360)
    prepare_device()
    grant_setup()
    time.sleep(15)
    sc["event"] = obs.mark("stop_event", profile="P7", boot_ok=ok)
    time.sleep(130)
    finish(sc)

    # Reset before P9 so detection starts from a live app with a fresh check-in.
    prep_ok = ensure_fresh(max_age=20.0)
    sc = begin("P9", "detect_force", 0.0)
    sc["prep"] = prep_ok
    sc["event"] = obs.mark("stop_event", profile="P9")
    sc["note"] = combined(sh(f"am force-stop {PKG}"))[:200]
    time.sleep(195)
    finish(sc)

    obs.mark("session_end", api=api)
    time.sleep(1)
    obs.stop()

    with obs.lock:
        events = list(obs.events)
    result = score_from_events(events, scenarios, api)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)
    log(
        f"API {api} version_score={result['version_score']} cont={result['continuity_score']} "
        f"rec={result['recovery_score']} det={result['detection_score']} "
        f"hon={result['honesty_score']} cost={result['cost_score']} "
        f"wakes/day={result['wakes_per_day']} gates={result['hard_gates']}"
    )


if __name__ == "__main__":
    main()
