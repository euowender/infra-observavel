"""Health checks: liveness, readiness and per-resource status."""

from __future__ import annotations

from dataclasses import dataclass

HEALTHY = "healthy"
DEGRADED = "degraded"
UNHEALTHY = "unhealthy"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    value: float | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail,
            "value": self.value,
        }


@dataclass
class HealthReport:
    status: str
    checks: list
    checked_at: float

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "checked_at": self.checked_at,
            "checks": [c.to_dict() for c in self.checks],
        }

    @property
    def http_status(self) -> int:
        return 503 if self.status == UNHEALTHY else 200


def _threshold_check(name, value, warning, critical, unit="%") -> Check:
    if value is None:
        return Check(name, DEGRADED, f"{name} unavailable on this host", None)
    if value >= critical:
        return Check(name, UNHEALTHY, f"{name} at {value}{unit}, critical threshold {critical}{unit}", value)
    if value >= warning:
        return Check(name, DEGRADED, f"{name} at {value}{unit}, warning threshold {warning}{unit}", value)
    return Check(name, HEALTHY, f"{name} at {value}{unit}", value)


def evaluate_health(snapshot, last_sample_at, now: float, config) -> HealthReport:
    checks = []

    if snapshot is None or last_sample_at is None:
        checks.append(Check("collector", UNHEALTHY, "no metric sample collected yet"))
        return HealthReport(UNHEALTHY, checks, now)

    age = now - last_sample_at
    if age > config.stale_after_seconds:
        checks.append(
            Check("collector", UNHEALTHY, f"last sample {round(age, 1)}s ago, stale after {config.stale_after_seconds}s", round(age, 1))
        )
    elif age > config.stale_after_seconds / 2:
        checks.append(Check("collector", DEGRADED, f"last sample {round(age, 1)}s ago", round(age, 1)))
    else:
        checks.append(Check("collector", HEALTHY, f"last sample {round(age, 1)}s ago", round(age, 1)))

    checks.append(_threshold_check("cpu", snapshot.cpu_percent, config.cpu_warning, config.cpu_critical))
    checks.append(_threshold_check("memory", snapshot.memory_percent, config.memory_warning, config.memory_critical))
    checks.append(_threshold_check("disk", snapshot.disk_max_percent, config.disk_warning, config.disk_critical))

    if not snapshot.disks:
        checks.append(Check("disk_paths", DEGRADED, "no configured disk path could be read"))

    statuses = {c.status for c in checks}
    if UNHEALTHY in statuses:
        status = UNHEALTHY
    elif DEGRADED in statuses:
        status = DEGRADED
    else:
        status = HEALTHY
    return HealthReport(status, checks, now)


def is_ready(snapshot, last_sample_at, now: float, config) -> bool:
    if snapshot is None or last_sample_at is None:
        return False
    return (now - last_sample_at) <= config.stale_after_seconds
