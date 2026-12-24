"""Exercise Day 3 against a migrated PostgreSQL database with the three seeded roles."""

from datetime import datetime, timedelta
from secrets import token_urlsafe
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal, get_db, get_engine
from app.main import app
from app.models import User, UserRole
from app.services import holiday_client
from app.utils.security import create_access_token


@pytest.fixture(name="api")
def isolated_api():
    """Use real authentication and isolate service commits inside an outer transaction."""
    with get_engine().connect() as connection:
        outer = connection.begin()
        try:
            roles = connection.execute(
                select(User.role, User.id).where(User.is_active.is_(True)).order_by(User.id)
            )
            ids = {}
            for role, user_id in roles:
                ids.setdefault(role.value, user_id)
            assert set(ids) == {role.value for role in UserRole}

            def isolated_db():
                with SessionLocal(bind=connection, join_transaction_mode="create_savepoint") as db:
                    yield db

            overrides = patch.dict(app.dependency_overrides, {get_db: isolated_db})
            with overrides, TestClient(app) as client:
                def request(role, method, path, expected=200, **kwargs):
                    headers = {}
                    if role:
                        token_role = "EMPLOYEE" if role == "OTHER_EMPLOYEE" else role
                        token = create_access_token(str(ids[role]), token_role)
                        headers["Authorization"] = f"Bearer {token}"
                    response = client.request(method, path, headers=headers, **kwargs)
                    assert response.status_code == expected, (method, path, response.status_code)
                    if expected >= 400:
                        assert set(response.json()) == {"error_code", "message"}
                    return response.json()

                yield request, ids
        finally:
            outer.rollback()


def _create(request, role="EMPLOYEE"):
    return request(role, "POST", "/tickets", 201, json={
        "title": "VPN outage", "description": "Network down",
    })


def _create_other_employee_ticket(request, ids):
    user = request("ADMIN", "POST", "/users", 201, json={
        "email": "other-day3@example.test", "full_name": "Other employee",
        "password": token_urlsafe(24),
    })
    ids["OTHER_EMPLOYEE"] = user["id"]
    return _create(request, "OTHER_EMPLOYEE")


def test_creation_and_ownership(api):
    """Verify classification, the UTC deadline, ownership and staff-only operations."""
    request, ids = api
    own = _create(request)
    other = _create_other_employee_ticket(request, ids)
    assert own["requester_id"] == ids["EMPLOYEE"]
    assert (own["category"], own["priority"], own["status"]) == ("NETWORK", "CRITICAL", "OPEN")
    sla = own["sla"]
    assert sla["sla_status"] == "ON_TRACK" and not sla["is_breached"]
    assert datetime.fromisoformat(sla["due_at"]) == (
        datetime.fromisoformat(own["created_at"]) + timedelta(hours=2)
    )
    visible = request("EMPLOYEE", "GET", "/tickets")
    assert own["id"] in {row["id"] for row in visible}
    assert all(row["requester_id"] == ids["EMPLOYEE"] for row in visible)
    listed = request("ADMIN", "GET", "/tickets")
    assert {own["id"], other["id"]} <= {row["id"] for row in listed}
    assert not {own["id"], other["id"]} & {row["id"] for row in request("SUPPORT", "GET", "/tickets")}
    request("EMPLOYEE", "GET", f"/tickets/{other['id']}", 403)
    path = f"/tickets/{own['id']}"
    request("EMPLOYEE", "PATCH", path + "/status", 403, json={"status": "IN_PROGRESS"})
    request("EMPLOYEE", "PATCH", path + "/assign", 403, json={"assignee_id": ids["SUPPORT"]})


