"""Drive the real Streamlit script with AppTest (sample bills come from the committed cache).

Covers the bill-app scenarios from build-utility-bill-decoder and the app-presentation scenarios from
refine-app-ui.
"""

import hashlib
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from billdecoder.schema import BillFacts, Level1

APP = str(Path(__file__).resolve().parents[1] / "app.py")
REPO = Path(APP).parents[1]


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


def plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def texts(at):
    return " ".join([plain(m.value) for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info]
                    + [e.value for e in at.error] + [w.value for w in at.warning])


def headline(at) -> str:
    block = next(m.value for m in at.markdown if 'class="bill-headline' in m.value)
    return plain(block)


def assistant_answers(at):
    return [m.markdown[0].value for m in at.chat_message if m.name == "assistant"]


def sha_of(relative: str) -> str:
    return hashlib.sha256((REPO / relative).read_bytes()).hexdigest()


# --- first screen ------------------------------------------------------------------------------------

def test_first_screen_is_minimal_with_privacy_line(env):
    at = run()
    assert not at.exception
    page = texts(at)
    assert "sent to Google's Gemini API" in page and "may use submitted data" in page  # disclosure visible
    assert "GEMINI_API_KEY is not set" in " ".join(c.value for c in at.caption)  # one-line, not a box
    assert not at.info and not at.warning  # no notice boxes above the uploader
    assert [e.label for e in at.expander] == ["What happens to my bill"]  # longer text collapsed
    assert at.title[0].value == "Utility Bill Decoder"
    assert not at.sidebar.button  # batch control hidden by default


def test_batch_control_visible_when_enabled(env, monkeypatch):
    monkeypatch.setenv("ENABLE_BATCH_UI", "true")
    at = run()
    assert [b.label for b in at.sidebar.button] == ["Generate CSVs"]


# --- headline and image -------------------------------------------------------------------------------

def test_headline_for_standard_bill(env):
    at = pick(run(), "KESC_0008")
    assert not at.exception
    text = headline(at)
    assert "Your KE bill for April 2026" in text
    assert "Pay PKR 3,430 by 21 April 2026" in text
    assert "up to PKR 3,716" in text and "151 units" in text and "PKR 3,430.24" in text
    assert not at.metric  # the four metric cards are gone
    assert at.get("image") and len(at.get("popover")) == 1  # compact preview plus a "View full size" popover
    assert at.get("popover")[0].proto.popover.label == "View full size"


def test_headline_for_credit_bill(env):
    text = headline(pick(run(), "LESCO_0005"))
    assert "in credit by PKR 54,770" in text and "Pay PKR -" not in text


def test_headline_cases_without_ui():
    from billdecoder import headline as app_helpers
    base = Level1(provider="LESCO", bill_month="2026-09", payable_within_due_date=8567, due_date=None,
                  units_consumed=188, current_bill=8096)
    _, head, _, credit = app_helpers.headline_parts(BillFacts(level1=base))
    assert "Pay PKR 8,567" in head and "due date is not shown on the bill" in head and not credit
    _, head, _, credit = app_helpers.headline_parts(BillFacts(level1=base.model_copy(update={"payable_within_due_date": 0})))
    assert head == "Nothing to pay this month" and credit
    _, head, support, _ = app_helpers.headline_parts(
        BillFacts(level1=Level1(provider="KE", payable_within_due_date=None)))
    assert "not shown on this bill" in head and "units used are not shown" in support


# --- details ------------------------------------------------------------------------------------------

def test_details_use_printed_labels_only(env):
    at = pick(run(), "KESC_0008")
    charges, taxes = at.table[1].value, at.table[2].value
    assert list(charges["Amount"]) == ["PKR 900", "PKR 1,054", "PKR 663.51", "PKR 52.91", "PKR 125.27", "PKR 64.93"]
    assert "Uniform Quarterly Adjustment" in list(charges.index) and "MUCT (KMC)" in list(taxes.index)
    for table in at.table[1:]:  # charges and taxes: printed label and amount only, no schema "Type" column
        assert list(table.value.columns) == ["Amount"] and table.value.index.name == "Line on your bill"
    assert "quarterly adjustment" not in [str(v).lower() for v in charges.index]  # label is the printed one
    assert "Total taxes: PKR 569.62" in texts(at)


