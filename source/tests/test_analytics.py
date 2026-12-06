"""Calculators against figures worked out by hand from the bill images."""

import pytest

from billdecoder import analytics as a
from billdecoder.schema import HistoryRow, NetMetering, Register
from tests.samples import kesc_0008, lesco_0001


# --- KESC_0008 (training bill, Guide 6.2) ---------------------------------------------------------

def test_history_excludes_current_month_on_ke_chart():
    rows = a.history_months(kesc_0008())
    assert len(rows) == 12 and rows[0].month == "2025-04" and rows[-1].month == "2026-03"


def test_guide_sample_months_above_200():
    r = a.months_above(kesc_0008(), 200)
    assert r.value == 2
    assert r.details["months"] == {"2025-07": 239, "2025-08": 203}
    assert r.details["current_units"] == 151 and r.details["current_above"] is False


def test_guide_sample_tax_share():
    r = a.tax_share(kesc_0008())
    assert r.value == 16.61  # 569.62 / 3430.24 = 16.606%
    assert r.inputs == {"total_taxes": 569.62, "current_bill": 3430.24}
    assert [t["amount"] for t in r.details["tax_lines"]] == [29.41, 520.21, 20.0]
    assert r.details["printed_tax_pct"] == 16.61


def test_kesc_average_and_max():
    avg = a.average_units(kesc_0008())
    assert avg.value == 156.42 and avg.details["history_total"] == 1877  # 1877 / 12
    assert avg.details["difference"] == -5.42
    top = a.max_month(kesc_0008())
    assert top.value == "2025-07" and top.details["units"] == 239


def test_kesc_yoy_trend_season():
    yoy = a.yoy_same_month(kesc_0008())
    assert yoy.value == 10 and yoy.details["last_year_month"] == "2025-04"  # 151 vs 141
    trend = a.trend_last_n(kesc_0008())
    assert trend.value == "up" and trend.inputs == {"2026-02": 88, "2026-03": 115, "2026-04": 151}
    assert trend.details["change"] == 63
    season = a.season_compare(kesc_0008())  # Dec-Feb spans the year boundary
    assert season.inputs["summer"] == {"2025-06": 197, "2025-07": 239, "2025-08": 203}
    assert season.inputs["winter"] == {"2025-12": 124, "2026-01": 96, "2026-02": 88}
    assert season.value == 331 and season.details["complete"]  # 639 - 308


def test_kesc_payments_only_three_months():
    r = a.payments_vs_bills(kesc_0008())
    assert r.value is True and r.details["months_checked"] == 3
    assert r.missing == ["the bill shows only 3 history months, not 12"]


def test_kesc_forecast_and_set_aside_are_estimates():
    f = a.forecast_next_month(kesc_0008())
    assert f.is_estimate and f.details["forecast_month"] == "2026-05"
    assert f.value == 147.21  # (May 2025 138 + 156.4167) / 2
    s = a.monthly_set_aside(kesc_0008())
    assert s.is_estimate and s.details["basis"] == "units x cost per unit"
    assert s.value == 3553.86  # 156.42 x 22.72
    assert "only 3 shown" in s.missing[0]


# --- LESCO_0001 (test bill) ------------------------------------------------------------------------

def test_lesco_average_max_yoy():
    f = lesco_0001()
    assert a.average_units(f).value == 185.67  # 2228 / 12
    assert a.max_month(f).value == "2026-03"  # 201
    yoy = a.yoy_same_month(f)
    assert yoy.value == 9 and yoy.details["difference_pct"] == 5.03  # 188 vs 179


def test_lesco_trend_mixed_and_season():
    f = lesco_0001()
    t = a.trend_last_n(f)
    assert t.value == "mixed" and t.inputs == {"2026-07": 191, "2026-08": 185, "2026-09": 188}
    assert t.details["steps"] == [-6, 3] and t.details["change"] == -3
    s = a.season_compare(f)
    assert s.value == 2 and s.details["summer_total"] == 555 and s.details["winter_total"] == 553


