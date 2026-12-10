"""Background collector: sample, record history, evaluate alerts and health."""

from __future__ import annotations

import logging
import threading
import time

from . import alerts as alerts_module
from . import health as health_module
from .history import MetricHistory
from .logs import get_logger, log_event
from .notifications import NotificationStore
from .metrics import collect_snapshot


class AppState:
    def __init__(self, config):
        self.config = config
        self.started_at = time.time()
        self.history = MetricHistory(config.history_capacity)
        self.notifications = NotificationStore()
        self.alert_engine = alerts_module.AlertEngine(alerts_module.default_rules(config))
        self.logger = get_logger()
        self._lock = threading.Lock()
        self._snapshot = None
        self._alerts: list = []
        self._health = None
        self._last_sample_at = None
        self._previous_cpu = None
        self._stop = threading.Event()
        self._thread = None
        self._previous_alert_status: dict = {}
        self._previous_health_status = None

    def sample_once(self, now: float | None = None):
        timestamp = time.time() if now is None else now
        snapshot, cpu_times = collect_snapshot(
            previous_cpu=self._previous_cpu,
            disk_paths=self.config.disk_paths,
            proc_root=self.config.proc_root,
            now=timestamp,
        )
        self._previous_cpu = cpu_times
        self.history.record(snapshot)
        current_alerts = self.alert_engine.evaluate(snapshot.numeric_series(), timestamp)
        report = health_module.evaluate_health(snapshot, timestamp, timestamp, self.config)
        with self._lock:
            self._snapshot = snapshot
            self._alerts = current_alerts
            self._health = report
            self._last_sample_at = timestamp
        self._log_transitions(current_alerts, report)
        return snapshot

    def _log_transitions(self, current_alerts, report) -> None:
        for alert in current_alerts:
            previous = self._previous_alert_status.get(alert.rule)
            if previous is not None and previous != alert.status:
                level = logging.WARNING if alert.status in ("warning", "critical") else logging.INFO
                log_event(
                    self.logger,
                    level,
                    "alert status changed",
                    rule=alert.rule,
                    metric=alert.metric,
                    from_status=previous,
                    to_status=alert.status,
                    value=alert.value,
                )
            self._previous_alert_status[alert.rule] = alert.status
        if self._previous_health_status is not None and self._previous_health_status != report.status:
            log_event(
                self.logger,
                logging.WARNING if report.status != health_module.HEALTHY else logging.INFO,
                "health status changed",
                from_status=self._previous_health_status,
                to_status=report.status,
            )
        self._previous_health_status = report.status

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def alerts(self):
        with self._lock:
            return list(self._alerts)

    def health(self, now: float | None = None):
        timestamp = time.time() if now is None else now
        with self._lock:
            snapshot = self._snapshot
            last = self._last_sample_at
        return health_module.evaluate_health(snapshot, last, timestamp, self.config)

    def ready(self, now: float | None = None) -> bool:
        timestamp = time.time() if now is None else now
        with self._lock:
            snapshot = self._snapshot
            last = self._last_sample_at
        return health_module.is_ready(snapshot, last, timestamp, self.config)

    def last_sample_at(self):
        with self._lock:
            return self._last_sample_at

    def _loop(self) -> None:
        # Prime the CPU delta so the first stored sample already has a value.
        try:
            self.sample_once()
        except Exception:  # pragma: no cover - defensive
            self.logger.exception("initial sample failed")
        while not self._stop.wait(self.config.sample_interval_seconds):
            try:
                self.sample_once()
            except Exception:  # pragma: no cover - defensive
                self.logger.exception("sample failed")

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="collector", daemon=True)
        self._thread.start()
        log_event(
            self.logger,
            logging.INFO,
            "collector started",
            interval_seconds=self.config.sample_interval_seconds,
            disk_paths=list(self.config.disk_paths),
        )

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
