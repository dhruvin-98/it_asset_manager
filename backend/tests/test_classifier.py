"""Verify deterministic classification, conflict handling and safe logging."""

from unittest.mock import patch

import pytest

from app.models import TicketCategory, TicketPriority
from app.services.ticket_classifier import classify_ticket, classify_with_reasons


@pytest.mark.parametrize(("text", "category", "priority"), [
    ("VPN is down for me, not a huge rush though", "NETWORK", "MEDIUM"),
    ("Fixed earlier, wait no, still failing", "OTHER", "HIGH"),
    ("heeeelp netwrk outge on prod", "NETWORK", "CRITICAL"),
    ("VPN is no longer down, just checking", "NETWORK", "LOW"),
    ("Laptop died, but I have a spare machine", "HARDWARE", "LOW"),
    ("Some information about a thing", "OTHER", "MEDIUM"),
    ("VPN outage Network down", "NETWORK", "CRITICAL"),
    ("Laptop is not starting", "HARDWARE", "HIGH"),
    ("SSO login blocked", "ACCESS", "HIGH"),
    ("2FA routine request", "ACCESS", "LOW"),
    ("DNS is down", "NETWORK", "CRITICAL"),
    ("BSOD", "SOFTWARE", "HIGH"),
    ("No internet", "NETWORK", "HIGH"),
    ("Laptop is not urgent", "HARDWARE", "LOW"),
    ("Access is not blocked", "ACCESS", "MEDIUM"),
    ("A criticality discussion", "OTHER", "MEDIUM"),
    ("Minor cosmetic laptop issue", "HARDWARE", "LOW"),
])
def test_classifier_rules(text, category, priority):
    assert classify_ticket(text, "") == (TicketCategory(category), TicketPriority(priority))


def test_self_correction_reports_reason():
    result = classify_with_reasons("Fixed earlier", "Wait no, still failing")
    assert result.priority == TicketPriority.HIGH
    assert "self_correction" in result.reasons


@pytest.mark.parametrize("text", [
    "Oh great, prod is on fire again",
    "Love when the VPN is down, not urgent though",
    "My favorite, network outage for me, just checking",
])
def test_irony_conflict_guard_and_safe_logging(text):
    result = classify_with_reasons(text, "private-example-value")
    assert result.priority != TicketPriority.LOW
    assert {"conflict_detected", "needs_triage"} <= set(result.reasons)
    with patch("app.services.ticket_classifier.get_logger") as get_logger:
        assert classify_ticket(text, "private-example-value") == (result.category, result.priority)
        message, *args = get_logger.return_value.info.call_args.args
        rendered = message % tuple(args)
        assert "conflict_detected" in rendered and "needs_triage" in rendered
        assert text not in rendered and "private-example-value" not in rendered


def test_irony_without_failure_is_not_flagged():
    result = classify_with_reasons("Oh great", "routine request")
    assert result.priority == TicketPriority.LOW
    assert "needs_triage" not in result.reasons
