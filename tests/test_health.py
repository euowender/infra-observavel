from conftest import make_snapshot

from infra_observavel.health import DEGRADED, HEALTHY, UNHEALTHY, evaluate_health, is_ready


def test_healthy_snapshot(config):
    report = evaluate_health(make_snapshot(), last_sample_at=1000.0, now=1005.0, config=config)
    assert report.status == HEALTHY
    assert report.http_status == 200


def test_no_sample_is_unhealthy(config):
    report = evaluate_health(None, None, now=1000.0, config=config)
    assert report.status == UNHEALTHY
    assert report.http_status == 503


def test_stale_sample_is_unhealthy(config):
    report = evaluate_health(make_snapshot(), last_sample_at=1000.0, now=2000.0, config=config)
    assert report.status == UNHEALTHY
    collector = next(c for c in report.checks if c.name == "collector")
    assert collector.status == UNHEALTHY


def test_warning_disk_degrades(config):
    report = evaluate_health(make_snapshot(disk_percent=85.0), 1000.0, 1001.0, config)
    assert report.status == DEGRADED
    assert report.http_status == 200


def test_critical_memory_is_unhealthy(config):
    report = evaluate_health(make_snapshot(memory_percent=97.0), 1000.0, 1001.0, config)
    assert report.status == UNHEALTHY


def test_missing_cpu_degrades_not_crashes(config):
    snapshot = make_snapshot()
    snapshot.cpu_percent = None
    report = evaluate_health(snapshot, 1000.0, 1001.0, config)
    cpu = next(c for c in report.checks if c.name == "cpu")
    assert cpu.status == DEGRADED
    assert report.status == DEGRADED


def test_no_disks_degrades(config):
    snapshot = make_snapshot()
    snapshot.disks = []
    report = evaluate_health(snapshot, 1000.0, 1001.0, config)
    assert any(c.name == "disk_paths" for c in report.checks)
    assert report.status == DEGRADED


def test_readiness(config):
    assert is_ready(make_snapshot(), 1000.0, 1010.0, config) is True
    assert is_ready(make_snapshot(), 1000.0, 2000.0, config) is False
    assert is_ready(None, None, 1000.0, config) is False


def test_report_serializes(config):
    report = evaluate_health(make_snapshot(), 1000.0, 1001.0, config)
    payload = report.to_dict()
    assert payload["status"] == HEALTHY
    assert all("name" in c and "detail" in c for c in payload["checks"])
