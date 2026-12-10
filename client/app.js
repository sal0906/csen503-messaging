import { createHttpClient } from "/http-client.js";
import { createWebSocketClient } from "/websocket-client.js";

const $ = selector => document.querySelector(selector);
const state = { user: null, conversations: [], selectedId: null, cursor: 0, seen: new Set(), messages: new Map(), failedMessages: new Map(), adapter: null, mode: "ws", registering: false, demo: false, viewRevision: 0, clientId: sessionStorage.getItem("client_instance_id") };
const unknownConversationIds = new Set();
let conversationRefreshPromise = null;
if (!state.clientId) { state.clientId = cryptoUuid(); sessionStorage.setItem("client_instance_id", state.clientId); }
function cryptoUuid() { const bytes = new Uint8Array(16); crypto.getRandomValues(bytes); bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128; const h = [...bytes].map(x => x.toString(16).padStart(2, "0")).join(""); return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`; }
function notice(text = "") { $("#notice").textContent = text; }
async function api(path, options = {}) { const response = await fetch(path, { credentials: "same-origin", ...options, headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers } }); if (response.status === 401) { showLogin(); throw new Error("Please log in again."); } const data = await response.json().catch(() => ({})); if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`); return data; }
function showLogin() { state.viewRevision += 1; state.adapter?.disconnect(); state.adapter = null; state.user = null; state.demo = false; $("#demo-banner").hidden = true; $("#chat-view").hidden = true; $("#auth-view").hidden = false; }
function status(value) { $("#status").textContent = ({ connecting: "Connecting…", connected: "Connected", reconnecting: "Connection interrupted; reconnecting…", unauthorized: "Session expired" })[value] || value; if (value === "unauthorized") showLogin(); }
function hasConversation(id) { return state.conversations.some(conv => conv.conversation_id === id); }
function refreshUnknownConversations() {
  if (conversationRefreshPromise || state.demo || !state.user || unknownConversationIds.size === 0) return;
  conversationRefreshPromise = loadConversations().catch(error => {
    // Messages are already in the shared store; a failed refresh must not lose them.
    notice(`Could not refresh conversations: ${error.message}`);
  }).finally(() => {
    for (const id of unknownConversationIds) if (hasConversation(id)) unknownConversationIds.delete(id);
    conversationRefreshPromise = null;
  });
}
function ensureConversationKnown(id) {
  if (!Number.isInteger(id) || hasConversation(id) || state.demo || !state.user) return;
  unknownConversationIds.add(id);
  refreshUnknownConversations();
}
function addMessage(msg, advanceCursor = false) {
  if (!msg || !Number.isInteger(msg.message_id)) return;
  if (advanceCursor) state.cursor = Math.max(state.cursor, msg.message_id);
  if (!state.seen.has(msg.message_id)) {
    state.seen.add(msg.message_id);
    state.messages.set(msg.message_id, msg);
  }
  ensureConversationKnown(msg.conversation_id);
}
function applyBatch(batch) { if (!Array.isArray(batch)) return; for (const msg of batch) addMessage(msg, true); renderMessages(); }
function renderMessages() { const list = $("#messages"); list.replaceChildren(); [...state.messages.values()].filter(m => m.conversation_id === state.selectedId).sort((a,b) => a.message_id-b.message_id).forEach(msg => { const item = document.createElement("li"); item.textContent = `${msg.sender_id === state.user.id ? "You" : `User ${msg.sender_id}`}: ${msg.text}`; list.append(item); }); renderFailedMessages(); }
function renderFailedMessages() { const host = $("#failed-messages"); host.replaceChildren(); for (const [id, payload] of state.failedMessages) { if (payload.conversation_id !== state.selectedId) continue; const row = document.createElement("p"), label = document.createElement("span"), button = document.createElement("button"); label.textContent = `Not sent: ${payload.text} `; button.type = "button"; button.textContent = "Retry"; button.addEventListener("click", () => sendPayload(id, payload)); row.append(label, button); host.append(row); } }
async function sendPayload(id, payload) { try { const result = await state.adapter.send(payload); state.failedMessages.delete(id); if (result && Number.isInteger(result.message_id)) addAcknowledgedMessage(result); else renderFailedMessages(); notice(""); } catch (error) { notice(error.message); renderFailedMessages(); } }
function addAcknowledgedMessage(msg) { addMessage(msg); renderMessages(); }
function connect(mode) { state.mode = mode; if (state.demo) { state.adapter?.disconnect(); state.adapter = null; status(`Demo preview — ${mode === "http" ? "HTTP long polling" : "WebSocket"} selected; no server connection`); return; } state.adapter?.disconnect(); state.adapter = mode === "http" ? createHttpClient() : createWebSocketClient(); state.adapter.connect({ clientId: state.clientId, getCursor: () => state.cursor, onBatch: applyBatch, onStatus: status, onAck: msg => { if (msg && Number.isInteger(msg.message_id) && !state.seen.has(msg.message_id)) { addAcknowledgedMessage(msg); } } }); }
function renderConversations() { const list = $("#conversation-list"); list.replaceChildren(); state.conversations.forEach(conv => { const li = document.createElement("li"), button = document.createElement("button"); button.type = "button"; button.textContent = `${conv.kind === "group" ? "# " : ""}${conv.name}`; button.addEventListener("click", () => { state.selectedId = conv.conversation_id; $("#room-title").textContent = conv.name; $("#send").disabled = false; renderMessages(); }); li.append(button); list.append(li); }); }
async function loadConversations(revision = state.viewRevision) { const data = await api("/api/conversations"); if (state.demo || revision !== state.viewRevision) return; state.conversations = data.conversations; renderConversations(); }
async function loadUsers(revision = state.viewRevision) { const data = await api("/api/users"); if (state.demo || revision !== state.viewRevision) return; for (const selector of ["#user-select", "#group-users"]) { const el = $(selector); el.replaceChildren(); data.users.forEach(user => { const option = document.createElement("option"); option.value = user.id; option.textContent = user.username; el.append(option); }); } }
async function enter(user) { const revision = ++state.viewRevision; state.user = user; state.demo = false; state.cursor = 0; state.seen.clear(); state.messages.clear(); state.failedMessages.clear(); $("#identity").textContent = user.username; $("#demo-banner").hidden = true; $("#auth-view").hidden = true; $("#chat-view").hidden = false; await Promise.all([loadConversations(revision), loadUsers(revision)]); if (state.demo || revision !== state.viewRevision) return; connect($("#mode").value); }
function enterDemo() { state.viewRevision += 1; state.adapter?.disconnect(); state.adapter = null; state.demo = true; state.user = { id: 1, username: "Demo user" }; state.cursor = 0; state.seen.clear(); state.messages.clear(); state.failedMessages.clear(); state.conversations = [{ conversation_id: 101, kind: "direct", name: "Yasmin" }, { conversation_id: 102, kind: "direct", name: "Omar" }, { conversation_id: 103, kind: "group", name: "CSEN 503 Team" }]; const samples = [{ conversation_id: 101, sender_id: 2, text: "أهلًا! How are you? 👋" }, { conversation_id: 101, sender_id: 1, text: "Doing well!\nTesting Arabic العربية, emojis 🚀, and symbols <>& \"quotes\"." }, { conversation_id: 102, sender_id: 3, text: "Try a multiline message:\nLine two\nالسطر الثالث" }, { conversation_id: 103, sender_id: 2, text: "Team chat is ready ✅" }]; samples.forEach((item, index) => { const message = { ...item, message_id: index + 1 }; state.messages.set(message.message_id, message); state.seen.add(message.message_id); }); $("#identity").textContent = "Demo user"; $("#demo-banner").hidden = false; $("#auth-view").hidden = true; $("#chat-view").hidden = false; renderConversations(); selectConversation(101, "Yasmin"); $("#send").disabled = false; status("Demo mode — no server connection"); }
function selectConversation(id, name) { state.selectedId = id; $("#room-title").textContent = name; $("#send").disabled = false; renderMessages(); }
$("#auth-toggle").addEventListener("click", () => { state.registering = !state.registering; $("#auth-title").textContent = state.registering ? "Create account" : "Sign in"; $("#auth-submit").textContent = state.registering ? "Register" : "Log in"; $("#auth-toggle").textContent = state.registering ? "Back to sign in" : "Create an account"; });
$("#auth-form").addEventListener("submit", async event => { event.preventDefault(); notice(); const credentials = { username: $("#username").value.trim(), password: $("#password").value }; try { if (state.registering) await api("/api/register", { method: "POST", body: JSON.stringify(credentials) }); const data = await api("/api/login", { method: "POST", body: JSON.stringify(credentials) }); await enter(data.user); } catch (error) { notice(error.message); } });
$("#direct-form").addEventListener("submit", async event => { event.preventDefault(); if (state.demo) return; try { const data = await api("/api/conversations/direct", { method: "POST", body: JSON.stringify({ recipient_id: Number($("#user-select").value) }) }); await loadConversations(); selectConversation(data.conversation.conversation_id, data.conversation.name); } catch (error) { notice(error.message); } });
$("#group-form").addEventListener("submit", async event => { event.preventDefault(); if (state.demo) return; const member_ids = [...$("#group-users").selectedOptions].map(x => Number(x.value)); if (member_ids.length < 2) { notice("Select at least two participants."); return; } try { const data = await api("/api/conversations/group", { method: "POST", body: JSON.stringify({ name: $("#group-name").value.trim(), member_ids }) }); await loadConversations(); selectConversation(data.conversation.conversation_id, data.conversation.name); } catch (error) { notice(error.message); } });
$("#compose").addEventListener("submit", async event => { event.preventDefault(); if (!state.selectedId) return; const text = $("#message").value; if (state.demo) { const id = Math.max(0, ...state.messages.keys()) + 1; state.messages.set(id, { message_id: id, conversation_id: state.selectedId, sender_id: state.user.id, text }); state.seen.add(id); $("#message").value = ""; renderMessages(); return; } const payload = { client_message_id: cryptoUuid(), conversation_id: state.selectedId, text }; const id = payload.client_message_id; state.failedMessages.set(id, payload); $("#message").value = ""; renderFailedMessages(); await sendPayload(id, payload); });
$("#mode").addEventListener("change", event => connect(event.target.value));
$("#demo-mode").addEventListener("click", enterDemo);
$("#logout").addEventListener("click", async () => { if (state.demo) { showLogin(); status("Ready to sign in"); return; } try { await api("/api/logout", { method: "POST" }); } catch {} showLogin(); });
const startupRevision = state.viewRevision;
api("/api/me").then(data => {
  if (state.demo || startupRevision !== state.viewRevision) return;
  return enter(data.user);
}).catch(() => {
  if (state.demo || startupRevision !== state.viewRevision) return;
  status("Ready to sign in");
  if (!$("#auth-view").hidden) notice("");
});
