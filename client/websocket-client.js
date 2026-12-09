export function createWebSocketClient() {
  let socket, options, retryTimer, retryDelay = 500, stopped = true, syncing = false, syncQueued = false;
  const pendingSends = new Map();
  function sync() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (syncing) { syncQueued = true; return; }
    try {
      socket.send(JSON.stringify({ type: "sync", after: options.getCursor() }));
      syncing = true;
    } catch {
      // Keep synchronization pending; reconnect's onopen will request it again.
      syncing = false;
      syncQueued = true;
    }
  }
  function open() {
    if (stopped) return;
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${scheme}//${location.host}/ws?client_id=${encodeURIComponent(options.clientId)}`);
    socket.onopen = () => { retryDelay = 500; options.onStatus("connected"); if (syncQueued) syncQueued = false; sync(); };
    socket.onmessage = event => {
      let frame; try { frame = JSON.parse(event.data); } catch { return; }
      if (frame.type === "batch" && Array.isArray(frame.messages)) { options.onBatch(frame.messages); syncing = false; if (syncQueued) { syncQueued = false; sync(); } }
      else if (frame.type === "changed") sync();
      else if (frame.type === "ack") {
        const message = frame.message;
        const pending = pendingSends.get(message?.client_message_id);
        if (pending) { pendingSends.delete(message.client_message_id); pending.resolve(message); }
        options.onAck?.(message);
      }
    };
    socket.onerror = () => options.onStatus("reconnecting");
    socket.onclose = event => {
      syncing = false;
      for (const [id, pending] of pendingSends) { pendingSends.delete(id); pending.reject(new Error("Connection closed before message acknowledgement. Retry to send the same message.")); }
      if (event.code === 4401) { options.onStatus("unauthorized"); return; }
      if (!stopped) { options.onStatus("reconnecting"); retryTimer = setTimeout(open, retryDelay); retryDelay = Math.min(retryDelay * 2, 8000); }
    };
  }
  return {
    connect(value) { this.disconnect(); options = value; stopped = false; retryDelay = 500; options.onStatus("connecting"); open(); },
    send(payload) {
      if (!socket || socket.readyState !== WebSocket.OPEN) return Promise.reject(new Error("WebSocket is not connected"));
      return new Promise((resolve, reject) => {
        pendingSends.set(payload.client_message_id, { resolve, reject });
        try { socket.send(JSON.stringify({ type: "send", message: payload })); }
        catch { pendingSends.delete(payload.client_message_id); reject(new Error("WebSocket is not connected")); }
      });
    },
    disconnect() { stopped = true; clearTimeout(retryTimer); if (socket) { socket.onclose = null; socket.close(); } socket = null; syncing = false; syncQueued = false; }
  };
}
