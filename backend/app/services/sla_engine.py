"""Calculate support ticket service-level deadlines and outcomes."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from app.models.ticket import TicketPriority, TicketStatus
from app.utils.exceptions import ValidationError


SLA_TARGET_HOURS = {
    TicketPriority.CRITICAL: 2,
    TicketPriority.HIGH: 4,
    TicketPriority.MEDIUM: 8,
    TicketPriority.LOW: 24,
}
AT_RISK_FRACTION = 0.75

SLAStatus = Literal["ON_TRACK", "AT_RISK", "BREACHED", "MET", "MET_LATE"]


@dataclass(frozen=True)
class SLAResult:
    """Hold a ticket's SLA measurements and current outcome."""

    elapsed_hours: float
    due_at: datetime
    remaining_hours: float
    is_breached: bool
    sla_status: SLAStatus


def _as_utc(value: datetime, field: str) -> datetime:
    """Require an aware timestamp and normalize it to UTC."""
    if value.utcoffset() is None:
        raise ValidationError(f"{field} must be timezone-aware.")
    return value.astimezone(UTC)


def calculate_sla(
    priority: TicketPriority,
    created_at: datetime,
    status: TicketStatus = TicketStatus.OPEN,
    resolved_at: datetime | None = None,
    *,
    now: datetime | None = None,
) -> SLAResult:
    """Measure against UTC wall-clock targets; freeze elapsed time at resolution."""
    target_hours = SLA_TARGET_HOURS.get(priority)
    if target_hours is None:
        raise ValidationError("Invalid ticket priority.")

    created_at = _as_utc(created_at, "created_at")
    is_resolved = status in (TicketStatus.RESOLVED, TicketStatus.CLOSED)
    if is_resolved:
        if resolved_at is None:
            raise ValidationError("Resolved and closed tickets require resolved_at.")
        end_at = _as_utc(resolved_at, "resolved_at")
    else:
        end_at = _as_utc(now if now is not None else datetime.now(UTC), "now")

    if end_at < created_at:
        raise ValidationError("SLA end time cannot precede ticket creation.")

    due_at = created_at + timedelta(hours=target_hours)
    elapsed_hours = (end_at - created_at).total_seconds() / 3600
    remaining_hours = (due_at - end_at).total_seconds() / 3600
    is_breached = end_at > due_at

    sla_status: SLAStatus
    if is_resolved:
        sla_status = "MET_LATE" if is_breached else "MET"
    elif is_breached:
        sla_status = "BREACHED"
    elif elapsed_hours >= target_hours * AT_RISK_FRACTION:
        sla_status = "AT_RISK"
    else:
        sla_status = "ON_TRACK"

    return SLAResult(elapsed_hours, due_at, remaining_hours, is_breached, sla_status)
