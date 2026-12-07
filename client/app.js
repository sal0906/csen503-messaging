// Member 4 owns the complete phone client: login, conversations, adapters and UI state.
const status = document.querySelector("#status");
const message = document.querySelector("#message");
const messages = document.querySelector("#messages");

async function checkServer() {
  try {
    const response = await fetch("/health");
    status.textContent = response.ok ? "Server reachable" : "Server check failed";
  } catch {
    status.textContent = "Server unreachable";
  }
}

document.querySelector("#compose").addEventListener("submit", (event) => {
  event.preventDefault();
  const item = document.createElement("li");
  item.textContent = message.value;
  messages.append(item);
  message.value = "";
});

checkServer();
