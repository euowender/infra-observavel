"""Infrastructure metric collection.

Pure parsers for Linux ``/proc`` files keep the logic testable with fixture
strings. Collection degrades gracefully when a source is unavailable (for
example on a non-Linux host): missing values become ``None`` instead of
raising, so health checks can report the gap explicitly.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CpuTimes:
    total: int
    idle: int


@dataclass
class DiskUsage:
    mount: str
    total_bytes: int
    used_bytes: int
    free_bytes: int

    @property
    def percent(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return round(self.used_bytes / self.total_bytes * 100.0, 2)

    def to_dict(self) -> dict:
        return {
            "mount": self.mount,
            "total_bytes": self.total_bytes,
            "used_bytes": self.used_bytes,
            "free_bytes": self.free_bytes,
            "percent": self.percent,
        }


@dataclass
class Snapshot:
    timestamp: float
    cpu_percent: float | None = None
    cpu_count: int = 0
    load1: float | None = None
    load5: float | None = None
    load15: float | None = None
    memory_total_bytes: int | None = None
    memory_available_bytes: int | None = None
    swap_total_bytes: int | None = None
    swap_free_bytes: int | None = None
    disks: list = field(default_factory=list)
    uptime_seconds: float | None = None
    process_count: int | None = None
    network_rx_bytes: int | None = None
    network_tx_bytes: int | None = None

    @property
    def memory_used_bytes(self) -> int | None:
        if self.memory_total_bytes is None or self.memory_available_bytes is None:
            return None
        return max(0, self.memory_total_bytes - self.memory_available_bytes)

    @property
    def memory_percent(self) -> float | None:
        used = self.memory_used_bytes
        if used is None or not self.memory_total_bytes:
            return None
        return round(used / self.memory_total_bytes * 100.0, 2)

    @property
    def swap_percent(self) -> float | None:
        if not self.swap_total_bytes or self.swap_free_bytes is None:
            return None
        used = max(0, self.swap_total_bytes - self.swap_free_bytes)
        return round(used / self.swap_total_bytes * 100.0, 2)

    @property
    def disk_max_percent(self) -> float | None:
        if not self.disks:
            return None
        return max(d.percent for d in self.disks)

    @property
    def load1_per_cpu(self) -> float | None:
        if self.load1 is None or not self.cpu_count:
            return None
        return round(self.load1 / self.cpu_count, 3)

    def numeric_series(self) -> dict:
        """Flat numeric values used by history, alerts and Prometheus."""
        series = {
            "cpu_percent": self.cpu_percent,
            "load1": self.load1,
            "load5": self.load5,
            "load15": self.load15,
            "load1_per_cpu": self.load1_per_cpu,
            "memory_percent": self.memory_percent,
            "swap_percent": self.swap_percent,
            "disk_max_percent": self.disk_max_percent,
            "uptime_seconds": self.uptime_seconds,
            "process_count": float(self.process_count) if self.process_count is not None else None,
            "network_rx_bytes": float(self.network_rx_bytes) if self.network_rx_bytes is not None else None,
            "network_tx_bytes": float(self.network_tx_bytes) if self.network_tx_bytes is not None else None,
        }
        return series

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "cpu_percent": self.cpu_percent,
            "cpu_count": self.cpu_count,
            "load1": self.load1,
            "load5": self.load5,
            "load15": self.load15,
            "load1_per_cpu": self.load1_per_cpu,
            "memory_total_bytes": self.memory_total_bytes,
            "memory_available_bytes": self.memory_available_bytes,
            "memory_used_bytes": self.memory_used_bytes,
            "memory_percent": self.memory_percent,
            "swap_total_bytes": self.swap_total_bytes,
            "swap_free_bytes": self.swap_free_bytes,
            "swap_percent": self.swap_percent,
            "disks": [d.to_dict() for d in self.disks],
            "disk_max_percent": self.disk_max_percent,
            "uptime_seconds": self.uptime_seconds,
            "process_count": self.process_count,
            "network_rx_bytes": self.network_rx_bytes,
            "network_tx_bytes": self.network_tx_bytes,
        }


def parse_cpu_times(text: str) -> CpuTimes | None:
    for line in text.splitlines():
        if line.startswith("cpu "):
            parts = line.split()[1:]
            try:
                values = [int(p) for p in parts]
            except ValueError:
                return None
            if len(values) < 5:
                return None
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            return CpuTimes(total=sum(values), idle=idle)
    return None


def compute_cpu_percent(previous: CpuTimes | None, current: CpuTimes | None) -> float | None:
    if previous is None or current is None:
        return None
    total_delta = current.total - previous.total
    idle_delta = current.idle - previous.idle
    if total_delta <= 0:
        return None
    busy = total_delta - idle_delta
    percent = busy / total_delta * 100.0
    return round(max(0.0, min(100.0, percent)), 2)


def parse_meminfo(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, _, rest = line.partition(":")
        parts = rest.split()
        if not parts:
            continue
        try:
            number = int(parts[0])
        except ValueError:
            continue
        if len(parts) > 1 and parts[1].lower() == "kb":
            number *= 1024
        values[key.strip()] = number
    return values


def parse_loadavg(text: str) -> tuple | None:
    parts = text.split()
    if len(parts) < 3:
        return None
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except ValueError:
        return None


def parse_uptime(text: str) -> float | None:
    parts = text.split()
    if not parts:
        return None
    try:
        return float(parts[0])
    except ValueError:
        return None


def parse_net_dev(text: str) -> tuple | None:
    rx_total = 0
    tx_total = 0
    found = False
    for line in text.splitlines():
        if ":" not in line:
            continue
        iface, _, rest = line.partition(":")
        if iface.strip() == "lo":
            continue
        parts = rest.split()
        if len(parts) < 16:
            continue
        try:
            rx_total += int(parts[0])
            tx_total += int(parts[8])
            found = True
        except ValueError:
            continue
    if not found:
        return None
    return (rx_total, tx_total)


def count_processes(proc_root: str) -> int | None:
    try:
        return sum(1 for name in os.listdir(proc_root) if name.isdigit())
    except OSError:
        return None


def collect_disks(paths) -> list:
    disks = []
    for path in paths:
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        disks.append(
            DiskUsage(
                mount=path,
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
            )
        )
    return disks


def _read(proc_root: str, name: str) -> str | None:
    try:
        with open(os.path.join(proc_root, name), encoding="utf-8", errors="ignore") as handle:
            return handle.read()
    except OSError:
        return None


def collect_snapshot(
    previous_cpu: CpuTimes | None = None,
    disk_paths=("/",),
    proc_root: str = "/proc",
    now: float | None = None,
) -> tuple:
    """Collect one snapshot. Returns (snapshot, current_cpu_times)."""
    timestamp = time.time() if now is None else now
    snapshot = Snapshot(timestamp=timestamp, cpu_count=os.cpu_count() or 0)

    cpu_text = _read(proc_root, "stat")
    current_cpu = parse_cpu_times(cpu_text) if cpu_text else None
    snapshot.cpu_percent = compute_cpu_percent(previous_cpu, current_cpu)

    mem_text = _read(proc_root, "meminfo")
    if mem_text:
        mem = parse_meminfo(mem_text)
        snapshot.memory_total_bytes = mem.get("MemTotal")
        snapshot.memory_available_bytes = mem.get("MemAvailable", mem.get("MemFree"))
        snapshot.swap_total_bytes = mem.get("SwapTotal")
        snapshot.swap_free_bytes = mem.get("SwapFree")

    load_text = _read(proc_root, "loadavg")
    load = parse_loadavg(load_text) if load_text else None
    if load is None:
        try:
            load = os.getloadavg()
        except (OSError, AttributeError):
            load = None
    if load is not None:
        snapshot.load1, snapshot.load5, snapshot.load15 = load

    uptime_text = _read(proc_root, "uptime")
    snapshot.uptime_seconds = parse_uptime(uptime_text) if uptime_text else None

    net_text = _read(proc_root, "net/dev")
    net = parse_net_dev(net_text) if net_text else None
    if net is not None:
        snapshot.network_rx_bytes, snapshot.network_tx_bytes = net

    snapshot.process_count = count_processes(proc_root)
    snapshot.disks = collect_disks(disk_paths)
    return snapshot, current_cpu
