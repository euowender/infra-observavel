from infra_observavel.alerts import CRITICAL, OK, UNKNOWN, WARNING, AlertEngine, Rule, default_rules


def engine(sustain=1):
    return AlertEngine([Rule("cpu_high", "cpu_percent", 80.0, 95.0, sustain)])


def test_ok_below_warning():
    alert = engine().evaluate({"cpu_percent": 10.0}, now=100.0)[0]
    assert alert.status == OK


def test_warning_and_critical_thresholds():
    e = engine()
    assert e.evaluate({"cpu_percent": 85.0}, now=1.0)[0].status == WARNING
    assert e.evaluate({"cpu_percent": 99.0}, now=2.0)[0].status == CRITICAL


def test_missing_value_is_unknown():
    alert = engine().evaluate({}, now=1.0)[0]
    assert alert.status == UNKNOWN
    assert alert.value is None


def test_sustain_requires_consecutive_breaches():
    e = engine(sustain=3)
    assert e.evaluate({"cpu_percent": 99.0}, now=1.0)[0].status == OK
    assert e.evaluate({"cpu_percent": 99.0}, now=2.0)[0].status == OK
    alert = e.evaluate({"cpu_percent": 99.0}, now=3.0)[0]
    assert alert.status == CRITICAL
    assert alert.since == 3.0
    assert alert.consecutive == 3


def test_spike_does_not_escalate_with_sustain():
    e = engine(sustain=2)
    e.evaluate({"cpu_percent": 99.0}, now=1.0)
    alert = e.evaluate({"cpu_percent": 10.0}, now=2.0)[0]
    assert alert.status == OK


def test_deescalation_is_immediate():
    e = engine(sustain=1)
    e.evaluate({"cpu_percent": 99.0}, now=1.0)
    alert = e.evaluate({"cpu_percent": 85.0}, now=2.0)[0]
    assert alert.status == WARNING
    alert = e.evaluate({"cpu_percent": 5.0}, now=3.0)[0]
    assert alert.status == OK
    assert alert.since is None


def test_worst_status():
    e = AlertEngine([
        Rule("a", "x", 10, 20, 1),
        Rule("b", "y", 10, 20, 1),
    ])
    alerts = e.evaluate({"x": 15.0, "y": 1.0}, now=1.0)
    assert AlertEngine.worst_status(alerts) == WARNING
    alerts = e.evaluate({"x": 15.0, "y": 25.0}, now=2.0)
    assert AlertEngine.worst_status(alerts) == CRITICAL


def test_default_rules_cover_core_metrics(config):
    rules = default_rules(config)
    metrics = {r.metric for r in rules}
    assert metrics == {"cpu_percent", "memory_percent", "disk_max_percent", "load1_per_cpu"}
    assert all(r.sustain_samples == config.alert_sustain_samples for r in rules)
