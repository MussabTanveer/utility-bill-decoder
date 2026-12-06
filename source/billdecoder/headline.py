"""The bill headline: what to pay and by when, as plain sentences (openspec refine-app-ui, design D2).

Built only from extracted Level 1 facts, using the same money and date formatting as the answers.
"""

from __future__ import annotations

from .analytics import month_label
from .answer import day, pkr, units
from .schema import BillFacts


def headline_parts(facts: BillFacts) -> tuple[str, str, str, bool]:
    """(bill-for line, headline HTML, supporting sentence, is_credit) built only from extracted facts (design D2)."""
    l1 = facts.level1
    who = f"Your {l1.provider} bill" if l1.provider else "Your bill"
    bill_for = f"{who} for {month_label(l1.bill_month)}" if l1.bill_month else who
    p, credit = l1.payable_within_due_date, False
    if p is None:
        head = "The amount payable is not shown on this bill."
    elif p < 0:
        head, credit = f"Your account is in credit by {pkr(-p)}", True
    elif p == 0:
        head, credit = "Nothing to pay this month", True
    elif l1.due_date:
        head = f'Pay {pkr(p)} by <span class="due-marker">{day(l1.due_date)}</span>'
    else:
        head = f"Pay {pkr(p)}<small>The due date is not shown on the bill.</small>"

    sentences = []
    if p is not None and p > 0 and l1.payable_after_due_date is not None:
        sentences.append(f"After the due date you'd pay up to {pkr(l1.payable_after_due_date)}.")
    use = f"you used {units(l1.units_consumed)}" if l1.units_consumed is not None else "units used are not shown"
    cur = (f"the current bill is {pkr(l1.current_bill)}" if l1.current_bill is not None
           else "the current bill is not shown")
    sentences.append(f"This month {use}; {cur}.")
    return bill_for, head, " ".join(sentences), credit
