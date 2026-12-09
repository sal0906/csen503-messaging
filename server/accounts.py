
"""Member 3: registration, login, sessions and current-user lookup.

Implement password hashing/session storage here. See docs/INTERFACE.md for the exact
cookie rules, endpoint responses and helper functions required by the other modules.
"""

import hashlib
import hmac
import os
import sqlite3
from . import storage
import secrets
from datetime import datetime, timedelta, timezone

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


def _get_user_id_from_token(session_token: str | None) -> int | None:
    if not session_token:
        return None

    token_hash = hashlib.sha256(
        session_token.encode("utf-8")
    ).hexdigest()

    return storage.get_session_user_id(token_hash)


def require_user_id(request: Request) -> int:
    """Return the authenticated user ID or raise HTTP 401."""

    session_token = request.cookies.get("session")

    user_id = _get_user_id_from_token(session_token)

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated"
        )

    return user_id


def websocket_user_id(socket: WebSocket) -> int | None:
    """Return the authenticated user ID, or None, from the WebSocket cookie."""

    session_token = socket.cookies.get("session")

    return _get_user_id_from_token(session_token)


@router.post("/api/register", status_code=201)
async def register(credentials: Credentials):
    # Remove leading and trailing whitespace.
    username = credentials.username.strip()

    # Validate the username after trimming.
    if not 3 <= len(username) <= 32:
        raise HTTPException(
            status_code=400,
            detail="Username must be between 3 and 32 characters"
        )

    # Generate a case-insensitive username key.
    username_key = username.casefold()

    # Reject an already registered username.
    if storage.get_user_by_username_key(username_key) is not None:
        raise HTTPException(
            status_code=409,
            detail="Username already exists"
        )

    # Hash the password before storing it.
    password_hash = hash_password(credentials.password)

    try:
        user = storage.create_user(
            username,
            username_key,
            password_hash
        )

    # Reject possible duplicate username creation (2 at the same time).
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Username already exists"
        )

    return {"user": user}


@router.post("/api/login")
async def login(credentials: Credentials, response: Response):
    # Normalize the username.
    username_key = credentials.username.strip().casefold()

    # Retrieve the account.
    user = storage.get_user_by_username_key(username_key)

    # Verify the password.
    if user is None or not verify_password(
        credentials.password,
        user["password_hash"]
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    # Generate a secure random session token.
    session_token = secrets.token_urlsafe(32)

    # Hash the token before storing it.
    token_hash = hashlib.sha256(
        session_token.encode("utf-8")
    ).hexdigest()

    # Set the session expiration to seven days.
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=7)
    ).isoformat(timespec="seconds").replace("+00:00", "Z")

    # Store the hashed token in the database.
    storage.create_session(
        user["id"],
        token_hash,
        expires_at
    )

    # Send the original token to the browser.
    response.set_cookie(
        key="session",
        value=session_token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=7 * 24 * 60 * 60,
        secure=False
    )

    return {
        "user": {
            "id": user["id"],
            "username": user["username"]
        }
    }


@router.get("/api/me")
async def me(request: Request):
    # Retrieve the authenticated user's ID.
    user_id = require_user_id(request)

    # Retrieve the user's public account information.
    user = storage.get_user_by_id(user_id)

    # Reject the request if the account no longer exists.
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated"
        )

    return {"user": user}


@router.post("/api/logout")
async def logout(request: Request, response: Response):
    # Verify that the current session is valid.
    require_user_id(request)

    # Retrieve the original session token.
    session_token = request.cookies["session"]

    # Hash the token to identify its database record.
    token_hash = hashlib.sha256(
        session_token.encode("utf-8")
    ).hexdigest()

    # Delete only this session.
    storage.delete_session(token_hash)

    # Clear the browser's session cookie.
    response.delete_cookie(
        key="session",
        httponly=True,
        samesite="lax",
        path="/",
        secure=False
    )

    return {"ok": True}

@router.get("/api/users")
async def users(request: Request):
    # Identify the authenticated user.
    user_id = require_user_id(request)

    # Retrieve all other registered users.
    user_list = storage.list_users(user_id)

    return {"users": user_list}
