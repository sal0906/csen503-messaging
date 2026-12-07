"""Member 1: shared messaging service used by both HTTP and WebSocket adapters.

Both adapters must call this module; neither adapter writes directly to SQLite.
See docs/INTERFACE.md for the notification/version contract.
"""

from .contracts import Message, MessageBatch, SendMessage


async def send_message(sender_id: int, request: SendMessage) -> Message:
    """Authorize, persist idempotently, record first insert, then notify all members."""
    raise NotImplementedError("Member 1: implement shared send and broadcast notification")


async def sync_messages(user_id: int, after: int) -> MessageBatch:
    """Return authorized messages with IDs > after, in ascending global ID order."""
    raise NotImplementedError("Member 1: connect this to Member 3's history query")


def get_change_version(user_id: int) -> int:
    """Snapshot the user's notification generation before a long-poll query."""
    raise NotImplementedError("Member 1: implement the per-user notification generation")


async def wait_for_change(user_id: int, observed_version: int, timeout: float) -> None:
    """Wait until generation changes or timeout; all waiters for the user must wake."""
    raise NotImplementedError("Member 1: implement broadcast-safe notification waiting")
