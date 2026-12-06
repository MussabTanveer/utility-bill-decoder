"""Streamlit app: upload a bill, see its details and ask questions.

    streamlit run app.py

Uses the same extraction and answering code as the batch CSV generation. A visitor's bills and
answers live only in their own session (st.session_state); uploaded images are kept in memory only.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from billdecoder.analytics import month_label
from billdecoder.answer import TEMPLATE_QUESTIONS, answer_question, day, pkr
from billdecoder.batch import run_batch
from billdecoder.config import SOURCE_DIR, BillDecoderError, MissingApiKey, QuotaExceeded, load_settings
from billdecoder.extract import Extractor
from billdecoder.llm import LLMClient
from billdecoder.schema import BillFacts

REPO_DIR = SOURCE_DIR.parent
SAMPLE_DIRS = [REPO_DIR / "train" / "bills", REPO_DIR / "test" / "bills"]
NOT_SHOWN = "Not shown on bill"
PRIVACY_NOTICE = (
    "**Privacy:** your bill image is sent, as uploaded, to Google's Gemini API to read it. On the free tier "
    "Google may use submitted data to improve its products. The app never stores your image; it keeps only "
    "the extracted (non-identifying) bill figures, and names or ID numbers are removed from every result."
)

st.set_page_config(page_title="Utility Bill Decoder", page_icon="⚡", layout="centered")


# --- shared, stateless resources -------------------------------------------------------------------

@st.cache_resource
def get_settings():
    return load_settings()


@st.cache_resource
def get_extractor(_settings) -> Extractor:
    return Extractor(_settings)


@st.cache_resource
def get_llm(_settings) -> LLMClient:
    return LLMClient(_settings)  # raises MissingApiKey if no key is configured


def show_error(exc: Exception) -> None:
    if isinstance(exc, BillDecoderError):
        st.error(f"**{exc.message}**  \n{exc.hint}", icon="⚠️")
    else:  # unexpected: still no stack trace for the user
        st.error("**Something went wrong while processing the bill.**  \nPlease try again, or try a different image.",
                 icon="⚠️")


# --- session state ---------------------------------------------------------------------------------

def session() -> dict:
    ss = st.session_state
    ss.setdefault("bills", {})      # image sha -> {"name", "facts", "image"}
    ss.setdefault("current", None)  # image sha
    ss.setdefault("chats", {})      # image sha -> [(question, answer_text, source)]
    ss.setdefault("questions_asked", 0)
    return ss


def process_bill(name: str, data: bytes, settings) -> None:
    ss = session()
    sha = hashlib.sha256(data).hexdigest()
    if sha not in ss.bills:
        if len(ss.bills) >= settings.session_bill_limit:
            st.warning(f"You've reached this session's limit of {settings.session_bill_limit} bills. "
                       "Reload the page to start a new session.")
            return
        error = None
        with st.status("Reading your bill...", expanded=False) as status:
            try:
                facts = get_extractor(settings).extract(data)
                status.update(label="Bill read", state="complete")
            except Exception as exc:
                error = exc
                status.update(label="Could not read this bill", state="error")
        if error is not None:  # outside the collapsed status box, so the banner is visible
            show_error(error)
            return
        ss.bills[sha] = {"name": name, "facts": facts, "image": data}
    ss.current = sha


# --- display helpers -------------------------------------------------------------------------------

def show(value, kind: str = "num") -> str:
    if value is None:
        return NOT_SHOWN
    if kind == "pkr":
        return pkr(value)
    if kind == "date":
        return day(value)
    if kind == "month":
        return month_label(value)
    if kind == "units":
        return f"{value:,.2f}".removesuffix(".00") + " units"
    return f"{value:,.2f}".removesuffix(".00") if isinstance(value, (int, float)) else str(value)


def line_table(facts: BillFacts, section: str) -> pd.DataFrame:
    rows = [{"Line (as printed)": i.label, "Type": i.type.replace("_", " "), "Amount (PKR)": f"{i.amount:,.2f}"}
            for i in facts.line_items if i.section == section]
    return pd.DataFrame(rows)


def render_details(facts: BillFacts) -> None:
    l1 = facts.level1
    st.subheader(f"{l1.provider or 'Bill'} · {show(l1.bill_month, 'month')}")
    c1, c2 = st.columns(2)
    c1.metric("Payable by due date", show(l1.payable_within_due_date, "pkr"))
    c2.metric("Due date", show(l1.due_date, "date"))
    c3, c4 = st.columns(2)
    c3.metric("Units this month", show(l1.units_consumed, "units"))
    c4.metric("Current bill", show(l1.current_bill, "pkr"))

    with st.expander("Dates, readings and account details", expanded=True):
        details = {
            "Tariff": show(l1.tariff, "text"),
            "Sanctioned load": NOT_SHOWN if l1.sanctioned_load_kw is None else f"{show(l1.sanctioned_load_kw)} kW",
            "Reading date": show(l1.reading_date, "date"),
            "Issue date": show(l1.issue_date, "date"),
            "Due date": show(l1.due_date, "date"),
            "Previous reading": show(l1.previous_reading),
            "Current reading": show(l1.current_reading),
            "Units consumed": show(l1.units_consumed, "units"),
            "Arrears": show(l1.arrears, "pkr"),
            "Payable after due date (highest)": show(l1.payable_after_due_date, "pkr"),
        }
        st.table(pd.DataFrame({"Field": details.keys(), "Value": details.values()}).set_index("Field"))
        if len(facts.net_metering.registers) > 1:
            st.caption("This bill prints several meter registers, so no single previous/current reading is shown.")

    st.markdown("**Charges**")
    charges = line_table(facts, "charges")
    if charges.empty:
        st.caption("No charge lines are printed on this bill.")
    else:
        st.dataframe(charges, hide_index=True, use_container_width=True)
    st.caption(f"Total charges: {show(l1.total_charges, 'pkr')}")

    st.markdown("**Taxes**")
    taxes = line_table(facts, "taxes")
    if taxes.empty:
        st.caption("This bill prints only a combined tax amount, not individual tax lines.")
    else:
        st.dataframe(taxes, hide_index=True, use_container_width=True)
    st.caption(f"Total taxes: {show(l1.total_taxes, 'pkr')}")


def ask(facts: BillFacts, sha: str, question: str, settings) -> None:
    ss = session()
    if ss.questions_asked >= settings.session_question_limit:
        st.warning(f"You've reached this session's limit of {settings.session_question_limit} questions. "
                   "Reload the page to start a new session.")
        return
    try:
        llm = get_llm(settings) if not _is_template(question) else None
        with st.spinner("Working out the answer..."):
            answer = answer_question(facts, question, llm)
    except Exception as exc:
        show_error(exc)
        return
    ss.questions_asked += 1
    ss.chats.setdefault(sha, []).append((question, answer.text, answer.source))


def _is_template(question: str) -> bool:
    from billdecoder.answer import template_id_for
    return template_id_for(question) is not None


def render_qa(facts: BillFacts, sha: str, settings) -> None:
    st.subheader("Ask about this bill")
    with st.expander("Suggested questions"):
        for qid, text in TEMPLATE_QUESTIONS.items():
            if st.button(text, key=f"suggest-{sha[:8]}-{qid}", use_container_width=True):
                ask(facts, sha, text, settings)
    question = st.chat_input("Type a question, e.g. How much of my bill is taxes?")
    if question:
        ask(facts, sha, question, settings)
    for q, a, source in session().chats.get(sha, []):
        with st.chat_message("user"):
            st.write(q)
        with st.chat_message("assistant"):
            st.write(a)
            if source == "model":
                st.caption("Answered by Gemini using calculations on this bill's figures.")


def render_batch(settings) -> None:
    with st.sidebar:
        st.header("Generate results")
        st.caption("Runs the solution on a folder of bills and writes level1.csv and level2.csv.")
        bills = st.text_input("Bills folder", str(REPO_DIR / "test" / "bills"))
        templates = st.text_input("Templates folder", str(REPO_DIR / "test" / "csv"))
        out = st.text_input("Output folder", str(REPO_DIR / "output"))
        if st.button("Generate CSVs", type="primary"):
            bar = st.progress(0.0, text="Starting...")
            try:
                result = run_batch(Path(bills), Path(templates), Path(out), settings,
                                   progress=lambda b, i, n: bar.progress(i / n, text=f"{b} ({i}/{n})"))
            except Exception as exc:
                show_error(exc)
                return
            bar.progress(1.0, text="Done")
            st.success(f"Wrote {result.level1_path} ({result.bills} rows) and {result.level2_path} "
                       f"({result.answers} rows) with {result.model_calls} model request(s).")
            for bill_id, err in result.errors.items():
                st.warning(f"{bill_id}: {err}")


# --- page ------------------------------------------------------------------------------------------

def main() -> None:
    try:
        settings = get_settings()
    except BillDecoderError as exc:
        show_error(exc)
        st.stop()
    ss = session()

    st.title("⚡ Utility Bill Decoder")
    st.write("Upload a K-Electric, LESCO or IESCO electricity bill (scan, screenshot or photo) to see its "
             "details in plain language and ask questions about it.")
    try:
        settings.require_api_key()
    except MissingApiKey as exc:
        st.info(f"**{exc.message}** New bills can't be read until a key is set; bills already processed "
                f"(and the sample bills) still work.  \n{exc.hint}", icon="🔑")

    st.info(PRIVACY_NOTICE, icon="🔒")
    upload = st.file_uploader("Bill image (PNG or JPG)", type=["png", "jpg", "jpeg"])
    samples = [p for d in SAMPLE_DIRS if d.is_dir() for p in sorted(d.glob("*"))]
    sample = st.selectbox("...or try a sample bill", ["—"] + [p.stem for p in samples]) if samples else "—"

    if upload is not None:
        data = upload.getvalue()
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            st.error(f"**That file is larger than {settings.max_upload_mb} MB.**  \n"
                     "Please upload a smaller photo or screenshot of the bill.", icon="⚠️")
        else:
            process_bill(upload.name, data, settings)
    elif sample != "—":
        path = next(p for p in samples if p.stem == sample)
        process_bill(path.name, path.read_bytes(), settings)

    if settings.enable_batch_ui:
        render_batch(settings)

    current = ss.bills.get(ss.current) if ss.current else None
    if current is None:
        return
    if upload is None and sample == "—":
        return
    facts: BillFacts = current["facts"]
    st.image(current["image"], caption=current["name"], use_container_width=True)
    for note in facts.notes:
        st.caption(f"Note from reading the bill: {note}")
    render_details(facts)
    st.divider()
    render_qa(facts, ss.current, settings)


main()
