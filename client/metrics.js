const status = document.querySelector("#metrics-status");
const activeClients = document.querySelector("#active-clients");
const clientBreakdown = document.querySelector("#client-breakdown");
const messagesPerSecond = document.querySelector("#messages-per-second");
const dispatchLatency = document.querySelector("#dispatch-latency");

async function refreshMetrics() {
  try {
    const response = await fetch("/api/metrics", { credentials: "same-origin" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    activeClients.textContent = String(data.active_clients ?? "—");
    clientBreakdown.textContent = `WebSocket: ${data.active_websocket_clients ?? "—"} · HTTP: ${data.active_http_clients ?? "—"}`;
    messagesPerSecond.textContent = Number(data.accepted_messages_per_second ?? 0).toFixed(1);
    dispatchLatency.textContent = data.average_dispatch_latency_ms == null
      ? "—"
      : `${Number(data.average_dispatch_latency_ms).toFixed(1)} ms`;
    status.textContent = `Live · updated ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    status.textContent = `Metrics unavailable: ${error.message}`;
  }
}

refreshMetrics();
setInterval(refreshMetrics, 1000);
