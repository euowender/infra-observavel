"""HTTP API and dashboard server (standard library only)."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import platform
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__
from .logs import get_logger, log_event
from .notifications import MAX_BODY_BYTES, InvalidWebhookPayload, parse_alertmanager_payload
from .prometheus import render_prometheus

_STATIC_FILES = {"index.html", "app.js", "styles.css"}


def system_info(state) -> dict:
    snapshot = state.snapshot()
    return {
        "hostname": platform.node(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_count": snapshot.cpu_count if snapshot else (os.cpu_count() or 0),
        "exporter_version": __version__,
        "started_at": state.started_at,
        "sample_interval_seconds": state.config.sample_interval_seconds,
        "disk_paths": list(state.config.disk_paths),
    }


def make_handler(state, web_dir: str):
    logger = get_logger()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "infra-observavel/" + __version__

        def log_message(self, fmt, *args):  # silence default access log
            pass

        def _send(self, status, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            log_event(logger, logging.INFO, "request", method=self.command, path=self.path, status=status)

        def _json(self, status, payload):
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

        def _static(self, name: str):
            if name not in _STATIC_FILES:
                self._json(404, {"error": "not found"})
                return
            path = os.path.join(web_dir, name)
            try:
                with open(path, "rb") as handle:
                    body = handle.read()
            except OSError:
                self._json(404, {"error": "static file unavailable"})
                return
            content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            self._send(200, body, content_type + "; charset=utf-8")

        def do_GET(self):
            parsed = urlparse(self.path)
            route = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            now = time.time()

            if route == "/":
                self._static("index.html")
            elif route in ("/app.js", "/styles.css"):
                self._static(route.lstrip("/"))
            elif route == "/health":
                report = state.health(now)
                self._json(report.http_status, report.to_dict())
            elif route == "/health/ready":
                ready = state.ready(now)
                self._json(200 if ready else 503, {"ready": ready, "last_sample_at": state.last_sample_at()})
            elif route == "/health/live":
                self._json(200, {"live": True})
            elif route == "/metrics":
                body = render_prometheus(state.snapshot(), state.alerts(), state.health(now), state.started_at, now)
                self._send(200, body.encode("utf-8"), "text/plain; version=0.0.4; charset=utf-8")
            elif route == "/api/v1/metrics":
                snapshot = state.snapshot()
                if snapshot is None:
                    self._json(503, {"error": "no sample collected yet"})
                    return
                self._json(
                    200,
                    {
                        "snapshot": snapshot.to_dict(),
                        "alerts": [a.to_dict() for a in state.alerts()],
                        "health": state.health(now).to_dict(),
                    },
                )
            elif route == "/api/v1/alerts":
                self._json(200, {"alerts": [a.to_dict() for a in state.alerts()]})
            elif route == "/api/v1/alerts/notifications":
                notifications = state.notifications.list()
                self._json(
                    200,
                    {
                        "notifications": notifications,
                        "count": len(notifications),
                        "capacity": state.notifications.capacity,
                    },
                )
            elif route == "/api/v1/system":
                self._json(200, system_info(state))
            elif route == "/api/v1/history":
                metric = (query.get("metric") or ["cpu_percent"])[0]
                if metric not in state.history.metric_names():
                    self._json(400, {"error": "unknown metric", "metric": metric, "available": state.history.metric_names()})
                    return
                try:
                    window = float((query.get("window") or ["300"])[0])
                except ValueError:
                    self._json(400, {"error": "window must be a number of seconds"})
                    return
                window = max(1.0, min(window, 86400.0))
                self._json(
                    200,
                    {
                        "metric": metric,
                        "window_seconds": window,
                        "points": state.history.points(metric, window, now),
                        "stats": state.history.stats(metric, window, now),
                    },
                )
            elif route == "/api/v1/metrics/names":
                self._json(200, {"metrics": state.history.metric_names()})
            else:
                self._json(404, {"error": "not found", "path": route})

        def do_HEAD(self):
            self.do_GET()

        def do_POST(self):
            route = urlparse(self.path).path.rstrip("/") or "/"
            if route != "/api/v1/alerts/webhook":
                self._json(405, {"error": "method not allowed"})
                return
            self._alertmanager_webhook()

        def _alertmanager_webhook(self):
            raw_length = self.headers.get("Content-Length")
            try:
                length = int(raw_length) if raw_length is not None else -1
            except ValueError:
                length = -1
            if length < 0:
                self._json(400, {"error": "missing or invalid Content-Length"})
                return
            if length > MAX_BODY_BYTES:
                # Refuse before reading: the connection cannot be reused
                # safely with an unread oversized body still in flight.
                self.close_connection = True
                self._json(413, {"error": "payload too large", "max_bytes": MAX_BODY_BYTES})
                return
            body = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._json(400, {"error": "body must be valid JSON"})
                return
            try:
                notifications = parse_alertmanager_payload(payload)
            except InvalidWebhookPayload as error:
                self._json(400, {"error": str(error)})
                return
            stored = state.notifications.add_many(notifications)
            log_event(
                logger,
                logging.WARNING if any(n["status"] == "firing" for n in notifications) else logging.INFO,
                "alertmanager webhook received",
                received=len(notifications),
                stored=stored,
                alertnames=sorted({n["labels"].get("alertname", "") for n in notifications}),
                severities=sorted({n["labels"].get("severity", "") for n in notifications}),
                statuses=sorted({n["status"] for n in notifications}),
            )
            self._json(200, {"received": len(notifications), "stored": stored})

        def _method_not_allowed(self):
            self._json(405, {"error": "method not allowed"})
        do_PUT = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_PATCH = _method_not_allowed

    return Handler


def create_server(state, web_dir: str, host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(state, web_dir))
