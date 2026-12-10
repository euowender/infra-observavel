"""Stage 2 configuration contracts: Prometheus rules, Alertmanager
routing, Grafana dashboards, Compose wiring, Pages build and the
dashboard's blueprint identity.

These tests are text/JSON based on purpose: the project has no YAML
dependency, and the contracts that matter (alert names, thresholds,
metric references, routing targets) are checkable without one.
"""

import importlib.util
import json
import os
import re

from conftest import make_snapshot

from infra_observavel.prometheus import render_prometheus

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def emitted_metrics():
    """Metric names the exporter actually exposes, from a real render."""
    from infra_observavel.alerts import AlertEngine, default_rules
    from infra_observavel.config import Config
    from infra_observavel.health import evaluate_health

    config = Config()
    snapshot = make_snapshot()
    alerts = AlertEngine(default_rules(config)).evaluate(snapshot.numeric_series(), 1000.0)
    health = evaluate_health(snapshot, 1000.0, 1000.0, config)
    text = render_prometheus(snapshot, alerts, health, 900.0, 1000.0)
    return set(re.findall(r"^# TYPE (\S+) ", text, flags=re.MULTILINE))


PROMQL_KEYWORDS = {
    "or", "and", "unless", "by", "without", "on", "ignoring",
    "group_left", "group_right", "bool", "offset", "at",
}


def metrics_referenced(expr):
    """Metric names used in a PromQL expression (functions excluded)."""
    cleaned = re.sub(r'"[^"]*"', "", expr)
    cleaned = re.sub(r"\{[^}]*\}", "", cleaned)
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    found = set()
    for match in re.finditer(r"[a-zA-Z_:][a-zA-Z0-9_:]*", cleaned):
        token = match.group(0)
        rest = cleaned[match.end():].lstrip()
        if rest.startswith("("):
            continue  # function or aggregator
        if token in PROMQL_KEYWORDS:
            continue
        found.add(token)
    return found


def recording_rules(alerts_yml):
    return set(re.findall(r"record:\s*(\S+)", alerts_yml))


def alert_exprs(alerts_yml):
    """Map alert name -> list of exprs (same name may repeat per severity)."""
    result = {}
    current = None
    for line in alerts_yml.splitlines():
        alert_match = re.search(r"-\s*alert:\s*(\S+)", line)
        if alert_match:
            current = alert_match.group(1)
            continue
        record_match = re.search(r"-\s*record:\s*(\S+)", line)
        if record_match:
            current = None
            continue
        expr_match = re.search(r"expr:\s*(.+)$", line)
        if expr_match and current:
            result.setdefault(current, []).append(expr_match.group(1).strip())
    return result


def all_exprs(alerts_yml):
    return re.findall(r"expr:\s*(.+)$", alerts_yml, flags=re.MULTILINE)


# --- Prometheus rules ---

REQUIRED_ALERTS = {
    "ExporterDown",
    "HighCpuWarning",
    "HighCpuCritical",
    "HighMemoryWarning",
    "HighMemoryCritical",
    "DiskFillingUp",
    "HighLoadPerCpu",
    "HealthUnhealthy",
    "HealthDegraded",
    "AlertRuleCritical",
}


def test_alerts_yml_defines_required_alerts():
    alerts = read("prometheus", "alerts.yml")
    names = set(re.findall(r"-\s*alert:\s*(\S+)", alerts))
    assert REQUIRED_ALERTS <= names


def test_alerts_yml_defines_recording_rules():
    rules = recording_rules(read("prometheus", "alerts.yml"))
    assert "infra:load1_per_cpu" in rules
    assert "infra:network_receive_bytes_per_second" in rules
    assert "infra:network_transmit_bytes_per_second" in rules
    alerts = read("prometheus", "alerts.yml")
    assert "rate(infra_network_receive_bytes_total[5m])" in alerts
    assert "rate(infra_network_transmit_bytes_total[5m])" in alerts


