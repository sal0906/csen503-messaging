export function createWebSocketClient() {
  let socket, options, retryTimer, retryDelay = 500, stopped = true, syncing = false, syncQueued = false;
  const pendingSends = new Map();
  const acknowledgementTimeoutMs = 12000;
  function settlePending(id, error, message) {
    const pending = pendingSends.get(id);
    if (!pending) return false;
    pendingSends.delete(id);
    clearTimeout(pending.timeout);
    if (error) pending.reject(error);
    else pending.resolve(message);
    return true;
  }
  function rejectPendingSends() {
    for (const id of pendingSends.keys()) settlePending(id, new Error("Connection closed before message acknowledgement. Retry to send the same message."));
  }
  function serverError(frame) {
    const detail = frame.detail;
    let message = typeof detail === "string" ? detail.trim() : "";
    if (Array.isArray(detail)) {
      message = detail.map(item => {
        if (typeof item === "string") return item;
        if (!item || typeof item.msg !== "string") return "";
        const location = Array.isArray(item.loc) ? item.loc.filter(part => !["body", "query", "path"].includes(part)).join(".") : "";
        return location ? `${location}: ${item.msg}` : item.msg;
      }).filter(Boolean).join("; ");
    }
    const code = Number.isInteger(frame.code) ? frame.code : null;
    const error = new Error(`${message || "Message rejected"}${code === null ? "" : ` (HTTP ${code})`}`);
    error.statusCode = code;
    error.permanent = [403, 404, 422].includes(code);
    return error;
  }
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
        const settled = message && settlePending(message.client_message_id, null, message);
        if (settled) options.onAck?.(message);
      }
      else if (frame.type === "error" && typeof frame.client_message_id === "string") {
        settlePending(frame.client_message_id, serverError(frame));
      }
    };
    socket.onerror = () => options.onStatus("reconnecting");
    socket.onclose = event => {
      syncing = false;
      rejectPendingSends();
      if (event.code === 4401) { options.onStatus("unauthorized"); return; }
      if (!stopped) { options.onStatus("reconnecting"); retryTimer = setTimeout(open, retryDelay); retryDelay = Math.min(retryDelay * 2, 8000); }
    };
  }
  return {
    connect(value) { this.disconnect(); options = value; stopped = false; retryDelay = 500; options.onStatus("connecting"); open(); },
    send(payload) {
      if (!socket || socket.readyState !== WebSocket.OPEN) return Promise.reject(new Error("WebSocket is not connected"));
      return new Promise((resolve, reject) => {
        const id = payload.client_message_id;
        if (pendingSends.has(id)) { reject(new Error("A send with this client message ID is already pending.")); return; }
        const pending = { resolve, reject, timeout: null };
        pendingSends.set(id, pending);
        pending.timeout = setTimeout(() => {
          settlePending(id, new Error("No acknowledgement received. Retry to send the same message."));
        }, acknowledgementTimeoutMs);
        try { socket.send(JSON.stringify({ type: "send", message: payload })); }
        catch { settlePending(id, new Error("WebSocket is not connected")); }
      });
    },
    disconnect() { stopped = true; clearTimeout(retryTimer); rejectPendingSends(); if (socket) { socket.onclose = null; socket.close(); } socket = null; syncing = false; syncQueued = false; }
  };
}