def test_lesco_payments_all_paid():
    r = a.payments_vs_bills(lesco_0001())
    assert r.value is True and r.details["months_checked"] == 12 and r.missing == []
    assert r.details["total_billed"] == 66120 and r.details["total_paid"] == 66219


def test_lesco_forecast_set_aside_same_units():
    f = lesco_0001()
    fc = a.forecast_next_month(f)
    assert fc.value == 188.83 and fc.details["rounded"] == 189  # (Oct 2025 192 + 185.67) / 2
    sa = a.monthly_set_aside(f)
    assert sa.value == 5510 and sa.details["annual_total"] == 66120
    su = a.same_units_estimate(f)
    assert su.is_estimate and su.value == 8096
    assert su.details["cost_per_unit"] == 43.06  # 8096 / 188
    assert su.details["previous_month"] == "2026-08" and su.details["previous_month_estimate"] == 7966.1  # 185 x 43.06


def test_lesco_fpa_and_late_payment():
    f = lesco_0001()
    fpa = a.fpa_info(f)
    assert fpa.value == 471 and fpa.details["month"] == "2026-07" and fpa.details["in_charges_list"] is False
    late = a.late_payment(f)
    assert late.inputs["surcharges"] == [339, 678] and late.details["highest_late_amount"] == 9245


# --- edge cases ------------------------------------------------------------------------------------

def test_missing_month_is_reported_not_guessed():
    f = lesco_0001()
    f.history = [r for r in f.history if r.month not in ("2025-09", "2026-08", "2026-01")]
    yoy = a.yoy_same_month(f)
    assert yoy.value is None and yoy.missing == ["September 2025 is not in the printed history"]
    t = a.trend_last_n(f)
    assert t.inputs == {"2026-07": 191, "2026-09": 188} and t.missing == ["August 2026 is not shown"]
    s = a.season_compare(f)
    assert not s.details["complete"] and "January is not shown" in s.missing
    assert s.value == round((555 / 3) - ((189 + 182) / 2), 2)  # averages when months are missing


def test_null_bill_amount_and_unpaid_month():
    f = lesco_0001()
    f.history[3] = HistoryRow(month="2025-12", units=189, bill_amount=None, payment=None)
    f.history[4] = HistoryRow(month="2026-01", units=182, bill_amount=2705, payment=0)
    r = a.payments_vs_bills(f)
    assert r.value is False and r.details["no_payment"] == ["2026-01"] and r.details["months_checked"] == 11
    sa = a.monthly_set_aside(f)  # 11 billed amounts is still enough to average directly
    assert sa.details["basis"] == "billed amounts" and sa.value == round((66120 - 2780) / 11, 2)
    assert sa.missing == ["the bill shows only 11 history months, not 12"]


def test_no_history_at_all():
    f = lesco_0001()
    f.history = []
    for calc in (a.average_units, a.max_month, a.payments_vs_bills, a.forecast_next_month):
        r = calc(f)
        assert r.value is None and r.missing


def test_net_metering_signals():
    f = lesco_0001()
    assert a.net_metering_status(f).value is False
    f.net_metering = NetMetering(labelled_net_metering=True, evidence=["NET METERING CONNECTION"],
                                 registers=[Register(units=1017), Register(units=1037)])
    f.history[0] = HistoryRow(month="2025-09", units=-142)
    r = a.net_metering_status(f)
    assert r.value is True and "NET METERING CONNECTION" in r.details["evidence"]
    assert any("negative" in e for e in r.details["evidence"])


def test_month_helpers():
    assert a.add_months("2026-01", -1) == "2025-12" and a.add_months("2025-12", 1) == "2026-01"
    assert a.add_months("2026-09", -12) == "2025-09" and a.month_label("2026-02") == "February 2026"


def test_results_serialise_for_tools():
    import json
    for calc in (a.average_units, a.season_compare, a.payments_vs_bills, a.same_units_estimate):
        json.dumps(calc(lesco_0001()).to_dict())
