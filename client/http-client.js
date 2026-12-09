export function createHttpClient() {
  let running = false;
  let controller;
  let config;
  async function pollLoop() {
    while (running) {
      try {
        const response = await fetch(`/api/messages?after=${encodeURIComponent(config.getCursor())}&timeout=5`, { credentials: "same-origin", headers: { "X-Client-ID": config.clientId }, signal: controller.signal });
        if (response.status === 401) { config.onStatus("unauthorized"); disconnect(); return; }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        config.onBatch(data.messages);
        config.onStatus("connected");
      } catch (error) {
        if (!running || error.name === "AbortError") return;
        config.onStatus("reconnecting");
        await new Promise(resolve => setTimeout(resolve, 700));
      }
    }
  }
  function disconnect() { running = false; controller?.abort(); }
  return {
    connect(options) { disconnect(); config = options; controller = new AbortController(); running = true; config.onStatus("connecting"); void pollLoop(); },
    async send(payload) {
      const response = await fetch("/api/messages", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Client-ID": config.clientId }, body: JSON.stringify(payload) });
      if (response.status === 401) { config.onStatus("unauthorized"); disconnect(); throw new Error("Session expired"); }
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    },
    disconnect
  };
}
