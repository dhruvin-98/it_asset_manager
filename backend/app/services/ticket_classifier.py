"""Classify support tickets using deterministic keyword and phrase rules."""

import re

from app.models.ticket import TicketCategory, TicketPriority


# Specific access and connectivity signals take precedence over device names.
CATEGORY_RULES = (
    (TicketCategory.ACCESS, (
        "password", "passwords", "login", "log in", "sign in", "locked out",
        "account locked", "access denied", "access request", "request access",
        "permission", "permissions", "authentication", "mfa", "2fa", "security breach",
    )),
    (TicketCategory.NETWORK, (
        "vpn", "network", "internet", "wifi", "wi fi", "ethernet", "dns",
        "router", "connectivity", "connection timeout",
    )),
    (TicketCategory.HARDWARE, (
        "laptop", "laptops", "desktop", "computer", "monitor", "keyboard", "mouse",
        "printer", "printers", "scanner", "screen", "battery", "charger", "hardware",
    )),
    (TicketCategory.SOFTWARE, (
        "software", "application", "app", "apps", "program", "windows", "linux",
        "office", "excel", "outlook", "email", "installation", "install", "update",
        "crash", "crashes", "bug", "driver",
    )),
    (TicketCategory.NETWORK, ("outage",)),
    (TicketCategory.ACCESS, ("access", "account")),
)

CRITICAL_SIGNALS = (
    "critical", "outage", "down", "data loss", "security breach", "ransomware",
    "all users affected", "company wide outage",
)
HIGH_SIGNALS = (
    "high priority", "urgent", "asap", "blocker", "blocked", "cannot work",
    "can not work", "can't work", "unable to work", "work stopped",
    "cannot log in", "can't log in", "unable to log in",
)
LOW_SIGNALS = (
    "low priority", "minor", "cosmetic", "non urgent", "not urgent", "nice to have",
    "how to", "routine request", "general question", "information request", "feature request",
)


def _normalize(value: str) -> str:
    """Normalize case, separators, and apostrophes for whole-word matching."""
    words = re.findall(r"[^\W_]+(?:'[^\W_]+)?", value.casefold().replace("’", "'"))
    return f" {' '.join(words)} "


def _matches(text: str, phrases: tuple[str, ...]) -> bool:
    """Match complete words or normalized phrases within padded text."""
    return any(f" {phrase} " in text for phrase in phrases)


def classify_ticket(title: str, description: str) -> tuple[TicketCategory, TicketPriority]:
    """Return the first matching category and highest matching urgency level."""
    text = _normalize(f"{title} {description}")
    category = next(
        (candidate for candidate, phrases in CATEGORY_RULES if _matches(text, phrases)),
        TicketCategory.OTHER,
    )

    if _matches(text, CRITICAL_SIGNALS):
        priority = TicketPriority.CRITICAL
    elif _matches(re.sub(r"\b(?:non|not) urgent\b", " ", text), HIGH_SIGNALS):
        priority = TicketPriority.HIGH
    elif _matches(text, LOW_SIGNALS):
        priority = TicketPriority.LOW
    else:
        priority = TicketPriority.MEDIUM

    return category, priority
