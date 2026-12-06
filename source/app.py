"""Streamlit app: upload a bill, see its details and ask questions.

    streamlit run app.py

Uses the same extraction and answering code as the batch CSV generation. A visitor's bills and
answers live only in their own session (st.session_state); uploaded images are kept in memory only.
"""

from __future__ import annotations

import hashlib
import html
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from billdecoder.analytics import month_label
from billdecoder.answer import TEMPLATE_QUESTIONS, answer_question, day, pkr
from billdecoder.batch import run_batch
from billdecoder.compare import compare_bills
from billdecoder.config import SOURCE_DIR, BillDecoderError, MissingApiKey, QuotaExceeded, load_settings
from billdecoder.extract import Extractor
from billdecoder.glossary import explained_lines
from billdecoder.headline import headline_parts
from billdecoder.llm import LLMClient
from billdecoder.schema import BillFacts

REPO_DIR = SOURCE_DIR.parent
SAMPLE_DIRS = [REPO_DIR / "train" / "bills", REPO_DIR / "test" / "bills"]
NOT_SHOWN = "Not shown on bill"
PRIVACY_LINE = ("Your bill image is sent to Google's Gemini API to be read. On the free tier, Google may use "
                "submitted data to improve its products.")
PRIVACY_DETAIL = (
    "The image is sent as uploaded; the provider's grey boxes are the only masking. The app does not store "
    "your image: it keeps only the bill figures it reads, for this browser session, and removes names, "
    "addresses and ID numbers from every result. Sample bills and the quick questions use no API calls."
)
# Short labels for the 12 template questions (design D6); each asks the full question.
SHORT_LABELS = {
    "Q1": "Solar or standard?", "Q2": "Highest month", "Q3": "Fuel adjustment", "Q4": "Late payment",
    "Q5": "Vs last year", "Q6": "Vs my average", "Q7": "Summer vs winter", "Q8": "Paid every bill?",
    "Q9": "Last 3 months", "Q10": "Next month", "Q11": "Monthly set-aside", "Q12": "Same units cost",
}
# Colours that CSS and the chart need per mode (the rest of the theme is in .streamlit/config.toml).
# 10Pearls colours (App Challenge post); contrast of each text colour on its background >= 4.5:1.
PALETTE = {
    "light": {"muted": "#5A5478", "headline": "#37288A", "credit": "#1C7A4E",
              "chart": ("#A59AE6", "#5D47D8")},
    "dark": {"muted": "#CBC3EE", "headline": "#BCDCCC", "credit": "#BCDCCC",
             "chart": ("#D8D2F2", "#BCDCCC")},
}
MARKER, MARKER_INK = "#F7D181", "#201941"  # brand yellow behind the due date, ink text on it

st.set_page_config(page_title="Utility Bill Decoder", page_icon="⚡", layout="centered")


def palette() -> dict:
    theme = getattr(st.context, "theme", None)
    return PALETTE["dark" if theme is not None and getattr(theme, "type", None) == "dark" else "light"]


def inject_css() -> None:
    c = palette()
    st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Nastaliq+Urdu:wght@400;600&display=swap');
.bill-for {{ color: {c["muted"]}; margin: 0.25rem 0 0.25rem; }}
.bill-headline {{ font-size: 2.25rem; font-weight: 700; line-height: 1.25; margin: 0 0 0.5rem; color: {c["headline"]}; }}
.bill-headline.credit {{ color: {c["credit"]}; }}
.bill-headline small {{ display: block; font-size: 1.05rem; font-weight: 400; color: {c["muted"]}; }}
.due-marker {{ background: {MARKER}; color: {MARKER_INK}; padding: 0 0.2em; border-radius: 2px;
  -webkit-box-decoration-break: clone; box-decoration-break: clone; }}
.bill-support {{ color: {c["muted"]}; font-size: 1.05rem; max-width: 62ch; margin: 0 0 1rem; }}
.urdu {{ font-family: 'Noto Nastaliq Urdu', serif; direction: rtl; text-align: right; line-height: 2.2;
  margin-bottom: 0.75rem; }}
