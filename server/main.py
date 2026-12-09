from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import accounts, groups, http_chat, metrics, storage, websocket_chat


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create the database before the server accepts any request."""
    storage.initialize_db()
    yield


app = FastAPI(lifespan=lifespan)
for module in (accounts, groups, http_chat, metrics, websocket_chat):
    app.include_router(module.router)


@app.get("/health")
def health():
    return {"status": "ok"}


client_directory = Path(__file__).resolve().parent.parent / "client"
app.mount("/", StaticFiles(directory=client_directory, html=True), name="client")
