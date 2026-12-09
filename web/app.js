"use strict";

// Dashboard for infra-observavel. Vanilla JS, SVG charts, no dependencies.
// When the API is unreachable (for example on a static GitHub Pages demo),
// the page falls back to clearly labelled simulated data.

const REFRESH_MS = 5000;
const HISTORY_WINDOW = 600;

const state = {
  demo: false,
  demoTick: 0,
  demoSeries: { cpu_percent: [], memory_percent: [], disk_max_percent: [], load1_per_cpu: [] },
};

function el(id) { return document.getElementById(id); }

function fmtPercent(value) {
  return value === null || value === undefined ? "n/a" : value.toFixed(1) + "%";
}

function fmtBytes(bytes) {
  if (bytes === null || bytes === undefined) return "n/a";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return value.toFixed(1) + " " + units[unit];
}

function fmtUptime(seconds) {
  if (seconds === null || seconds === undefined) return "n/a";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return days + "d " + hours + "h " + minutes + "m";
}

function barClass(percent, warn, crit) {
  if (percent >= crit) return "crit";
  if (percent >= warn) return "warn";
  return "";
}

function setCard(prefix, value, display, warn, crit, scaleMax) {
  el(prefix + "-value").textContent = display;
  const bar = el(prefix + "-bar");
  const pct = value === null || value === undefined ? 0 : Math.min(100, (value / scaleMax) * 100);
  bar.style.width = pct + "%";
  bar.className = barClass(value || 0, warn, crit);
}

function drawChart(svgId, points, maxValue) {
  const svg = el(svgId);
  if (!points.length) { svg.innerHTML = ""; return; }
  const width = 300;
  const height = 64;
  const max = maxValue || Math.max(...points.map((p) => p.value), 1);
  const stepX = points.length > 1 ? width / (points.length - 1) : width;
  const coords = points.map((p, i) => {
    const x = (i * stepX).toFixed(1);
    const y = (height - (p.value / max) * (height - 6) - 3).toFixed(1);
    return x + "," + y;
  });
  const area = "0," + height + " " + coords.join(" ") + " " + width + "," + height;
  svg.innerHTML =
    '<polygon class="area" points="' + area + '"></polygon>' +
    '<polyline points="' + coords.join(" ") + '"></polyline>';
}

function statsText(stats) {
  if (!stats || !stats.count) return "no samples in window";
  return "avg " + stats.avg + " · p95 " + stats.p95 + " · max " + stats.max + " · " + stats.count + " samples";
}

function renderAlerts(alerts) {
  const body = el("alerts-body");
  body.innerHTML = alerts.map((a) =>
    "<tr><td>" + a.rule + "</td>" +
    '<td class="status-' + a.status + '">' + a.status + "</td>" +
    "<td>" + (a.value === null ? "n/a" : a.value) + "</td>" +
    "<td>" + a.warning + " / " + a.critical + "</td></tr>"
  ).join("");
}

function renderHealth(health) {
  const badge = el("health-badge");
  badge.textContent = health.status;
  badge.className = "badge badge-" + health.status;
  el("health-body").innerHTML = health.checks.map((c) =>
    "<tr><td>" + c.name + "</td>" +
    '<td class="status-' + c.status + '">' + c.status + "</td>" +
    "<td>" + c.detail + "</td></tr>"
  ).join("");
}

function renderSystem(system, snapshot) {
  const rows = [
    ["Hostname", system.hostname],
    ["Platform", system.platform],
    ["CPUs", system.cpu_count],
    ["Uptime", fmtUptime(snapshot.uptime_seconds)],
    ["Processes", snapshot.process_count],
    ["Memory", fmtBytes(snapshot.memory_used_bytes) + " / " + fmtBytes(snapshot.memory_total_bytes)],
    ["Network RX", fmtBytes(snapshot.network_rx_bytes)],
    ["Network TX", fmtBytes(snapshot.network_tx_bytes)],
    ["Exporter", "v" + system.exporter_version],
  ];
  el("system-list").innerHTML = rows.map(([k, v]) => "<dt>" + k + "</dt><dd>" + v + "</dd>").join("");
  el("disks-body").innerHTML = snapshot.disks.map((d) =>
    "<tr><td>" + d.mount + "</td><td>" + fmtPercent(d.percent) + "</td><td>" + fmtBytes(d.free_bytes) + "</td></tr>"
  ).join("");
}