def test_alerts_yml_only_references_known_metrics():
    alerts = read("prometheus", "alerts.yml")
    known = emitted_metrics() | recording_rules(alerts)
    for expr in all_exprs(alerts):
        referenced = metrics_referenced(expr)
        assert referenced <= known, f"{expr!r} references unknown metrics {referenced - known}"


def test_alert_thresholds_match_config_defaults():
    exprs = alert_exprs(read("prometheus", "alerts.yml"))
    assert any("> 80" in e for e in exprs["HighCpuWarning"])
    assert any("> 95" in e for e in exprs["HighCpuCritical"])
    assert any("> 85" in e for e in exprs["HighMemoryWarning"])
    assert any("> 95" in e for e in exprs["HighMemoryCritical"])
    assert any("> 80" in e for e in exprs["DiskFillingUp"])
    assert any("> 90" in e for e in exprs["DiskFillingUp"])
    assert any("predict_linear" in e and "6 * 3600" in e for e in exprs["DiskFillingUp"])
    assert any("> 1" in e for e in exprs["HighLoadPerCpu"])
    assert any("> 2" in e for e in exprs["HighLoadPerCpu"])
    assert any("infra_alert_status >= 3" in e for e in exprs["AlertRuleCritical"])
    assert any("infra_health_status == 0" in e for e in exprs["HealthUnhealthy"])
    assert any("infra_health_status == 0.5" in e for e in exprs["HealthDegraded"])


def test_alerts_carry_severity_service_labels_and_annotations():
    alerts = read("prometheus", "alerts.yml")
    alert_blocks = alerts.count("- alert:")
    assert alerts.count("severity:") >= alert_blocks
    assert alerts.count("service: infra-observavel") >= alert_blocks
    assert alerts.count("summary:") >= alert_blocks
    assert alerts.count("description:") >= alert_blocks
    assert "$labels" in alerts
    assert "$value" in alerts
    assert alerts.count("for:") >= alert_blocks


def test_prometheus_yml_loads_rules_and_alertmanager():
    prom = read("prometheus", "prometheus.yml")
    assert "rule_files:" in prom
    assert "/etc/prometheus/alerts.yml" in prom
    assert "alerting:" in prom
    assert "alertmanager:9093" in prom


# --- Alertmanager ---


def test_alertmanager_routes_by_severity_to_webhook():
    am = read("alertmanager", "alertmanager.yml")
    assert 'group_by: ["alertname", "severity"]' in am
    assert 'severity="critical"' in am
    assert 'severity="warning"' in am
    assert "http://app:8080/api/v1/alerts/webhook" in am
    assert "send_resolved: true" in am
    # Critical repeats faster than warning.
    critical = am.split('severity="critical"')[1]
    assert "repeat_interval: 30m" in critical.split('severity="warning"')[0]
    assert "repeat_interval: 4h" in am


def test_alertmanager_inhibits_warning_when_critical_fires():
    am = read("alertmanager", "alertmanager.yml")
    assert "inhibit_rules:" in am
    inhibit = am.split("inhibit_rules:")[1]
    assert 'severity="critical"' in inhibit
    assert 'severity="warning"' in inhibit
    assert 'equal: ["alertname", "service"]' in inhibit


def test_alertmanager_has_no_secrets():
    am = read("alertmanager", "alertmanager.yml").lower()
    for word in ("password", "token", "secret", "api_key"):
        assert word not in am


# --- Docker Compose ---


def test_compose_wires_alertmanager_and_rules():
    compose = read("docker-compose.yml")
    assert "alertmanager:" in compose
    assert "prom/alertmanager:v0.28.1" in compose
    assert '"9093:9093"' in compose
    assert "http://127.0.0.1:9093/-/healthy" in compose
    assert "./alertmanager/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" in compose
    assert "./prometheus/alerts.yml:/etc/prometheus/alerts.yml:ro" in compose
    assert "alertmanager-data:" in compose
    prometheus_block = compose.split("\n  prometheus:")[1].split("\n  alertmanager:")[0]
    assert "alertmanager:" in prometheus_block  # prometheus depends_on it
    assert "condition: service_healthy" in prometheus_block


