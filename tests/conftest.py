import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest

from infra_observavel.config import Config
from infra_observavel.metrics import DiskUsage, Snapshot


@pytest.fixture
def config():
    return Config(
        sample_interval_seconds=0.5,
        history_capacity=100,
        disk_paths=("/",),
        alert_sustain_samples=2,
        stale_after_seconds=30.0,
    )


def make_snapshot(timestamp=1000.0, cpu=25.0, memory_percent=40.0, disk_percent=50.0, load1=0.8):
    total_mem = 16 * 1024**3
    available = int(total_mem * (1 - memory_percent / 100.0))
    total_disk = 100 * 1024**3
    used_disk = int(total_disk * disk_percent / 100.0)
    return Snapshot(
        timestamp=timestamp,
        cpu_percent=cpu,
        cpu_count=4,
        load1=load1,
        load5=load1,
        load15=load1,
        memory_total_bytes=total_mem,
        memory_available_bytes=available,
        swap_total_bytes=2 * 1024**3,
        swap_free_bytes=2 * 1024**3,
        disks=[DiskUsage("/", total_disk, used_disk, total_disk - used_disk)],
        uptime_seconds=86400.0,
        process_count=120,
        network_rx_bytes=1024,
        network_tx_bytes=2048,
    )
