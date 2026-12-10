"use strict";

// Operations-desk dashboard for infra-observavel. Vanilla JS, no
// dependencies. Live mode reads the JSON API; when the API is
// unreachable (static hosting such as GitHub Pages) it switches to
// clearly labelled simulated data, including example notifications.

const REFRESH_MS = 5000;
const HISTORY_WINDOW = 600;
const METRIC_LABELS = {
  cpu_percent: "CPU %",
  memory_percent: "Memory %",
  disk_max_percent: "Disk %",
  load1_per_cpu: "Load / CPU",
  swap_percent: "Swap %",
  process_count: "Processes",
};

const state = {
  demo: false,
  metric: "cpu_percent",
  demoSeries: null,
  demoTick: 0,
};

function el(id) {
  return document.getElementById(id);
}

function fmt(value, digits) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(digits === undefined ? 1 : digits);
}

function fmtBytes(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let value = Number(bytes);
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return value.toFixed(unit === 0 ? 0 : 1) + " " + units[unit];
}

function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.floor(Number(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return d + "d " + h + "h";
  if (h > 0) return h + "h " + m + "m";
  return m + "m " + (s % 60) + "s";
}

function fmtTime(epochSeconds) {
  if (!epochSeconds) return "—";
  return new Date(epochSeconds * 1000).toLocaleTimeString();
}

function escapeHtml(text) {
  return String(text === null || text === undefined ? "" : text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setGauge(prefix, percent, valueText, detailText, status) {
  const arc = el(prefix + "-arc");
  const clamped = Math.max(0, Math.min(100, percent === null || percent === undefined ? 0 : percent));
  arc.style.strokeDashoffset = String(100 - clamped);
  arc.classList.toggle("is-warning", status === "warning");
  arc.classList.toggle("is-critical", status === "critical");
  el(prefix + "-value").textContent = valueText;
  el(prefix + "-detail").textContent = detailText;
}

function gaugeStatus(value, warning, critical) {
  if (value === null || value === undefined) return "unknown";
  if (value >= critical) return "critical";
  if (value >= warning) return "warning";
  return "ok";
}

function renderSnapshot(snapshot, alerts, health, system) {
  const byRule = {};
  for (const alert of alerts || []) byRule[alert.rule] = alert;

  setGauge(
    "cpu",
    snapshot.cpu_percent,
    fmt(snapshot.cpu_percent, 0),
    snapshot.cpu_count + " CPUs · load " + fmt(snapshot.load1, 2) + " / " + fmt(snapshot.load5, 2) + " / " + fmt(snapshot.load15, 2),
    byRule.cpu_high ? byRule.cpu_high.status : gaugeStatus(snapshot.cpu_percent, 80, 95)
  );
  setGauge(
    "memory",
    snapshot.memory_percent,
    fmt(snapshot.memory_percent, 0),
    fmtBytes(snapshot.memory_used_bytes) + " of " + fmtBytes(snapshot.memory_total_bytes) + " · swap " + fmt(snapshot.swap_percent, 0) + "%",
    byRule.memory_high ? byRule.memory_high.status : gaugeStatus(snapshot.memory_percent, 85, 95)
  );
  const fullest = (snapshot.disks || []).slice().sort((a, b) => b.percent - a.percent)[0];
  setGauge(
    "disk",
    snapshot.disk_max_percent,
    fmt(snapshot.disk_max_percent, 0),
    fullest ? fullest.mount + " · " + fmtBytes(fullest.free_bytes) + " free" : "no disk data",
    byRule.disk_high ? byRule.disk_high.status : gaugeStatus(snapshot.disk_max_percent, 80, 90)
  );
  const load = snapshot.load1_per_cpu;
  setGauge(
    "load",
    load === null || load === undefined ? null : (load / 3) * 100,
    fmt(load, 2),
    "load1 " + fmt(snapshot.load1, 2) + " across " + snapshot.cpu_count + " CPUs",
    byRule.load_high ? byRule.load_high.status : gaugeStatus(load, 1, 2)
  );

  renderStatus(snapshot, alerts, health);
  renderHealth(health);
  renderIncidents(alerts);
  renderSystem(snapshot, system);
  el("updated-at").textContent = "updated " + fmtTime(snapshot.timestamp);
}

function renderStatus(snapshot, alerts, health) {
  const strip = el("status-strip");
  const status = health && health.status ? health.status : "unknown";
  strip.classList.toggle("is-degraded", status === "degraded");
  strip.classList.toggle("is-unhealthy", status === "unhealthy");
  el("overall-status").textContent =
    status === "healthy" ? "All systems healthy" : status === "degraded" ? "Degraded" : status === "unhealthy" ? "Unhealthy" : "Status unknown";
  const firing = (alerts || []).filter((a) => a.status === "warning" || a.status === "critical");
  el("status-summary").textContent =
    firing.length === 0
      ? "no alert rule is firing · host up " + fmtDuration(snapshot.uptime_seconds)
      : firing.length + " rule(s) firing: " + firing.map((a) => a.rule + " (" + a.status + ")").join(", ");
  el("meta-mode").textContent = state.demo ? "demo" : "live";
}

function renderHealth(health) {
  const checks = (health && health.checks) || [];
  const marks = { healthy: "✓", degraded: "!", unhealthy: "×" };
  el("health-summary").textContent = health ? "overall: " + health.status : "—";
  el("health-list").innerHTML = checks
    .map(
      (check) =>
        '<li class="check is-' + escapeHtml(check.status) + '">' +
        '<span class="check-mark">' + (marks[check.status] || "?") + "</span>" +
        '<span class="check-name">' + escapeHtml(check.name) + "</span>" +
        '<span class="check-detail mono">' + escapeHtml(check.detail) + "</span></li>"
    )
    .join("");
}

function renderIncidents(alerts) {
  const list = alerts || [];
  const firing = list.filter((a) => a.status === "warning" || a.status === "critical").length;
  el("incidents-summary").textContent = firing === 0 ? "all rules within thresholds" : firing + " of " + list.length + " rules firing";
  el("incidents-list").innerHTML = list
    .map((alert) => {
      const value = alert.value === null || alert.value === undefined ? "—" : fmt(alert.value, alert.metric === "load1_per_cpu" ? 2 : 1);
      const since = alert.since ? "since " + fmtTime(alert.since) : "within thresholds";
      return (
        '<article class="incident is-' + escapeHtml(alert.status) + '">' +
        '<div class="incident-head"><span class="incident-rule">' + escapeHtml(alert.rule) + "</span>" +
        '<span class="incident-status">' + escapeHtml(alert.status) + "</span></div>" +
        '<p class="incident-value">' + value + "</p>" +
        '<p class="incident-desc">' + escapeHtml(alert.description || alert.metric) + "</p>" +
        '<p class="incident-meta mono">metric ' + escapeHtml(alert.metric) + " · warn " + alert.warning + " · crit " + alert.critical + " · " + since + "</p></article>"
      );
    })
    .join("");
}

function inventoryItem(label, value) {
  return "<div><dt>" + escapeHtml(label) + "</dt><dd>" + escapeHtml(value) + "</dd></div>";
}

function renderSystem(snapshot, system) {
  system = system || {};
  el("meta-hostname").textContent = system.hostname || "—";
  el("meta-version").textContent = system.exporter_version ? "v" + system.exporter_version : "—";
  el("system-grid").innerHTML = [
    inventoryItem("Hostname", system.hostname || "—"),
    inventoryItem("Platform", system.platform || "—"),
    inventoryItem("Python", system.python_version || "—"),
    inventoryItem("CPUs", snapshot.cpu_count),
    inventoryItem("Processes", snapshot.process_count === null ? "—" : snapshot.process_count),
    inventoryItem("Host uptime", fmtDuration(snapshot.uptime_seconds)),
    inventoryItem("Network RX", fmtBytes(snapshot.network_rx_bytes)),
    inventoryItem("Network TX", fmtBytes(snapshot.network_tx_bytes)),
    inventoryItem("Swap", fmt(snapshot.swap_percent, 1) + "% of " + fmtBytes(snapshot.swap_total_bytes)),
    inventoryItem("Sample interval", system.sample_interval_seconds ? system.sample_interval_seconds + "s" : "—"),
    inventoryItem("Exporter started", system.started_at ? fmtTime(system.started_at) : "—"),
    inventoryItem("Disk paths", (system.disk_paths || []).join(", ") || "—"),
  ].join("");
  const disks = snapshot.disks || [];
  el("disks-body").innerHTML = disks.length
    ? disks
        .map(
          (disk) =>
            "<tr><td>" + escapeHtml(disk.mount) + "</td><td>" + fmt(disk.percent, 1) + "%</td><td>" + fmtBytes(disk.free_bytes) + "</td><td>" + fmtBytes(disk.total_bytes) + "</td></tr>"
        )
        .join("")
    : '<tr><td colspan="4" class="muted">No disk data</td></tr>';
}

function renderNotifications(notifications) {
  const list = notifications || [];
  el("notifications-summary").textContent = list.length ? list.length + " notification(s), newest first" : "webhook timeline";
  el("notifications-empty").hidden = list.length > 0;
  el("notifications-list").innerHTML = list
    .map((n) => {
      const labels = n.labels || {};
      const annotations = n.annotations || {};
      const severity = labels.severity || "";
      const received = n.received_at ? new Date(n.received_at).toLocaleString() : "—";
      const summary = annotations.summary || annotations.description || "";
      return (
        '<li class="is-' + escapeHtml(n.status || "") + '">' +
        '<div class="notif-head"><span class="notif-name">' + escapeHtml(labels.alertname || "alert") + "</span>" +
        (severity ? '<span class="notif-severity' + (severity === "critical" ? " is-critical" : "") + '">' + escapeHtml(severity) + "</span>" : "") +
        '<span class="notif-status">' + escapeHtml(n.status || "") + "</span></div>" +
        (summary ? '<p class="notif-summary">' + escapeHtml(summary) + "</p>" : "") +
        '<p class="notif-meta mono">received ' + escapeHtml(received) +
        (n.starts_at ? " · started " + escapeHtml(new Date(n.starts_at).toLocaleString()) : "") +
        (labels.instance ? " · " + escapeHtml(labels.instance) : "") +
        (n.fingerprint ? " · fp " + escapeHtml(String(n.fingerprint).slice(0, 10)) : "") +
        "</p></li>"
      );
    })
    .join("");
}

function drawChart(points, metric) {
  const canvas = el("history-chart");
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  const padL = 46;
  const padR = 12;
  const padT = 14;
  const padB = 26;
  ctx.clearRect(0, 0, width, height);

  const values = points.map((p) => p.value);
  const isPercent = metric.endsWith("_percent");
  const max = isPercent ? 100 : Math.max(1, ...values) * 1.15;
  const min = 0;

  ctx.font = "11px ui-monospace, Menlo, Consolas, monospace";
  ctx.strokeStyle = "rgba(22,50,79,0.18)";
  ctx.fillStyle = "#6b7a89";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i += 1) {
    const y = padT + ((height - padT - padB) * i) / 4;
    const value = max - ((max - min) * i) / 4;
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(width - padR, y);
    ctx.stroke();
    ctx.fillText(value.toFixed(isPercent ? 0 : 1), 6, y + 3);
  }
  ctx.fillText(METRIC_LABELS[metric] || metric, padL, height - 8);

  if (points.length < 2) {
    ctx.fillStyle = "#16324f";
    ctx.fillText("collecting samples…", padL + 8, padT + 20);
    return;
  }

  const t0 = points[0].timestamp;
  const t1 = points[points.length - 1].timestamp || t0 + 1;
  const x = (ts) => padL + ((ts - t0) / Math.max(1, t1 - t0)) * (width - padL - padR);
  const y = (v) => padT + (1 - (v - min) / (max - min)) * (height - padT - padB);

  ctx.beginPath();
  points.forEach((p, i) => (i === 0 ? ctx.moveTo(x(p.timestamp), y(p.value)) : ctx.lineTo(x(p.timestamp), y(p.value))));
  ctx.strokeStyle = "#16324f";
  ctx.lineWidth = 2;
  ctx.stroke();

  ctx.lineTo(x(t1), height - padB);
  ctx.lineTo(x(t0), height - padB);
  ctx.closePath();
  ctx.fillStyle = "rgba(23,126,112,0.16)";
  ctx.fill();

  const last = points[points.length - 1];
  ctx.beginPath();
  ctx.arc(x(last.timestamp), y(last.value), 4, 0, Math.PI * 2);
  ctx.fillStyle = "#e05d2a";
  ctx.fill();
  ctx.strokeStyle = "#16324f";
  ctx.stroke();
}

function renderStats(stats, metric) {
  if (!stats || !stats.count) {
    el("chart-stats").textContent = "no samples in window yet";
    return;
  }
  el("chart-stats").textContent =
    (METRIC_LABELS[metric] || metric) +
    " · last " + fmt(stats.last, 2) +
    " · avg " + fmt(stats.avg, 2) +
    " · p95 " + fmt(stats.p95, 2) +
    " · min " + fmt(stats.min, 2) +
    " · max " + fmt(stats.max, 2) +
    " · " + stats.count + " samples / " + HISTORY_WINDOW + "s";
}

async function fetchJson(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(path + " -> " + response.status);
  return response.json();
}

async function refreshLive() {
  const [metrics, system, history, notifications] = await Promise.all([
    fetchJson("/api/v1/metrics"),
    fetchJson("/api/v1/system"),
    fetchJson("/api/v1/history?metric=" + encodeURIComponent(state.metric) + "&window=" + HISTORY_WINDOW),
    fetchJson("/api/v1/alerts/notifications").catch(() => ({ notifications: [] })),
  ]);
  renderSnapshot(metrics.snapshot, metrics.alerts, metrics.health, system);
  drawChart(history.points || [], state.metric);
  renderStats(history.stats, state.metric);
  renderNotifications(notifications.notifications || []);
}

/* --- demo fallback (static hosting) --- */

function demoSeedSeries() {
  const now = Date.now() / 1000;
  const series = {};
  const shapes = {
    cpu_percent: [42, 14],
    memory_percent: [57, 5],
    disk_max_percent: [63, 0.4],
    load1_per_cpu: [0.42, 0.18],
    swap_percent: [4, 1.5],
    process_count: [214, 9],
  };
  for (const metric of Object.keys(shapes)) {
    const [base, swing] = shapes[metric];
    series[metric] = [];
    for (let i = 0; i < 90; i += 1) {
      const wave = Math.sin(i / 9) * swing + Math.sin(i / 3.7) * swing * 0.35;
      series[metric].push({ timestamp: now - (90 - i) * 5, value: Math.max(0, base + wave) });
    }
  }
  return series;
}

function demoStats(points) {
  const values = points.map((p) => p.value).slice().sort((a, b) => a - b);
  if (!values.length) return { count: 0 };
  const sum = values.reduce((a, b) => a + b, 0);
  return {
    count: values.length,
    min: values[0],
    max: values[values.length - 1],
    avg: sum / values.length,
    p95: values[Math.floor(values.length * 0.95)],
    last: points[points.length - 1].value,
  };
}

function refreshDemo() {
  if (!state.demoSeries) state.demoSeries = demoSeedSeries();
  state.demoTick += 1;
  const now = Date.now() / 1000;
  const last = {};
  for (const metric of Object.keys(state.demoSeries)) {
    const series = state.demoSeries[metric];
    const previous = series[series.length - 1].value;
    const drift = Math.sin(state.demoTick / 6) * (metric === "load1_per_cpu" ? 0.04 : 1.6);
    const next = Math.max(0, previous + drift + (Math.random() - 0.5) * (metric === "load1_per_cpu" ? 0.03 : 1.2));
    series.push({ timestamp: now, value: next });
    if (series.length > 140) series.shift();
    last[metric] = next;
  }

  const snapshot = {
    timestamp: now,
    cpu_percent: last.cpu_percent,
    cpu_count: 4,
    load1: last.load1_per_cpu * 4,
    load5: last.load1_per_cpu * 3.8,
    load15: last.load1_per_cpu * 3.6,
    load1_per_cpu: last.load1_per_cpu,
    memory_percent: last.memory_percent,
    memory_used_bytes: (16 * 1024 ** 3 * last.memory_percent) / 100,
    memory_total_bytes: 16 * 1024 ** 3,
    swap_percent: last.swap_percent,
    swap_total_bytes: 2 * 1024 ** 3,
    disk_max_percent: last.disk_max_percent,
    disks: [{ mount: "/", percent: last.disk_max_percent, free_bytes: 182 * 1024 ** 3, total_bytes: 500 * 1024 ** 3 }],
    uptime_seconds: 86400 * 3 + state.demoTick * 5,
    process_count: Math.round(last.process_count),
    network_rx_bytes: 4.8 * 1024 ** 3 + state.demoTick * 220000,
    network_tx_bytes: 1.9 * 1024 ** 3 + state.demoTick * 90000,
  };
  const alerts = [
    { rule: "cpu_high", metric: "cpu_percent", status: gaugeStatus(snapshot.cpu_percent, 80, 95), value: snapshot.cpu_percent, warning: 80, critical: 95, since: null, description: "CPU utilization above threshold (simulated)" },
    { rule: "memory_high", metric: "memory_percent", status: gaugeStatus(snapshot.memory_percent, 85, 95), value: snapshot.memory_percent, warning: 85, critical: 95, since: null, description: "Memory utilization above threshold (simulated)" },
    { rule: "disk_high", metric: "disk_max_percent", status: gaugeStatus(snapshot.disk_max_percent, 80, 90), value: snapshot.disk_max_percent, warning: 80, critical: 90, since: null, description: "Fullest monitored disk above threshold (simulated)" },
    { rule: "load_high", metric: "load1_per_cpu", status: gaugeStatus(snapshot.load1_per_cpu, 1, 2), value: snapshot.load1_per_cpu, warning: 1, critical: 2, since: null, description: "1-minute load per CPU above threshold (simulated)" },
  ];
  const health = {
    status: "healthy",
    checks: [
      { name: "collector", status: "healthy", detail: "simulated sample" },
      { name: "cpu", status: "healthy", detail: "cpu at " + fmt(snapshot.cpu_percent) + "%" },
      { name: "memory", status: "healthy", detail: "memory at " + fmt(snapshot.memory_percent) + "%" },
      { name: "disk", status: "healthy", detail: "disk at " + fmt(snapshot.disk_max_percent) + "%" },
    ],
  };
  const system = {
    hostname: "demo-host",
    platform: "static demo (simulated)",
    python_version: "—",
    exporter_version: "demo",
    started_at: now - 3600,
    sample_interval_seconds: 5,
    disk_paths: ["/"],
  };
  renderSnapshot(snapshot, alerts, health, system);
  const points = state.demoSeries[state.metric];
  drawChart(points, state.metric);
  renderStats(demoStats(points), state.metric);
  renderNotifications([
    {
      fingerprint: "demo-fp-0001",
      status: "resolved",
      labels: { alertname: "HighCpuWarning", severity: "warning", instance: "demo-host:8080" },
      annotations: { summary: "Example notification: CPU utilization above 80% (simulated)" },
      starts_at: new Date((now - 1800) * 1000).toISOString(),
      received_at: new Date((now - 240) * 1000).toISOString(),
    },
    {
      fingerprint: "demo-fp-0002",
      status: "firing",
      labels: { alertname: "DiskFillingUp", severity: "warning", instance: "demo-host:8080" },
      annotations: { summary: "Example notification: disk / above 80% (simulated)" },
      starts_at: new Date((now - 900) * 1000).toISOString(),
      received_at: new Date((now - 120) * 1000).toISOString(),
    },
  ]);
}

/* --- wiring --- */

el("metric-tabs").addEventListener("click", (event) => {
  const button = event.target.closest(".tab");
  if (!button) return;
  state.metric = button.dataset.metric;
  for (const tab of el("metric-tabs").querySelectorAll(".tab")) {
    tab.classList.toggle("is-active", tab === button);
  }
  refresh();
});

async function refresh() {
  if (state.demo) {
    refreshDemo();
    return;
  }
  try {
    await refreshLive();
  } catch (error) {
    state.demo = true;
    el("demo-badge").hidden = false;
    refreshDemo();
  }
}

refresh();
setInterval(refresh, REFRESH_MS);
