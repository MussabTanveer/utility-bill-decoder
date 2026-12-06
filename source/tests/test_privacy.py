import pytest

from billdecoder.privacy import REMOVED, find_identifiers, scrub_facts, scrub_text
from billdecoder.schema import BillFacts, Level1, LineItem


@pytest.mark.parametrize("text", [
    "Overlay shows 31.510371 74.275720 Ver: 87.9",
    "CNIC 35202-1234567-1 on file",
    "Meter No. S-1812742",
    "METER NO: 3-166208",
    "KE NTN No. 1543137-1",
    "KE GST No. 12-00-2716-007-28",
    "LESCO GST # 0305271600291",
    "Call 0300-1234567 or +92 321 7654321",
    "Helpline 042-99204798",
    "Reference 06115310539074",
])
def test_identifiers_removed(text):
    clean, removed = scrub_text(text)
    assert removed >= 1 and REMOVED in clean
    assert find_identifiers(clean) == []


@pytest.mark.parametrize("text", [
    "Taxes are PKR 569.62 of PKR 3,430.24 (about 16.6%).",
    "Payable within due date: PKR 8,567 by 2026-09-28.",
    "Readings 5949.08 -> 6625.57, 676 units; FCA :Feb-26 at 1.4235",
    "Months Jul 2025 (239) and Aug 2025 (203); range 101-200 units",
    "Arrears -91,877.02 and net metering benefit -114,640.13",
    "Tariff A-1A(01), sanctioned load 3 kW, 12 months, 2,064 units total",
])
def test_amounts_and_dates_survive(text):
    assert scrub_text(text) == (text, 0)


def test_scrub_facts_cleans_text_fields_only():
    facts = BillFacts(
        level1=Level1(tariff="A1-R", current_bill=3430.24),
        line_items=[LineItem(section="charges", label="Meter S-1812742 rent", type="meter_rent", amount=25)],
        notes=["GPS 31.585566 74.353680 on photo"],
    )
    clean = scrub_facts(facts)
    assert clean.line_items[0].label == f"Meter {REMOVED} rent"
    assert REMOVED in clean.notes[0]
    assert clean.level1.current_bill == 3430.24 and clean.level1.tariff == "A1-R"
    assert facts.notes[0].startswith("GPS 31.5")  # original untouched
