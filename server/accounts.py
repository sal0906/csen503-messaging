
"""Member 3: registration, login, sessions and current-user lookup.

Implement password hashing/session storage here. See docs/INTERFACE.md for the exact
cookie rules, endpoint responses and helper functions required by the other modules.
"""

import hashlib
import hmac
import os

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket
from pydantic import BaseModel, Field

router = APIRouter()
PBKDF2_ITERATIONS = 600_000


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8)

def hash_password(password: str) -> str:
    salt = os.urandom(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS
    )

    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}"
        f"${salt.hex()}${password_hash.hex()}"
    )

def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, expected_hash_hex = (
            stored_hash.split("$")
        )

        if algorithm != "pbkdf2_sha256":
            return False

        if int(iterations) != PBKDF2_ITERATIONS:
            return False

        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(expected_hash_hex)

        if len(salt) != 16 or len(expected_hash) != 32:
            return False

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            PBKDF2_ITERATIONS
        )

        return hmac.compare_digest(actual_hash, expected_hash)

    except (ValueError, TypeError, AttributeError):
        return False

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
