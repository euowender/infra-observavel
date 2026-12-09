import json
import logging

from infra_observavel.config import Config
from infra_observavel.logs import JsonFormatter, log_event


def test_config_defaults():
    config = Config.from_env({})
    assert config.port == 8080
    assert config.disk_paths == ("/",)
    assert config.cpu_warning == 80.0


def test_config_from_env_overrides():
    config = Config.from_env({
        "INFRA_PORT": "9090",
        "INFRA_DISK_PATHS": "/,/data",
        "INFRA_CPU_CRITICAL": "90",
        "INFRA_SAMPLE_INTERVAL": "2.5",
    })
    assert config.port == 9090
    assert config.disk_paths == ("/", "/data")
    assert config.cpu_critical == 90.0
    assert config.sample_interval_seconds == 2.5


def test_config_invalid_values_fall_back():
    config = Config.from_env({"INFRA_PORT": "abc", "INFRA_CPU_WARNING": "xyz"})
    assert config.port == 8080
    assert config.cpu_warning == 80.0


def test_config_clamps_unsafe_values():
    config = Config.from_env({"INFRA_SAMPLE_INTERVAL": "0.01", "INFRA_HISTORY_CAPACITY": "2"})
    assert config.sample_interval_seconds == 0.5
    assert config.history_capacity == 10


def test_json_formatter_includes_context():
    record = logging.LogRecord("test", logging.WARNING, __file__, 1, "hello", (), None)
    record.context = {"rule": "cpu_high", "value": 99}
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "WARNING"
    assert payload["message"] == "hello"
    assert payload["rule"] == "cpu_high"
    assert "timestamp" in payload


def test_log_event_attaches_context(caplog):
    logger = logging.getLogger("infra-test")
    with caplog.at_level(logging.INFO, logger="infra-test"):
        log_event(logger, logging.INFO, "sampled", cpu=12.5)
    record = caplog.records[0]
    assert record.context == {"cpu": 12.5}
