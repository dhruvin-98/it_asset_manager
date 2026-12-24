"""Classify support tickets using deterministic, clause-aware scoring."""

from dataclasses import dataclass
from difflib import SequenceMatcher
import re

from app.models.ticket import TicketCategory, TicketPriority
from app.utils.logger import get_logger


# Specific access and connectivity signals take precedence over device names.
CATEGORY_RULES = (
    (TicketCategory.ACCESS, (
        "password", "passwords", "login", "log in", "sign in", "locked out",
        "account locked", "access denied", "access request", "request access",
        "permission", "permissions", "authentication", "mfa", "two factor authentication",
        "single sign on", "security breach",
    )),
    (TicketCategory.NETWORK, (
        "virtual private network", "network", "internet", "wifi", "wi fi", "ethernet",
        "domain name system",
        "router", "connectivity", "connection timeout",
    )),
    (TicketCategory.SOFTWARE, ("blue screen of death",)),
    (TicketCategory.HARDWARE, (
        "laptop", "laptops", "desktop", "computer", "monitor", "keyboard", "mouse",
        "printer", "printers", "scanner", "screen", "battery", "charger", "hardware",
        "headphone", "headphones", "headset",
    )),
    (TicketCategory.SOFTWARE, (
        "software", "application", "app", "apps", "program", "windows", "linux",
        "office", "excel", "outlook", "email", "installation", "install", "update",
        "crash", "crashes", "crashed", "bug", "driver",
    )),
    (TicketCategory.NETWORK, ("outage",)),
    (TicketCategory.ACCESS, ("access", "account")),
)

ABBREVIATIONS = {
    "vpn": "virtual private network", "sso": "single sign on",
    "bsod": "blue screen of death", "2fa": "two factor authentication",
    "dns": "domain name system", "prod": "production",
}
FUZZY_VOCABULARY = (
    "critical", "outage", "laptop", "network", "access", "blocker", "urgent",
    "broken", "crashed", "corrupted", "security", "breach",
)
SCOPE_SIGNALS = {
    6: ("all users", "everyone", "company wide", "entire team", "all employees"),
    2: ("production", "multiple users", "whole department"),
    -1: ("for me", "only me", "just me", "single user"),
}
URGENCY_SIGNALS = {
    6: ("critical",),
    4: ("high priority", "urgent", "asap", "immediately", "blocker", "help"),
}
SEVERITY_SIGNALS = {
    6: ("outage", "down", "data loss", "security breach", "ransomware", "on fire"),
    4: ("blocked", "cannot work", "can not work", "can't work", "unable to work",
        "work stopped", "cannot log in", "can't log in", "unable to log in", "broken",
        "crashed", "corrupted", "died", "still failing", "failing", "not starting",
        "not working", "won't start", "no internet", "blue screen of death"),
}
RECOVERY_SIGNALS = ("no longer", "fixed earlier", "already fixed", "resolved", "working again")
DAMPENERS = (
    "low priority", "minor", "cosmetic", "non urgent", "not urgent", "nice to have",
    "how to", "routine request", "general question", "information request", "feature request",
    "not a huge rush", "no rush", "not a rush", "can wait", "just checking",
    "spare machine", "workaround", *RECOVERY_SIGNALS,
)
IRONY_MARKERS = (
    "oh great", "love when", "my favorite", "works every time", "on fire again",
)
NEGATORS = {"no", "not", "never", "non", "isn't", "wasn't", "aren't", "weren't"}
CLAUSE_BREAK = re.compile(r"[,.!?;:\n]+|\b(?:but|however|though|although|except|wait|actually)\b")
KNOWN_WORDS = set(ABBREVIATIONS) | set(NEGATORS) | {
    word for phrases in (
        *(phrases for _, phrases in CATEGORY_RULES),
        *SCOPE_SIGNALS.values(), *URGENCY_SIGNALS.values(), *SEVERITY_SIGNALS.values(),
        DAMPENERS, IRONY_MARKERS, FUZZY_VOCABULARY,
    ) for phrase in phrases for word in phrase.split()
}


@dataclass(frozen=True)
class ClassificationResult:
    """Internal decision and safe diagnostic reasons; not part of the API schema."""

    category: TicketCategory
    priority: TicketPriority
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ClauseSignals:
    """Weighted evidence from a single clause."""

    category: TicketCategory
    scope: int
    urgency: int
    severity: int
    dampened: bool
    irony: bool

    @property
    def score(self) -> int:
        """Boost network/access only when there is actual urgency or failure evidence."""
        boost = int(self.category in (TicketCategory.NETWORK, TicketCategory.ACCESS)
                    and max(self.urgency, self.severity, self.scope) > 0)
        return self.scope + self.urgency + self.severity + boost


