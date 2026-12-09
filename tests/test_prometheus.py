import math

from conftest import make_snapshot

from infra_observavel.alerts import AlertEngine, Rule
from infra_observavel.health import evaluate_health
from infra_observavel.prometheus import escape_label, format_value, render_prometheus


def test_escape_label():
    assert escape_label('a"b\\c\nd') == 'a\\"b\\\\c\\nd'


def test_format_value():
    assert format_value(42.0) == "42"
    assert format_value(1.5) == "1.5"
    assert format_value(None) == "NaN"
    assert format_value(math.inf) == "+Inf"
    assert format_value(-math.inf) == "-Inf"


def test_render_contains_core_metrics(config):
    snapshot = make_snapshot(cpu=42.5)
    alerts = AlertEngine([Rule("cpu_high", "cpu_percent", 80, 95, 1)]).evaluate(
        snapshot.numeric_series(), now=1000.0
    )
    health = evaluate_health(snapshot, 1000.0, 1000.0, config)
    text = render_prometheus(snapshot, alerts, health, started_at=900.0, now=1000.0)
    assert "# TYPE infra_cpu_percent gauge" in text
    assert "infra_cpu_percent 42.5" in text
    assert 'infra_disk_percent{mount="/"} 50' in text
    assert "# TYPE infra_network_receive_bytes_total counter" in text
    assert 'infra_alert_status{rule="cpu_high",metric="cpu_percent"} 0' in text
    assert "infra_health_status 1" in text
    assert "infra_exporter_uptime_seconds 100" in text
    assert text.endswith("\n")


def test_render_without_snapshot_reports_down():
    text = render_prometheus(None, [], None, started_at=0.0, now=10.0)
    assert "infra_up 0" in text


def test_render_critical_alert_value(config):
    snapshot = make_snapshot(cpu=99.0)
    alerts = AlertEngine([Rule("cpu_high", "cpu_percent", 80, 95, 1)]).evaluate(
        snapshot.numeric_series(), now=1000.0
    )
    health = evaluate_health(snapshot, 1000.0, 1000.0, config)
    text = render_prometheus(snapshot, alerts, health, started_at=900.0, now=1000.0)
    assert 'infra_alert_status{rule="cpu_high",metric="cpu_percent"} 3' in text
    assert "infra_health_status 0" in text