# --- Grafana dashboards ---


def load_dashboards():
    dashboards = {}
    for name in ("infra-observavel.json", "alerts-health.json"):
        dashboards[name] = json.loads(read("grafana", "dashboards", name))
    return dashboards


def test_grafana_dashboards_parse_with_unique_uids():
    dashboards = load_dashboards()
    uids = [d["uid"] for d in dashboards.values()]
    assert len(uids) == len(set(uids))
    for dashboard in dashboards.values():
        panel_ids = [p["id"] for p in dashboard["panels"]]
        assert len(panel_ids) == len(set(panel_ids)), dashboard["uid"]
        assert dashboard["title"]
        for panel in dashboard["panels"]:
            assert panel["datasource"]["uid"] == "prometheus"


def test_grafana_exprs_reference_known_metrics():
    known = emitted_metrics() | recording_rules(read("prometheus", "alerts.yml"))
    for name, dashboard in load_dashboards().items():
        for panel in dashboard["panels"]:
            for target in panel.get("targets", []):
                referenced = metrics_referenced(target["expr"])
                assert referenced <= known, f"{name} panel {panel['title']!r}: {referenced - known}"


def test_host_dashboard_covers_stage2_panels():
    dashboard = load_dashboards()["infra-observavel.json"]
    exprs = " ".join(t["expr"] for p in dashboard["panels"] for t in p.get("targets", []))
    for metric in (
        "infra:network_receive_bytes_per_second",
        "infra:network_transmit_bytes_per_second",
        "infra_swap_percent",
        "infra_process_count",
        "infra_disk_free_bytes",
        "infra_exporter_uptime_seconds",
        "infra:load1_per_cpu",
    ):
        assert metric in exprs


def test_alerts_dashboard_covers_health_and_rules():
    dashboard = load_dashboards()["alerts-health.json"]
    exprs = " ".join(t["expr"] for p in dashboard["panels"] for t in p.get("targets", []))
    assert "infra_health_status" in exprs
    assert "infra:alerts_firing" in exprs
    assert "infra_alert_status" in exprs
    assert "infra_exporter_uptime_seconds" in exprs


# --- GitHub Pages build ---


def test_build_pages_copies_dashboard(tmp_path):
    spec = importlib.util.spec_from_file_location("build_pages", os.path.join(ROOT, "scripts", "build_pages.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    docs = tmp_path / "docs"
    copied = module.build(web_dir=os.path.join(ROOT, "web"), docs_dir=str(docs))
    assert len(copied) == 4
    for name in ("index.html", "app.js", "styles.css"):
        assert (docs / name).read_bytes() == open(os.path.join(ROOT, "web", name), "rb").read()
    assert (docs / ".nojekyll").exists()


def test_committed_docs_match_web():
    for name in ("index.html", "app.js", "styles.css"):
        assert read("docs", name) == read("web", name), f"docs/{name} is stale; run scripts/build_pages.py"


# --- Dashboard identity and wiring ---


def test_dashboard_js_ids_all_exist_in_html():
    html = read("web", "index.html")
    js = read("web", "app.js")
    used = set(re.findall(r'el\("([^"]+)"\)', js))
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    missing = used - html_ids
    assert not missing, f"JS references missing element ids: {missing}"
    for prefix in ("cpu", "memory", "disk", "load"):
        for suffix in ("arc", "value", "detail"):
            assert f"{prefix}-{suffix}" in html_ids


def test_dashboard_has_blueprint_light_identity():
    css = read("web", "styles.css")
    html = read("web", "index.html")
    assert "#f6f3ec" in css  # drafting paper background
    assert "Georgia" in css  # serif display type
    assert "#0f1419" not in css  # stage 1 dark background is gone
    assert 'class="gauge"' in html  # semicircular SVG gauges
    assert "history-chart" in html
    assert "metric-tabs" in html
    assert "incidents-list" in html
    assert "health-list" in html
    assert "notifications-list" in html
    js = read("web", "app.js")
    assert "/api/v1/alerts/notifications" in js
    assert "refreshLive" in js
