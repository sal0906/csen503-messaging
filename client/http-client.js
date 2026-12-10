export function createHttpClient() {
  let activeRun = null;

  function sendError(statusCode, bodyText) {
    if (statusCode >= 500) return `Server error (${statusCode}). Please try again.`;
    let payload, parsed = false;
    try { payload = JSON.parse(bodyText); parsed = true; } catch {}
    const detail = value => {
      if (typeof value === "string") return value.trim();
      if (Array.isArray(value)) return value.map(detail).filter(Boolean).join("; ");
      if (!value || typeof value !== "object") return "";
      if (typeof value.msg === "string") {
        const location = Array.isArray(value.loc) ? value.loc.filter(part => !["body", "query", "path"].includes(part)).join(".") : "";
        return location ? `${location}: ${value.msg}` : value.msg;
      }
      for (const key of ["detail", "error", "message"]) { const message = detail(value[key]); if (message) return message; }
      return "";
    };
    let message = detail(payload);
    if (!message && !parsed && bodyText && !/^[\s]*[\[{]/.test(bodyText) && !/<(?:!doctype|html|body)\b/i.test(bodyText) && !/(?:traceback|stack trace|internal server error)/i.test(bodyText)) message = bodyText.trim();
    if (!message || message.length > 500) return `Request failed (HTTP ${statusCode})`;
    return `${message} (HTTP ${statusCode})`;
  }

  function disconnect() {
    const run = activeRun;
    if (!run) return;
    activeRun = null;
    run.controller.abort();
    if (run.retryTimer !== null) {
      clearTimeout(run.retryTimer);
      run.retryTimer = null;
      const resume = run.retryWaitResolve;
      run.retryWaitResolve = null;
      resume?.();
    }
  }

  function waitBeforeRetry(run, delay) {
    return new Promise(resolve => {
      run.retryWaitResolve = resolve;
      run.retryTimer = setTimeout(() => {
        run.retryTimer = null;
        run.retryWaitResolve = null;
        resolve();
      }, delay);
    });
  }

  async function pollLoop(run) {
    let retryAttempt = 0;
    while (activeRun === run) {
      try {
        const response = await fetch(`/api/messages?after=${encodeURIComponent(run.config.getCursor())}&timeout=5`, {
          credentials: "same-origin",
          headers: { "X-Client-ID": run.config.clientId },
          signal: run.controller.signal
        });
        if (activeRun !== run) return;
        if (response.status === 401) {
          run.config.onStatus("unauthorized");
          disconnect();
          return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (activeRun !== run) return;
        run.config.onBatch(data.messages);
        run.config.onStatus("connected");
        retryAttempt = 0;
      } catch (error) {
        if (activeRun !== run || error.name === "AbortError") return;
        run.config.onStatus("reconnecting");
        const delay = Math.min(500 * (2 ** retryAttempt), 8000);
        retryAttempt += 1;
        await waitBeforeRetry(run, delay);
      }
    }
  }

  return {
    connect(options) {
      disconnect();
      const run = { config: options, controller: new AbortController(), retryTimer: null, retryWaitResolve: null };
      activeRun = run;
      options.onStatus("connecting");
      void pollLoop(run);
    },
    async send(payload) {
      const run = activeRun;
      if (!run) throw new Error("HTTP client is not connected");
      const response = await fetch("/api/messages", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Client-ID": run.config.clientId },
        body: JSON.stringify(payload)
      });
      if (response.status === 401) {
        if (activeRun === run) {
          run.config.onStatus("unauthorized");
          disconnect();
        }
        const error = new Error("Session expired");
        error.statusCode = 401;
        throw error;
      }
      if (!response.ok) {
        const error = new Error(sendError(response.status, await response.text().catch(() => "")));
        error.statusCode = response.status;
        error.permanent = [403, 404, 422].includes(response.status);
        throw error;
      }
      return response.json();
    },
    disconnect
  };
}
