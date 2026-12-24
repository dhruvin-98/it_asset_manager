"""Build inventory and ticket analytics and spreadsheet-safe CSV exports."""

import csv
import json
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from enum import Enum
from io import StringIO
from typing import get_args

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    AssetCategory, AssetModel, AssetStatus, Ticket, TicketCategory, TicketPriority, TicketStatus,
)
from app.services.sla_engine import SLAStatus, calculate_sla as compute_sla_summary
from app.utils.auth_deps import measure_execution_time
from app.utils.exceptions import DatabaseUnavailableError
from app.utils.logger import get_logger


def _tickets(db: Session, assignee_id: int | None) -> list[Ticket]:
    """Read tickets in stable export order."""
    try:
        statement = select(Ticket).order_by(Ticket.id)
        if assignee_id is not None:
            statement = statement.where(Ticket.assignee_id == assignee_id)
        return list(db.scalars(statement))
    except SQLAlchemyError as exc:
        get_logger().error("Ticket report lookup failed.")
        raise DatabaseUnavailableError() from exc


def _assets(db: Session) -> list[AssetModel]:
    """Read assets in stable export order."""
    try:
        return list(db.scalars(select(AssetModel).order_by(AssetModel.id)))
    except SQLAlchemyError as exc:
        get_logger().error("Asset report lookup failed.")
        raise DatabaseUnavailableError() from exc


def _sla_status(ticket: Ticket, now: datetime) -> SLAStatus:
    """Calculate the SLA outcome using the shared engine and report timestamp."""
    return compute_sla_summary(
        ticket.priority, ticket.created_at, ticket.status, ticket.resolved_at, now=now,
    ).sla_status


@measure_execution_time
def get_summary(db: Session, *, assignee_id: int | None = None) -> dict:
    """Return totals and counts for every supported ticket and asset classification."""
    tickets = _tickets(db, assignee_id)
    assets = _assets(db)
    now = datetime.now(UTC)
    ticket_counts = {
        "by_status": dict.fromkeys((item.value for item in TicketStatus), 0),
        "by_priority": dict.fromkeys((item.value for item in TicketPriority), 0),
        "by_category": dict.fromkeys((item.value for item in TicketCategory), 0),
        "by_sla_status": dict.fromkeys(get_args(SLAStatus), 0),
    }
    asset_counts = {
        "by_category": dict.fromkeys((item.value for item in AssetCategory), 0),
        "by_status": dict.fromkeys((item.value for item in AssetStatus), 0),
    }
    for ticket in tickets:
        ticket_counts["by_status"][ticket.status.value] += 1
        ticket_counts["by_priority"][ticket.priority.value] += 1
        ticket_counts["by_category"][ticket.category.value] += 1
        ticket_counts["by_sla_status"][_sla_status(ticket, now)] += 1
    for asset in assets:
        asset_counts["by_category"][asset.category.value] += 1
        asset_counts["by_status"][asset.status.value] += 1
    resolution_hours = [
        (ticket.resolved_at - ticket.created_at).total_seconds() / 3600
        for ticket in tickets
        if ticket.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED)
        and ticket.resolved_at is not None
    ]
    return {
        "tickets": {
            "total": len(tickets), **ticket_counts,
            "avg_resolution_hours": sum(resolution_hours) / len(resolution_hours)
            if resolution_hours else 0.0,
        },
        "assets": {"total": len(assets), **asset_counts},
    }


def _safe_cell(value: object) -> str:
    """Format a CSV cell and neutralize spreadsheet formula prefixes."""
    if value is None:
        return ""
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, datetime):
        value = value.isoformat()
    cell = str(value)
    if cell.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + cell
    return cell


def _csv_chunks(header: tuple[str, ...], rows: Iterable[tuple]) -> Iterator[str]:
    """Reuse a single row buffer and yield each escaped CSV record."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    yield output.getvalue()
    for row in rows:
        output.seek(0)
        output.truncate()
        writer.writerow(map(_safe_cell, row))
        yield output.getvalue()


def export_tickets_csv(db: Session, *, assignee_id: int | None = None) -> Iterator[str]:
    """Serialize ticket records with their current SLA outcomes."""
    tickets = _tickets(db, assignee_id)
    now = datetime.now(UTC)
    # Fetch while the request dependency is open; serialize after it is closed.
    header = (
        "id", "title", "description", "category", "priority", "status", "requester_id",
        "assignee_id", "asset_id", "created_at", "updated_at", "resolved_at", "closed_at",
        "sla_status",
    )
    rows = (
        (
            ticket.id, ticket.title, ticket.description, ticket.category, ticket.priority,
            ticket.status, ticket.requester_id, ticket.assignee_id, ticket.asset_id,
            ticket.created_at, ticket.updated_at, ticket.resolved_at, ticket.closed_at,
            _sla_status(ticket, now),
        ) for ticket in tickets
    )
    return _csv_chunks(header, rows)


def export_assets_csv(db: Session) -> Iterator[str]:
    """Serialize inventory records and their JSON specifications."""
    header = (
        "id", "asset_tag", "serial_number", "name", "category", "status", "specs_json",
        "created_at", "updated_at",
    )
    rows = (
        (
            asset.id, asset.asset_tag, asset.serial_number, asset.name, asset.category,
            asset.status, json.dumps(asset.specs_json), asset.created_at, asset.updated_at,
        ) for asset in _assets(db)
    )
    return _csv_chunks(header, rows)
