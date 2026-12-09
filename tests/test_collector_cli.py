import json
import time

from infra_observavel.cli import build_parser, main
from infra_observavel.collector import AppState


def test_collector_sample_populates_state(config):
    state = AppState(config)
    snapshot = state.sample_once()
    assert snapshot.cpu_count > 0
    assert state.snapshot() is snapshot
    assert len(state.alerts()) == 4
    assert state.history.size() > 0
    assert state.ready() is True
    assert state.health().status in ("healthy", "degraded", "unhealthy")


def test_collector_second_sample_has_cpu_value(config):
    state = AppState(config)
    state.sample_once()
    time.sleep(0.15)
    snapshot = state.sample_once()
    assert snapshot.cpu_percent is not None
    assert 0.0 <= snapshot.cpu_percent <= 100.0


def test_collector_thread_lifecycle(config):
    state = AppState(config)
    state.start()
    try:
        deadline = time.time() + 3
        while state.snapshot() is None and time.time() < deadline:
            time.sleep(0.05)
        assert state.snapshot() is not None
    finally:
        state.stop()
    assert state._thread is None


def test_cli_version(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip()


def test_cli_snapshot_json(capsys):
    assert main(["snapshot"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["snapshot"]["cpu_count"] > 0
    assert "alerts" in payload
    assert "health" in payload


def test_cli_snapshot_prometheus(capsys):
    assert main(["snapshot", "--format", "prometheus"]) == 0
    out = capsys.readouterr().out
    assert "infra_cpu_percent" in out


def test_cli_check_exit_code_contract(capsys):
    code = main(["check"])
    assert code in (0, 1, 2)
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] in ("healthy", "degraded", "unhealthy")


def test_cli_no_command_shows_help(capsys):
    assert main([]) == 2
    assert "usage" in capsys.readouterr().out.lower()


def test_parser_has_subcommands():
    parser = build_parser()
    args = parser.parse_args(["serve", "--port", "9999"])
    assert args.port == 9999