def test_resolution_and_closure(api):
    """Only an administrator can close a resolved ticket, preserving its SLA."""
    request, ids = api
    path = f"/tickets/{_create(request)['id']}"
    request("ADMIN", "PATCH", path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    status_path = path + "/status"
    started = request("SUPPORT", "PATCH", status_path, json={"status": "IN_PROGRESS"})
    assert started["status"] == "IN_PROGRESS"
    resolved = request("SUPPORT", "PATCH", status_path, json={"status": "RESOLVED"})
    assert resolved["status"] == "RESOLVED" and resolved["resolved_at"]
    request("SUPPORT", "PATCH", status_path, 403, json={"status": "CLOSED"})
    assert request("EMPLOYEE", "GET", path) == resolved
    closed = request("ADMIN", "PATCH", status_path, json={"status": "CLOSED"})
    assert closed["status"] == "CLOSED" and closed["closed_at"]
    assert closed["resolved_at"] == resolved["resolved_at"]
    assert closed["sla"] == resolved["sla"]
    request("ADMIN", "PATCH", status_path, 422, json={"status": "IN_PROGRESS"})


def test_comment_visibility(api):
    """Keep internal messages private and reject cross-requester comment access."""
    request, ids = api
    ticket_path = f"/tickets/{_create(request)['id']}"
    request("ADMIN", "PATCH", ticket_path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    path = ticket_path + "/comments"
    public = request("EMPLOYEE", "POST", path, 201, json={"body": "Follow-up"})
    note = {"body": "Staff only", "is_internal": True}
    request("EMPLOYEE", "POST", path, 403, json=note)
    internal = request("SUPPORT", "POST", path, 201, json=note)
    assert request("EMPLOYEE", "GET", path) == [public]
    assert request("ADMIN", "GET", path) == [public, internal]
    other = f"/tickets/{_create_other_employee_ticket(request, ids)['id']}/comments"
    request("EMPLOYEE", "GET", other, 403)
    request("EMPLOYEE", "POST", other, 403, json={"body": "Follow-up"})


@pytest.mark.parametrize("action", ["assign", "status"])
def test_failed_writes(api, action):
    """Check validation failures and actual rollback after a flushed update."""
    request, ids = api
    path = f"/tickets/{_create(request)['id']}"
    before = request("ADMIN", "PATCH", path + "/assign", json={"assignee_id": ids["SUPPORT"]})
    assert before["assignee_id"] == ids["SUPPORT"]
    if action == "assign":
        invalid, valid = {"assignee_id": ids["EMPLOYEE"]}, {"assignee_id": ids["ADMIN"]}
    else:
        invalid, valid = {"status": "RESOLVED"}, {"status": "IN_PROGRESS"}
    target = f"{path}/{action}"
    request("SUPPORT", "PATCH", target, 422, json=invalid)
    with patch.object(Session, "commit", side_effect=SQLAlchemyError) as commit:
        request("SUPPORT", "PATCH", target, 503, json=valid)
        commit.assert_called_once()
    after = request("ADMIN", "GET", path)
    for field in ("assignee_id", "status", "resolved_at", "closed_at", "updated_at"):
        assert after[field] == before[field]


def test_holiday_calendar(api):
    """Check authentication, input validation, provider data and cold timeout fallback."""
    request, _ = api
    path = "/holidays?year=2026&country_code=de"
    sample = {
        "date": "2026-01-01", "name": "New Year's Day", "localName": "Neujahr",
        "countryCode": "DE", "global": True, "types": ["Public"],
    }
    with patch.dict("app.services.holiday_client._cache", clear=True), patch.object(
        httpx.AsyncClient, "get"
    ) as fetch:
        request(None, "GET", path, 401)
        for query in ("country_code=DEU", "country_code=12", "year=0", "year=10000"):
            request("EMPLOYEE", "GET", "/holidays?" + query, 422)
        fetch.assert_not_awaited()
        url = f"{holiday_client.NAGER_URL}/2026/DE"
        fetch.return_value = httpx.Response(200, json=[sample], request=httpx.Request("GET", url))
        calendar = request("EMPLOYEE", "GET", path)
        fetch.assert_awaited_once_with(url)
        assert calendar["source"] == "live" and calendar["data_available"]
        assert calendar["holidays"][0]["date"] == sample["date"]
        fetch.side_effect = httpx.ReadTimeout("Simulated timeout")
        fallback = request("SUPPORT", "GET", "/holidays?year=2026&country_code=IN")
        assert fallback["source"] == "fallback" and not fallback["data_available"]
        assert fallback["holidays"] == []
