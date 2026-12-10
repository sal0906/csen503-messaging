import { createHttpClient } from "/http-client.js";
import { createWebSocketClient } from "/websocket-client.js";

const $ = selector => document.querySelector(selector);
const state = { user: null, conversations: [], selectedId: null, cursor: 0, seen: new Set(), messages: new Map(), failedMessages: new Map(), confirmedClientMessageIds: new Set(), noticeMessageId: null, userNames: new Map(), adapter: null, mode: "ws", registering: false, logoutPending: false, viewRevision: 0, clientId: sessionStorage.getItem("client_instance_id") };
const unknownConversationIds = new Set();
let conversationRefreshPromise = null;
let unknownConversationVersion = 0;
let conversationRequest = null;
let usersRequest = null;
let listRefreshTimer = null;
let listRefreshPromise = null;
let renderedConversationId = null;
let adapterGeneration = 0;
const renderedMessageElements = new Map();
if (!state.clientId) { state.clientId = cryptoUuid(); sessionStorage.setItem("client_instance_id", state.clientId); }
function cryptoUuid() { const bytes = new Uint8Array(16); crypto.getRandomValues(bytes); bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128; const h = [...bytes].map(x => x.toString(16).padStart(2, "0")).join(""); return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`; }
function notice(text = "", failedMessageId = null) { state.noticeMessageId = failedMessageId; $("#notice").textContent = text; }
function formatErrorDetail(value) {
  if (typeof value === "string") return value.trim();
  if (Array.isArray(value)) return value.map(formatErrorDetail).filter(Boolean).join("; ");
  if (!value || typeof value !== "object") return "";
  if (typeof value.msg === "string") {
    const location = Array.isArray(value.loc) ? value.loc.filter(part => !["body", "query", "path"].includes(part)).join(".") : "";
    return location ? `${location}: ${value.msg}` : value.msg;
  }
  for (const key of ["detail", "error", "message"]) {
    const message = formatErrorDetail(value[key]);
    if (message) return message;
  }
  return "";
}
function apiErrorMessage(bodyText, statusCode) {
  if (statusCode >= 500) return `Server error (${statusCode}). Please try again.`;
  let payload;
  let parsed = false;
  try { payload = JSON.parse(bodyText); parsed = true; } catch {}
  let message = formatErrorDetail(payload);
  if (!message && !parsed && bodyText && !/^[\s]*[\[{]/.test(bodyText) && !/<(?:!doctype|html|body)\b/i.test(bodyText) && !/(?:traceback|stack trace|internal server error)/i.test(bodyText)) message = bodyText.trim();
  if (!message || message.length > 500) return `Request failed (HTTP ${statusCode})`;
  return `${message} (HTTP ${statusCode})`;
}
async function api(path, options = {}, revision = state.viewRevision) {
  const response = await fetch(path, { credentials: "same-origin", ...options, headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers } });
  if (response.status === 401) {
    if (revision === state.viewRevision && ["/api/login", "/api/register"].includes(path)) {
      throw new Error(apiErrorMessage(await response.text().catch(() => ""), response.status));
    }
    if (revision === state.viewRevision) showLogin();
    throw new Error("Please log in again.");
  }
  if (!response.ok) throw new Error(apiErrorMessage(await response.text().catch(() => ""), response.status));
  return response.json();
}
function stopListRefresh() { clearInterval(listRefreshTimer); listRefreshTimer = null; }
function clearAccountState() {
  stopListRefresh();
  adapterGeneration += 1;
  state.adapter?.disconnect();
  state.adapter = null;
  state.user = null;
  state.conversations = [];
  state.selectedId = null;
  state.cursor = 0;
  state.seen.clear();
  state.messages.clear();
  state.failedMessages.clear();
  state.confirmedClientMessageIds.clear();
  state.userNames.clear();
  unknownConversationIds.clear();
  unknownConversationVersion += 1;
  conversationRefreshPromise = null;
  conversationRequest = null;
  usersRequest = null;
  listRefreshPromise = null;
  renderedConversationId = null;
  renderedMessageElements.clear();
  $("#identity").textContent = "";
  $("#conversation-list").replaceChildren();
  $("#messages").replaceChildren();
  $("#failed-messages").replaceChildren();
  $("#user-select").replaceChildren();
  $("#group-users").replaceChildren();
  $("#username").value = "";
  $("#message").value = "";
  $("#group-name").value = "";
  $("#password").value = "";
  $("#room-title").textContent = "Choose a conversation";
  $("#send").disabled = true;
  notice("");
}
function setAuthenticationBusy(busy) {
  for (const selector of ["#username", "#password", "#auth-submit", "#auth-toggle"]) $(selector).disabled = busy;
}
function setRegistrationMode(registering) {
  state.registering = registering;
  $("#auth-title").textContent = registering ? "Create account" : "Sign in";
  $("#auth-submit").textContent = registering ? "Register" : "Log in";
  $("#auth-toggle").textContent = registering ? "Back to sign in" : "Create an account";
}
function showLogin() {
  state.viewRevision += 1;
  clearAccountState();
  setRegistrationMode(false);
  setAuthenticationBusy(state.logoutPending);
  notice("");
  $("#status").textContent = state.logoutPending ? "Logging out…" : "Ready to sign in";
  $("#chat-view").hidden = true;
  $("#auth-view").hidden = false;
}
function status(value) { $("#status").textContent = ({ connecting: "Connecting…", connected: "Connected", reconnecting: "Connection interrupted; reconnecting…", unauthorized: "Session expired" })[value] || value; if (value === "unauthorized") showLogin(); }
function hasConversation(id) { return state.conversations.some(conv => conv.conversation_id === id); }
function refreshUnknownConversations() {
  if (conversationRefreshPromise || !state.user || unknownConversationIds.size === 0) return;
  const revision = state.viewRevision;
  const activeRequest = conversationRequest?.revision === revision ? conversationRequest : null;
  const versionAtRequestStart = activeRequest ? activeRequest.unknownVersion : unknownConversationVersion;
  const refresh = loadConversations().catch(error => {
    // Messages are already in the shared store; a failed refresh must not lose them.
    if (revision === state.viewRevision) notice(`Could not refresh conversations: ${error.message}`);
  }).finally(() => {
    if (revision !== state.viewRevision) return;
    for (const id of unknownConversationIds) if (hasConversation(id)) unknownConversationIds.delete(id);
    if (conversationRefreshPromise === refresh) conversationRefreshPromise = null;
    // A newly unknown ID may have arrived after the in-flight request's snapshot.
    if (unknownConversationIds.size > 0 && unknownConversationVersion !== versionAtRequestStart) refreshUnknownConversations();
  });
  conversationRefreshPromise = refresh;
}
function ensureConversationKnown(id) {
  if (!Number.isInteger(id) || hasConversation(id) || !state.user) return;
  if (!unknownConversationIds.has(id)) {
    unknownConversationIds.add(id);
    unknownConversationVersion += 1;
    refreshUnknownConversations();
  }
}
function addMessage(msg, advanceCursor = false) {
  if (!msg || !Number.isInteger(msg.message_id)) return false;
  if (advanceCursor) state.cursor = Math.max(state.cursor, msg.message_id);
  let added = false;
  if (!state.seen.has(msg.message_id)) {
    state.seen.add(msg.message_id);
    state.messages.set(msg.message_id, msg);
    added = true;
  }
  ensureConversationKnown(msg.conversation_id);
  return added;
}
function applyBatch(batch) {
  if (!Array.isArray(batch)) return;
  let changed = false;
  for (const msg of batch) {
    if (!msg || !Number.isInteger(msg.message_id)) continue;
    changed = addMessage(msg, true) || changed;
    if (msg.sender_id === state.user?.id && typeof msg.client_message_id === "string" && state.failedMessages.has(msg.client_message_id)) {
      // Keep the delivery confirmation so a late send rejection cannot restore its warning.
      state.confirmedClientMessageIds.add(msg.client_message_id);
      state.failedMessages.delete(msg.client_message_id);
      changed = true;
      if (state.noticeMessageId === msg.client_message_id) notice("");
    }
  }
  if (changed) renderMessages();
}
function senderLabel(msg) { const name = state.userNames.get(msg.sender_id); return `${msg.sender_id === state.user.id ? "You" : (name || `User ${msg.sender_id}`)}: ${msg.text}`; }
function renderMessages() {
  const list = $("#messages");
  if (renderedConversationId !== state.selectedId) {
    list.replaceChildren();
    renderedMessageElements.clear();
    renderedConversationId = state.selectedId;
  }
  const visible = [...state.messages.values()].filter(msg => msg.conversation_id === state.selectedId).sort((a, b) => a.message_id - b.message_id);
  const visibleIds = new Set(visible.map(msg => msg.message_id));
  visible.forEach((msg, index) => {
    let item = renderedMessageElements.get(msg.message_id);
    if (!item) {
      item = document.createElement("li");
      item.dataset.messageId = String(msg.message_id);
      renderedMessageElements.set(msg.message_id, item);
    }
    const label = senderLabel(msg);
    if (item.textContent !== label) item.textContent = label;
    const current = list.children[index];
    if (current !== item) list.insertBefore(item, current || null);
  });
  for (const [id, item] of renderedMessageElements) {
    if (!visibleIds.has(id)) { item.remove(); renderedMessageElements.delete(id); }
  }
  renderFailedMessages();
}
function renderFailedMessages() { const host = $("#failed-messages"); host.replaceChildren(); for (const [id, payload] of state.failedMessages) { if (payload.conversation_id !== state.selectedId) continue; const row = document.createElement("p"), label = document.createElement("span"), button = document.createElement("button"); label.textContent = `Not sent: ${payload.text} `; button.type = "button"; button.textContent = "Retry"; button.addEventListener("click", () => sendPayload(id, payload)); row.append(label, button); host.append(row); } }
async function sendPayload(id, payload) {
  const revision = state.viewRevision;
  const adapter = state.adapter;
  try {
    if (!adapter) throw new Error("Messaging is not connected");
    const result = await adapter.send(payload);
    if (revision !== state.viewRevision) return;
    state.failedMessages.delete(id);
    if (result && Number.isInteger(result.message_id)) addAcknowledgedMessage(result);
    else renderFailedMessages();
    notice("");
  } catch (error) {
    if (revision !== state.viewRevision) return;
    if (state.confirmedClientMessageIds.has(id)) {
      state.failedMessages.delete(id);
      if (state.noticeMessageId === id) notice("");
      renderFailedMessages();
      return;
    }
    if (error.permanent || [403, 404, 422].includes(error.statusCode)) state.failedMessages.delete(id);
    notice(error.message, state.failedMessages.has(id) ? id : null);
    renderFailedMessages();
  }
}
function addAcknowledgedMessage(msg) { if (addMessage(msg)) renderMessages(); }
function connect(mode) {
  state.mode = mode;
  const generation = ++adapterGeneration;
  state.adapter?.disconnect();
  state.adapter = mode === "http" ? createHttpClient() : createWebSocketClient();
  const current = () => generation === adapterGeneration && state.user;
  state.adapter.connect({
    clientId: state.clientId,
    getCursor: () => state.cursor,
    onBatch: batch => { if (current()) applyBatch(batch); },
    onStatus: value => { if (current()) status(value); },
    onAck: msg => { if (current() && msg && Number.isInteger(msg.message_id) && !state.seen.has(msg.message_id)) addAcknowledgedMessage(msg); }
  });
}
function renderConversations() {
  const list = $("#conversation-list");
  list.replaceChildren();
  state.conversations.forEach(conv => {
    const li = document.createElement("li"), button = document.createElement("button");
    button.type = "button";
    button.textContent = `${conv.kind === "group" ? "# " : ""}${conv.name}`;
    button.setAttribute("aria-pressed", String(conv.conversation_id === state.selectedId));
    button.addEventListener("click", () => selectConversation(conv.conversation_id, conv.name));
    li.append(button);
    list.append(li);
  });
  const selected = state.conversations.find(conv => conv.conversation_id === state.selectedId);
  if (selected) $("#room-title").textContent = selected.name;
  if (state.selectedId && !selected) {
    state.selectedId = null;
    $("#room-title").textContent = "Choose a conversation";
    $("#send").disabled = true;
    renderMessages();
  }
}
function sameConversations(left, right) {
  if (!Array.isArray(left) || left.length !== right.length) return false;
  return left.every((a, index) => {
    const b = right[index];
    return a.conversation_id === b.conversation_id && a.kind === b.kind && a.name === b.name && JSON.stringify(a.member_ids || []) === JSON.stringify(b.member_ids || []);
  });
}
async function loadConversations(revision = state.viewRevision) {
  let request = conversationRequest;
  if (!request || request.revision !== revision) {
    request = { revision, unknownVersion: unknownConversationVersion, promise: null };
    request.promise = api("/api/conversations", {}, revision);
    conversationRequest = request;
    request.promise.then(() => { if (conversationRequest === request) conversationRequest = null; }, () => { if (conversationRequest === request) conversationRequest = null; });
  }
  const data = await request.promise;
  if (revision !== state.viewRevision) return;
  const conversations = Array.isArray(data.conversations) ? data.conversations : [];
  if (!sameConversations(state.conversations, conversations)) { state.conversations = conversations; renderConversations(); }
  for (const id of unknownConversationIds) if (hasConversation(id)) unknownConversationIds.delete(id);
}
function renderUserOptions(users) {
  for (const selector of ["#user-select", "#group-users"]) {
    const el = $(selector);
    const selected = new Set([...el.selectedOptions].map(option => option.value));
    el.replaceChildren();
    users.forEach(user => {
      const option = document.createElement("option");
      option.value = String(user.id);
      option.textContent = user.username;
      option.selected = selected.has(option.value);
      el.append(option);
    });
  }
}
async function loadUsers(revision = state.viewRevision) {
  let request = usersRequest;
  if (!request || request.revision !== revision) {
    request = { revision, promise: null };
    request.promise = api("/api/users", {}, revision);
    usersRequest = request;
    request.promise.then(() => { if (usersRequest === request) usersRequest = null; }, () => { if (usersRequest === request) usersRequest = null; });
  }
  const data = await request.promise;
  if (revision !== state.viewRevision) return;
  const users = Array.isArray(data.users) ? data.users : [];
  const nextNames = new Map(users.map(user => [Number(user.id), user.username]));
  const changed = nextNames.size !== state.userNames.size || [...nextNames].some(([id, name]) => state.userNames.get(id) !== name);
  if (changed) { state.userNames = nextNames; renderUserOptions(users); renderMessages(); }
}
function refreshLists() {
  if (listRefreshPromise || !state.user) return;
  const revision = state.viewRevision;
  const refresh = Promise.all([loadUsers(revision), loadConversations(revision)]).catch(error => {
    if (state.user && revision === state.viewRevision) notice(`Could not refresh lists: ${error.message}`);
  });
  listRefreshPromise = refresh;
  refresh.then(() => { if (listRefreshPromise === refresh) listRefreshPromise = null; }, () => { if (listRefreshPromise === refresh) listRefreshPromise = null; });
}
function startListRefresh() { stopListRefresh(); listRefreshTimer = setInterval(refreshLists, 2500); }
async function enter(user) {
  if (!user || !Number.isInteger(user.id) || typeof user.username !== "string") {
    showLogin();
    notice("The server could not verify your session. Please sign in again.");
    return;
  }
  const revision = ++state.viewRevision;
  clearAccountState();
  state.user = user;
  $("#identity").textContent = user.username;
  $("#auth-view").hidden = true;
  $("#chat-view").hidden = false;
  try { await Promise.all([loadConversations(revision), loadUsers(revision)]); }
  catch (error) { if (revision === state.viewRevision) notice(`Could not load account data: ${error.message}`); }
  if (revision !== state.viewRevision) return;
  connect($("#mode").value);
  startListRefresh();
}
function selectConversation(id, name) { state.selectedId = id; $("#room-title").textContent = name; $("#send").disabled = false; renderMessages(); }
$("#auth-toggle").addEventListener("click", () => { if (!state.logoutPending) setRegistrationMode(!state.registering); });
$("#auth-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (state.logoutPending) return;
  notice();
  const revision = state.viewRevision;
  const credentials = { username: $("#username").value.trim(), password: $("#password").value };
  try {
    if (state.registering) await api("/api/register", { method: "POST", body: JSON.stringify(credentials) }, revision);
    if (revision !== state.viewRevision) return;
    const data = await api("/api/login", { method: "POST", body: JSON.stringify(credentials) }, revision);
    if (revision === state.viewRevision) await enter(data.user);
  } catch (error) {
    if (revision === state.viewRevision) notice(error.message);
  }
});
$("#direct-form").addEventListener("submit", async event => {
  event.preventDefault();
  const revision = state.viewRevision;
  try {
    const data = await api("/api/conversations/direct", { method: "POST", body: JSON.stringify({ recipient_id: Number($("#user-select").value) }) }, revision);
    if (revision !== state.viewRevision) return;
    await loadConversations(revision);
    if (revision === state.viewRevision) selectConversation(data.conversation.conversation_id, data.conversation.name);
  } catch (error) { if (revision === state.viewRevision) notice(error.message); }
});
$("#group-form").addEventListener("submit", async event => {
  event.preventDefault();
  const revision = state.viewRevision;
  const name = $("#group-name").value.trim();
  const member_ids = [...$("#group-users").selectedOptions].map(option => Number(option.value));
  if (!name) { notice("Enter a group name."); return; }
  if ([...name].length > 50) { notice("Group name must be 50 characters or fewer."); return; }
  if (member_ids.length < 2) { notice("Select at least two participants."); return; }
  try {
    const data = await api("/api/conversations/group", { method: "POST", body: JSON.stringify({ name, member_ids }) }, revision);
    if (revision !== state.viewRevision) return;
    await loadConversations(revision);
    if (revision === state.viewRevision) selectConversation(data.conversation.conversation_id, data.conversation.name);
  } catch (error) { if (revision === state.viewRevision) notice(error.message); }
});
$("#compose").addEventListener("submit", async event => { event.preventDefault(); if (!state.user || !state.selectedId) return; const text = $("#message").value; const payload = { client_message_id: cryptoUuid(), conversation_id: state.selectedId, text }; const id = payload.client_message_id; state.failedMessages.set(id, payload); $("#message").value = ""; renderFailedMessages(); await sendPayload(id, payload); });
$("#mode").addEventListener("change", event => connect(event.target.value));
$("#logout").addEventListener("click", async () => {
  if (state.logoutPending || !state.user) return;
  const revision = state.viewRevision;
  state.logoutPending = true;
  showLogin();
  $("#status").textContent = "Logging out…";
  notice("Logging out…");
  try {
    await api("/api/logout", { method: "POST" }, revision);
    notice("");
  } catch (error) {
    notice(`Logout could not be confirmed: ${error.message}. You can sign in after this request has ended.`);
  } finally {
    state.logoutPending = false;
    setAuthenticationBusy(false);
    $("#status").textContent = "Ready to sign in";
  }
});
const startupRevision = state.viewRevision;
api("/api/me").then(data => {
  if (startupRevision !== state.viewRevision) return;
  return enter(data.user);
}).catch(error => {
  if (startupRevision !== state.viewRevision || state.logoutPending) return;
  status("Unable to reach the server");
  if (!$("#auth-view").hidden) notice(`Could not restore your session: ${error.message}`);
});
