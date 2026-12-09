"""Command line interface: serve, snapshot, check, version."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

from . import __version__
from .api import create_server
from .collector import AppState
from .config import Config
from .health import DEGRADED, HEALTHY, UNHEALTHY
from .logs import get_logger, log_event
from .prometheus import render_prometheus


def default_web_dir() -> str:
    env = os.environ.get("INFRA_WEB_DIR")
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "..", "..", "web"),
        os.path.join(os.getcwd(), "web"),
        "/app/web",
    ]
    for candidate in candidates:
        normalized = os.path.normpath(candidate)
        if os.path.isfile(os.path.join(normalized, "index.html")):
            return normalized
    return os.path.normpath(candidates[0])


def _primed_state(config: Config) -> AppState:
    state = AppState(config)
    state.sample_once()
    # Second sample gives CPU utilization a real delta to compute from.
    time.sleep(0.2)
    state.sample_once()
    return state


def cmd_serve(args) -> int:
    config = Config.from_env()
    if args.host:
        config = Config(**{**config.__dict__, "host": args.host})
    if args.port:
        config = Config(**{**config.__dict__, "port": args.port})
    state = AppState(config)
    state.start()
    server = create_server(state, default_web_dir(), config.host, config.port)
    logger = get_logger()
    log_event(logger, logging.INFO, "server listening", host=config.host, port=config.port, version=__version__)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.stop()
        server.shutdown()
    return 0


def cmd_snapshot(args) -> int:
    config = Config.from_env()
    state = _primed_state(config)
    now = time.time()
    if args.format == "prometheus":
        sys.stdout.write(render_prometheus(state.snapshot(), state.alerts(), state.health(now), state.started_at, now))
    else:
        payload = {
            "snapshot": state.snapshot().to_dict(),
            "alerts": [a.to_dict() for a in state.alerts()],
            "health": state.health(now).to_dict(),
        }
        print(json.dumps(payload, indent=2))
    return 0


def cmd_check(args) -> int:
    """Exit code contract: 0 healthy, 1 degraded, 2 unhealthy."""
    config = Config.from_env()
    state = _primed_state(config)
    report = state.health()
    print(json.dumps(report.to_dict(), indent=2))
    return {HEALTHY: 0, DEGRADED: 1, UNHEALTHY: 2}[report.status]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="infra-observavel", description="Observable infrastructure monitoring exporter")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the HTTP API, dashboard and collector")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    serve.set_defaults(func=cmd_serve)

    snapshot = sub.add_parser("snapshot", help="print one collected snapshot")
    snapshot.add_argument("--format", choices=["json", "prometheus"], default="json")
    snapshot.set_defaults(func=cmd_snapshot)

    check = sub.add_parser("check", help="evaluate health once (exit 0 healthy, 1 degraded, 2 unhealthy)")
    check.set_defaults(func=cmd_check)

    version = sub.add_parser("version", help="print version")
    version.set_defaults(func=lambda args: (print(__version__), 0)[1])
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
