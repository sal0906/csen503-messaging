"""Member 3: SQLite schema and persistence for accounts, conversations and messages.

Implement the database functions below. Their behavior and data shapes are fixed in
`docs/INTERFACE.md`. Keep each operation transactional and short; never wait for a
socket/HTTP poll while a database transaction is open.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from datetime import datetime, timezone

from .contracts import (
    Message,
    SendMessage,
    NotAMember,
    ConversationNotFound
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DB_PATH = PROJECT_ROOT / "data" / "messaging.sqlite3"


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DB_PATH,
        timeout=5.0
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_db() -> None:
    """Create the data directory, tables, indexes and SQLite settings idempotently."""

    with get_connection() as connection:

        # Enable Write-Ahead Logging for better concurrent read/write behavior.
        connection.execute("PRAGMA journal_mode = WAL")

        # Keep all schema creation in one transaction.
        connection.execute("BEGIN")

        # 1. Registered users
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                username_key TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        # 2. Login sessions
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # 3. Direct and group conversations
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL
                    CHECK (kind IN ('direct', 'group')),
                name TEXT,
                direct_pair_key TEXT UNIQUE,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,

                FOREIGN KEY (created_by)
                    REFERENCES users(id),

                CHECK (
                    (kind = 'direct' AND direct_pair_key IS NOT NULL)
                    OR
                    (kind = 'group' AND direct_pair_key IS NULL)
                )
            )
        """)

        # 4. Conversation membership
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_members (
                conversation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                joined_at TEXT NOT NULL,

                PRIMARY KEY (conversation_id, user_id),

                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # 5. Persisted messages
        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                client_message_id TEXT NOT NULL,
                text TEXT NOT NULL
                    CHECK (length(text) BETWEEN 1 AND 4000),
                created_at TEXT NOT NULL,

                UNIQUE (sender_id, client_message_id),

                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (sender_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # Indexes for frequently used lookups
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_sessions_user_id
            ON sessions(user_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_members_user_id
            ON conversation_members(user_id, conversation_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, message_id)
        """)


def create_user(username: str, username_key: str, password_hash: str) -> dict:
    created_at = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (
                username,
                username_key,
                password_hash,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (username, username_key, password_hash, created_at)
        )

        return {
            "id": cursor.lastrowid,
            "username": username
        }


def get_user_by_username_key(username_key: str) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT id, username, password_hash
            FROM users
            WHERE username_key = ?
            """,
            (username_key,)
        ).fetchone()

        if row is None:
            return None

        return dict(row)


def create_session(user_id: int, token_hash: str, expires_at: str) -> None:
    created_at = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO sessions (
                user_id,
                token_hash,
                created_at,
                expires_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (user_id, token_hash, created_at, expires_at)
        )


def get_session_user_id(token_hash: str) -> int | None:
    now = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT user_id
            FROM sessions
            WHERE token_hash = ?
              AND julianday(expires_at) > julianday(?)
            """,
            (token_hash, now)
        ).fetchone()

        if row is None:
            return None

        return row["user_id"]


def delete_session(token_hash: str) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            DELETE FROM sessions
            WHERE token_hash = ?
            """,
            (token_hash,)
        )


def list_users(exclude_user_id: int) -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, username
            FROM users
            WHERE id != ?
            ORDER BY username_key
            """,
            (exclude_user_id,)
        ).fetchall()

        return [dict(row) for row in rows]


def list_conversations(user_id: int) -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                c.id AS conversation_id,
                c.kind,
                c.name,
                member.user_id AS member_id,
                member_user.username AS member_username
            FROM conversations AS c
            JOIN conversation_members AS current_member
                ON current_member.conversation_id = c.id
                AND current_member.user_id = ?
            JOIN conversation_members AS member
                ON member.conversation_id = c.id
            JOIN users AS member_user
                ON member_user.id = member.user_id
            ORDER BY c.id, member.user_id
            """,
            (user_id,)
        ).fetchall()

        conversations = {}

        for row in rows:
            conversation_id = row["conversation_id"]

            if conversation_id not in conversations:
                conversations[conversation_id] = {
                    "conversation_id": conversation_id,
                    "kind": row["kind"],
                    "name": row["name"],
                    "member_ids": []
                }

            conversation = conversations[conversation_id]

            conversation["member_ids"].append(row["member_id"])

            if (
                row["kind"] == "direct"
                and row["member_id"] != user_id
            ):
                conversation["name"] = row["member_username"]

        return list(conversations.values())


