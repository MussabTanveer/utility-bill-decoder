import pytest

from billdecoder.normalize import normalize, parse_amount, parse_date, parse_month
from billdecoder.schema import RawBill


@pytest.mark.parametrize("text,expected", [
    ("Rs. 19,964", 19964),
    ("38209CR", -38209),
    ("54770CR", -54770),
    ("-0.53", -0.53),
    ("Rs. -91,877.02", -91877.02),
    ("1,054.00", 1054.0),
    ("39411 / 2", 39411),
    ("Rs.3,716", 3716),
    ("NOT TO BE PAID", None),
    ("", None),
    (None, None),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("2026-09-22", "2026-09-22"),
    ("22nd Sep 2026", "2026-09-22"),
    ("28 SEP 26", "2026-09-28"),
    ("07-Apr-2026", "2026-04-07"),
    ("03-Apr-26", "2026-04-03"),
    ("31 FEB 26", None),
    ("soon", None),
])
def test_parse_date(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("2026-03", "2026-03"), ("MAR 2026", "2026-03"), ("SEP 26", "2026-09"), ("Apr-26", "2026-04"),
    ("03/26", "2026-03"), ("JUL 25", "2025-07"), ("13/26", None),
])
def test_parse_month(text, expected):
    assert parse_month(text) == expected


def raw(**kw):
    base = {"readable": True, "net_metering": {"labelled_net_metering": False}}
    base.update(kw)
    return RawBill.model_validate(base)


def test_late_amount_is_highest():
    facts = normalize(raw(late_payment_amounts=["8,906", "9,245"]))
    assert facts.level1.payable_after_due_date == 9245


def test_no_late_amount_is_null():
    assert normalize(raw(late_payment_amounts=["NOT TO BE PAID"])).level1.payable_after_due_date is None


def test_subsidy_negative_and_zero_lines_dropped():
    facts = normalize(raw(charges=[
        {"label": "Total Electricity Charges", "type": "energy", "amount": "7348"},
        {"label": "Subsidies", "type": "subsidy", "amount": "566"},
        {"label": "Meter Rent", "type": "meter_rent", "amount": "0"},
        {"label": "Blank", "type": "other", "amount": ""},
    ]))
    assert [c.model_dump() for c in facts.level1.charges] == [
        {"type": "energy", "amount": 7348}, {"type": "subsidy", "amount": -566},
    ]


def test_combined_tax_moves_to_total():
    facts = normalize(raw(taxes=[{"label": "Taxes 16.23 %", "type": "other_tax", "amount": "1314"}]))
    assert facts.level1.taxes == [] and facts.level1.total_taxes == 1314


def test_itemised_taxes_kept_and_unknown_type_mapped():
    facts = normalize(raw(taxes=[
        {"label": "Electricity Duty", "type": "electricity_duty", "amount": "29.41"},
        {"label": "TV Fee", "type": "tv", "amount": "35"},
    ]))
    assert [t.type for t in facts.level1.taxes] == ["electricity_duty", "other_tax"]


def test_repeated_types_stay_separate():
    facts = normalize(raw(charges=[
        {"label": "Variable Upto 100 Units", "type": "energy", "amount": "1,054.00"},
        {"label": "Variable Upto 200 Units", "type": "energy", "amount": "663.51"},
    ]))
    assert [c.amount for c in facts.level1.charges] == [1054.0, 663.51]


def test_multiple_registers_null_readings():
    facts = normalize(raw(previous_reading="1163.29", current_reading="1923.73", units_consumed="901",
                          registers=[{"label": "Off Peak", "units": "760.44"}, {"label": "Peak", "units": "140.5"}]))
    assert facts.level1.previous_reading is None and facts.level1.current_reading is None
    assert facts.level1.units_consumed == 901
    assert any("registers" in n for n in facts.notes)


def test_totals_mismatch_noted_not_changed():
    facts = normalize(raw(
        charges=[{"label": "Fixed", "type": "fixed", "amount": "900"}, {"label": "Var", "type": "energy", "amount": "1000"}],
        total_charges="2,000",
    ))
    assert facts.level1.total_charges == 2000
    assert sum(c.amount for c in facts.level1.charges) == 1900
    assert any("sum to 1900" in n for n in facts.notes)


def test_fpa_amount_from_charge_line_when_not_separate():
    facts = normalize(raw(charges=[{"label": "FCA :Feb-26", "type": "fpa", "amount": "125.27"}], fpa_month="Feb-26"))
    assert facts.fpa_amount == 125.27 and facts.fpa_month == "2026-02"


def test_history_sorted_and_parsed():
    facts = normalize(raw(history=[
        {"month": "2026-02", "units": "-809", "bill_amount": "-6,686"},
        {"month": "JUL 25", "units": "781", "bill_amount": "-35,552", "payment": None},
        {"month": "??", "units": "1"},
    ]))
    assert [(h.month, h.units, h.bill_amount) for h in facts.history] == [
        ("2025-07", 781, -35552), ("2026-02", -809, -6686),
    ]