.urdu .amount {{ direction: ltr; unicode-bidi: isolate; font-family: inherit; }}
@media (max-width: 480px) {{ .bill-headline {{ font-size: 1.9rem; }} }}
</style>""", unsafe_allow_html=True)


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
    ss.setdefault("last_input", None)  # sha of the file/sample last chosen in the widgets
    ss.setdefault("pill_round", 0)     # bumps after each question so the shortcut chips reset
    ss.setdefault("qa_notice", None)   # ("warning"|"error", message or exception) from the last ask
    return ss


def process_bill(name: str, data: bytes, settings) -> None:
    """Read a newly chosen bill once; reruns with the same widget value do nothing (no repeated API calls)."""
    ss = session()
    sha = hashlib.sha256(data).hexdigest()
    if sha == ss.last_input:
        if ss.get("last_error") is not None:  # keep showing why it failed, with a way to retry
            show_error(ss.last_error)
            if st.button("Try again"):
                ss.last_input = ss.last_error = None
                st.rerun()
        return  # otherwise keep whichever bill the user is viewing
    ss.last_input, ss.last_error = sha, None
    if sha not in ss.bills:
        if len(ss.bills) >= settings.session_bill_limit:
            st.warning(f"You've reached this session's limit of {settings.session_bill_limit} bills. "
                       "Reload the page to start a new session.")
            return
        progress = st.empty()  # the "Reading..." status disappears once the bill is read
        with progress.status("Reading your bill...", expanded=False) as status:
            try:
                facts = get_extractor(settings).extract(data)
            except Exception as exc:
                ss.last_error = exc
                status.update(label="Could not read this bill", state="error")
        if ss.last_error is None:
            progress.empty()
        if ss.last_error is not None:  # outside the collapsed status box, so the banner is visible
            show_error(ss.last_error)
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
    """Printed label and amount only; schema type names are internal (spec: plain-language content)."""
    rows = [{"Line on your bill": i.label, "Amount": pkr(i.amount)} for i in facts.line_items if i.section == section]
    return pd.DataFrame(rows).set_index("Line on your bill") if rows else pd.DataFrame()


def render_headline(facts: BillFacts) -> None:
    bill_for, head, support, credit = headline_parts(facts)
    # <div>s rather than <p>s: Streamlit's paragraph styles would override the headline size.
    st.markdown(f'<div class="bill-for">{html.escape(bill_for)}</div>'
                f'<div class="bill-headline{" credit" if credit else ""}" role="heading" aria-level="2">{head}</div>'
                f'<div class="bill-support">{html.escape(support)}</div>', unsafe_allow_html=True)


def render_image(bill: dict) -> None:
    """Compact preview with a full-size view (design D4)."""
    st.image(bill["image"], width=320, caption=bill["name"], alt=f"Photo or scan of the bill {bill['name']}")
    with st.popover("View full size"):
        st.image(bill["image"], use_container_width=True, alt=f"Full-size image of the bill {bill['name']}")


def render_details(facts: BillFacts) -> None:
    l1 = facts.level1
    st.markdown("**Bill details**")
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
        st.table(charges)
    st.caption(f"Total charges: {show(l1.total_charges, 'pkr')}")

    st.markdown("**Taxes**")
    taxes = line_table(facts, "taxes")
    if taxes.empty:
        st.caption("This bill prints only a combined tax amount, not individual tax lines.")
    else:
        st.table(taxes)
    st.caption(f"Total taxes: {show(l1.total_taxes, 'pkr')}")

    if facts.notes:
        with st.expander("How this bill was read"):
            st.caption("Notes recorded while reading this bill:")
            for note in facts.notes:
                st.markdown(f"- {note}")


def render_explanations(facts: BillFacts, sha: str) -> None:
    lang = st.radio("Language", ["English", "اردو (Urdu)"], horizontal=True, key=f"lang-{sha[:8]}")
    code = "ur" if lang.startswith("اردو") else "en"
    rows = explained_lines(facts, code)
    if not rows:
        st.caption("No charge or tax lines were read from this bill.")
        return
    for section, title in (("charges", "Charges"), ("taxes", "Taxes")):
        items = [r for r in rows if r["section"] == section]
        if not items:
            continue
        st.markdown(f"**{title}**")
        for r in items:
            amount = pkr(r["amount"])
            if code == "ur":
                st.markdown(f'<div class="urdu" dir="rtl" lang="ur">'
                            f'<b dir="ltr">{html.escape(r["label"])}</b> &nbsp;<span class="amount">{html.escape(amount)}</span><br>'
                            f'{html.escape(r["explanation"])}</div>', unsafe_allow_html=True)
            else:
                st.markdown(f"**{r['label']}**: {amount}  \n{r['explanation']}")
    st.caption("Explanations are general descriptions of each kind of line; amounts are as printed on this bill.")


def render_history(facts: BillFacts) -> None:
    current = facts.level1.bill_month
    rows = [{"month": r.month, "units": r.units} for r in facts.history if r.units is not None]
    if current and facts.level1.units_consumed is not None and all(r["month"] != current for r in rows):
        rows.append({"month": current, "units": facts.level1.units_consumed})
    if not rows:
        st.caption("This bill does not print a consumption history.")
        return
    df = pd.DataFrame(sorted(rows, key=lambda r: r["month"]))
    df["Month"] = [month_label(m)[:3] + " " + m[2:4] for m in df["month"]]
    df["Period"] = ["Billed month" if m == current else "History" for m in df["month"]]
    chart = (
        alt.Chart(df)
        .mark_bar()
        .encode(
            x=alt.X("Month:N", sort=list(df["Month"]), title=None, axis=alt.Axis(labelAngle=-45)),
            y=alt.Y("units:Q", title="Units"),
            color=alt.Color("Period:N", scale=alt.Scale(domain=["History", "Billed month"],
                                                         range=list(palette()["chart"])),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=[alt.Tooltip("Month:N"), alt.Tooltip("units:Q", title="Units")],
        )
        .properties(height=260)
    )
    st.altair_chart(chart, use_container_width=True)
    note = f"{len(df)} months as printed on the bill"
    if facts.level1.provider == "KE":
        note += " (K-Electric prints a 13-month usage chart)"
    if (df["units"] < 0).any():
        note += "; negative values are net solar export on this net-metered connection"
    st.caption(note + ".")


def render_compare(sha: str) -> None:
    ss = session()
    others = {k: v for k, v in ss.bills.items() if k != sha}
    if not others:
        st.caption("Upload (or pick) another bill to compare it with this one. Bills you open in this session "
                   "stay available here.")
        return
    labels = {k: f"{v['name']} ({show(v['facts'].level1.bill_month, 'month')})" for k, v in others.items()}
    other = st.selectbox("Compare with", list(others), format_func=labels.get, key=f"cmp-{sha[:8]}")
    a, b = others[other]["facts"], ss.bills[sha]["facts"]
    rows, notes = compare_bills(a, b)
    name_a, name_b = others[other]["name"], ss.bills[sha]["name"]

    def cell(value, kind):
        if value is None:
            return NOT_SHOWN
        return show(value, kind) if kind in ("pkr", "units") else str(value)

    def diff(r):
        if r.difference is None:
            return "" if r.kind == "text" else "n/a"
        sign = "+" if r.difference > 0 else ""
        base = f"{sign}{r.difference:,.2f}".replace(".00", "")
        return base + (f" ({sign}{r.difference_pct:.1f}%)" if r.difference_pct is not None else "")

    table = pd.DataFrame({"": [r.label for r in rows], name_a: [cell(r.a, r.kind) for r in rows],
                          name_b: [cell(r.b, r.kind) for r in rows], "Difference (B - A)": [diff(r) for r in rows]})
    st.dataframe(table, hide_index=True, use_container_width=True)
    st.caption(f"A = {name_a}, B = {name_b} (the bill you are viewing). Differences are calculated from the "
               "extracted figures.")
    for n in notes:
        st.info(n, icon="ℹ️")


def ask(facts: BillFacts, sha: str, question: str, settings) -> None:
    """Answer and store in the chat; a problem is stored as a notice so it survives the rerun that follows."""
    ss = session()
    ss.qa_notice = None
    if ss.questions_asked >= settings.session_question_limit:
        ss.qa_notice = ("warning", f"You've reached this session's limit of {settings.session_question_limit} "
                                   "questions. Reload the page to start a new session.")
        return
    try:
        llm = get_llm(settings) if not _is_template(question) else None
        with st.spinner("Working out the answer..."):
            answer = answer_question(facts, question, llm)
    except Exception as exc:
        ss.qa_notice = ("error", exc)
        return
    ss.questions_asked += 1
    ss.chats.setdefault(sha, []).append((question, answer.text, answer.source))


def _is_template(question: str) -> bool:
    from billdecoder.answer import template_id_for
    return template_id_for(question) is not None


def render_qa(facts: BillFacts, sha: str, settings) -> None:
    ss = session()
    st.subheader("Ask about this bill")
    for q, a, source in ss.chats.get(sha, []):
        with st.chat_message("user"):
            st.write(q)
        with st.chat_message("assistant"):
            st.write(a)
            if source == "model":
                st.caption("Answered by Gemini using calculations on this bill's figures.")
    notice = ss.get("qa_notice")
    if notice:
        kind, value = notice
        show_error(value) if kind == "error" else st.warning(value)

    # The key changes after each ask, so the chips reset and a rerun never asks twice.
    round_key = f"pill-{sha[:8]}-{ss.pill_round}"
    choice = st.pills("Quick questions", list(SHORT_LABELS), format_func=SHORT_LABELS.get, key=round_key)
    question = st.chat_input("Type a question, e.g. How much of my bill is taxes?")
    asked = TEMPLATE_QUESTIONS[choice] if choice else question
    if asked:
        ask(facts, sha, asked, settings)
        ss.pill_round += 1
        st.rerun()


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

    inject_css()
    st.title("Utility Bill Decoder")
    st.write("Read your K-Electric, LESCO or IESCO electricity bill in plain words, and ask questions about it.")
    try:
        settings.require_api_key()
    except MissingApiKey as exc:
        st.caption(f"Setup needed: {exc.message} Only bills already read (like the samples) will work. {exc.hint}")

    upload = st.file_uploader("Upload a photo, scan or screenshot of your bill (PNG or JPG)",
                              type=["png", "jpg", "jpeg"])
    samples = [p for d in SAMPLE_DIRS if d.is_dir() for p in sorted(d.glob("*"))]
    sample = (st.selectbox("Or try a sample bill", [p.stem for p in samples], index=None,
                           placeholder="Choose a sample bill") if samples else None)
    st.caption(PRIVACY_LINE)
    with st.expander("What happens to my bill"):
        st.write(PRIVACY_DETAIL)

    if upload is not None:
        data = upload.getvalue()
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            st.error(f"**That file is larger than {settings.max_upload_mb} MB.**  \n"
                     "Please upload a smaller photo or screenshot of the bill.", icon="⚠️")
        else:
            process_bill(upload.name, data, settings)
    elif sample:
        path = next(p for p in samples if p.stem == sample)
        process_bill(path.name, path.read_bytes(), settings)

    if settings.enable_batch_ui:
        render_batch(settings)

    if len(ss.bills) > 1:
        names = {k: f"{v['name']} ({show(v['facts'].level1.bill_month, 'month')})" for k, v in ss.bills.items()}
        ss.current = st.radio("Your bills this session", list(names), format_func=names.get,
                              index=list(names).index(ss.current) if ss.current in names else 0, horizontal=True)
    current = ss.bills.get(ss.current) if ss.current else None
    if current is None:
        return
    facts: BillFacts = current["facts"]
    sha = ss.current
    render_headline(facts)
    render_image(current)
    # A key keeps the chosen tab across reruns (e.g. when switching the explanation language).
    details, explained, history, compare = st.tabs(["Details", "Line items explained", "Usage history", "Compare"],
                                                   key="bill-view")
    with details:
        render_details(facts)
    with explained:
        render_explanations(facts, sha)
    with history:
        render_history(facts)
    with compare:
        render_compare(sha)
    st.divider()
    render_qa(facts, sha, settings)

main()
