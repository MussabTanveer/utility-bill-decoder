"""Output scrubber that removes personal identifier patterns from text.

The extraction schema has no identifier fields; this is the second line of defence for free text
(labels, notes, answers) in case the model copies an identifier anyway. Patterns target identifier
shapes only, so amounts ("PKR 8,567", "3,430.24") and dates ("2026-09-28") pass through.
"""

from __future__ import annotations

import logging
import re

from .schema import BillFacts

log = logging.getLogger(__name__)

REMOVED = "[removed]"

_PATTERNS = [
    ("cnic", re.compile(r"\b\d{5}-\d{7}-\d\b")),
    ("coordinates", re.compile(r"-?\b\d{1,3}\.\d{4,}\s*[,;/]?\s*-?\d{1,3}\.\d{4,}\b")),
    ("phone", re.compile(r"(?:\+92[\s-]?|\b0)3\d{2}[\s-]?\d{7}\b|\b0\d{2,3}-\d{7,8}\b")),
    ("meter_id", re.compile(r"\b[A-Z]{1,3}-\d{5,}\b|\b\d-\d{6,}\b")),
    ("ntn", re.compile(r"\b\d{7}-\d\b")),
    # Dash- or space-grouped digit runs with 10+ digits in total (e.g. GST "12-00-2716-007-28").
    ("grouped_digits", re.compile(r"\b\d+(?:[-\s]\d+){2,}\b")),
    ("long_number", re.compile(r"\b\d{10,}\b")),
]


def _digits(s: str) -> int:
    return sum(ch.isdigit() for ch in s)


def scrub_text(text: str) -> tuple[str, int]:
    """Return (text with identifiers replaced, number of removals)."""
    removed = 0

    def replace(kind: str):
        def _sub(m: re.Match) -> str:
            nonlocal removed
            if kind == "grouped_digits" and _digits(m.group()) < 10:
                return m.group()  # dates, ranges and short groups are not identifiers
            removed += 1
            return REMOVED
        return _sub

    for kind, pattern in _PATTERNS:
        text = pattern.sub(replace(kind), text)
    if removed:
        log.info("Removed %d personal identifier(s) from output text", removed)
    return text, removed


def scrub(text: str | None) -> str | None:
    return None if text is None else scrub_text(text)[0]


def scrub_facts(facts: BillFacts) -> BillFacts:
    """Scrub every free-text value in the facts (numbers are left untouched)."""
    f = facts.model_copy(deep=True)
    f.level1.tariff = scrub(f.level1.tariff)
    for item in f.line_items:
        item.label = scrub(item.label) or ""
    for reg in f.net_metering.registers:
        reg.label = scrub(reg.label)
    f.net_metering.evidence = [scrub(e) or "" for e in f.net_metering.evidence]
    f.notes = [scrub(n) or "" for n in f.notes]
    return f


def find_identifiers(text: str) -> list[str]:
    """Matches in text, for scanning generated outputs (CSV validation)."""
    hits = []
    for kind, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            if kind == "grouped_digits" and _digits(m.group()) < 10:
                continue
            hits.append(m.group())
    return hits
