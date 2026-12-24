"""Authenticate and serve the operational WebSocket event stream."""

import asyncio
from contextlib import closing
from time import time

from anyio import CancelScope
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import SQLAlchemyError

from app.database.connection import get_db
from app.models import UserRole
from app.repositories import ticket_repo
from app.services.ws_manager import Connection, OperationalEvent, manager
from app.utils.auth_deps import get_current_user
from app.utils.exceptions import (
    AppBaseException, DatabaseUnavailableError, UnauthorizedError, ValidationError,
)
from app.utils.security import decode_access_token


router = APIRouter(prefix="/ws", tags=["WebSocket"])


def _connection_options(websocket: WebSocket) -> tuple[str, frozenset[int]]:
    """Read a bearer or query token and optional repeated ticket_id filters."""
    params = websocket.query_params
    # Uvicorn uses the scope's query string in handshake access logs.
    websocket.scope["query_string"] = b""
    authorization = websocket.headers.get("authorization")
    token = params.get("token", "")
    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer":
            raise UnauthorizedError()
    if not token:
        raise UnauthorizedError()
    try:
        ticket_ids = frozenset(int(value) for value in params.getlist("ticket_id"))
    except ValueError as exc:
        raise ValidationError("Invalid ticket subscription.") from exc
    if any(not 0 < ticket_id <= 2_147_483_647 for ticket_id in ticket_ids):
        raise ValidationError("Invalid ticket subscription.")
    return token, ticket_ids


def _authenticate(token: str) -> tuple[int, UserRole, float]:
    """Reuse REST authentication with a short-lived database session."""
    expires_at = float(decode_access_token(token)["exp"])
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with closing(get_db()) as sessions:
        user = get_current_user(credentials, next(sessions))
        return user.id, user.role, expires_at


def _support_message(connection: Connection, event: OperationalEvent) -> dict:
    """Recheck assignment at delivery; notify former assignees without ticket data."""
    try:
        with closing(get_db()) as sessions:
            ticket = ticket_repo.get_by_id(next(sessions), event.ticket_id)
            if (ticket is not None and ticket.assignee_id == connection.user_id
                    and event.assignee_id == connection.user_id):
                return event.message()
    except SQLAlchemyError as exc:
        raise DatabaseUnavailableError() from exc
    return OperationalEvent("tickets.scope_changed").message()


async def _serve(websocket: WebSocket, connection: Connection, token: str) -> None:
    """Serialize keepalive replies and events while detecting disconnects."""
    incoming = asyncio.create_task(websocket.receive())
    outgoing = asyncio.create_task(connection.events.get())
    try:
        while True:
            done, _ = await asyncio.wait((incoming, outgoing), return_when=asyncio.FIRST_COMPLETED)
            if incoming in done:
                message = incoming.result()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("text") == "ping":
                    user_id, role, _ = await run_in_threadpool(_authenticate, token)
                    if (user_id, role) != (connection.user_id, connection.role):
                        await websocket.close(code=1008)
                        return
                    await websocket.send_json({"type": "pong"})
                incoming = asyncio.create_task(websocket.receive())
            if outgoing in done:
                event = outgoing.result()
                if event is None or connection.overflowed:
                    await websocket.close(code=1013)
                    return
                # Roles and active status can change during a long-lived connection.
                user_id, role, _ = await run_in_threadpool(_authenticate, token)
                if (user_id, role) != (connection.user_id, connection.role):
                    await websocket.close(code=1008)
                    return
                message = (await run_in_threadpool(_support_message, connection, event)
                           if role == UserRole.SUPPORT and event.ticket_id is not None
                           else event.message())
                await websocket.send_json(message)
                outgoing = asyncio.create_task(connection.events.get())
    finally:
        incoming.cancel()
        outgoing.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(incoming, outgoing, return_exceptions=True)


@router.websocket("/tickets")
async def ticket_events(websocket: WebSocket) -> None:
    """Authenticate before accepting and release the session on every exit path."""
    try:
        token, ticket_ids = _connection_options(websocket)
        user_id, role, expires_at = await run_in_threadpool(_authenticate, token)
        if expires_at <= time():
            raise UnauthorizedError()
    except AppBaseException:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    connection = Connection(user_id, role, ticket_ids)
    manager.register(connection)
    try:
        async with asyncio.timeout(max(0, expires_at - time())):
            await _serve(websocket, connection, token)
    except (AppBaseException, TimeoutError):
        await websocket.close(code=1008)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        manager.disconnect(connection)
