"""Threshold alert rules with a sustain window to avoid flapping."""

from __future__ import annotations

from dataclasses import dataclass, field

OK = "ok"
WARNING = "warning"
CRITICAL = "critical"
UNKNOWN = "unknown"

_SEVERITY = {OK: 0, UNKNOWN: 1, WARNING: 2, CRITICAL: 3}


@dataclass(frozen=True)
class Rule:
    name: str
    metric: str
    warning: float
    critical: float
    sustain_samples: int = 1
    description: str = ""


@dataclass
class Alert:
    rule: str
    metric: str
    status: str
    value: float | None
    warning: float
    critical: float
    since: float | None
    consecutive: int
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "metric": self.metric,
            "status": self.status,
            "value": self.value,
            "warning": self.warning,
            "critical": self.critical,
            "since": self.since,
            "consecutive": self.consecutive,
            "description": self.description,
        }


@dataclass
class _RuleState:
    status: str = OK
    since: float | None = None
    consecutive: int = 0
    pending: str = OK


def default_rules(config) -> list:
    sustain = config.alert_sustain_samples
    return [
        Rule("cpu_high", "cpu_percent", config.cpu_warning, config.cpu_critical, sustain,
             "CPU utilization above threshold"),
        Rule("memory_high", "memory_percent", config.memory_warning, config.memory_critical, sustain,
             "Memory utilization above threshold"),
        Rule("disk_high", "disk_max_percent", config.disk_warning, config.disk_critical, sustain,
             "Fullest monitored disk above threshold"),
        Rule("load_high", "load1_per_cpu", config.load_warning_per_cpu, config.load_critical_per_cpu,
             sustain, "1-minute load per CPU above threshold"),
    ]


def _raw_status(rule: Rule, value: float | None) -> str:
    if value is None:
        return UNKNOWN
    if value >= rule.critical:
        return CRITICAL
    if value >= rule.warning:
        return WARNING
    return OK


class AlertEngine:
    """Escalation requires ``sustain_samples`` consecutive breaches.

    De-escalation is immediate once the value falls below the threshold,
    which keeps recovery signals fast while spikes do not page anyone.
    """

    def __init__(self, rules):
        self.rules = list(rules)
        self._states = {rule.name: _RuleState() for rule in self.rules}

    def evaluate(self, values: dict, now: float) -> list:
        alerts = []
        for rule in self.rules:
            value = values.get(rule.metric)
            state = self._states[rule.name]
            raw = _raw_status(rule, value)

            if raw == UNKNOWN:
                state.pending = UNKNOWN
                state.consecutive = 0
                if state.status != UNKNOWN:
                    state.status = UNKNOWN
                    state.since = now
            elif _SEVERITY[raw] > _SEVERITY[state.status] or (
                raw != OK and _SEVERITY[raw] >= _SEVERITY[state.pending]
            ):
                if raw == state.pending:
                    state.consecutive += 1
                else:
                    state.pending = raw
                    state.consecutive = 1
                if state.consecutive >= max(1, rule.sustain_samples):
                    if state.status != raw:
                        state.status = raw
                        state.since = now
            elif raw == state.status:
                state.pending = raw
                state.consecutive += 1
            else:
                # Value improved: de-escalate immediately.
                state.status = raw
                state.pending = raw
                state.consecutive = 1 if raw != OK else 0
                state.since = now if raw != OK else None

            alerts.append(
                Alert(
                    rule=rule.name,
                    metric=rule.metric,
                    status=state.status,
                    value=value,
                    warning=rule.warning,
                    critical=rule.critical,
                    since=state.since,
                    consecutive=state.consecutive,
                    description=rule.description,
                )
            )
        return alerts

    @staticmethod
    def worst_status(alerts) -> str:
        if not alerts:
            return OK
        return max((a.status for a in alerts), key=lambda s: _SEVERITY[s])
