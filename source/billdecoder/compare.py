"""Side-by-side comparison of two bills (design D13). Differences are computed here, never by a model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .analytics import month_label, r2
from .schema import BillFacts

SUMMARY_FIELDS = [
    ("Units consumed", "units_consumed", "units"),
    ("Current bill", "current_bill", "pkr"),
    ("Payable by due date", "payable_within_due_date", "pkr"),
    ("Total charges", "total_charges", "pkr"),
    ("Total taxes", "total_taxes", "pkr"),
    ("Arrears", "arrears", "pkr"),
]


@dataclass
class CompareRow:
    label: str
    kind: str  # "units", "pkr" or "text"
    a: Optional[float | str]
    b: Optional[float | str]
    difference: Optional[float] = None  # b - a
    difference_pct: Optional[float] = None


def _row(label: str, kind: str, a, b) -> CompareRow:
    row = CompareRow(label, kind, a, b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        row.difference = r2(b - a)
        row.difference_pct = r2((b - a) / abs(a) * 100) if a else None
    return row


def _by_type(facts: BillFacts, section: str) -> dict[str, float]:
    totals: dict[str, float] = {}
    for item in (facts.level1.charges if section == "charges" else facts.level1.taxes):
        totals[item.type] = r2(totals.get(item.type, 0) + item.amount)
    return totals


def compare_bills(a: BillFacts, b: BillFacts) -> tuple[list[CompareRow], list[str]]:
    """Rows comparing bill A with bill B (difference = B - A), plus notes about the comparison."""
    la, lb = a.level1, b.level1
    rows = [CompareRow("Provider", "text", la.provider, lb.provider),
            CompareRow("Bill month", "text", month_label(la.bill_month) if la.bill_month else None,
                       month_label(lb.bill_month) if lb.bill_month else None)]
    rows += [_row(label, kind, getattr(la, field), getattr(lb, field)) for label, field, kind in SUMMARY_FIELDS]
    for section, title in (("charges", "Charge"), ("taxes", "Tax")):
        ta, tb = _by_type(a, section), _by_type(b, section)
        for kind in sorted(ta.keys() | tb.keys()):
            rows.append(_row(f"{title}: {kind.replace('_', ' ')}", "pkr", ta.get(kind), tb.get(kind)))

    notes = []
    if la.provider and lb.provider and la.provider != lb.provider:
        notes.append(f"These bills are from different providers ({la.provider} and {lb.provider}), so their "
                     "charge lines are laid out differently and are not directly comparable.")
    if la.bill_month and lb.bill_month and la.bill_month == lb.bill_month:
        notes.append("Both bills are for the same month.")
    if (not a.level1.taxes) != (not b.level1.taxes):
        notes.append("One bill itemises its taxes and the other prints only a combined total.")
    return rows, notes
