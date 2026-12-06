"""Glossary (9.2) and two-bill comparison (9.4)."""

from typing import get_args

from billdecoder.compare import compare_bills
from billdecoder.glossary import BY_TYPE, explain, explained_lines, missing_types
from billdecoder.schema import ChargeType, LineItem, TaxType
from tests.samples import kesc_0008, lesco_0001


def test_every_guide_type_has_english_and_urdu():
    assert missing_types() == []
    for t in list(get_args(ChargeType)) + list(get_args(TaxType)):
        assert BY_TYPE[t].en and any("؀" <= ch <= "ۿ" for ch in BY_TYPE[t].ur)


def test_label_match_beats_type():
    f = kesc_0008()
    phl = LineItem(section="charges", label="Additional Surcharge (PHL)", type="surcharge", amount=64.93)
    assert "power sector debt" in explain(phl, f)
    muct = LineItem(section="taxes", label="MUCT (KMC)", type="municipal_tax", amount=20)
    assert "KMC in Karachi" in explain(muct, f)
    gst_fpa = LineItem(section="taxes", label="GST ON FPA", type="gst", amount=35)
    assert explain(gst_fpa, f).startswith("Sales tax on the fuel price adjustment")
    off = LineItem(section="charges", label="Variable Off Peak", type="energy", amount=1)
    peak = LineItem(section="charges", label="Variable Peak", type="energy", amount=1)
    assert "outside peak hours" in explain(off, f) and "during peak hours" in explain(peak, f)


def test_fpa_explanation_fills_month_in_both_languages():
    f = kesc_0008()  # FPA month 2026-02
    fca = LineItem(section="charges", label="FCA :Feb-26", type="fpa", amount=125.27)
    assert "in February 2026" in explain(fca, f, "en")
    assert "فروری 2026" in explain(fca, f, "ur")
    f.fpa_month = None
    assert "{month" not in explain(fca, f, "en") and "{month" not in explain(fca, f, "ur")


def test_combined_tax_row_added_for_summary_layout():
    rows = explained_lines(lesco_0001())
    assert rows[-1]["label"] == "Taxes (combined)" and rows[-1]["amount"] == 1314
    assert not any(r["label"] == "Taxes (combined)" for r in explained_lines(kesc_0008()))


def test_compare_differences_and_notes():
    rows, notes = compare_bills(kesc_0008(), lesco_0001())
    by = {r.label: r for r in rows}
    assert by["Units consumed"].difference == 37  # 188 - 151
    assert by["Current bill"].difference == 4665.76  # 8096 - 3430.24
    assert by["Current bill"].difference_pct == 136.02
    assert by["Charge: fixed"].b is None and by["Charge: fixed"].difference is None  # not on the LESCO bill
    assert by["Charge: subsidy"].a is None and by["Charge: subsidy"].b == -566
    assert any("different providers" in n for n in notes)
    assert any("combined total" in n for n in notes)


def test_compare_same_provider_no_provider_note():
    rows, notes = compare_bills(lesco_0001(), lesco_0001())
    assert all(r.difference in (None, 0) for r in rows)
    assert not any("different providers" in n for n in notes) and any("same month" in n for n in notes)
