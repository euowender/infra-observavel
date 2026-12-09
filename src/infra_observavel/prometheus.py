"""Prometheus text exposition format (version 0.0.4)."""

from __future__ import annotations

import math


def escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def format_value(value) -> str:
    if value is None:
        return "NaN"
    number = float(value)
    if math.isnan(number):
        return "NaN"
    if math.isinf(number):
        return "+Inf" if number > 0 else "-Inf"
    if number == int(number):
        return str(int(number))
    return repr(number)


def _metric(lines, name, help_text, metric_type, samples):
    lines.append(f"# HELP {name} {help_text}")
    lines.append(f"# TYPE {name} {metric_type}")
    for labels, value in samples:
        if labels:
            rendered = ",".join(f'{k}="{escape_label(str(v))}"' for k, v in labels.items())
            lines.append(f"{name}{{{rendered}}} {format_value(value)}")
        else:
            lines.append(f"{name} {format_value(value)}")


_ALERT_VALUE = {"ok": 0, "unknown": 1, "warning": 2, "critical": 3}
_HEALTH_VALUE = {"healthy": 1, "degraded": 0.5, "unhealthy": 0}


def render_prometheus(snapshot, alerts, health, started_at: float, now: float) -> str:
    lines: list = []
    if snapshot is None:
        _metric(lines, "infra_up", "Whether the exporter has collected a sample", "gauge", [({}, 0)])
        return "\n".join(lines) + "\n"

    _metric(lines, "infra_up", "Whether the exporter has collected a sample", "gauge", [({}, 1)])
    _metric(lines, "infra_cpu_percent", "CPU utilization percent", "gauge", [({}, snapshot.cpu_percent)])
    _metric(lines, "infra_cpu_count", "Number of CPUs", "gauge", [({}, snapshot.cpu_count)])
    _metric(lines, "infra_load1", "1-minute load average", "gauge", [({}, snapshot.load1)])
    _metric(lines, "infra_load5", "5-minute load average", "gauge", [({}, snapshot.load5)])
    _metric(lines, "infra_load15", "15-minute load average", "gauge", [({}, snapshot.load15)])
    _metric(lines, "infra_memory_percent", "Memory utilization percent", "gauge", [({}, snapshot.memory_percent)])
    _metric(lines, "infra_memory_total_bytes", "Total memory in bytes", "gauge", [({}, snapshot.memory_total_bytes)])
    _metric(lines, "infra_memory_available_bytes", "Available memory in bytes", "gauge", [({}, snapshot.memory_available_bytes)])
    _metric(lines, "infra_swap_percent", "Swap utilization percent", "gauge", [({}, snapshot.swap_percent)])
    _metric(
        lines,
        "infra_disk_percent",
        "Disk utilization percent per mount",
        "gauge",
        [({"mount": d.mount}, d.percent) for d in snapshot.disks],
    )
    _metric(
        lines,
        "infra_disk_free_bytes",
        "Free disk space in bytes per mount",
        "gauge",
        [({"mount": d.mount}, d.free_bytes) for d in snapshot.disks],
    )
    _metric(lines, "infra_uptime_seconds", "Host uptime in seconds", "gauge", [({}, snapshot.uptime_seconds)])
    _metric(lines, "infra_process_count", "Number of processes", "gauge", [({}, snapshot.process_count)])
    _metric(lines, "infra_network_receive_bytes_total", "Network bytes received (excluding loopback)", "counter", [({}, snapshot.network_rx_bytes)])
    _metric(lines, "infra_network_transmit_bytes_total", "Network bytes transmitted (excluding loopback)", "counter", [({}, snapshot.network_tx_bytes)])
    _metric(lines, "infra_exporter_uptime_seconds", "Exporter uptime in seconds", "gauge", [({}, max(0.0, now - started_at))])
    _metric(
        lines,
        "infra_alert_status",
        "Alert status per rule: 0 ok, 1 unknown, 2 warning, 3 critical",
        "gauge",
        [({"rule": a.rule, "metric": a.metric}, _ALERT_VALUE.get(a.status, 1)) for a in alerts],
    )
    health_value = _HEALTH_VALUE.get(health.status, 0) if health else 0
    _metric(lines, "infra_health_status", "Composite health: 1 healthy, 0.5 degraded, 0 unhealthy", "gauge", [({}, health_value)])
    return "\n".join(lines) + "\n"
