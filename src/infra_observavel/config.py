"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _float_env(env: dict, name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _int_env(env: dict, name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 8080
    sample_interval_seconds: float = 5.0
    history_capacity: int = 720
    disk_paths: tuple = ("/",)
    cpu_warning: float = 80.0
    cpu_critical: float = 95.0
    memory_warning: float = 85.0
    memory_critical: float = 95.0
    disk_warning: float = 80.0
    disk_critical: float = 90.0
    load_warning_per_cpu: float = 1.0
    load_critical_per_cpu: float = 2.0
    alert_sustain_samples: int = 2
    stale_after_seconds: float = 30.0
    proc_root: str = "/proc"

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Config":
        env = dict(os.environ if env is None else env)
        raw_paths = env.get("INFRA_DISK_PATHS", "/")
        paths = tuple(p.strip() for p in raw_paths.split(",") if p.strip()) or ("/",)
        return cls(
            host=env.get("INFRA_HOST", "0.0.0.0"),
            port=_int_env(env, "INFRA_PORT", 8080),
            sample_interval_seconds=max(0.5, _float_env(env, "INFRA_SAMPLE_INTERVAL", 5.0)),
            history_capacity=max(10, _int_env(env, "INFRA_HISTORY_CAPACITY", 720)),
            disk_paths=paths,
            cpu_warning=_float_env(env, "INFRA_CPU_WARNING", 80.0),
            cpu_critical=_float_env(env, "INFRA_CPU_CRITICAL", 95.0),
            memory_warning=_float_env(env, "INFRA_MEMORY_WARNING", 85.0),
            memory_critical=_float_env(env, "INFRA_MEMORY_CRITICAL", 95.0),
            disk_warning=_float_env(env, "INFRA_DISK_WARNING", 80.0),
            disk_critical=_float_env(env, "INFRA_DISK_CRITICAL", 90.0),
            load_warning_per_cpu=_float_env(env, "INFRA_LOAD_WARNING_PER_CPU", 1.0),
            load_critical_per_cpu=_float_env(env, "INFRA_LOAD_CRITICAL_PER_CPU", 2.0),
            alert_sustain_samples=max(1, _int_env(env, "INFRA_ALERT_SUSTAIN_SAMPLES", 2)),
            stale_after_seconds=max(1.0, _float_env(env, "INFRA_STALE_AFTER_SECONDS", 30.0)),
            proc_root=env.get("INFRA_PROC_ROOT", "/proc"),
        )
