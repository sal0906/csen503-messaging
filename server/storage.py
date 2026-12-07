"""Member 3: SQLite schema and persistence for accounts, conversations and messages.

Implement the database functions below. Their behavior and data shapes are fixed in
`docs/INTERFACE.md`. Keep each operation transactional and short; never wait for a
socket/HTTP poll while a database transaction is open.
"""

from .contracts import Message, SendMessage


def initialize_db() -> None:
    """Create the data directory, tables, indexes and SQLite settings idempotently."""
    raise NotImplementedError("Member 3: initialize the SQLite database")


def create_user(username: str, username_key: str, password_hash: str) -> dict:
    raise NotImplementedError("Member 3: insert a unique user")


def get_user_by_username_key(username_key: str) -> dict | None:
    raise NotImplementedError("Member 3: look up a user for login")


def create_session(user_id: int, token_hash: str, expires_at: str) -> None:
    raise NotImplementedError("Member 3: persist a hashed session token")


def get_session_user_id(token_hash: str) -> int | None:
    raise NotImplementedError("Member 3: resolve a non-expired session")


def delete_session(token_hash: str) -> None:
    raise NotImplementedError("Member 3: delete the current session")


def list_users(exclude_user_id: int) -> list[dict]:
    raise NotImplementedError("Member 3: list other registered users")


def list_conversations(user_id: int) -> list[dict]:
    raise NotImplementedError("Member 3: list conversations visible to this user")


def get_or_create_direct_conversation(user_id: int, recipient_id: int) -> dict:
    raise NotImplementedError("Member 3: return/create the unique direct conversation")


def create_group_conversation(creator_id: int, name: str, other_member_ids: list[int]) -> dict:
    raise NotImplementedError("Member 3: create a group and all memberships atomically")


def get_conversation_members(conversation_id: int) -> list[int]:
    raise NotImplementedError("Member 3: return all member user IDs")


def is_conversation_member(user_id: int, conversation_id: int) -> bool:
    raise NotImplementedError("Member 3: check conversation membership")


def save_message(sender_id: int, request: SendMessage) -> tuple[Message, bool]:
    """Return (persisted message, inserted). Enforce membership and idempotency."""
    raise NotImplementedError("Member 3: implement the atomic idempotent insert")


def messages_after(user_id: int, after: int) -> list[Message]:
    """Return authorized messages with IDs > after, globally ordered by message_id."""
    raise NotImplementedError("Member 3: implement the authorized history query")
