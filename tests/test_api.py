import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from infra_observavel.api import create_server
from infra_observavel.collector import AppState

WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "web")


@pytest.fixture
def server(config):
    state = AppState(config)
    state.sample_once()
    state.sample_once()
    httpd = create_server(state, WEB_DIR, "127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield base, state
    httpd.shutdown()
    state.stop()


def fetch(base, path, method="GET"):
    request = urllib.request.Request(base + path, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode("utf-8"), response.headers.get_content_type()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8"), error.headers.get_content_type()


def test_dashboard_served(server):
    base, _ = server
    status, body, content_type = fetch(base, "/")
    assert status == 200
    assert "infra-observavel" in body
    assert content_type == "text/html"


def test_static_assets_served(server):
    base, _ = server
    status, body, _ = fetch(base, "/app.js")
    assert status == 200
    assert "refreshLive" in body
    status, _, _ = fetch(base, "/styles.css")
    assert status == 200


def test_health_endpoints(server):
    base, _ = server
    status, body, _ = fetch(base, "/health/live")
    assert status == 200
    assert json.loads(body)["live"] is True
    status, body, _ = fetch(base, "/health/ready")
    assert status == 200
    assert json.loads(body)["ready"] is True
    status, body, _ = fetch(base, "/health")
    assert status in (200, 503)
    payload = json.loads(body)
    assert payload["status"] in ("healthy", "degraded", "unhealthy")
    assert payload["checks"]


def test_metrics_json(server):
    base, _ = server
    status, body, _ = fetch(base, "/api/v1/metrics")
    assert status == 200
    payload = json.loads(body)
    assert payload["snapshot"]["cpu_count"] > 0
    assert len(payload["alerts"]) == 4
    assert "health" in payload


def test_prometheus_endpoint(server):
    base, _ = server
    status, body, content_type = fetch(base, "/metrics")
    assert status == 200
    assert content_type == "text/plain"
    assert "infra_cpu_percent" in body
    assert "infra_disk_percent" in body


def test_history_endpoint(server):
    base, _ = server
    status, body, _ = fetch(base, "/api/v1/history?metric=memory_percent&window=300")
    assert status == 200
    payload = json.loads(body)
    assert payload["stats"]["count"] >= 1
    assert payload["points"]


def test_history_unknown_metric_is_400(server):
    base, _ = server
    status, body, _ = fetch(base, "/api/v1/history?metric=nope")
    assert status == 400
    assert "available" in json.loads(body)


def test_history_bad_window_is_400(server):
    base, _ = server
    status, _, _ = fetch(base, "/api/v1/history?metric=cpu_percent&window=abc")
    assert status == 400


def test_system_endpoint(server):
    base, _ = server
    status, body, _ = fetch(base, "/api/v1/system")
    assert status == 200
    payload = json.loads(body)
    assert payload["cpu_count"] > 0
    assert payload["exporter_version"]


def test_alerts_endpoint(server):
    base, _ = server
    status, body, _ = fetch(base, "/api/v1/alerts")
    assert status == 200
    rules = {a["rule"] for a in json.loads(body)["alerts"]}
    assert rules == {"cpu_high", "memory_high", "disk_high", "load_high"}


def test_unknown_route_404(server):
    base, _ = server
    status, _, _ = fetch(base, "/api/v1/unknown")
    assert status == 404


def test_post_not_allowed(server):
    base, _ = server
    status, _, _ = fetch(base, "/api/v1/metrics", method="POST")
    assert status == 405


def test_path_traversal_blocked(server):
    base, _ = server
    status, _, _ = fetch(base, "/../pyproject.toml")
    assert status == 404
