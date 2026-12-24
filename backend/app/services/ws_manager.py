"""Route committed operational events to authenticated WebSocket sessions."""

import asyncio
from dataclasses import dataclass, field
from threading import Lock

from app.models import UserRole


@dataclass(frozen=True)
# Routing IDs are intentionally separate from the public event envelope.
class OperationalEvent:  # pylint: disable=too-many-instance-attributes
    """An event with server-supplied recipient and visibility metadata."""

    type: str
    ticket_id: int | None = None
    asset_id: int | None = None
    recipient_user_id: int | None = None
    assignee_id: int | None = None
    previous_assignee_id: int | None = None
    is_internal: bool = False
    data: dict = field(default_factory=dict)

    def message(self) -> dict:
        """Expose the event payload without its private routing metadata."""
        return {
            "type": self.type, "ticket_id": self.ticket_id, "asset_id": self.asset_id,
            "is_internal": self.is_internal, "data": self.data,
        }


@dataclass(eq=False)
class Connection:
    """One authenticated socket's identity, subscription filter and bounded queue."""

    user_id: int
    role: UserRole
    ticket_ids: frozenset[int]
    loop: asyncio.AbstractEventLoop = field(default_factory=asyncio.get_running_loop)
    events: asyncio.Queue[OperationalEvent | None] = field(
        default_factory=lambda: asyncio.Queue(maxsize=128),
    )
    overflowed: bool = False

    def allows(self, event: OperationalEvent) -> bool:
        """Check ownership, staff privileges and optional ticket subscriptions."""
        if self.ticket_ids and event.ticket_id is not None:
            if event.ticket_id not in self.ticket_ids:
                return False
        if self.role == UserRole.ADMIN:
            return True
        if self.role == UserRole.SUPPORT:
            return event.ticket_id is None or self.user_id in (
                event.assignee_id, event.previous_assignee_id,
            )
        return (
            self.role == UserRole.EMPLOYEE and not event.is_internal
            and event.recipient_user_id == self.user_id
        )

    def enqueue(self, event: OperationalEvent) -> None:
        """Queue on the socket's event loop, signaling closure for a slow client."""
        if self.overflowed:
            return
        if self.events.full():
            self.overflowed = True
            while not self.events.empty():
                self.events.get_nowait()
            self.events.put_nowait(None)
            return
        self.events.put_nowait(event)


class ConnectionManager:
    """Track multiple sockets per user and bridge synchronous service workers to asyncio."""

    def __init__(self) -> None:
        self._connections: dict[int, set[Connection]] = {}
        self._lock = Lock()

    def register(self, connection: Connection) -> None:
        """Register an already authenticated socket."""
        with self._lock:
            self._connections.setdefault(connection.user_id, set()).add(connection)

    def disconnect(self, connection: Connection) -> None:
        """Remove only this socket, retaining other sessions for the user."""
        with self._lock:
            connections = self._connections.get(connection.user_id)
            if connections is not None:
                connections.discard(connection)
                if not connections:
                    del self._connections[connection.user_id]

    def emit(self, event: OperationalEvent) -> None:
        """Schedule authorized deliveries without blocking on socket I/O."""
        with self._lock:
            recipients = [
                connection for connections in self._connections.values()
                for connection in connections if connection.allows(event)
            ]
        for connection in recipients:
            try:
                connection.loop.call_soon_threadsafe(connection.enqueue, event)
            except RuntimeError:
                # A socket's event loop may have stopped after the snapshot.
                self.disconnect(connection)


manager = ConnectionManager()


def emit_after_commit(event: OperationalEvent) -> None:
    """Publish only after the caller's database transaction has committed successfully."""
    manager.emit(event)