def _correct_token(token: str) -> str:
    """Correct unfamiliar words against a small, fixed vocabulary only."""
    if len(token) < 4 or token in KNOWN_WORDS:
        return token
    candidates = sorted(
        ((SequenceMatcher(None, token, word).ratio(), word) for word in FUZZY_VOCABULARY
         if abs(len(token) - len(word)) <= 2), reverse=True,
    )
    matches = list(filter(lambda item: item[0] >= 0.82, candidates))
    if matches and (len(matches) == 1 or matches[0][0] > matches[1][0]):
        return matches[0][1]
    return token


def _normalize(value: str) -> str:
    """Expand shorthand and correct elongated and misspelled words in a clause."""
    words = re.findall(r"[^\W_]+(?:'[^\W_]+)?", value)
    collapsed = [re.sub(r"([a-z])\1{2,}", r"\1", word) for word in words]
    corrected = [_correct_token(word) for word in collapsed]
    return " ".join(ABBREVIATIONS.get(word, word) for word in corrected)


def _matches(text: str, phrases: tuple[str, ...]) -> bool:
    """Match complete words or normalized phrases."""
    return any(f" {phrase} " in f" {text} " for phrase in phrases)


def _affirmed(text: str, phrase: str) -> bool:
    """Ignore a signal if a negator occurs in its preceding three-word window."""
    words, signal = text.split(), phrase.split()
    for index, word in enumerate(words):
        if (word == signal[0] and words[index:index + len(signal)] == signal
                and not NEGATORS.intersection(words[max(0, index - 3):index])):
            return True
    return False


def _signal_score(text: str, rules: dict[int, tuple[str, ...]]) -> int:
    """Choose the strongest affirmed signal per dimension, avoiding keyword counts."""
    return next((weight for weight, phrases in sorted(rules.items(), reverse=True)
                 if any(_affirmed(text, phrase) for phrase in phrases)), 0)


def _category(text: str) -> TicketCategory:
    """Retain category specificity and use outage as a network fallback."""
    return next((category for category, phrases in CATEGORY_RULES if _matches(text, phrases)),
                TicketCategory.OTHER)


def _score_clause(text: str) -> ClauseSignals:
    """Evaluate scope, time pressure, failure and category evidence."""
    return ClauseSignals(
        category=_category(text), scope=_signal_score(text, SCOPE_SIGNALS),
        urgency=_signal_score(text, URGENCY_SIGNALS),
        severity=_signal_score(text, SEVERITY_SIGNALS),
        dampened=_matches(text, DAMPENERS), irony=_matches(text, IRONY_MARKERS),
    )


def _priority(score: float) -> TicketPriority:
    """Convert weighted evidence to the existing SLA priority levels."""
    if score >= 7:
        return TicketPriority.CRITICAL
    if score >= 4:
        return TicketPriority.HIGH
    if score <= -2:
        return TicketPriority.LOW
    return TicketPriority.MEDIUM


def classify_with_reasons(title: str, description: str) -> ClassificationResult:
    """Score mixed signals, favor trailing corrections and report uncertain irony."""
    raw = f"{title} {description}".casefold().replace("’", "'")
    clauses = list(filter(None, (_normalize(part) for part in CLAUSE_BREAK.split(raw)))) or [""]
    evidence = [_score_clause(clause) for clause in clauses]
    final = evidence[-1]
    earlier = max((item.score * 0.75 for item in evidence[:-1]), default=0)
    score = max(earlier, final.score * 1.25)
    reasons = ["weighted_signals"]

    # An explicit trailing workaround or resolution can outweigh earlier urgency.
    if final.dampened:
        score -= 6
        reasons.append("dampened")
    if final.severity and not final.dampened and any(item.dampened for item in evidence[:-1]):
        reasons.append("self_correction")

    broad_impact = any(item.scope >= 4 and item.severity for item in evidence)
    if broad_impact and final.dampened and not _matches(clauses[-1], RECOVERY_SIGNALS):
        score = max(score, 4)
    severity = any(item.severity for item in evidence)
    conflict = severity and any(item.irony for item in evidence)
    if conflict:
        score = max(score, 0)
        reasons.extend(("conflict_detected", "needs_triage"))

    category = next((item.category for item in reversed(evidence)
                     if item.category != TicketCategory.OTHER), TicketCategory.OTHER)
    return ClassificationResult(category, _priority(score), tuple(reasons))


def classify_ticket(title: str, description: str) -> tuple[TicketCategory, TicketPriority]:
    """Return the unchanged public tuple and log only safe decision metadata."""
    result = classify_with_reasons(title, description)
    get_logger().info("Ticket classification category=%s priority=%s reasons=%s",
                      result.category.value, result.priority.value, ",".join(result.reasons))
    return result.category, result.priority
