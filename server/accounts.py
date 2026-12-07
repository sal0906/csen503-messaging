"""Member 3: registration, login, sessions and current-user lookup.

Implement password hashing/session storage here. See docs/INTERFACE.md for the exact
cookie rules, endpoint responses and helper functions required by the other modules.
"""

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket
from pydantic import BaseModel, Field

router = APIRouter()


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8)


def require_user_id(request: Request) -> int:
    """Return the authenticated user ID or raise HTTP 401. Used by HTTP routes."""
    raise NotImplementedError("Member 3: resolve the HttpOnly session cookie")


def websocket_user_id(socket: WebSocket) -> int | None:
    """Return the authenticated user ID, or None, from the WebSocket cookie."""
    raise NotImplementedError("Member 3: resolve the WebSocket session cookie")


@router.post("/api/register", status_code=201)
async def register(credentials: Credentials):
    raise HTTPException(501, "Registration is a starter stub")


@router.post("/api/login")
async def login(credentials: Credentials, response: Response):
    raise HTTPException(501, "Login is a starter stub")


@router.get("/api/me")
async def me(request: Request):
    raise HTTPException(501, "Current-user lookup is a starter stub")


@router.post("/api/logout")
async def logout(request: Request, response: Response):
    raise HTTPException(501, "Logout is a starter stub")


@router.get("/api/users")
async def users(request: Request):
    raise HTTPException(501, "User listing is a starter stub")