def get_or_create_direct_conversation(user_id: int, recipient_id: int) -> dict:
    if user_id == recipient_id:
        raise ValueError("Cannot create a direct conversation with yourself")

    # Generate a consistent key regardless of user order.
    first_user_id, second_user_id = sorted((user_id, recipient_id))
    direct_pair_key = f"{first_user_id}:{second_user_id}"

    now = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:

        # Prevent simultaneous requests from creating duplicate conversations.
        connection.execute("BEGIN IMMEDIATE")

        # Verify that both users exist.
        users = connection.execute(
            """
            SELECT id, username
            FROM users
            WHERE id IN (?, ?)
            """,
            (first_user_id, second_user_id)
        ).fetchall()

        if len(users) != 2:
            raise ValueError("Both users must exist")

        # Find the existing direct conversation, if it exists.
        existing = connection.execute(
            """
            SELECT id
            FROM conversations
            WHERE kind = 'direct'
              AND direct_pair_key = ?
            """,
            (direct_pair_key,)
        ).fetchone()

        if existing is None:

            # Create a new direct conversation.
            cursor = connection.execute(
                """
                INSERT INTO conversations (
                    kind,
                    name,
                    direct_pair_key,
                    created_by,
                    created_at
                )
                VALUES ('direct', NULL, ?, ?, ?)
                """,
                (direct_pair_key, user_id, now)
            )

            conversation_id = cursor.lastrowid

            # Add both participants.
            connection.executemany(
                """
                INSERT INTO conversation_members (
                    conversation_id,
                    user_id,
                    joined_at
                )
                VALUES (?, ?, ?)
                """,
                [
                    (conversation_id, first_user_id, now),
                    (conversation_id, second_user_id, now)
                ]
            )

        else:
            # Reuse the existing conversation.
            conversation_id = existing["id"]

        # Retrieve all conversation members.
        members = connection.execute(
            """
            SELECT user_id
            FROM conversation_members
            WHERE conversation_id = ?
            ORDER BY user_id
            """,
            (conversation_id,)
        ).fetchall()

        # Find the recipient's username for the conversation display name.
        username_by_id = {
            row["id"]: row["username"]
            for row in users
        }

        return {
            "conversation_id": conversation_id,
            "kind": "direct",
            "name": username_by_id[recipient_id],
            "member_ids": [row["user_id"] for row in members]
        }


def create_group_conversation(creator_id: int, name: str, other_member_ids: list[int]) -> dict:
    name = name.strip()

    # Validate the group name.
    if not 1 <= len(name) <= 50:
        raise ValueError("Group name must be between 1 and 50 characters")

    # Validate the number of members.
    if len(other_member_ids) < 2:
        raise ValueError("A group requires at least two other members")

    # The creator is automatically included.
    if creator_id in other_member_ids:
        raise ValueError("The creator must not be included in member_ids")

    # Reject duplicate members.
    if len(set(other_member_ids)) != len(other_member_ids):
        raise ValueError("Duplicate member IDs are not allowed")

    # Reject invalid user IDs.
    if any(user_id <= 0 for user_id in other_member_ids):
        raise ValueError("Member IDs must be positive")

    # Combine the creator with the other members.
    member_ids = sorted([creator_id, *other_member_ids])

    now = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        # Verify that all members exist.
        placeholders = ", ".join("?" for _ in member_ids)

        count = connection.execute(
            f"SELECT COUNT(*) FROM users WHERE id IN ({placeholders})",
            member_ids
        ).fetchone()[0]

        if count != len(member_ids):
            raise LookupError("One or more group members do not exist")

        # Create the group conversation.
        cursor = connection.execute(
            """
            INSERT INTO conversations (
                kind, name, direct_pair_key, created_by, created_at
            )
            VALUES ('group', ?, NULL, ?, ?)
            """,
            (name, creator_id, now)
        )

        conversation_id = cursor.lastrowid

        # Insert all group memberships.
        connection.executemany(
            """
            INSERT INTO conversation_members (
                conversation_id, user_id, joined_at
            )
            VALUES (?, ?, ?)
            """,
            [
                (conversation_id, user_id, now)
                for user_id in member_ids
            ]
        )

        return {
            "conversation_id": conversation_id,
            "kind": "group",
            "name": name,
            "member_ids": member_ids
        }


