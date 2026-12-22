"""Has the client cancelled this call?

A call runs in a worker thread, and a thread cannot be interrupted: it has to ask. `check` is called where
stopping is still clean: while waiting for a turn, before the provider call, at each chunk of its answer
and just before each write. Past that last check a write goes to its end.
"""

from __future__ import annotations

from asyncio import CancelledError

from anyio import from_thread

__all__ = ["CancelledError", "check"]


def check() -> None:
    """Raise CancelledError if the MCP request this thread works for was cancelled, by the client
    (notifications/cancelled) or because the connection closed."""
    try:
        from_thread.check_cancelled()
    except RuntimeError:
        pass  # called directly, not through the server: there is no request to cancel
