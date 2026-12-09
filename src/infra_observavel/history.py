"""In-memory time series history with windowed statistics."""

from __future__ import annotations

import math
import threading
from collections import deque


def percentile(values, pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[int(rank)]
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


class MetricHistory:
    """Ring buffer per metric. Capacity bounds memory regardless of uptime."""

    def __init__(self, capacity: int = 720):
        self.capacity = max(10, capacity)
        self._series: dict = {}
        self._lock = threading.Lock()
        self.latest_snapshot = None

    def record(self, snapshot) -> None:
        with self._lock:
            self.latest_snapshot = snapshot
            for name, value in snapshot.numeric_series().items():
                if value is None:
                    continue
                series = self._series.setdefault(name, deque(maxlen=self.capacity))
                series.append((snapshot.timestamp, float(value)))

    def metric_names(self) -> list:
        with self._lock:
            return sorted(self._series.keys())

    def points(self, metric: str, window_seconds: float, now: float) -> list:
        with self._lock:
            series = self._series.get(metric)
            if not series:
                return []
            cutoff = now - max(0.0, window_seconds)
            return [
                {"timestamp": ts, "value": value}
                for ts, value in series
                if ts >= cutoff
            ]

    def stats(self, metric: str, window_seconds: float, now: float) -> dict:
        points = self.points(metric, window_seconds, now)
        values = [p["value"] for p in points]
        if not values:
            return {
                "metric": metric,
                "count": 0,
                "min": None,
                "max": None,
                "avg": None,
                "p95": None,
                "last": None,
            }
        return {
            "metric": metric,
            "count": len(values),
            "min": round(min(values), 3),
            "max": round(max(values), 3),
            "avg": round(sum(values) / len(values), 3),
            "p95": round(percentile(values, 95), 3),
            "last": values[-1],
        }

    def size(self) -> int:
        with self._lock:
            return sum(len(s) for s in self._series.values())
