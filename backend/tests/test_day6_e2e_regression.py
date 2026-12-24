"""Exercise Day 6 HTTP and WebSocket contracts against migrated PostgreSQL."""

import csv
from datetime import UTC, datetime, timedelta
from io import StringIO
from secrets import token_urlsafe
from types import GeneratorType, SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.api import ws
from app.database.connection import SessionLocal, get_db, get_engine
from app.database.seed import STARTER_ACCOUNTS
from app.main import app
from app.models import (
    ActivityLog, AssetAssignment, AssetModel, RevokedToken, Ticket, TicketComment, TicketHistory,
    User, UserRole,
)
from app.services import holiday_client, report_service
from app.services.ws_manager import OperationalEvent, manager
from app.utils.security import create_access_token, hash_password


def baseline(connection):
    """Record seeded identities and row counts without reading credentials."""
    users = connection.execute(select(User.id, User.email, User.role, User.is_active)
                               .order_by(User.id)).all()
    counts = tuple(connection.scalar(select(func.count()).select_from(model))
                   for model in (AssetModel, AssetAssignment, Ticket, TicketComment,
                                 TicketHistory, ActivityLog, RevokedToken))
    return users, counts


@pytest.fixture
def api():
    """Allow genuine service commits into savepoints, then roll back all test data."""
    with get_engine().connect() as connection:
        outer = connection.begin()
        before = baseline(connection)
        users, _ = before
        try:

            seed_emails = {email for _, email, _ in STARTER_ACCOUNTS}
            users = [row for row in users if row.email in seed_emails]
            assert len(users) == 3
            assert {role for _, _, role, active in users if active} == set(UserRole)
            ids = {role.value: user_id for user_id, _, role, _ in users}
            password = token_urlsafe(24)
            # Seed passwords are random and unavailable; temporarily replace their hashes.
            connection.execute(update(User).where(User.email.in_(seed_emails)).values(
                password_hash=hash_password(password),
            ))

            def isolated_db():
                with SessionLocal(bind=connection, join_transaction_mode="create_savepoint") as db:
                    yield db

            with patch.dict(app.dependency_overrides, {get_db: isolated_db}), \
                    patch.object(ws, "get_db", isolated_db), TestClient(app) as client:
                tokens = {}
                for user_id, email, role, _ in users:
                    response = client.post("/auth/login", json={"email": email, "password": password})
                    assert response.status_code == 200
                    data = response.json()
                    assert data["user"]["id"] == user_id
                    assert data["user"]["role"] == role.value
                    tokens[role.value] = {"Authorization": "Bearer " + data["access_token"]}

                def request(role, method, path, expected=200, **kwargs):
                    response = client.request(method, path, headers=tokens.get(role, {}), **kwargs)
                    assert response.status_code == expected, (method, path, response.status_code)
                    if expected >= 400:
                        assert set(response.json()) == {"error_code", "message"}
                    return response if response.headers.get("content-type", "").startswith(
                        "text/csv") else response.json()

                yield request, ids, client, tokens, connection
        finally:
            outer.rollback()
            assert baseline(connection) == before


def make_ticket(request, role="EMPLOYEE", **fields):
    return request(role, "POST", "/tickets", 201, json={
        "title": "VPN outage", "description": "Network down", **fields,
    })


def asset_payload(index="lifecycle", **fields):
    return {
        "asset_tag": f"E2E-{index}", "serial_number": f"SER-{index}",
        "name": "Regression laptop", "category": "LAPTOP",
        "specs": {"cpu": "i5", "ram_gb": 16, "storage_gb": 512}, **fields,
    }


def test_employee_only_ticket_creation(api):
    request, ids, _, _, connection = api
    payload = {"title": "VPN outage", "description": "Network down"}
    before = connection.scalar(select(func.count()).select_from(Ticket))
    with patch.object(manager, "emit", wraps=manager.emit) as publisher:
        request(None, "POST", "/tickets", 401, json=payload)
        for role in ("ADMIN", "SUPPORT"):
            request(role, "POST", "/tickets", 403, json=payload)
        assert connection.scalar(select(func.count()).select_from(Ticket)) == before
        publisher.assert_not_called()
        ticket = make_ticket(request)
        assert ticket["requester_id"] == ids["EMPLOYEE"]
        assert connection.scalar(select(func.count()).select_from(Ticket)) == before + 1
        publisher.assert_called_once()


