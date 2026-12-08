"""Member 1: shared messaging service used by both HTTP and WebSocket adapters.

Both adapters must call this module; neither adapter writes directly to SQLite.
See docs/INTERFACE.md for the notification/version contract.

Notification design (docs/INTERFACE.md section 7)
-------------------------------------------------
Each user has a monotonically increasing *version* number. Committing a message
bumps the version of every conversation member and wakes every waiter for them.

* A waiter takes a snapshot of the version BEFORE it queries the database.
* If a message commits after the snapshot, `wait_for_change` sees the version
  differs and returns immediately, so no notification is lost between the query
  and the start of the wait.
* Every waiter owns its own Future, so one waiter can never "consume" the event
  and starve the others (the bug a shared asyncio.Event would have).

All of this state is touched only from the event-loop thread and the functions
that mutate it contain no `await`, so no lock is needed.
"""

import asyncio
import logging
from typing import Callable

from . import metrics, storage
from .contracts import Message, MessageBatch, SendMessage

log = logging.getLogger(__name__)

# user_id -> notification generation. Missing means 0.
_versions: dict[int, int] = {}
# user_id -> futures of coroutines currently waiting for that user's version to change.
_waiters: dict[int, set[asyncio.Future]] = {}


def call_metric(hook: Callable, *args) -> None:
    """Call one of Member 2's metrics hooks without ever letting it break chat.

    A metrics bug must not lose or reject a message, so failures are logged and
    swallowed. NotImplementedError (hook not merged yet) is ignored quietly.
    """
    try:
        hook(*args)
    except NotImplementedError:
        pass
    except Exception:
        log.exception("metrics hook %s failed", getattr(hook, "__name__", hook))


def _notify(user_ids: list[int]) -> None:
    """Bump each user's version and wake all of their waiters. Contains no await."""
    for user_id in user_ids:
        _versions[user_id] = _versions.get(user_id, 0) + 1
        for future in _waiters.pop(user_id, ()):
            if not future.done():
                future.set_result(None)


async def send_message(sender_id: int, request: SendMessage) -> Message:
    """Authorize, persist idempotently, record first insert, then notify all members.

    Raises contracts.NotAMember / ConversationNotFound (from storage) for a bad conversation.
    A retry with the same client_message_id returns the original message; it does not
    count as a new accepted message but still notifies (harmless, see TEAM_DECISIONS 6).
    """
    # SQLite is synchronous: run it in a worker thread so the event loop stays free.
    message, inserted = await asyncio.to_thread(storage.save_message, sender_id, request)
    if inserted:
        call_metric(metrics.record_message_accepted, message.message_id)

    # The commit has happened; now (and only now) tell everyone, including the sender.
    members = await asyncio.to_thread(storage.get_conversation_members, message.conversation_id)
    _notify(members)
    return message


async def sync_messages(user_id: int, after: int) -> MessageBatch:
    """Return authorized messages with IDs > after, in ascending global ID order."""
    messages = await asyncio.to_thread(storage.messages_after, user_id, after)
    return MessageBatch(messages=messages)


def get_change_version(user_id: int) -> int:
    """Snapshot the user's notification generation before a long-poll query."""
    return _versions.get(user_id, 0)


async def wait_for_change(user_id: int, observed_version: int, timeout: float) -> None:
    """Wait until the user's version differs from `observed_version`, or `timeout` seconds pass.

    Returns immediately if the version already changed. Never raises on timeout.
    """
    if _versions.get(user_id, 0) != observed_version:
        return

    future: asyncio.Future = asyncio.get_running_loop().create_future()
    _waiters.setdefault(user_id, set()).add(future)
    try:
        await asyncio.wait_for(future, timeout)
    except asyncio.TimeoutError:
        pass
    finally:
        # Also runs on cancellation (client disconnected), so no waiter leaks.
        waiting = _waiters.get(user_id)
        if waiting is not None:
            waiting.discard(future)
            if not waiting:
                _waiters.pop(user_id, None)
