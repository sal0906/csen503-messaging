import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import accounts, groups, http_chat, metrics, storage, websocket_chat

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create the database before the server accepts any request."""
    try:
        storage.initialize_db()
    except NotImplementedError:
        # TEMPORARY: keeps the starter runnable until Member 3's storage is merged.
        # Remove this try/except once initialize_db() is implemented, so a real
        # database failure stops the server instead of being hidden.
        log.warning("storage.initialize_db() is not implemented yet; starting without a database")
    yield


app = FastAPI(lifespan=lifespan)
for module in (accounts, groups, http_chat, metrics, websocket_chat):
    app.include_router(module.router)


@app.get("/health")
def health():
    return {"status": "ok"}


client_directory = Path(__file__).resolve().parent.parent / "client"
app.mount("/", StaticFiles(directory=client_directory, html=True), name="client")
