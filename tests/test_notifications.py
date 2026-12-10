"""Alertmanager webhook: parsing, bounded store and HTTP behaviour."""

import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from infra_observavel.api import create_server
from infra_observavel.collector import AppState
from infra_observavel.notifications import (
    MAX_BODY_BYTES,
    MAX_NOTIFICATIONS,
    InvalidWebhookPayload,
    NotificationStore,
    parse_alertmanager_payload,
)

WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "web")


def alertmanager_payload(alerts=None, **overrides):
    payload = {
        "receiver": "infra-webhook",
        "status": "firing",
        "alerts": alerts
        if alerts is not None
        else [
            {
                "status": "firing",
                "labels": {
                    "alertname": "HighCpuWarning",
                    "severity": "warning",
                    "service": "infra-observavel",
                    "instance": "app:8080",
                },
                "annotations": {
                    "summary": "CPU utilization above 80% on app:8080",
                    "description": "CPU has been above the warning threshold of 80% for 5 minutes.",
                },
                "startsAt": "2026-12-10T10:00:00.000Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "generatorURL": "http://prometheus:9090/graph",
                "fingerprint": "abc123fingerprint",
            }
        ],
        "groupLabels": {"alertname": "HighCpuWarning", "severity": "warning"},
        "commonLabels": {"alertname": "HighCpuWarning", "severity": "warning"},
        "commonAnnotations": {},
        "externalURL": "http://alertmanager:9093",
        "version": "4",
        "groupKey": '{}/{severity="warning"}:{alertname="HighCpuWarning"}',
        "truncatedAlerts": 0,
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def server(config):
    state = AppState(config)
    state.sample_once()
    httpd = create_server(state, WEB_DIR, "127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield base, state
    httpd.shutdown()
    state.stop()


def request(base, path, method="GET", body=None, content_type="application/json"):
    data = body.encode("utf-8") if isinstance(body, str) else body
    req = urllib.request.Request(base + path, method=method, data=data)
    if data is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


# --- parsing ---


def test_parse_valid_payload_keeps_alert_fields():
    notifications = parse_alertmanager_payload(alertmanager_payload(), now=1000.0)
    assert len(notifications) == 1
    note = notifications[0]
    assert note["fingerprint"] == "abc123fingerprint"
    assert note["status"] == "firing"
    assert note["labels"]["alertname"] == "HighCpuWarning"
    assert note["labels"]["severity"] == "warning"
    assert note["annotations"]["summary"].startswith("CPU utilization")
    assert note["starts_at"] == "2026-12-10T10:00:00.000Z"
    assert note["received_at_epoch"] == 1000.0
    assert note["received_at"]
    assert note["receiver"] == "infra-webhook"
    assert note["version"] == "4"


def test_parse_empty_alerts_list_is_valid():
    assert parse_alertmanager_payload(alertmanager_payload(alerts=[])) == []


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "alerts",
        {},
        {"alerts": "not-a-list"},
        {"alerts": {"alertname": "x"}},
        {"alerts": ["not-an-object"]},
        {"alerts": [{"labels": ["not", "a", "map"]}]},
        {"alerts": [{"annotations": 42}]},
    ],
)
def test_parse_invalid_shapes_raise(payload):
    with pytest.raises(InvalidWebhookPayload):
        parse_alertmanager_payload(payload)


def test_parse_coerces_label_values_to_strings():
    payload = alertmanager_payload(alerts=[{"status": "resolved", "labels": {"code": 3}, "annotations": {}}])
    note = parse_alertmanager_payload(payload)[0]
    assert note["labels"] == {"code": "3"}
    assert note["status"] == "resolved"


# --- bounded store ---


def test_store_is_bounded_at_50_and_newest_first():
    store = NotificationStore()
    batch = parse_alertmanager_payload(
        alertmanager_payload(alerts=[{"fingerprint": f"fp-{i}", "status": "firing"} for i in range(60)])
    )
    stored = store.add_many(batch)
    assert stored == MAX_NOTIFICATIONS == 50
    listed = store.list()
    assert len(listed) == 50
    assert listed[0]["fingerprint"] == "fp-59"
    assert listed[-1]["fingerprint"] == "fp-10"


# --- HTTP behaviour ---


def test_webhook_accepts_valid_payload_and_lists_it(server):
    base, _ = server
    status, body = request(base, "/api/v1/alerts/webhook", method="POST", body=json.dumps(alertmanager_payload()))
    assert status == 200
    assert json.loads(body) == {"received": 1, "stored": 1}

    status, body = request(base, "/api/v1/alerts/notifications")
    assert status == 200
    payload = json.loads(body)
    assert payload["count"] == 1
    assert payload["capacity"] == 50
    note = payload["notifications"][0]
    assert note["labels"]["alertname"] == "HighCpuWarning"
    assert note["status"] == "firing"
    assert note["received_at"]


def test_webhook_accepts_multiple_alerts_in_one_group(server):
    base, _ = server
    payload = alertmanager_payload(
        alerts=[
            {"fingerprint": "a", "status": "firing", "labels": {"alertname": "DiskFillingUp"}},
            {"fingerprint": "b", "status": "resolved", "labels": {"alertname": "HighCpuWarning"}},
        ]
    )
    status, body = request(base, "/api/v1/alerts/webhook", method="POST", body=json.dumps(payload))
    assert status == 200
    assert json.loads(body)["received"] == 2
    status, body = request(base, "/api/v1/alerts/notifications")
    fingerprints = [n["fingerprint"] for n in json.loads(body)["notifications"]]
    assert fingerprints == ["b", "a"]  # newest first


def test_notifications_start_empty(server):
    base, _ = server
    status, body = request(base, "/api/v1/alerts/notifications")
    assert status == 200
    assert json.loads(body)["notifications"] == []


def test_webhook_rejects_malformed_json(server):
    base, _ = server
    status, body = request(base, "/api/v1/alerts/webhook", method="POST", body="{not json")
    assert status == 400
    assert "error" in json.loads(body)


def test_webhook_rejects_wrong_shape(server):
    base, _ = server
    status, _ = request(base, "/api/v1/alerts/webhook", method="POST", body=json.dumps({"alerts": "nope"}))
    assert status == 400
    status, _ = request(base, "/api/v1/alerts/webhook", method="POST", body=json.dumps([1, 2, 3]))
    assert status == 400


def test_webhook_rejects_oversized_body_with_413(server):
    base, _ = server
    oversized = "x" * (MAX_BODY_BYTES + 1)
    status, body = request(base, "/api/v1/alerts/webhook", method="POST", body=oversized)
    assert status == 413
    assert json.loads(body)["max_bytes"] == MAX_BODY_BYTES


def test_post_to_other_routes_still_405(server):
    base, _ = server
    for path in ("/api/v1/metrics", "/api/v1/alerts", "/api/v1/alerts/notifications", "/metrics"):
        status, _ = request(base, path, method="POST", body="{}")
        assert status == 405, path


def test_webhook_store_limit_over_http(server):
    base, _ = server
    payload = alertmanager_payload(alerts=[{"fingerprint": f"fp-{i}", "status": "firing"} for i in range(55)])
    status, body = request(base, "/api/v1/alerts/webhook", method="POST", body=json.dumps(payload))
    assert status == 200
    assert json.loads(body)["stored"] == 50
    status, body = request(base, "/api/v1/alerts/notifications")
    assert json.loads(body)["count"] == 50
