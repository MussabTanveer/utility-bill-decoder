"""Drive the real Streamlit script with AppTest (sample bills come from the committed cache)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "your-api-key-here")  # placeholder: cached bills only
    monkeypatch.setenv("ENABLE_BATCH_UI", "false")
    monkeypatch.setenv("SESSION_QUESTION_LIMIT", "20")


def run():
    import streamlit as st
    st.cache_resource.clear()  # settings are cached per process; tests change the environment
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def pick(at, sample):
    at.selectbox[0].select(sample).run()
    return at


def texts(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info]
                    + [e.value for e in at.error] + [w.value for w in at.warning])


def test_start_page_shows_notice_and_missing_key(env):
    at = run()
    assert not at.exception
    page = texts(at)
    assert "Google's Gemini API" in page and "GEMINI_API_KEY is not set" in page
    assert not at.sidebar.button  # batch control hidden by default


def test_sample_bill_details(env):
    at = pick(run(), "KESC_0008")
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Payable by due date"] == "PKR 3,430"
    assert metrics["Due date"] == "21 April 2026"
    assert metrics["Units this month"] == "151 units"
    assert metrics["Current bill"] == "PKR 3,430.24"
    charges, taxes = at.dataframe[0].value, at.dataframe[1].value
    assert list(charges["Amount (PKR)"]) == ["900.00", "1,054.00", "663.51", "52.91", "125.27", "64.93"]
    assert "MUCT (KMC)" in list(taxes["Line (as printed)"])
    assert "Total taxes: PKR 569.62" in texts(at)


def test_null_fields_show_not_shown(env):
    at = pick(run(), "LESCO_0005")  # net-metered: readings null, payable after due date null
    table = at.table[0].value
    assert table.loc["Previous reading", "Value"] == "Not shown on bill"
    assert table.loc["Payable after due date (highest)", "Value"] == "Not shown on bill"
    assert "several meter registers" in texts(at)


def test_suggested_question_answers_without_model(env):
    at = pick(run(), "LESCO_0001")
    button = next(b for b in at.button if b.label.startswith("Am I consuming more units"))
    button.click().run()
    assert not at.exception
    answers = [m.markdown[0].value for m in at.chat_message if m.name == "assistant"]
    assert answers and "179 units in September 2025" in answers[0]


def test_free_form_without_key_shows_error(env):
    at = pick(run(), "LESCO_0001")
    at.chat_input[0].set_value("How much more did I pay in July than in March?").run()
    assert not at.exception
    assert any("GEMINI_API_KEY is not set" in e.value for e in at.error)


def test_question_limit(env, monkeypatch):
    monkeypatch.setenv("SESSION_QUESTION_LIMIT", "1")
    at = pick(run(), "LESCO_0001")
    buttons = [b for b in at.button if b.label in ("Am I consuming more units than in the same month last year?",)]
    buttons[0].click().run()
    next(b for b in at.button if b.label.startswith("Have my units")).click().run()
    assert any("limit of 1 questions" in w.value for w in at.warning)


def test_batch_control_visible_when_enabled(env, monkeypatch):
    monkeypatch.setenv("ENABLE_BATCH_UI", "true")
    at = run()
    assert [b.label for b in at.sidebar.button] == ["Generate CSVs"]


def test_tabs_explanations_chart_and_compare(env):
    at = pick(run(), "KESC_0008")
    assert [t.label for t in at.tabs] == ["Details", "Line items explained", "Usage history", "Compare"]
    page = " ".join(m.value for m in at.markdown)
    assert "Fuel price adjustment" in page and "in February 2026" in page
    assert any("13-month usage chart" in c.value for c in at.caption)
    assert any("Upload (or pick) another bill" in c.value for c in at.caption)  # nothing to compare yet
    at.radio[0].set_value("اردو (Urdu)").run()  # explanation language
    assert any("فروری 2026" in m.value for m in at.markdown)


def test_switch_between_session_bills_and_compare(env):
    at = pick(run(), "KESC_0008")
    at.selectbox[0].select("LESCO_0001").run()
    switcher = next(r for r in at.radio if r.label == "Your bills this session")
    assert len(switcher.options) == 2
    cmp = at.dataframe[-1].value
    assert list(cmp.columns)[-1] == "Difference (B - A)"
    assert cmp.set_index("").loc["Units consumed", "Difference (B - A)"] == "+37 (+24.5%)"
    import hashlib
    kesc = hashlib.sha256((Path(APP).parents[1] / "train/bills/KESC_0008.png").read_bytes()).hexdigest()
    switcher.set_value(kesc).run()  # back to KESC_0008: must not snap back to LESCO_0001
    assert {m.label: m.value for m in at.metric}["Current bill"] == "PKR 3,430.24"
