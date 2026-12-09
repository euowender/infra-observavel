from conftest import make_snapshot

from infra_observavel.history import MetricHistory, percentile


def test_percentile_basic():
    assert percentile([], 95) is None
    assert percentile([10], 95) == 10
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([1, 2, 3, 4, 5], 100) == 5


def test_record_and_points_window():
    history = MetricHistory(capacity=100)
    for i in range(5):
        history.record(make_snapshot(timestamp=1000.0 + i * 10, cpu=float(i * 10)))
    points = history.points("cpu_percent", window_seconds=25, now=1040.0)
    assert [p["value"] for p in points] == [20.0, 30.0, 40.0]


def test_stats_window():
    history = MetricHistory(capacity=100)
    for i in range(1, 11):
        history.record(make_snapshot(timestamp=1000.0 + i, cpu=float(i)))
    stats = history.stats("cpu_percent", window_seconds=100, now=1010.0)
    assert stats["count"] == 10
    assert stats["min"] == 1.0
    assert stats["max"] == 10.0
    assert stats["avg"] == 5.5
    assert stats["last"] == 10.0
    assert stats["p95"] >= 9.0


def test_stats_empty_metric():
    history = MetricHistory(capacity=10)
    stats = history.stats("cpu_percent", window_seconds=60, now=0.0)
    assert stats["count"] == 0
    assert stats["avg"] is None


def test_capacity_bounds_memory():
    history = MetricHistory(capacity=10)
    for i in range(50):
        history.record(make_snapshot(timestamp=float(i), cpu=1.0))
    points = history.points("cpu_percent", window_seconds=10000, now=49.0)
    assert len(points) == 10
    assert points[0]["timestamp"] == 40.0


def test_none_values_are_skipped():
    history = MetricHistory(capacity=10)
    snapshot = make_snapshot()
    snapshot.cpu_percent = None
    history.record(snapshot)
    assert "cpu_percent" not in history.metric_names()
    assert "memory_percent" in history.metric_names()


def test_metric_names_sorted():
    history = MetricHistory(capacity=10)
    history.record(make_snapshot())
    names = history.metric_names()
    assert names == sorted(names)
    assert "disk_max_percent" in names
