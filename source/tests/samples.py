"""Hand-built BillFacts for two training/test bills, read from the images (no model involved)."""

import json
from pathlib import Path

from billdecoder.schema import BillFacts, HistoryRow, Level1, LineItem

FIXTURES = Path(__file__).parent / "fixtures"


def _h(month, units, bill=None, payment=None):
    return HistoryRow(month=month, units=units, bill_amount=bill, payment=payment)


def kesc_0008() -> BillFacts:
    """Training bill KESC_0008 (Guide 5.5 / 6.2): 13-month chart, 3 months of payments."""
    units = [141, 138, 197, 239, 203, 176, 173, 187, 124, 96, 88, 115, 151]  # Apr 2025 .. Apr 2026
    months = [f"2025-{m:02d}" for m in range(4, 13)] + [f"2026-{m:02d}" for m in range(1, 5)]
    pay = {"2026-01": (2780.55, 2780), "2026-02": (2782.51, 2783), "2026-03": (2577.31, 2577)}
    history = [_h(m, u, *pay.get(m, (None, None))) for m, u in zip(months, units)]
    return BillFacts(
        level1=Level1.model_validate(json.loads((FIXTURES / "KESC_0008.json").read_text())),
        line_items=[
            LineItem(section="taxes", label="Electricity Duty", type="electricity_duty", amount=29.41),
            LineItem(section="taxes", label="Sales Tax u/s 3(1)*", type="gst", amount=520.21),
            LineItem(section="taxes", label="MUCT (KMC)", type="municipal_tax", amount=20.0),
        ],
        history=history, fpa_amount=125.27, fpa_month="2026-02",
        late_payment_amounts=[3574, 3716], late_payment_surcharges=[143.03, 286.06],
        energy_pct=83.39, tax_pct=16.61,
    )


def lesco_0001() -> BillFacts:
    """Test bill LESCO_0001: 12-month history with payments, Sep 2026 bill, FPA in the right column."""
    rows = [("2025-09", 179, 2179, 2179), ("2025-10", 192, 2377, 2476), ("2025-11", 191, 2547, 2547),
            ("2025-12", 189, 2780, 2780), ("2026-01", 182, 2705, 2705), ("2026-02", 182, 2871, 2871),
            ("2026-03", 201, 10410, 10410), ("2026-04", 165, 7783, 7783), ("2026-05", 192, 8520, 8520),
            ("2026-06", 179, 8026, 8026), ("2026-07", 191, 8027, 8027), ("2026-08", 185, 7895, 7895)]
    return BillFacts(
        level1=Level1(provider="LESCO", tariff="A-1A(01)", sanctioned_load_kw=3, bill_month="2026-09",
                      reading_date="2026-09-15", issue_date="2026-09-18", due_date="2026-09-28",
                      previous_reading=9919, current_reading=10107, units_consumed=188,
                      charges=[{"type": "energy", "amount": 7348}, {"type": "subsidy", "amount": -566}],
                      total_charges=6782, taxes=[], total_taxes=1314, current_bill=8096, arrears=0,
                      payable_within_due_date=8567, payable_after_due_date=9245),
        history=[_h(*r) for r in rows], fpa_amount=471, fpa_month="2026-07",
        late_payment_amounts=[8906, 9245], late_payment_surcharges=[339, 678], energy_pct=83.77, tax_pct=16.23,
    )
