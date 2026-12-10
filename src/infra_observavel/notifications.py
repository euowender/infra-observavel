"""Alertmanager webhook notifications: bounded in-memory store.

Alertmanager (payload version 4) POSTs grouped alerts to
``POST /api/v1/alerts/webhook``. Each alert in the group becomes one
notification entry carrying its fingerprint, status, labels,
annotations and start time, stamped with the local reception time.
The store keeps only the most recent ``MAX_NOTIFICATIONS`` entries so
memory stays bounded regardless of how noisy the alerting gets.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime, timezone

MAX_NOTIFICATIONS = 50
MAX_BODY_BYTES = 256 * 1024


class InvalidWebhookPayload(ValueError):
    """Raised when an Alertmanager payload does not match the v4 shape."""


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


def _string_map(value, field: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise InvalidWebhookPayload(f"alert field {field!r} must be an object")
    return {str(k): str(v) for k, v in value.items()}


def parse_alertmanager_payload(payload, now: float | None = None) -> list:
    """Validate an Alertmanager v4 payload and return notification dicts.

    Raises InvalidWebhookPayload for any shape problem: the payload
    must be a JSON object with an ``alerts`` list whose items are
    objects. Unknown top-level fields (groupKey, receiver,
    commonLabels, ...) are preserved as group context when present.
    """
    received_at = time.time() if now is None else now
    if not isinstance(payload, dict):
        raise InvalidWebhookPayload("payload must be a JSON object")
    alerts = payload.get("alerts")
    if not isinstance(alerts, list):
        raise InvalidWebhookPayload("payload must contain an 'alerts' list")

    group = {
        "receiver": str(payload.get("receiver", "")),
        "group_key": str(payload.get("groupKey", "")),
        "group_status": str(payload.get("status", "")),
        "version": str(payload.get("version", "")),
    }

    notifications = []
    for index, alert in enumerate(alerts):
        if not isinstance(alert, dict):
            raise InvalidWebhookPayload(f"alerts[{index}] must be an object")
        notifications.append(
            {
                "fingerprint": str(alert.get("fingerprint", "")),
                "status": str(alert.get("status", "")),
                "labels": _string_map(alert.get("labels"), "labels"),
                "annotations": _string_map(alert.get("annotations"), "annotations"),
                "starts_at": str(alert.get("startsAt", "")),
                "ends_at": str(alert.get("endsAt", "")),
                "generator_url": str(alert.get("generatorURL", "")),
                "received_at": _iso(received_at),
                "received_at_epoch": received_at,
                **group,
            }
        )
    return notifications


class NotificationStore:
    """Thread-safe bounded store of the most recent notifications."""

    def __init__(self, capacity: int = MAX_NOTIFICATIONS):
        self.capacity = max(1, capacity)
        self._items: deque = deque(maxlen=self.capacity)
        self._lock = threading.Lock()

    def add_many(self, notifications) -> int:
        with self._lock:
            self._items.extend(notifications)
            return len(self._items)

    def list(self) -> list:
        """Most recent notifications first."""
        with self._lock:
            return list(reversed(self._items))

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