function renderSnapshot(snapshot, alerts, health, system) {
  setCard("cpu", snapshot.cpu_percent, fmtPercent(snapshot.cpu_percent), 80, 95, 100);
  setCard("memory", snapshot.memory_percent, fmtPercent(snapshot.memory_percent), 85, 95, 100);
  setCard("disk", snapshot.disk_max_percent, fmtPercent(snapshot.disk_max_percent), 80, 90, 100);
  const load = snapshot.load1_per_cpu;
  setCard("load", load, load === null ? "n/a" : load.toFixed(2), 1, 2, 2);
  renderAlerts(alerts);
  renderHealth(health);
  renderSystem(system, snapshot);
  el("updated-at").textContent = "updated " + new Date(snapshot.timestamp * 1000).toLocaleTimeString();
}

async function fetchJson(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok && response.status !== 503) throw new Error(path + " -> " + response.status);
  return response.json();
}

async function refreshLive() {
  const [metrics, system] = await Promise.all([
    fetchJson("/api/v1/metrics"),
    fetchJson("/api/v1/system"),
  ]);
  renderSnapshot(metrics.snapshot, metrics.alerts, metrics.health, system);
  const charts = [
    ["cpu", "cpu_percent", 100],
    ["memory", "memory_percent", 100],
    ["disk", "disk_max_percent", 100],
    ["load", "load1_per_cpu", null],
  ];
  for (const [prefix, metric, max] of charts) {
    const history = await fetchJson("/api/v1/history?metric=" + metric + "&window=" + HISTORY_WINDOW);
    drawChart(prefix + "-chart", history.points, max);
    el(prefix + "-stats").textContent = statsText(history.stats);
  }
}

// --- Demo fallback (static hosting without the API) ---

function demoValue(base, amplitude, tick, phase) {
  return Math.max(0, base + Math.sin(tick / 6 + phase) * amplitude + Math.sin(tick / 2.3 + phase * 2) * amplitude * 0.3);
}

function refreshDemo() {
  state.demoTick += 1;
  const t = state.demoTick;
  const cpu = demoValue(42, 18, t, 0);
  const memory = demoValue(61, 6, t, 1.7);
  const disk = 57.4;
  const load = demoValue(0.55, 0.25, t, 0.6);
  const now = Date.now() / 1000;
  const series = state.demoSeries;
  series.cpu_percent.push({ timestamp: now, value: cpu });
  series.memory_percent.push({ timestamp: now, value: memory });
  series.disk_max_percent.push({ timestamp: now, value: disk });
  series.load1_per_cpu.push({ timestamp: now, value: load });
  for (const key of Object.keys(series)) {
    if (series[key].length > 60) series[key].shift();
  }
  const snapshot = {
    timestamp: now,
    cpu_percent: cpu,
    cpu_count: 4,
    load1_per_cpu: load,
    memory_percent: memory,
    memory_used_bytes: 10.2 * 1024 ** 3,
    memory_total_bytes: 16 * 1024 ** 3,
    disk_max_percent: disk,
    disks: [{ mount: "/", percent: disk, free_bytes: 182 * 1024 ** 3 }],
    uptime_seconds: 86400 * 3 + t * 5,
    process_count: 214,
    network_rx_bytes: 4.8 * 1024 ** 3,
    network_tx_bytes: 1.9 * 1024 ** 3,
  };
  const alerts = [
    { rule: "cpu_high", status: "ok", value: cpu.toFixed(1), warning: 80, critical: 95 },
    { rule: "memory_high", status: "ok", value: memory.toFixed(1), warning: 85, critical: 95 },
    { rule: "disk_high", status: "ok", value: disk, warning: 80, critical: 90 },
    { rule: "load_high", status: "ok", value: load.toFixed(2), warning: 1, critical: 2 },
  ];
  const health = {
    status: "healthy",
    checks: [
      { name: "collector", status: "healthy", detail: "simulated sample" },
      { name: "cpu", status: "healthy", detail: "cpu at " + cpu.toFixed(1) + "%" },
      { name: "memory", status: "healthy", detail: "memory at " + memory.toFixed(1) + "%" },
      { name: "disk", status: "healthy", detail: "disk at " + disk + "%" },
    ],
  };
  const system = { hostname: "demo-host", platform: "static demo", cpu_count: 4, exporter_version: "demo" };
  renderSnapshot(snapshot, alerts, health, system);
  drawChart("cpu-chart", series.cpu_percent, 100);
  drawChart("memory-chart", series.memory_percent, 100);
  drawChart("disk-chart", series.disk_max_percent, 100);
  drawChart("load-chart", series.load1_per_cpu, null);
  for (const prefix of ["cpu", "memory", "disk", "load"]) {
    el(prefix + "-stats").textContent = "simulated series";
  }
}

async function refresh() {
  if (state.demo) { refreshDemo(); return; }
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