def test_asset_privacy_and_lost_status(api):
    request, ids, *_ = api
    own = request("ADMIN", "POST", "/assets", 201, json=asset_payload("privacy-own"))
    other = request("ADMIN", "POST", "/assets", 201, json=asset_payload("privacy-other"))
    own_path, other_path = f"/assets/{own['id']}", f"/assets/{other['id']}"
    for path in (own_path, other_path):
        request("EMPLOYEE", "GET", path, 403)
        request("EMPLOYEE", "GET", path + "/history", 403)
    request("ADMIN", "POST", own_path + "/assign", json={"user_id": ids["SUPPORT"], "notes": "private"})
    request("ADMIN", "POST", own_path + "/reassign", json={"user_id": ids["EMPLOYEE"]})
    request("ADMIN", "POST", other_path + "/assign", json={"user_id": ids["SUPPORT"]})
    assert {row["id"] for row in request("EMPLOYEE", "GET", "/assets")} & {own["id"], other["id"]} == {own["id"]}
    assert request("EMPLOYEE", "GET", own_path)["history_count"] == 1
    assert all(row["user_id"] == ids["EMPLOYEE"] for row in request("EMPLOYEE", "GET", own_path + "/history"))
    request("EMPLOYEE", "GET", other_path, 403)
    request("EMPLOYEE", "GET", other_path + "/history", 403)
    request("EMPLOYEE", "POST", "/tickets", 403, json={
        "title": "Unrelated asset", "description": "test", "asset_id": other["id"],
    })
    assert len(request("SUPPORT", "GET", own_path + "/history")) == 2
    request("ADMIN", "POST", own_path + "/return", json={"status": "LOST"})
    assert request("ADMIN", "GET", own_path)["status"] == "LOST"
    assert own["id"] in {row["id"] for row in request("ADMIN", "GET", "/assets?status=LOST")}
    request("EMPLOYEE", "GET", own_path, 403)
    request("EMPLOYEE", "GET", own_path + "/history", 403)
    request("ADMIN", "POST", own_path + "/assign", 409, json={"user_id": ids["EMPLOYEE"]})


def test_logout_revocation(api):
    request, ids, client, tokens, connection = api
    other_token = create_access_token(str(ids["EMPLOYEE"]), "EMPLOYEE")
    logged_out = tokens["EMPLOYEE"]
    with client.websocket_connect("/ws/tickets", headers=logged_out) as socket:
        request("EMPLOYEE", "POST", "/auth/logout")
        request("EMPLOYEE", "GET", "/auth/me", 401)
        request("EMPLOYEE", "POST", "/tickets", 401, json={"title": "Test", "description": "Test"})
        socket.send_text("ping")
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/tickets", headers=logged_out):
            pytest.fail("Revoked token accepted")
    assert client.get("/auth/me", headers={"Authorization": "Bearer " + other_token}).status_code == 200
    assert connection.scalar(select(func.count()).select_from(RevokedToken)) >= 1