def get_conversation_members(conversation_id: int) -> list[int]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT user_id
            FROM conversation_members
            WHERE conversation_id = ?
            ORDER BY user_id
            """,
            (conversation_id,)
        ).fetchall()

        return [row["user_id"] for row in rows]


def is_conversation_member(user_id: int, conversation_id: int) -> bool:
    with get_connection() as connection:
        return _is_conversation_member(
            connection, user_id, conversation_id
        )


def save_message(sender_id: int, request: SendMessage) -> tuple[Message, bool]:
    client_message_id = str(request.client_message_id)

    created_at = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    with get_connection() as connection:

        # Start an immediate transaction to prevent concurrent duplicate inserts.
        connection.execute("BEGIN IMMEDIATE")

        # Check whether the conversation exists.
        conversation = connection.execute(
            """
            SELECT 1
            FROM conversations
            WHERE id = ?
            """,
            (request.conversation_id,)
        ).fetchone()

        if conversation is None:
            raise ConversationNotFound(
                "Conversation does not exist"
            )

        # Verify that the sender belongs to the conversation.
        if not _is_conversation_member(
            connection,sender_id,request.conversation_id
        ):
            raise NotAMember(
                "Sender is not a member of this conversation"
            )

        # Check whether this message was already saved.
        existing = connection.execute(
            """
            SELECT message_id, conversation_id, sender_id,
                   client_message_id, text, created_at
            FROM messages
            WHERE sender_id = ?
              AND client_message_id = ?
            """,
            (sender_id, client_message_id)
        ).fetchone()

        if existing is not None:
            return Message(**dict(existing)), False

        # Insert the new message.
        cursor = connection.execute(
            """
            INSERT INTO messages (
                conversation_id,
                sender_id,
                client_message_id,
                text,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                request.conversation_id,
                sender_id,
                client_message_id,
                request.text,
                created_at
            )
        )

        # Retrieve the complete persisted message.
        row = connection.execute(
            """
            SELECT message_id, conversation_id, sender_id,
                   client_message_id, text, created_at
            FROM messages
            WHERE message_id = ?
            """,
            (cursor.lastrowid,)
        ).fetchone()

        return Message(**dict(row)), True


def messages_after(user_id: int, after: int) -> list[Message]:
    """Return authorized messages with IDs > after, globally ordered by message_id."""

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                m.message_id,
                m.conversation_id,
                m.sender_id,
                m.client_message_id,
                m.text,
                m.created_at
            FROM messages AS m
            WHERE m.message_id > ?
              AND EXISTS (
                  SELECT 1
                  FROM conversation_members AS cm
                  WHERE cm.conversation_id = m.conversation_id
                    AND cm.user_id = ?
              )
            ORDER BY m.message_id
            """,
            (after, user_id)
        ).fetchall()

        return [Message(**dict(row)) for row in rows]

def get_user_by_id(user_id: int) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT id, username
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        return dict(row) if row is not None else None

def _is_conversation_member(
    connection: sqlite3.Connection,
    user_id: int,
    conversation_id: int
) -> bool:

    row = connection.execute(
        """
        SELECT 1
        FROM conversation_members
        WHERE user_id = ?
          AND conversation_id = ?
        """,
        (user_id, conversation_id)
    ).fetchone()

    return row is not None