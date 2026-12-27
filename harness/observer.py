#!/usr/bin/env python3
"""Outside observer for the fast loop.

Runs on the GitHub Actions runner host, not inside the app.
Judges check-ins from the moment they arrive over HTTP, never from the app log.
Also acts as the outside watchdog: an alert is raised after `detect_after`
seconds of silence since the last check-in.
"""
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class Observer:
    def __init__(self, package, push_action, adb="adb", port=8787, detect_after=120.0):
        self.package = package
        self.push_action = push_action
        self.adb = adb
        self.port = port
        self.detect_after = detect_after

        self.events = []
        self.lock = threading.Lock()
        self.last_checkin = None
        self.alert_active = False
        self.push_ms = 0
        self._next_push = None
        self.stop_event = threading.Event()
        self.threads = []

        observer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                try:
                    self._handle()
                except Exception as exc:  # noqa: BLE001
                    observer._error(exc)
                    try:
                        self.send_response(500)
                        self.end_headers()
                    except Exception:
                        pass

            def _handle(self):
                parsed = urlparse(self.path)
                q = parse_qs(parsed.query)
                path = parsed.path
                now = time.time()
                if path == "/checkin":
                    with observer.lock:
                        observer._append_locked({
                            "t": now,
                            "type": "checkin",
                            "install": (q.get("install") or [""])[0],
                            "source": (q.get("source") or [""])[0],
                        })
                        observer.last_checkin = now
                        observer.alert_active = False
                elif path == "/status":
                    with observer.lock:
                        observer._append_locked({
                            "t": now,
                            "type": "status",
                            "state": (q.get("state") or [""])[0],
                            "reasons": (q.get("reasons") or [""])[0],
                        })
                elif path == "/wake":
                    with observer.lock:
                        observer._append_locked({
                            "t": now,
                            "type": "wake",
                            "source": (q.get("source") or [""])[0],
                        })
                elif path == "/push":
                    try:
                        ms = int((q.get("ms") or ["0"])[0])
                    except ValueError:
                        ms = 0
                    with observer.lock:
                        observer.push_ms = max(0, ms)
                        observer._next_push = (
                            None if observer.push_ms == 0 else now + observer.push_ms / 1000.0
                        )
                        observer._append_locked({
                            "t": now,
                            "type": "push_config",
                            "ms": observer.push_ms,
                        })
                elif path == "/health":
                    pass
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.daemon_threads = True

    def _append_locked(self, event):
        self.events.append(event)

    def _error(self, exc):
        with self.lock:
            self._append_locked({"t": time.time(), "type": "observer_error", "error": str(exc)})

    def mark(self, _event, **data):
        event = {"t": time.time(), "type": _event}
        event.update(data)
        with self.lock:
            self._append_locked(event)
        print(f"[observer] {event['t']:.3f} {_event} {data}", flush=True)
        return event["t"]

    def start(self):
        for target in (self._watchdog, self._push_loop):
            th = threading.Thread(target=target, daemon=True)
            th.start()
            self.threads.append(th)
        th = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        th.start()
        self.threads.append(th)
        print(f"[observer] listening on 127.0.0.1:{self.port}", flush=True)

    def stop(self):
        self.stop_event.set()
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass

    def _watchdog(self):
        while not self.stop_event.wait(1.0):
            with self.lock:
                last = self.last_checkin
                if last is not None and not self.alert_active and (time.time() - last) >= self.detect_after:
                    self.alert_active = True
                    self._append_locked({
                        "t": time.time(),
                        "type": "alert",
                        "silence_s": round(time.time() - last, 1),
                    })
                    print(f"[observer] alert raised after {time.time() - last:.1f}s of silence", flush=True)

    def _push_loop(self):
        while not self.stop_event.wait(0.2):
            with self.lock:
                ms = self.push_ms
                next_push = self._next_push
                now = time.time()
                if ms <= 0 or next_push is None or now < next_push:
                    continue
                self._next_push = now + ms / 1000.0
            try:
                subprocess.run(
                    [self.adb, "shell", "am", "broadcast", "-a", self.push_action, "-p", self.package],
                    capture_output=True, text=True, timeout=30,
                )
            except Exception as exc:  # noqa: BLE001
                self._error(exc)
            with self.lock:
                self._append_locked({"t": time.time(), "type": "push_sent"})