def test_null_fields_show_not_shown(env):
    at = pick(run(), "LESCO_0005")  # net-metered: readings null, payable after due date null
    table = at.table[0].value
    assert table.loc["Previous reading", "Value"] == "Not shown on bill"
    assert table.loc["Payable after due date (highest)", "Value"] == "Not shown on bill"
    assert "several meter registers" in texts(at)


def test_reading_notes_only_in_collapsed_section(env):
    at = pick(run(), "LESCO_0001")  # has extraction notes
    notes = next(e for e in at.expander if e.label == "How this bill was read")
    assert notes.markdown  # notes live inside the expander
    assert not any("Note from reading the bill" in c.value for c in at.caption)


# --- tabs ---------------------------------------------------------------------------------------------

def test_tabs_explanations_chart_and_compare(env):
    at = pick(run(), "KESC_0008")
    assert [t.label for t in at.tabs] == ["Details", "Line items explained", "Usage history", "Compare"]
    page = texts(at)
    assert "Fuel price adjustment" in page and "in February 2026" in page
    assert any("13-month usage chart" in c.value for c in at.caption)
    assert any("Upload (or pick) another bill" in c.value for c in at.caption)  # nothing to compare yet
    at.radio[0].set_value("اردو (Urdu)").run()  # explanation language
    urdu = [m.value for m in at.markdown if 'class="urdu"' in m.value]
    assert urdu and any("فروری 2026" in u for u in urdu) and 'dir="rtl"' in urdu[0]


def test_switch_between_session_bills_and_compare(env):
    at = pick(run(), "KESC_0008")
    at.selectbox[0].select("LESCO_0001").run()
    switcher = next(r for r in at.radio if r.label == "Your bills this session")
    assert len(switcher.options) == 2
    cmp = at.dataframe[-1].value
    assert list(cmp.columns)[-1] == "Difference (B - A)"
    assert cmp.set_index("").loc["Units consumed", "Difference (B - A)"] == "+37 (+24.5%)"
    switcher.set_value(sha_of("train/bills/KESC_0008.png")).run()  # must not snap back to LESCO_0001
    assert "Pay PKR 3,430 by 21 April 2026" in headline(at)


# --- questions ----------------------------------------------------------------------------------------

def test_shortcut_asks_full_question_once(env):
    at = pick(run(), "LESCO_0001")
    chips = at.button_group[0]
    assert chips.label == "Quick questions" and len(chips.options) == 12
    chips.set_value("Q4").run()
    assert not at.exception
    users = [m.markdown[0].value for m in at.chat_message if m.name == "user"]
    assert users == ["If I don't pay on time, what late payment surcharges will be added?"]
    assert "PKR 339" in assistant_answers(at)[0]
    at.run()  # a plain rerun must not ask again
    assert len([m for m in at.chat_message if m.name == "user"]) == 1


def test_shortcut_answer_without_model(env):
    at = pick(run(), "LESCO_0001")
    at.button_group[0].set_value("Q5").run()
    assert "179 units in September 2025" in assistant_answers(at)[0]


def test_free_form_without_key_shows_error(env):
    at = pick(run(), "LESCO_0001")
    at.chat_input[0].set_value("How much more did I pay in July than in March?").run()
    assert not at.exception
    assert any("GEMINI_API_KEY is not set" in e.value for e in at.error)


def test_question_limit(env, monkeypatch):
    monkeypatch.setenv("SESSION_QUESTION_LIMIT", "1")
    at = pick(run(), "LESCO_0001")
    at.button_group[0].set_value("Q5").run()
    at.button_group[0].set_value("Q9").run()
    assert any("limit of 1 questions" in w.value for w in at.warning)
    assert len(assistant_answers(at)) == 1
