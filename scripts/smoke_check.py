"""End-to-end smoke check against a locally started server.

Usage: PYTHONPATH=src python scripts/smoke_check.py [base_url]
Starts its own server on an ephemeral port when no base URL is given.
Exits non-zero when any check fails.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request

sys.path.insert(0, "src")

from infra_observavel.api import create_server
from infra_observavel.collector import AppState
from infra_observavel.config import Config


def get(base: str, path: str):
    with urllib.request.urlopen(base + path, timeout=5) as response:
        return response.status, response.read().decode("utf-8")


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else None
    server = None
    state = None
    if base is None:
        config = Config(sample_interval_seconds=0.5)
        state = AppState(config)
        state.start()
        server = create_server(state, "web", "127.0.0.1", 0)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        time.sleep(1.2)

    checks = []
    try:
        status, _ = get(base, "/health/live")
        checks.append(("liveness", status == 200))
        status, body = get(base, "/health/ready")
        checks.append(("readiness", status == 200 and json.loads(body)["ready"]))
        status, body = get(base, "/api/v1/metrics")
        payload = json.loads(body)
        checks.append(("metrics api", status == 200 and "snapshot" in payload and "alerts" in payload))
        checks.append(("cpu collected", payload["snapshot"]["cpu_count"] > 0))
        status, body = get(base, "/metrics")
        checks.append(("prometheus exposition", status == 200 and "infra_cpu_percent" in body))
        status, body = get(base, "/api/v1/history?metric=cpu_percent&window=300")
        checks.append(("history api", status == 200 and json.loads(body)["stats"]["count"] >= 1))
        status, body = get(base, "/")
        checks.append(("dashboard", status == 200 and "infra-observavel" in body))
    finally:
        if server is not None:
            server.shutdown()
        if state is not None:
            state.stop()

    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if failed:
        print(f"smoke check failed: {', '.join(failed)}")
        return 1
    print(f"smoke check passed: {len(checks)}/{len(checks)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
