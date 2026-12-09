# infra-observavel

Infrastructure observability stack: a lightweight metrics exporter with threshold alerts, health checks, structured logs, a live dashboard, and a Docker Compose setup with Prometheus and Grafana.

The exporter is written in Python using only the standard library. It reads host metrics from Linux `/proc`, keeps a bounded in-memory time series, evaluates alert rules with a sustain window, and exposes the results as JSON, as a Prometheus scrape target, and through a vanilla JavaScript dashboard.

## Features

- **Metrics collection** — CPU utilization (computed from `/proc/stat` deltas), load average, memory and swap, disk usage per configured path, uptime, process count, and network throughput counters.
- **Time series history** — ring buffer per metric with windowed statistics (min, max, average, p95, last), bounded memory regardless of uptime.
- **Alert rules** — CPU, memory, disk, and load-per-CPU thresholds with warning/critical levels. Escalation requires consecutive breaching samples, so single spikes do not page anyone; recovery is immediate.
- **Health checks** — liveness, readiness, and a composite health report (collector freshness, CPU, memory, disk) with `healthy` / `degraded` / `unhealthy` states mapped to HTTP status codes.
- **Prometheus exposition** — text format 0.0.4 at `/metrics`, including per-mount disk gauges, network counters, alert status, and composite health.
- **Structured logging** — one JSON object per line, with alert and health transitions logged as events.
- **Dashboard** — dependency-free HTML/CSS/JS with SVG charts, alert table, and health panel, refreshed every 5 seconds. When the API is unreachable (static hosting), it switches to clearly labelled simulated data.
- **Docker Compose stack** — exporter, Prometheus (7-day retention), and Grafana with a provisioned datasource and a starter host-overview dashboard.
- **CLI** — `serve`, `snapshot` (JSON or Prometheus format), `check` (exit code 0 healthy, 1 degraded, 2 unhealthy), and `version`.

## Architecture

```mermaid
flowchart LR
    subgraph Host
        A["/proc/stat, meminfo,<br/>loadavg, net/dev"]
        B[Disk usage]
    end
    subgraph Exporter
        C[Collector thread]
        D[History ring buffer]
        E[Alert engine]
        F[Health evaluator]
        G[HTTP API]
    end
    subgraph Consumers
        H[Dashboard]
        I[Prometheus]
        J[Grafana]
        K[CLI check]
    end
    A --> C
    B --> C
    C --> D
    C --> E
    C --> F
    D --> G
    E --> G
    F --> G
    G --> H
    G --> I
    I --> J
    F --> K
```

## Quick start

### With Docker Compose (exporter + Prometheus + Grafana)

```bash
docker compose up --build
```

- Dashboard and API: http://localhost:8080
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (admin / admin — change the password outside local use)

### Without Docker

```bash
PYTHONPATH=src python -m infra_observavel serve --port 8080
```

Requires Python 3.11+. No third-party packages are needed at runtime.

## API

| Endpoint | Description |
| --- | --- |
| `GET /` | Dashboard |
| `GET /health` | Composite health report (200 healthy/degraded, 503 unhealthy) |
| `GET /health/live` | Liveness probe |
| `GET /health/ready` | Readiness probe (fresh sample available) |
| `GET /metrics` | Prometheus exposition |
| `GET /api/v1/metrics` | Latest snapshot, alerts, and health as JSON |
| `GET /api/v1/alerts` | Current alert states |
| `GET /api/v1/system` | Host and exporter information |
| `GET /api/v1/history?metric=cpu_percent&window=600` | Time series points and windowed statistics |
| `GET /api/v1/metrics/names` | Available history metric names |

Example:

```bash
curl -s localhost:8080/api/v1/metrics | python -m json.tool
curl -s localhost:8080/metrics | head -n 30
```

## Configuration

All settings come from environment variables with safe defaults; see `.env.example`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `INFRA_PORT` | `8080` | HTTP port |
| `INFRA_SAMPLE_INTERVAL` | `5` | Seconds between samples |
| `INFRA_HISTORY_CAPACITY` | `720` | Points kept per metric |
| `INFRA_DISK_PATHS` | `/` | Comma-separated paths to monitor |
| `INFRA_CPU_WARNING` / `INFRA_CPU_CRITICAL` | `80` / `95` | CPU percent thresholds |
| `INFRA_MEMORY_WARNING` / `INFRA_MEMORY_CRITICAL` | `85` / `95` | Memory percent thresholds |
| `INFRA_DISK_WARNING` / `INFRA_DISK_CRITICAL` | `80` / `90` | Disk percent thresholds |
| `INFRA_LOAD_WARNING_PER_CPU` / `INFRA_LOAD_CRITICAL_PER_CPU` | `1.0` / `2.0` | Load-per-CPU thresholds |
| `INFRA_ALERT_SUSTAIN_SAMPLES` | `2` | Consecutive breaches before escalation |
| `INFRA_STALE_AFTER_SECONDS` | `30` | Sample age that marks the collector unhealthy |

## Tests

```bash
python -m pip install pytest
python -m pytest -q
PYTHONPATH=src python scripts/smoke_check.py
```

The suite covers the `/proc` parsers with fixture data, CPU delta math, history windows and percentiles, alert escalation and recovery, health mapping, Prometheus formatting and label escaping, configuration parsing, structured logs, the HTTP API end to end, and the CLI exit-code contract.

## Project status

Stage 1 (this release): exporter core, alert engine, health checks, Prometheus exposition, dashboard, Docker Compose stack with Prometheus and Grafana provisioning, tests, and CI.

Stage 2 (planned): Prometheus alerting rules with Alertmanager routing, expanded Grafana dashboards, a static GitHub Pages demonstration, and profile integration.

## Notes and limits

- Metrics come from Linux `/proc`; on other platforms CPU and memory values are unavailable and health checks report that explicitly instead of failing.
- History is in memory by design. Prometheus is the long-term store in the Compose stack.
- The Grafana admin password in `docker-compose.yml` is a local-development default.

## License

MIT
