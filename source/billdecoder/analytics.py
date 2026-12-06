"""Pure calculators over BillFacts (design D6).

Every calculator returns a CalcResult with the value, the inputs it used, the method in words, what
was missing and whether the value is an estimate, so answers can show their working. Nothing here
calls a model or uses outside tariff data.

Conventions (stated in every result that uses them):
- "History months" are the months printed in the bill's history *before* the billed month. KE charts
  also print the current month; it is not counted as history (Guide 6.2: "12 previous months").
- The current month is the billed month (bill_month) with units_consumed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from .schema import BillFacts, HistoryRow

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
               "October", "November", "December"]
SUMMER = (6, 7, 8)
WINTER = (12, 1, 2)


@dataclass
class CalcResult:
    name: str
    value: Any
    method: str
    inputs: dict[str, Any] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    is_estimate: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.value is not None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- month helpers ------------------------------------------------------------------------------

def add_months(month: str, delta: int) -> str:
    y, m = map(int, month.split("-"))
    total = y * 12 + (m - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def month_label(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{MONTH_NAMES[m - 1]} {y}"


def r2(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(x + 0.0, 2)


# --- data views ---------------------------------------------------------------------------------

def history_months(facts: BillFacts, n: int = 12) -> list[HistoryRow]:
    """The last n history rows before the billed month (all rows if bill_month is unknown)."""
    bm = facts.level1.bill_month
    rows = [r for r in facts.history if bm is None or r.month < bm]
    return rows[-n:]


def current_row(facts: BillFacts) -> Optional[HistoryRow]:
    l1 = facts.level1
    if l1.bill_month is None:
        return None
    printed = next((r for r in facts.history if r.month == l1.bill_month), None)
    units = l1.units_consumed if l1.units_consumed is not None else (printed.units if printed else None)
    return HistoryRow(month=l1.bill_month, units=units, bill_amount=l1.current_bill,
                      payment=printed.payment if printed else None)


def units_by_month(facts: BillFacts) -> dict[str, float]:
    """History months plus the current month, for lookups by YYYY-MM."""
    table = {r.month: r.units for r in facts.history if r.units is not None}
    cur = current_row(facts)
    if cur and cur.units is not None:
        table[cur.month] = cur.units
    return table


def _units_rows(rows: list[HistoryRow]) -> list[HistoryRow]:
    return [r for r in rows if r.units is not None]


def _history_note(rows: list[HistoryRow], wanted: int = 12) -> list[str]:
    if len(rows) >= wanted:
        return []
    return [f"the bill shows only {len(rows)} history month{'' if len(rows) == 1 else 's'}, not {wanted}"]


# --- calculators --------------------------------------------------------------------------------

def average_units(facts: BillFacts) -> CalcResult:
    rows = _units_rows(history_months(facts))
    cur = current_row(facts)
    if not rows:
        return CalcResult("average_units", None, "No monthly units are printed in the history.",
                          missing=["monthly units are not shown in the history"])
    total = sum(r.units for r in rows)
    avg = total / len(rows)
    details: dict[str, Any] = {"history_total": r2(total), "months_used": len(rows)}
    if cur and cur.units is not None:
        details.update(current_month=cur.month, current_units=cur.units,
                       difference=r2(cur.units - avg), difference_pct=r2((cur.units - avg) / avg * 100) if avg else None)
    return CalcResult(
        "average_units", r2(avg),
        f"Average of the {len(rows)} history months before the billed month: {r2(total):g} / {len(rows)}.",
        inputs={r.month: r.units for r in rows}, missing=_history_note(rows), details=details,
    )


def max_month(facts: BillFacts) -> CalcResult:
    rows = _units_rows(history_months(facts))
    if not rows:
        return CalcResult("max_month", None, "No monthly units are printed in the history.", missing=["monthly units are not shown in the history"])
    top = max(r.units for r in rows)
    winners = [r.month for r in rows if r.units == top]
    cur = current_row(facts)
    details = {"months": winners, "units": top}
    if cur and cur.units is not None:
        details.update(current_month=cur.month, current_units=cur.units, current_is_higher=cur.units > top)
    return CalcResult("max_month", winners[0],
                      f"Highest units among the {len(rows)} history months before the billed month.",
                      inputs={r.month: r.units for r in rows}, missing=_history_note(rows), details=details)


def months_above(facts: BillFacts, threshold: float) -> CalcResult:
    rows = _units_rows(history_months(facts))
    if not rows:
        return CalcResult("months_above", None, "No monthly units are printed in the history.", missing=["monthly units are not shown in the history"])
    above = [r for r in rows if r.units > threshold]
    cur = current_row(facts)
    details = {"months": {r.month: r.units for r in above}, "threshold": threshold}
    if cur and cur.units is not None:
        details.update(current_month=cur.month, current_units=cur.units, current_above=cur.units > threshold)
    return CalcResult("months_above", len(above),
                      f"Count of the {len(rows)} history months with more than {threshold:g} units.",
                      inputs={r.month: r.units for r in rows}, missing=_history_note(rows), details=details)


def yoy_same_month(facts: BillFacts) -> CalcResult:
    cur = current_row(facts)
    if not cur or cur.units is None:
        return CalcResult("yoy_same_month", None, "The current month's units are not shown.", missing=["the current month's units are not shown"])
    last_year = add_months(cur.month, -12)
    prev = units_by_month(facts).get(last_year)
    if prev is None:
        return CalcResult("yoy_same_month", None, f"{month_label(last_year)} is not in the printed history.",
                          inputs={cur.month: cur.units}, missing=[f"{month_label(last_year)} is not in the printed history"])
    diff = cur.units - prev
    return CalcResult(
        "yoy_same_month", r2(diff),
        f"Current month ({month_label(cur.month)}) minus the same month last year ({month_label(last_year)}).",
        inputs={cur.month: cur.units, last_year: prev},
        details={"current_month": cur.month, "current_units": cur.units, "last_year_month": last_year,
                 "last_year_units": prev, "difference_pct": r2(diff / prev * 100) if prev else None},
    )


def trend_last_n(facts: BillFacts, n: int = 3) -> CalcResult:
    table = units_by_month(facts)
    cur = current_row(facts)
    end = cur.month if cur and cur.units is not None else (max(table) if table else None)
    if end is None:
        return CalcResult("trend_last_n", None, "No monthly units are shown.", missing=["monthly units are not shown"])
    months = [add_months(end, -i) for i in range(n - 1, -1, -1)]
    missing = [month_label(m) for m in months if m not in table]
    series = {m: table[m] for m in months if m in table}
    if len(series) < 2:
        return CalcResult("trend_last_n", None, f"Fewer than two of the last {n} months are shown.",
                          inputs=series, missing=[f"{m} is not shown" for m in missing])
    values = list(series.values())
    steps = [b - a for a, b in zip(values, values[1:])]
    if all(s > 0 for s in steps):
        direction = "up"
    elif all(s < 0 for s in steps):
        direction = "down"
    elif all(s == 0 for s in steps):
        direction = "flat"
    else:
        direction = "mixed"
    change = values[-1] - values[0]
    return CalcResult(
        "trend_last_n", direction,
        f"Month-to-month change over the {n} most recent months ending with the billed month.",
        inputs=series, missing=[f"{m} is not shown" for m in missing],
        details={"steps": [r2(s) for s in steps], "change": r2(change),
                 "change_pct": r2(change / values[0] * 100) if values[0] else None,
                 "first_month": list(series)[0], "last_month": list(series)[-1]},
    )


def _latest(table: dict[str, float], month_numbers: tuple[int, ...], end: str) -> dict[str, float]:
    """For each calendar month, its most recent occurrence on or before `end`."""
    picked = {}
    for mnum in month_numbers:
        candidates = [m for m in table if int(m[5:]) == mnum and m <= end]
        if candidates:
            latest = max(candidates)
            picked[latest] = table[latest]
    return dict(sorted(picked.items()))


def season_compare(facts: BillFacts) -> CalcResult:
    table = units_by_month(facts)
    if not table:
        return CalcResult("season_compare", None, "No monthly units are shown.", missing=["monthly units are not shown"])
    end = max(table)
    summer, winter = _latest(table, SUMMER, end), _latest(table, WINTER, end)
    missing = [f"{MONTH_NAMES[m - 1]} is not shown" for m in SUMMER if not any(int(k[5:]) == m for k in summer)]
    missing += [f"{MONTH_NAMES[m - 1]} is not shown" for m in WINTER if not any(int(k[5:]) == m for k in winter)]
    if not summer or not winter:
        return CalcResult("season_compare", None, "The bill does not show both summer and winter months.",
                          inputs={**summer, **winter}, missing=missing)
    s_avg, w_avg = sum(summer.values()) / len(summer), sum(winter.values()) / len(winter)
    complete = len(summer) == 3 and len(winter) == 3
    value = sum(summer.values()) - sum(winter.values()) if complete else (s_avg - w_avg)
    method = ("Total units June-August minus total units December-February, using the most recent of each month shown."
              if complete else
              "Average monthly units June-August minus December-February (not every month is shown), using the most recent of each month shown.")
    return CalcResult(
        "season_compare", r2(value), method, inputs={"summer": summer, "winter": winter}, missing=missing,
        details={"summer_total": r2(sum(summer.values())), "winter_total": r2(sum(winter.values())),
                 "summer_avg": r2(s_avg), "winter_avg": r2(w_avg), "per_month_difference": r2(s_avg - w_avg),
                 "complete": complete},
    )


def payments_vs_bills(facts: BillFacts) -> CalcResult:
    rows = [r for r in history_months(facts) if r.bill_amount is not None]
    if not rows:
        return CalcResult("payments_vs_bills", None, "The bill does not print billed amounts with payments.",
                          missing=["billed amounts and payments are not shown"])
    with_payment_col = [r for r in rows if r.payment is not None]
    if not with_payment_col:
        return CalcResult("payments_vs_bills", None, "The payment column is blank for every history month.",
                          inputs={r.month: {"bill": r.bill_amount} for r in rows}, missing=["payments are not shown"])
    paid, partial, unpaid = [], [], []
    for r in rows:
        if r.bill_amount <= 0:
            paid.append(r.month)  # nothing was due (credit or zero bill)
        elif r.payment is None or r.payment <= 0:
            unpaid.append(r.month)
        elif r.payment + 1 >= r.bill_amount:  # within PKR 1 (KE rounds payments)
            paid.append(r.month)
        else:
            partial.append(r.month)
    total_billed = sum(r.bill_amount for r in rows)
    total_paid = sum(r.payment or 0 for r in rows)
    missing = _history_note(rows)
    return CalcResult(
        "payments_vs_bills", len(unpaid) == 0 and len(partial) == 0,
        f"Each of the {len(rows)} history months with a billed amount: payment at least the bill (within PKR 1), "
        "less than the bill, or no payment recorded.",
        inputs={r.month: {"bill": r.bill_amount, "payment": r.payment} for r in rows}, missing=missing,
        details={"months_checked": len(rows), "paid": paid, "partial": partial, "no_payment": unpaid,
                 "total_billed": r2(total_billed), "total_paid": r2(total_paid),
                 "difference": r2(total_paid - total_billed)},
    )


def forecast_next_month(facts: BillFacts) -> CalcResult:
    cur = current_row(facts)
    avg = average_units(facts)
    if not cur or avg.value is None:
        return CalcResult("forecast_next_month", None, "Not enough monthly history to estimate.", missing=avg.missing,
                          is_estimate=True)
    nxt = add_months(cur.month, 1)
    same_last_year = units_by_month(facts).get(add_months(nxt, -12))
    if same_last_year is not None:
        value = (same_last_year + avg.value) / 2
        method = (f"Estimate: mean of {month_label(add_months(nxt, -12))} ({same_last_year:g} units, same month last year) "
                  f"and the history average ({avg.value:g} units).")
    else:
        value = avg.value
        method = f"Estimate: the history average ({avg.value:g} units); the same month last year is not shown."
    return CalcResult(
        "forecast_next_month", r2(value), method, is_estimate=True,
        inputs={"same_month_last_year": same_last_year, "history_average": avg.value},
        missing=avg.missing + ([] if same_last_year is not None else [f"units for {month_label(add_months(nxt, -12))}"]),
        details={"forecast_month": nxt, "rounded": round(value)},
    )


def effective_rate(facts: BillFacts) -> CalcResult:
    l1 = facts.level1
    if not l1.current_bill or not l1.units_consumed or l1.units_consumed <= 0:
        return CalcResult("effective_rate", None, "Needs the current bill and units consumed.",
                          missing=[m for m, v in (("the current bill is not shown", l1.current_bill),
                                                   ("units consumed are not shown", l1.units_consumed)) if not v])
    rate = l1.current_bill / l1.units_consumed
    return CalcResult("effective_rate", r2(rate),
                      f"Current bill / units consumed = {l1.current_bill:g} / {l1.units_consumed:g} (includes fixed charges and taxes).",
                      inputs={"current_bill": l1.current_bill, "units_consumed": l1.units_consumed})


MIN_BILLS_FOR_AVERAGE = 6  # enough printed bills to average directly (KE prints only 3)


def monthly_set_aside(facts: BillFacts) -> CalcResult:
    rows = [r for r in history_months(facts) if r.bill_amount is not None]
    if len(rows) >= MIN_BILLS_FOR_AVERAGE:
        total = sum(r.bill_amount for r in rows)
        value = max(total / len(rows), 0)
        return CalcResult(
            "monthly_set_aside", r2(value),
            f"Total of the {len(rows)} billed amounts in the history ({r2(total):g}) / {len(rows)}.",
            inputs={r.month: r.bill_amount for r in rows}, is_estimate=True, missing=_history_note(rows),
            details={"annual_total": r2(total), "basis": "billed amounts", "in_credit": total <= 0},
        )
    # Too few billed amounts (e.g. KE prints three): estimate from units at this bill's cost per unit.
    rate = effective_rate(facts)
    avg = average_units(facts)
    if rate.value is None or avg.value is None:
        return CalcResult("monthly_set_aside", None, "Not enough billed amounts or units to estimate.",
                          missing=rate.missing + avg.missing, is_estimate=True)
    value = avg.value * rate.value
    return CalcResult(
        "monthly_set_aside", r2(value),
        f"Estimate: average monthly units ({avg.value:g}) x this bill's cost per unit (PKR {rate.value:g}); "
        f"the bill prints only {len(rows)} billed amount{'' if len(rows) == 1 else 's'}, so a 12-month bill total is not available.",
        inputs={"average_units": avg.value, "cost_per_unit": rate.value, **{r.month: r.bill_amount for r in rows}},
        missing=[f"billed amounts for 12 months (only {len(rows)} shown)"] + avg.missing, is_estimate=True,
        details={"annual_total": r2(value * 12), "basis": "units x cost per unit",
                 "printed_bills_average": r2(sum(r.bill_amount for r in rows) / len(rows)) if rows else None},
    )


def same_units_estimate(facts: BillFacts) -> CalcResult:
    rate = effective_rate(facts)
    if rate.value is None:
        return CalcResult("same_units_estimate", None, rate.method, missing=rate.missing, is_estimate=True)
    l1 = facts.level1
    prev = history_months(facts, 1)
    prev_row = prev[0] if prev and prev[0].units is not None else None
    details: dict[str, Any] = {"current_month": l1.bill_month, "current_units": l1.units_consumed,
                               "current_bill": l1.current_bill, "cost_per_unit": rate.value}
    if prev_row:
        details.update(previous_month=prev_row.month, previous_units=prev_row.units,
                       previous_month_estimate=r2(prev_row.units * rate.value),
                       previous_month_printed_bill=prev_row.bill_amount)
    return CalcResult(
        "same_units_estimate", r2(l1.current_bill),
        f"Estimate: same units as the billed month at this bill's cost per unit "
        f"({l1.units_consumed:g} x PKR {rate.value:g} = PKR {l1.current_bill:g}); fuel and quarterly adjustments change month to month.",
        inputs=rate.inputs, is_estimate=True, details=details,
    )


def tax_share(facts: BillFacts) -> CalcResult:
    l1 = facts.level1
    total = l1.total_taxes if l1.total_taxes is not None else (sum(t.amount for t in l1.taxes) if l1.taxes else None)
    if total is None or not l1.current_bill:
        return CalcResult("tax_share", None, "Needs the tax total and the current bill.",
                          missing=[m for m, v in (("the tax total is not shown", total), ("the current bill is not shown", l1.current_bill)) if not v])
    pct = total / l1.current_bill * 100
    lines = [{"label": i.label, "type": i.type, "amount": i.amount} for i in facts.line_items if i.section == "taxes"]
    return CalcResult(
        "tax_share", r2(pct), f"Taxes / current bill = {total:g} / {l1.current_bill:g} x 100.",
        inputs={"total_taxes": total, "current_bill": l1.current_bill},
        details={"tax_lines": lines, "printed_tax_pct": facts.tax_pct, "printed_energy_pct": facts.energy_pct},
    )


def net_metering_status(facts: BillFacts) -> CalcResult:
    nm = facts.net_metering
    evidence = list(nm.evidence)
    if len(nm.registers) > 1:
        labels = [r.label for r in nm.registers if r.label]
        evidence.append(f"{len(nm.registers)} meter registers" + (f" ({', '.join(labels)})" if labels else ""))
    negative = [r.month for r in facts.history if r.units is not None and r.units < 0]
    if negative:
        evidence.append(f"negative (exported) units in {len(negative)} history month(s)")
    is_nm = nm.labelled_net_metering or nm.net_metering_benefit is not None or bool(negative)
    return CalcResult(
        "net_metering_status", is_nm,
        "Net metering if the bill prints a net-metering label, benefit, import/export registers or negative units.",
        inputs={"tariff": facts.level1.tariff},
        details={"evidence": evidence, "registers": len(nm.registers), "benefit": nm.net_metering_benefit,
                 "negative_months": negative},
    )


def fpa_info(facts: BillFacts) -> CalcResult:
    in_charges = [c.amount for c in facts.level1.charges if c.type == "fpa"]
    amount = facts.fpa_amount if facts.fpa_amount is not None else (sum(in_charges) if in_charges else None)
    if amount is None:
        return CalcResult("fpa_info", None, "No fuel price adjustment (FPA/FCA) is printed on this bill.",
                          missing=["no FPA amount is printed"])
    return CalcResult(
        "fpa_info", r2(amount), "FPA/FCA amount and reference month as printed.",
        inputs={"fpa_amount": amount, "fpa_month": facts.fpa_month},
        missing=[] if facts.fpa_month else ["the FPA month is not stated"],
        details={"month": facts.fpa_month, "in_charges_list": bool(in_charges)},
    )


def late_payment(facts: BillFacts) -> CalcResult:
    l1 = facts.level1
    lps = facts.late_payment_surcharges
    late = facts.late_payment_amounts
    if not lps and not late:
        return CalcResult("late_payment", None, "No late payment amounts are printed.", missing=["no late payment surcharge is printed"],
                          details={"due_date": l1.due_date, "payable_within_due_date": l1.payable_within_due_date})
    return CalcResult(
        "late_payment", r2(max(lps)) if lps else None, "Late payment surcharges and late amounts as printed.",
        inputs={"surcharges": lps, "late_amounts": late, "payable_within_due_date": l1.payable_within_due_date},
        details={"due_date": l1.due_date, "highest_late_amount": l1.payable_after_due_date},
    )