def test_history_activity_and_priority_override(api):
    request, ids, client, tokens, connection = api
    private_text = "sensitive-ticket-text-example"
    ticket = make_ticket(request, title=private_text, description=private_text, priority="LOW")
    path = f"/tickets/{ticket['id']}"
    assert request("EMPLOYEE", "GET", path + "/history")[0]["field_changed"] == "created"
    request("SUPPORT", "GET", path + "/history", 403)
    request("EMPLOYEE", "PATCH", path + "/priority", 403, json={"priority": "HIGH"})
    request("SUPPORT", "PATCH", path + "/priority", 403, json={"priority": "HIGH"})
    request("ADMIN", "PATCH", path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    history_before = connection.scalar(select(func.count()).select_from(TicketHistory))
    activity_before = connection.scalar(select(func.count()).select_from(ActivityLog))
    with patch.object(Session, "commit", side_effect=SQLAlchemyError("Injected failure")), \
            patch.object(manager, "emit", wraps=manager.emit) as publisher:
        request("ADMIN", "PATCH", path + "/priority", 503, json={"priority": "HIGH"})
        publisher.assert_not_called()
    assert connection.scalar(select(func.count()).select_from(TicketHistory)) == history_before
    assert connection.scalar(select(func.count()).select_from(ActivityLog)) == activity_before
    assert request("ADMIN", "GET", path)["priority"] == "LOW"
    with client.websocket_connect("/ws/tickets", headers=tokens["SUPPORT"]) as socket:
        updated = request("ADMIN", "PATCH", path + "/priority", json={"priority": "HIGH"})
        assert updated["priority"] == "HIGH"
        assert datetime.fromisoformat(updated["sla"]["due_at"]) == datetime.fromisoformat(ticket["created_at"]) + timedelta(hours=4)
        assert socket.receive_json()["type"] == "ticket.priority_changed"
    request("SUPPORT", "PATCH", path + "/status", json={"status": "IN_PROGRESS"})
    request("SUPPORT", "PATCH", path + "/status", json={"status": "RESOLVED"})
    request("ADMIN", "PATCH", path + "/status", json={"status": "CLOSED"})
    request("ADMIN", "PATCH", path + "/priority", 409, json={"priority": "LOW"})
    history = request("ADMIN", "GET", path + "/history")
    assert any(row["field_changed"] == "priority" and row["old_value"] == "LOW" and row["new_value"] == "HIGH" and row["actor_id"] == ids["ADMIN"] for row in history)
    assert {row["new_value"] for row in history if row["field_changed"] == "status"} >= {"IN_PROGRESS", "RESOLVED", "CLOSED"}
    assert request("SUPPORT", "GET", path + "/history") == history
    assert request("EMPLOYEE", "GET", path + "/history") == history
    request(None, "GET", "/activity-logs", 401)
    request("EMPLOYEE", "GET", "/activity-logs", 403)
    request("SUPPORT", "GET", "/activity-logs", 403)
    logs = request("ADMIN", "GET", f"/activity-logs?entity_type=ticket&entity_id={ticket['id']}")
    assert logs["total"] >= 6
    assert {row["action"] for row in logs["items"] if row["outcome"] == "SUCCESS"} >= {
        "create_ticket", "assign_ticket", "update_ticket_priority", "update_ticket_status",
    }
    assert private_text not in str(logs) and private_text not in str(history)
    assert connection.scalar(select(func.count()).select_from(TicketHistory).where(TicketHistory.ticket_id == ticket["id"])) == len(history)
    assert len(request("ADMIN", "GET", "/activity-logs?limit=1")["items"]) == 1


def test_auth_and_ticket_privacy(api):
    request, ids, client, tokens, _ = api
    request(None, "GET", "/auth/me", 401)
    for role, user_id in ids.items():
        assert request(role, "GET", "/auth/me")["id"] == user_id
    credentials = {"email": "day6@example.test", "password": token_urlsafe(24)}
    registered = request("ADMIN", "POST", "/users", 201, json={
        **credentials, "full_name": "Regression employee", "role": "EMPLOYEE",
    })
    assert registered["role"] == "EMPLOYEE"
    request(None, "POST", "/auth/login", 401, json={**credentials, "password": token_urlsafe(24)})
    assert client.get("/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401

    own = make_ticket(request)
    login = request(None, "POST", "/auth/login", json=credentials)
    tokens["OTHER_EMPLOYEE"] = {"Authorization": "Bearer " + login["access_token"]}
    other = make_ticket(request, "OTHER_EMPLOYEE")
    assert other["requester_id"] == registered["id"]
    path = f"/tickets/{own['id']}"
    visible = request("EMPLOYEE", "GET", "/tickets")
    assert own["id"] in {ticket["id"] for ticket in visible}
    assert all(ticket["requester_id"] == ids["EMPLOYEE"] for ticket in visible)
    assert {ticket["id"] for ticket in request("ADMIN", "GET", "/tickets")} >= {
        own["id"], other["id"],
    }
    request("ADMIN", "PATCH", path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    request("EMPLOYEE", "GET", f"/tickets/{other['id']}", 403)
    request("EMPLOYEE", "PATCH", path + "/assign", 403, json={"assignee_id": ids["SUPPORT"]})
    request("EMPLOYEE", "PATCH", path + "/status", 403, json={"status": "IN_PROGRESS"})
    public = request("EMPLOYEE", "POST", path + "/comments", 201, json={"body": "Public"})
    internal = {"body": "Private diagnostic", "is_internal": True}
    request("EMPLOYEE", "POST", path + "/comments", 403, json=internal)
    private = request("SUPPORT", "POST", path + "/comments", 201, json=internal)
    assert request("EMPLOYEE", "GET", path + "/comments") == [public]
    for role in ("ADMIN", "SUPPORT"):
        assert request(role, "GET", path + "/comments") == [public, private]
    request("SUPPORT", "PATCH", path + "/status", json={"status": "IN_PROGRESS"})
    resolved = request("SUPPORT", "PATCH", path + "/status", json={"status": "RESOLVED"})
    request("SUPPORT", "PATCH", path + "/status", 403, json={"status": "CLOSED"})
    closed = request("ADMIN", "PATCH", path + "/status", json={"status": "CLOSED"})
    assert closed["status"] == "CLOSED" and closed["closed_at"]
    assert closed["resolved_at"] == resolved["resolved_at"]
    assert closed["sla"] == resolved["sla"]


def test_support_assigned_only(api):
    request, ids, client, tokens, _ = api
    second_support = {"email": "support-b@example.test", "password": token_urlsafe(24)}
    second = request("ADMIN", "POST", "/users", 201, json={
        **second_support, "full_name": "Support B", "role": "SUPPORT",
    })
    login = request(None, "POST", "/auth/login", json=second_support)
    tokens["SUPPORT_B"] = {"Authorization": "Bearer " + login["access_token"]}
    other_employee = {"email": "employee-b@example.test", "password": token_urlsafe(24)}
    request("ADMIN", "POST", "/users", 201, json={
        **other_employee, "full_name": "Employee B", "role": "EMPLOYEE",
    })
    login = request(None, "POST", "/auth/login", json=other_employee)
    tokens["EMPLOYEE_B"] = {"Authorization": "Bearer " + login["access_token"]}

    a_id, b_id = ids["SUPPORT"], second["id"]
    with client.websocket_connect("/ws/tickets", headers=tokens["SUPPORT"]) as socket:
        unassigned = make_ticket(request)
        b_ticket = make_ticket(request, "EMPLOYEE_B")
        a_ticket = make_ticket(request)
        a_path, b_path = f"/tickets/{a_ticket['id']}", f"/tickets/{b_ticket['id']}"
        pending_path = f"/tickets/{unassigned['id']}"
        assert not request("SUPPORT_B", "GET", "/tickets")
        request("ADMIN", "PATCH", b_path + "/assign", json={"assignee_id": b_id})
        request("ADMIN", "PATCH", a_path + "/assign", json={"assignee_id": a_id})
        # No unassigned creation or B assignment event may precede A's assignment.
        assert socket.receive_json() == {
            "type": "ticket.assigned", "ticket_id": a_ticket["id"], "asset_id": None,
            "is_internal": False, "data": {"assignee_id": a_id},
        }
        all_ids = {unassigned["id"], a_ticket["id"], b_ticket["id"]}
        assert all_ids <= {row["id"] for row in request("ADMIN", "GET", "/tickets")}
        for role, assigned_id, ticket in (("SUPPORT", a_id, a_ticket), ("SUPPORT_B", b_id, b_ticket)):
            rows = request(role, "GET", "/tickets")
            assert {row["id"] for row in rows} & all_ids == {ticket["id"]}
            assert all(row["assignee_id"] == assigned_id for row in rows)
            filtered = request(role, "GET", f"/tickets?assignee_id={assigned_id}&status=OPEN")
            assert {row["id"] for row in filtered} == {row["id"] for row in rows if row["status"] == "OPEN"}
            csv_rows = list(csv.DictReader(StringIO(request(role, "GET", "/reports/tickets.csv").text)))
            assert {int(row["id"]) for row in csv_rows} & all_ids == {ticket["id"]}
            assert request(role, "GET", "/reports/summary")["tickets"]["total"] == len(rows)
        employee_ids = {row["id"] for row in request("EMPLOYEE", "GET", "/tickets")}
        assert employee_ids & all_ids == {unassigned["id"], a_ticket["id"]}
        request("SUPPORT", "GET", f"/tickets?assignee_id={b_id}", 403)
        for role, forbidden_paths in (("SUPPORT", (b_path, pending_path)), ("SUPPORT_B", (a_path, pending_path))):
            for target in forbidden_paths:
                request(role, "GET", target, 403)
                request(role, "GET", target + "/comments", 403)
                request(role, "PATCH", target + "/status", 403, json={"status": "IN_PROGRESS"})
                request(role, "PATCH", target + "/assign", 403, json={"assignee_id": a_id})
                request(role, "POST", target + "/comments", 403, json={"body": "Unauthorized"})
        request("SUPPORT", "POST", a_path + "/comments", 201, json={"body": "Private", "is_internal": True})
        assert socket.receive_json()["type"] == "ticket.comment_added"
        assert not request("EMPLOYEE", "GET", a_path + "/comments")
        request("SUPPORT", "PATCH", a_path + "/assign", json={"assignee_id": b_id})
        safe_refresh = {"type": "tickets.scope_changed", "ticket_id": None, "asset_id": None,
                        "is_internal": False, "data": {}}
        assert socket.receive_json() == safe_refresh
        request("SUPPORT", "GET", a_path, 403)
        # Previously queued ticket events must also lose their payload at delivery.
        stale_event = OperationalEvent("ticket.status_changed", ticket_id=a_ticket["id"], assignee_id=a_id)
        assert ws._support_message(SimpleNamespace(user_id=a_id), stale_event) == safe_refresh
        request("SUPPORT_B", "PATCH", b_path + "/status", json={"status": "IN_PROGRESS"})
        request("ADMIN", "PATCH", pending_path + "/assign", json={"assignee_id": a_id})
        assert socket.receive_json()["ticket_id"] == unassigned["id"]

    with client.websocket_connect("/ws/tickets", headers=tokens["SUPPORT_B"]) as socket:
        request("SUPPORT", "PATCH", pending_path + "/status", json={"status": "IN_PROGRESS"})
        request("SUPPORT_B", "PATCH", a_path + "/status", json={"status": "IN_PROGRESS"})
        assert socket.receive_json()["ticket_id"] == a_ticket["id"]


def test_asset_lifecycle_and_rollback(api):
    request, ids, *_ = api
    payload = asset_payload()
    for role in ("EMPLOYEE", "SUPPORT"):
        request(role, "POST", "/assets", 403, json=payload)
    asset = request("ADMIN", "POST", "/assets", 201, json=payload)
    assert asset["status"] == "AVAILABLE"
    request("ADMIN", "POST", "/assets", 409, json=payload)
    path = f"/assets/{asset['id']}"
    employee = {"user_id": ids["EMPLOYEE"]}
    support = {"user_id": ids["SUPPORT"]}
    request("EMPLOYEE", "POST", path + "/assign", 403, json=employee)
    first = request("SUPPORT", "POST", path + "/assign", json=employee)
    assert first["assigned_by_id"] == ids["SUPPORT"]
    assert first["user_id"] == ids["EMPLOYEE"]
    request("ADMIN", "POST", path + "/assign", 409, json=support)
    request("ADMIN", "POST", path + "/reassign", 409, json=employee)
    before = request("ADMIN", "GET", path)
    assert before["status"] == "ASSIGNED" and before["active_assignment"] == first
    assert before["history_count"] == 1
    with patch.object(Session, "commit", side_effect=SQLAlchemyError("Injected failure")) as commit:
        request("ADMIN", "POST", path + "/reassign", 503, json=support)
        commit.assert_called_once()
    assert request("ADMIN", "GET", path) == before
    assert request("ADMIN", "GET", path + "/history") == [first]
    second = request("ADMIN", "POST", path + "/reassign", json=support)
    assert second["user_id"] == ids["SUPPORT"] and second["id"] != first["id"]
    history = request("SUPPORT", "GET", path + "/history")
    assert [row["id"] for row in history] == [first["id"], second["id"]]
    assert history[0]["returned_at"] and history[1]["returned_at"] is None
    with patch.object(Session, "commit", side_effect=SQLAlchemyError("Injected failure")):
        request("SUPPORT", "POST", path + "/return", 503)
    assert request("SUPPORT", "GET", path + "/history") == history
    returned = request("SUPPORT", "POST", path + "/return", json={"notes": "Checked"})
    assert returned["id"] == second["id"] and returned["returned_at"]
    assert "Checked" in returned["notes"]
    detail = request("ADMIN", "GET", path)
    assert detail["status"] == "AVAILABLE" and detail["active_assignment"] is None
    assert detail["history_count"] == 2
    request("SUPPORT", "POST", path + "/return", 409)


def test_classification_and_sla(api):
    request, ids, _, _, connection = api
    first = make_ticket(request)
    second = make_ticket(request)
    for ticket in (first, second):
        assert (ticket["category"], ticket["priority"], ticket["status"]) == (
            "NETWORK", "CRITICAL", "OPEN",
        )
        created = datetime.fromisoformat(ticket["created_at"])
        assert datetime.fromisoformat(ticket["sla"]["due_at"]) == created + timedelta(hours=2)
        assert created.utcoffset() == timedelta(0)
        assert ticket["sla"]["sla_status"] == "ON_TRACK"
    path = f"/tickets/{first['id']}"
    request("ADMIN", "PATCH", path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    for age, expected in ((105, "AT_RISK"), (125, "BREACHED")):
        connection.execute(update(Ticket).where(Ticket.id == first["id"]).values(
            created_at=datetime.now(UTC) - timedelta(minutes=age),
        ))
        sla = request("EMPLOYEE", "GET", path)["sla"]
        assert sla["sla_status"] == expected
        assert sla["is_breached"] == (expected == "BREACHED")
    request("SUPPORT", "PATCH", path + "/status", json={"status": "IN_PROGRESS"})
    resolved = request("SUPPORT", "PATCH", path + "/status", json={"status": "RESOLVED"})
    assert resolved["sla"]["sla_status"] == "MET_LATE"
    assert request("EMPLOYEE", "GET", path)["sla"] == resolved["sla"]


def test_websocket_commit_order_and_rollback(api):
    request, ids, client, tokens, connection = api
    with pytest.raises(WebSocketDisconnect) as denied:
        with client.websocket_connect("/ws/tickets"):
            pytest.fail("Unauthenticated socket accepted")
    assert denied.value.code == 1008

    timeline = []
    original_commit = Session.commit
    original_emit = manager.emit

    def commit(db):
        original_commit(db)
        timeline.append("commit")

    def emit(event):
        assert timeline[-1] == "commit"
        timeline.append(event.type)
        original_emit(event)

    with client.websocket_connect("/ws/tickets", headers=tokens["ADMIN"]) as socket:
        socket.send_text("ping")
        assert socket.receive_json() == {"type": "pong"}
        with patch.object(Session, "commit", autospec=True, side_effect=commit), \
                patch.object(manager, "emit", side_effect=emit) as publisher:
            ticket = make_ticket(request)
            assert timeline == ["commit", "ticket.created"]
            publisher.assert_called_once()
            assert socket.receive_json() == {
                "type": "ticket.created", "ticket_id": ticket["id"], "asset_id": None,
                "is_internal": False, "data": {"status": "OPEN"},
            }
            path = f"/tickets/{ticket['id']}"
            actions = [
                ("PATCH", path + "/assign", {"assignee_id": ids["SUPPORT"]}, "ticket.assigned"),
                ("PATCH", path + "/status", {"status": "IN_PROGRESS"}, "ticket.status_changed"),
                ("POST", path + "/comments", {"body": "Public update"}, "ticket.comment_added"),
            ]
            for method, target, body, event_type in actions:
                role = "ADMIN" if target.endswith("/assign") else "SUPPORT"
                request(role, method, target, 201 if method == "POST" else 200, json=body)
                assert timeline[-2:] == ["commit", event_type]
                message = socket.receive_json()
                assert message["type"] == event_type and message["ticket_id"] == ticket["id"]

        # Every write has already flushed before the injected commit failure.
        before = connection.execute(select(Ticket.__table__).order_by(Ticket.id)).all()
        comments = connection.execute(select(TicketComment.__table__)).all()
        failures = [
            ("POST", "/tickets", {"title": "Rollback", "description": "Rollback"}),
            ("PATCH", path + "/assign", {"assignee_id": ids["ADMIN"]}),
            ("PATCH", path + "/status", {"status": "RESOLVED"}),
            ("POST", path + "/comments", {"body": "Rolled back"}),
        ]
        with patch.object(manager, "emit", wraps=manager.emit) as publisher, \
                patch.object(Session, "commit", side_effect=SQLAlchemyError("Injected failure")) as failed:
            for method, target, body in failures:
                role = "EMPLOYEE" if target == "/tickets" else "SUPPORT"
                request(role, method, target, 503, json=body)
            assert failed.call_count == len(failures)
            publisher.assert_not_called()
        assert connection.execute(select(Ticket.__table__).order_by(Ticket.id)).all() == before
        assert connection.execute(select(TicketComment.__table__)).all() == comments


def test_reports_and_csv_formula_escaping(api):
    request, ids, _, _, connection = api
    initial = {role: request(role, "GET", "/reports/summary") for role in ("ADMIN", "SUPPORT")}
    ticket_ids, asset_ids = [], []
    prefixes = ("=", "+", "-", "@", "\t", "\r")
    for prefix_index, prefix in enumerate(prefixes):
        value = prefix + "SUM(1,2)"
        ticket = make_ticket(request, title=value, description=value)
        request("ADMIN", "PATCH", f"/tickets/{ticket['id']}/assign", json={"assignee_id": ids["SUPPORT"]})
        asset = request("ADMIN", "POST", "/assets", 201, json=asset_payload(
            str(prefix_index), name=value,
        ))
        ticket_ids.append(ticket["id"])
        asset_ids.append(asset["id"])
        # API text fields trim leading whitespace. Persist raw legacy values to exercise
        # the export boundary for tab and carriage-return prefixes as well.
        if prefix in ("\t", "\r"):
            connection.execute(update(Ticket).where(Ticket.id == ticket["id"]).values(
                title=value, description=value,
            ))
            connection.execute(update(AssetModel).where(AssetModel.id == asset["id"]).values(
                name=value,
            ))
    for suffix in ("summary", "tickets.csv", "assets.csv"):
        request("EMPLOYEE", "GET", "/reports/" + suffix, 403)
    for role in ("ADMIN", "SUPPORT"):
        summary = request(role, "GET", "/reports/summary")
        assert summary["tickets"]["total"] == initial[role]["tickets"]["total"] + len(prefixes)
        assert summary["assets"]["total"] == initial[role]["assets"]["total"] + len(prefixes)
        assert summary["tickets"]["by_status"]["OPEN"] == initial[role]["tickets"]["by_status"]["OPEN"] + len(prefixes)
        assert summary["tickets"]["by_sla_status"]["ON_TRACK"] == initial[role]["tickets"]["by_sla_status"]["ON_TRACK"] + len(prefixes)
        assert summary["assets"]["by_status"]["AVAILABLE"] == initial[role]["assets"]["by_status"]["AVAILABLE"] + len(prefixes)
        for filename, fields in (("tickets.csv", ("title", "description")),
                                 ("assets.csv", ("name",))):
            response = request(role, "GET", "/reports/" + filename)
            assert response.headers["content-disposition"] == f'attachment; filename="{filename}"'
            expected_ids = ticket_ids if filename == "tickets.csv" else asset_ids
            rows = [row for row in csv.DictReader(StringIO(response.text, newline=""))
                    if int(row["id"]) in expected_ids]
            assert len(rows) == len(prefixes)
            for field in fields:
                assert [row[field] for row in rows] == ["'" + prefix + "SUM(1,2)" for prefix in prefixes]

    with Session(bind=connection) as db:
        for export, fields in ((report_service.export_tickets_csv, ("title", "description")),
                               (report_service.export_assets_csv, ("name",))):
            chunks = export(db)
            assert isinstance(chunks, GeneratorType)
            header = next(chunks)
            assert all(field in header for field in fields)
            assert next(chunks).startswith(str(ticket_ids[0] if "title" in fields else asset_ids[0]))
            chunks.close()


def test_report_average_resolution_hours(api):
    request, ids, _, _, connection = api
    assert request("ADMIN", "GET", "/reports/summary")["tickets"]["avg_resolution_hours"] == 0.0
    created = datetime.now(UTC) - timedelta(hours=12)
    for status, hours, assignee in (("RESOLVED", 2, ids["SUPPORT"]),
                                    ("CLOSED", 6, None), ("OPEN", None, ids["SUPPORT"])):
        ticket = make_ticket(request)
        connection.execute(update(Ticket).where(Ticket.id == ticket["id"]).values(
            status=status, assignee_id=assignee, created_at=created,
            resolved_at=created + timedelta(hours=hours) if hours is not None else None,
        ))
    assert request("ADMIN", "GET", "/reports/summary")["tickets"]["avg_resolution_hours"] == 4.0
    assert request("SUPPORT", "GET", "/reports/summary")["tickets"]["avg_resolution_hours"] == 2.0


def test_admin_user_management(api):
    request, ids, *_ = api
    admin = ids["ADMIN"]
    employee = ids["EMPLOYEE"]
    role_path = f"/admin/users/{employee}/role"
    status_path = f"/admin/users/{employee}/status"
    for role in ("SUPPORT", "EMPLOYEE"):
        request(role, "GET", "/admin/users", 403)
        request(role, "PATCH", role_path, 403, json={"role": "SUPPORT"})
        request(role, "PATCH", status_path, 403, json={"is_active": False})
    request("EMPLOYEE", "GET", "/users", 403)
    directory = request("SUPPORT", "GET", "/users")
    assert {row["id"] for row in directory} >= set(ids.values())
    page = request("ADMIN", "GET", "/admin/users?role=EMPLOYEE&is_active=true&limit=1")
    assert page["total"] >= 1 and page["items"][0]["role"] == "EMPLOYEE"
    assert page["items"][0]["is_active"] is True
    assert request("ADMIN", "PATCH", role_path, json={"role": "SUPPORT"})["role"] == "SUPPORT"
    assert request("EMPLOYEE", "GET", "/auth/me")["role"] == "SUPPORT"
    request("EMPLOYEE", "POST", "/tickets", 403, json={
        "title": "Role changed", "description": "Creation must use current database role",
    })
    assert request("ADMIN", "PATCH", status_path, json={"is_active": False})["is_active"] is False
    request("EMPLOYEE", "GET", "/auth/me", 401)
    request("ADMIN", "PATCH", role_path, 409, json={"role": "EMPLOYEE"})
    assert request("ADMIN", "PATCH", status_path, json={"is_active": True})["is_active"] is True
    assert request("ADMIN", "PATCH", role_path, json={"role": "EMPLOYEE"})["role"] == "EMPLOYEE"
    request("ADMIN", "PATCH", f"/admin/users/{admin}/status", 409, json={"is_active": False})
    request("ADMIN", "PATCH", f"/admin/users/{admin}/role", 409, json={"role": "SUPPORT"})
    assert request("ADMIN", "GET", "/auth/me")["role"] == "ADMIN"


def test_admin_user_provisioning(api):
    request, _, _, _, connection = api
    password = token_urlsafe(24)
    payload = {"full_name": "Provisioned user", "email": "provisioned@example.test",
               "password": password, "role": "EMPLOYEE"}
    before = connection.scalar(select(func.count()).select_from(User))
    for role, expected in ((None, 401), ("SUPPORT", 403), ("EMPLOYEE", 403)):
        request(role, "POST", "/users", expected, json=payload)
    for role in (None, "EMPLOYEE", "SUPPORT", "ADMIN"):
        request(role, "POST", "/auth/register", 403, json=payload)
    for invalid in ({"email": "broken"}, {"password": "short"}, {"role": "OWNER"},
                    {"full_name": "  "}):
        request("ADMIN", "POST", "/users", 422, json={**payload, **invalid})
    assert connection.scalar(select(func.count()).select_from(User)) == before
    for role in ("EMPLOYEE", "SUPPORT", "ADMIN"):
        credentials = {"email": f"provisioned-{role.lower()}@example.test", "password": password}
        body = {**payload, **credentials, "role": role}
        created = request("ADMIN", "POST", "/users", 201, json=body)
        assert created["role"] == role and created["is_active"]
        assert "password" not in created and "password_hash" not in created
        hashed = connection.scalar(select(User.password_hash).where(User.id == created["id"]))
        assert hashed.startswith("pbkdf2_sha256$") and hashed != password
        assert request(None, "POST", "/auth/login", json=credentials)["user"] == created
        request("ADMIN", "POST", "/users", 409, json=body)
        assert created["id"] in {user["id"] for user in request("SUPPORT", "GET", "/users")}
    assert connection.scalar(select(func.count()).select_from(User)) == before + 3


def test_cached_holiday_fallback(api):
    request, *_ = api
    path = "/holidays?year=2026&country_code=de"
    sample = {"date": "2026-01-01", "name": "New Year's Day", "localName": "Neujahr",
              "countryCode": "DE", "global": True, "types": ["Public"]}
    with patch.dict(holiday_client._cache, clear=True), \
            patch.object(holiday_client, "monotonic", return_value=100) as clock, \
            patch.object(httpx.AsyncClient, "get") as fetch:
        request(None, "GET", path, 401)
        for query in ("country_code=DEU", "year=0", "year=10000"):
            request("EMPLOYEE", "GET", "/holidays?" + query, 422)
        fetch.assert_not_awaited()
        url = f"{holiday_client.NAGER_URL}/2026/DE"
        fetch.return_value = httpx.Response(200, json=[sample], request=httpx.Request("GET", url))
        live = request("EMPLOYEE", "GET", path)
        assert live["source"] == "live" and live["data_available"]
        assert live["holidays"][0]["date"] == sample["date"]
        assert request("SUPPORT", "GET", "/holidays?year=2026&country_code=DE") == live
        fetch.assert_awaited_once_with(url)
        clock.return_value += holiday_client.CACHE_TTL_SECONDS + 1
        fetch.side_effect = httpx.ReadTimeout("Injected timeout")
        stale = request("ADMIN", "GET", path)
        assert stale["source"] == "fallback" and stale["data_available"]
        assert stale["holidays"] == live["holidays"]
        assert request("EMPLOYEE", "GET", path) == stale
        assert fetch.await_count == 2
        cold = request("SUPPORT", "GET", "/holidays?year=2026&country_code=IN")
        assert cold["source"] == "fallback" and not cold["data_available"]
        assert cold["holidays"] == []
