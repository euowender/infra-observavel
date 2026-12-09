from infra_observavel.metrics import (
    CpuTimes,
    DiskUsage,
    collect_snapshot,
    compute_cpu_percent,
    parse_cpu_times,
    parse_loadavg,
    parse_meminfo,
    parse_net_dev,
    parse_uptime,
)

CPU_TEXT = """cpu  1000 20 500 8000 200 0 50 0 0 0
cpu0 500 10 250 4000 100 0 25 0 0 0
intr 12345
"""

MEM_TEXT = """MemTotal:       16384000 kB
MemFree:         1024000 kB
MemAvailable:    8192000 kB
SwapTotal:       2097152 kB
SwapFree:        2097152 kB
"""

NET_TEXT = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo: 5000 10 0 0 0 0 0 0 5000 10 0 0 0 0 0 0
  eth0: 100000 100 0 0 0 0 0 0 40000 90 0 0 0 0 0 0
  eth1: 200000 200 0 0 0 0 0 0 60000 190 0 0 0 0 0 0
"""


def test_parse_cpu_times_aggregate_line():
    times = parse_cpu_times(CPU_TEXT)
    assert times.total == 1000 + 20 + 500 + 8000 + 200 + 50
    assert times.idle == 8200


def test_parse_cpu_times_missing_returns_none():
    assert parse_cpu_times("intr 1\n") is None


def test_compute_cpu_percent_from_delta():
    previous = CpuTimes(total=1000, idle=800)
    current = CpuTimes(total=2000, idle=1300)
    assert compute_cpu_percent(previous, current) == 50.0


def test_compute_cpu_percent_needs_previous():
    assert compute_cpu_percent(None, CpuTimes(total=10, idle=5)) is None


def test_compute_cpu_percent_zero_delta():
    times = CpuTimes(total=100, idle=50)
    assert compute_cpu_percent(times, times) is None


def test_parse_meminfo_converts_kb_to_bytes():
    mem = parse_meminfo(MEM_TEXT)
    assert mem["MemTotal"] == 16384000 * 1024
    assert mem["MemAvailable"] == 8192000 * 1024


def test_parse_meminfo_ignores_garbage():
    assert parse_meminfo("not a meminfo line\nFoo: bar\n") == {}


def test_parse_loadavg():
    assert parse_loadavg("1.50 1.20 0.90 2/300 1234\n") == (1.5, 1.2, 0.9)


def test_parse_loadavg_invalid():
    assert parse_loadavg("x y z") is None
    assert parse_loadavg("") is None


def test_parse_uptime():
    assert parse_uptime("123456.78 987654.32\n") == 123456.78
    assert parse_uptime("abc") is None


def test_parse_net_dev_excludes_loopback_and_sums():
    rx, tx = parse_net_dev(NET_TEXT)
    assert rx == 300000
    assert tx == 100000


def test_parse_net_dev_no_interfaces():
    assert parse_net_dev("header only\n") is None


def test_disk_usage_percent():
    disk = DiskUsage("/", total_bytes=200, used_bytes=50, free_bytes=150)
    assert disk.percent == 25.0
    assert DiskUsage("/", 0, 0, 0).percent == 0.0


def test_collect_snapshot_with_fake_proc(tmp_path):
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    (proc / "stat").write_text(CPU_TEXT)
    (proc / "meminfo").write_text(MEM_TEXT)
    (proc / "loadavg").write_text("2.00 1.00 0.50 1/100 99\n")
    (proc / "uptime").write_text("3600.5 7200.0\n")
    (proc / "net" / "dev").write_text(NET_TEXT)
    (proc / "123").mkdir()
    (proc / "456").mkdir()

    snapshot, cpu_times = collect_snapshot(
        previous_cpu=CpuTimes(total=9770 - 2000, idle=8200 - 1000),
        disk_paths=(str(tmp_path),),
        proc_root=str(proc),
        now=1000.0,
    )
    assert cpu_times is not None
    assert snapshot.cpu_percent == 50.0
    assert snapshot.load1 == 2.0
    assert snapshot.memory_percent == 50.0
    assert snapshot.uptime_seconds == 3600.5
    assert snapshot.network_rx_bytes == 300000
    assert snapshot.process_count == 2
    assert len(snapshot.disks) == 1
    assert snapshot.timestamp == 1000.0


def test_collect_snapshot_missing_proc_degrades(tmp_path):
    snapshot, cpu_times = collect_snapshot(
        disk_paths=(str(tmp_path), "/does/not/exist"),
        proc_root=str(tmp_path / "no-proc"),
        now=5.0,
    )
    assert cpu_times is None
    assert snapshot.cpu_percent is None
    assert snapshot.memory_percent is None
    assert len(snapshot.disks) == 1  # unreadable path skipped, valid one kept
    assert snapshot.load1 is not None  # falls back to os.getloadavg


def test_snapshot_numeric_series_and_dict():
    from conftest import make_snapshot

    snapshot = make_snapshot(cpu=33.0)
    series = snapshot.numeric_series()
    assert series["cpu_percent"] == 33.0
    assert series["load1_per_cpu"] == 0.2
    payload = snapshot.to_dict()
    assert payload["disks"][0]["mount"] == "/"
    assert payload["memory_percent"] == 40.0
