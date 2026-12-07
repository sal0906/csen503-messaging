from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import accounts, groups, http_chat, metrics, websocket_chat

app = FastAPI()
for module in (accounts, groups, http_chat, metrics, websocket_chat):
    app.include_router(module.router)

# Member 1: once Member 3's storage.initialize_db() is implemented, call it from
# a FastAPI lifespan context before serving requests. Keep the starter runnable
# until that implementation is merged.


@app.get("/health")
def health():
    return {"status": "ok"}


client_directory = Path(__file__).resolve().parent.parent / "client"
app.mount("/", StaticFiles(directory=client_directory, html=True), name="client")
