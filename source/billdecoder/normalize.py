"""Turn the model's as-printed RawBill into a normalised BillFacts (design D4).

Values are converted, never corrected: consistency checks only add notes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional, get_args

from .schema import (
    BillFacts, Charge, ChargeType, HistoryRow, Level1, LineItem, NetMetering, RawBill, RawLine, Register, Tax, TaxType,
)

CHARGE_TYPES = set(get_args(ChargeType))
TAX_TYPES = set(get_args(TaxType))
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_CURRENCY = re.compile(r"\b(?:rs|pkr)\b\.?", re.IGNORECASE)
_CREDIT = re.compile(r"\bCR\b|\dCR", re.IGNORECASE)
_COMBINED_TAX_LABEL = re.compile(r"^\s*(total\s+)?tax(es)?\b", re.IGNORECASE)
TOLERANCE = 1.0  # PKR; printed totals are often rounded


def parse_amount(text: Optional[str]) -> Optional[float]:
    """'Rs. 19,964' -> 19964; '38209CR' -> -38209; '39411 / 2' -> 39411; blank or words -> None."""
    if text is None:
        return None
    s = _CURRENCY.sub(" ", str(text)).strip()
    match = _NUMBER.search(s)
    if not match:
        return None
    value = float(match.group().replace(",", ""))
    if _CREDIT.search(s) and value > 0:
        value = -value
    return value


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 else n


def parse_date(text: Optional[str]) -> Optional[str]:
    """Accept ISO or printed forms ('28 SEP 26', '21st Apr 2026', '07-Apr-2026', '03-Apr-26')."""
    if not text:
        return None
    s = text.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?[\s\-/]+([A-Za-z]{3})[A-Za-z]*[\s\-/,]+(\d{2,4})", s)
        if not m or m[2].lower() not in MONTHS:
            return None
        y, mo, d = _year(m[3]), MONTHS[m[2].lower()], int(m[1])
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_month(text: Optional[str]) -> Optional[str]:
    """Accept 'YYYY-MM' or printed forms ('SEP 26', 'Apr-26', 'JUL 2026', '03/26')."""
    if not text:
        return None
    s = text.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", s)
    if m:
        y, mo = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"([A-Za-z]{3})[A-Za-z]*[\s\-/,:]*(\d{2,4})", s):
        if m[1].lower() not in MONTHS:
            return None
        y, mo = _year(m[2]), MONTHS[m[1].lower()]
    elif m := re.fullmatch(r"(\d{1,2})/(\d{2,4})", s):
        y, mo = _year(m[2]), int(m[1])
    else:
        return None
    return f"{y:04d}-{mo:02d}" if 1 <= mo <= 12 else None


def _lines(raw_lines: list[RawLine], allowed: set[str], fallback: str) -> list[LineItem]:
    items = []
    for line in raw_lines:
        amount = parse_amount(line.amount)
        if amount is None or amount == 0:
            continue  # Guide 5.3: skip blank lines and lines printed as 0
        kind = line.type if line.type in allowed else fallback
        if kind == "subsidy":
            amount = -abs(amount)  # subsidies are credits even when printed without a sign
        items.append(LineItem(section="charges" if allowed is CHARGE_TYPES else "taxes", label=line.label.strip(),
                              type=kind, amount=amount))
    return items


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE


def consistency_notes(l1: Level1, fpa_amount: Optional[float], net_metering_benefit: Optional[float] = None) -> list[str]:
    notes = []
    if l1.charges and l1.total_charges is not None:
        s = round(sum(c.amount for c in l1.charges), 2)
        if not _close(s, l1.total_charges):
            notes.append(f"Charge lines sum to {s}, printed total_charges is {l1.total_charges}.")
    if l1.taxes and l1.total_taxes is not None:
        s = round(sum(t.amount for t in l1.taxes), 2)
        if not _close(s, l1.total_taxes):
            notes.append(f"Tax lines sum to {s}, printed total_taxes is {l1.total_taxes}.")
    if None not in (l1.total_charges, l1.total_taxes, l1.current_bill):
        s = round(l1.total_charges + l1.total_taxes, 2)
        if not _close(s, l1.current_bill):
            notes.append(f"total_charges + total_taxes = {s}, printed current_bill is {l1.current_bill}.")
    if l1.current_bill is not None and l1.payable_within_due_date is not None:
        expected = l1.current_bill + (l1.arrears or 0)
        with_fpa = expected + (fpa_amount or 0)
        net_balance = expected + (net_metering_benefit or 0)
        # A net-metered account in credit prints 0 as payable.
        in_credit = net_metering_benefit is not None and net_balance <= 0 and l1.payable_within_due_date == 0
        if not (in_credit or _close(expected, l1.payable_within_due_date) or _close(with_fpa, l1.payable_within_due_date)):
            notes.append(
                f"current_bill + arrears (+ FPA) does not match payable_within_due_date {l1.payable_within_due_date}."
            )
    return notes


def normalize(raw: RawBill) -> BillFacts:
    notes = list(raw.notes)
    charge_items = _lines(raw.charges, CHARGE_TYPES, "other")
    tax_items = _lines(raw.taxes, TAX_TYPES, "other_tax")
    total_taxes = parse_amount(raw.total_taxes)

    # Guide 5.3: a single combined "Taxes" amount is not a tax line.
    if len(tax_items) == 1 and _COMBINED_TAX_LABEL.match(tax_items[0].label):
        total_taxes = total_taxes if total_taxes is not None else tax_items[0].amount
        tax_items = []

    registers = [
        Register(label=r.label, previous_reading=parse_amount(r.previous_reading),
                 current_reading=parse_amount(r.current_reading), units=parse_amount(r.units))
        for r in raw.registers
    ]
    previous_reading = parse_amount(raw.previous_reading)
    current_reading = parse_amount(raw.current_reading)
    if len(registers) > 1 and (previous_reading is not None or current_reading is not None):
        notes.append("Several meter registers are printed, so previous/current reading are left null.")
        previous_reading = current_reading = None

    late_amounts = [a for a in (parse_amount(t) for t in raw.late_payment_amounts) if a is not None]
    fpa_amount = parse_amount(raw.fpa_amount)
    if fpa_amount is None:
        fpa_lines = [c.amount for c in charge_items if c.type == "fpa"]
        fpa_amount = round(sum(fpa_lines), 2) if fpa_lines else None

    level1 = Level1(
        provider=raw.provider,
        tariff=raw.tariff.strip() if raw.tariff else None,
        sanctioned_load_kw=parse_amount(raw.sanctioned_load_kw),
        bill_month=parse_month(raw.bill_month),
        reading_date=parse_date(raw.reading_date),
        issue_date=parse_date(raw.issue_date),
        due_date=parse_date(raw.due_date),
        previous_reading=previous_reading,
        current_reading=current_reading,
        units_consumed=parse_amount(raw.units_consumed),
        charges=[Charge(type=c.type, amount=c.amount) for c in charge_items],
        total_charges=parse_amount(raw.total_charges),
        taxes=[Tax(type=t.type, amount=t.amount) for t in tax_items],
        total_taxes=total_taxes,
        current_bill=parse_amount(raw.current_bill),
        arrears=parse_amount(raw.arrears),
        payable_within_due_date=parse_amount(raw.payable_within_due_date),
        payable_after_due_date=max(late_amounts) if late_amounts else None,
    )

    history = []
    for row in raw.history:
        month = parse_month(row.month)
        if month is None:
            continue
        history.append(HistoryRow(month=month, units=parse_amount(row.units),
                                  bill_amount=parse_amount(row.bill_amount), payment=parse_amount(row.payment)))
    history.sort(key=lambda r: r.month)

    net_metering_benefit = parse_amount(raw.net_metering.net_metering_benefit)
    return BillFacts(
        level1=level1,
        line_items=charge_items + tax_items,
        history=history,
        fpa_amount=fpa_amount,
        fpa_month=parse_month(raw.fpa_month),
        late_payment_amounts=late_amounts,
        late_payment_surcharges=[a for a in (parse_amount(t) for t in raw.late_payment_surcharges) if a is not None],
        energy_pct=parse_amount(raw.energy_pct),
        tax_pct=parse_amount(raw.tax_pct),
        net_metering=NetMetering(
            labelled_net_metering=raw.net_metering.labelled_net_metering,
            evidence=raw.net_metering.evidence,
            net_metering_benefit=net_metering_benefit,
            registers=registers,
        ),
        notes=notes + consistency_notes(level1, fpa_amount, net_metering_benefit),
    )
