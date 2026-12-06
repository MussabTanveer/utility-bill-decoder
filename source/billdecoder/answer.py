"""Level 2 answers: templated Q1-Q12 (design D6) and tool-calling free-form questions (design D7).

Templates turn calculator results into plain English. Every number in an answer comes from the bill
facts or a calculator result; estimates say so, interpretations are stated, and missing data is named.
"""

from __future__ import annotations

import ast
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from . import analytics as a
from .analytics import CalcResult, month_label
from .llm import Tool
from .privacy import scrub_text
from .schema import BillFacts

if TYPE_CHECKING:
    from .llm import LLMClient

log = logging.getLogger(__name__)

TEMPLATE_QUESTIONS = {
    "Q1": "Is this a net-metered (solar) connection or a standard connection? How did you tell?",
    "Q2": "Which month in the last 12 months had the highest units consumed?",
    "Q3": "How much fuel adjustment am I being charged (shown as FPA or FCA on the bill), and for which month?",
    "Q4": "If I don't pay on time, what late payment surcharges will be added?",
    "Q5": "Am I consuming more units than in the same month last year?",
    "Q6": "What are my average monthly units consumed, and how does this month compare?",
    "Q7": "How many more units do I consume in summer (June-August) than in winter (December-February)?",
    "Q8": "Looking at the payments for the 12 months shown on the bill, have I been paying every bill?",
    "Q9": "Have my units consumed gone up or down over the last 3 months?",
    "Q10": "Based on the 12 months trend, how many units should I expect to consume next month?",
    "Q11": "If I wanted to spread my electricity cost evenly across the year, how much should I set aside each month?",
    "Q12": "If I consume the same units as last month, what would my bill be roughly?",
}


@dataclass
class Answer:
    text: str
    calcs: list[CalcResult] = field(default_factory=list)
    source: str = "template"  # "template", "model" or "fallback"
    tool_calls: list[dict] = field(default_factory=list)


# --- formatting -----------------------------------------------------------------------------------

def num(x: Optional[float], dp: int = 2) -> str:
    """3430.24 -> '3,430.24'; 1877.0 -> '1,877'."""
    if x is None:
        return "not shown"
    text = f"{x:,.{dp}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def pkr(x: Optional[float]) -> str:
    """Money keeps two decimals unless it is a whole amount: 2612.8 -> 'PKR 2,612.80', 3430 -> 'PKR 3,430'."""
    if x is None:
        return "not shown"
    text = f"{abs(x):,.2f}".removesuffix(".00")
    return f"PKR -{text}" if x < 0 else f"PKR {text}"


def day(iso: Optional[str]) -> str:
    """'2026-04-21' -> '21 April 2026'."""
    if not iso:
        return "the due date"
    y, m, d = iso.split("-")
    return f"{int(d)} {a.MONTH_NAMES[int(m) - 1]} {y}"


def method(r: CalcResult) -> str:
    return r.method.removeprefix("Estimate: ")


def units(x: Optional[float]) -> str:
    return "not shown" if x is None else f"{num(x)} units"


def pct(x: Optional[float]) -> str:
    return "n/a" if x is None else f"{num(x, 1)}%"


def ml(month: Optional[str]) -> str:
    return month_label(month) if month else "the billed month"


def series(table: dict[str, float]) -> str:
    return ", ".join(f"{month_label(m)}: {num(v)}" for m, v in table.items())


def missing_sentence(r: CalcResult) -> str:
    if not r.missing:
        return ""
    text = "; ".join(r.missing)
    return f" Note: {text[0].upper() + text[1:]}."


def declined(prefix: str, r: CalcResult) -> str:
    """'I cannot ...: <reason>.' using the most specific reason available."""
    reason = "; ".join(r.missing) if r.missing else r.method.rstrip(".")
    return f"{prefix}: {reason}."


def net_note(f: BillFacts) -> str:
    """History units on a net-metered bill are net of solar export; say so when negatives appear."""
    nm = a.net_metering_status(f)
    if nm.value and nm.details["negative_months"]:
        return (" This is a net-metered connection, so these unit figures are net of solar export: "
                "negative values mean more was exported than imported.")
    return ""


# --- templates ------------------------------------------------------------------------------------

def q1(f: BillFacts) -> Answer:
    r = a.net_metering_status(f)
    l1 = f.level1
    if r.value:
        evidence, seen = [], set()
        for e in r.details["evidence"]:
            if e.lower() not in seen:
                seen.add(e.lower())
                evidence.append(e)
        if r.details["benefit"] is not None:
            evidence = [e for e in evidence if e.lower() != "net metering benefit"]
            evidence.append(f"a net metering benefit of {pkr(r.details['benefit'])}")
        text = "This appears to be a net-metered (solar) connection. The bill shows: " + "; ".join(evidence) + "."
    else:
        reading = (f"a single meter reading ({num(l1.previous_reading)} to {num(l1.current_reading)}, "
                   f"{units(l1.units_consumed)})" if l1.previous_reading is not None else "one set of consumption figures")
        text = (f"This looks like a standard connection, not net-metered. The bill shows {reading}, "
                "with no export (solar) readings, no net-metering label and no net-metering credit"
                + (f"; the tariff is {l1.tariff}." if l1.tariff else "."))
    return Answer(text, [r])


def q2(f: BillFacts) -> Answer:
    r = a.max_month(f)
    if not r.ok:
        return Answer("The bill does not show monthly consumption history, so this cannot be answered.", [r])
    d = r.details
    months = " and ".join(month_label(m) for m in d["months"])
    text = f"{months} had the highest consumption in the {len(r.inputs)} history months shown, at {units(d['units'])}."
    if "current_units" in d:
        if d["current_is_higher"]:
            text += f" The billed month, {ml(d['current_month'])}, is higher still at {units(d['current_units'])}."
        else:
            text += f" The billed month, {ml(d['current_month'])}, used {units(d['current_units'])}."
    return Answer(text + missing_sentence(r) + net_note(f), [r])


def q3(f: BillFacts) -> Answer:
    r = a.fpa_info(f)
    if not r.ok:
        return Answer("No fuel price adjustment (FPA or FCA) is printed on this bill.", [r])
    l1 = f.level1
    month = f" for {month_label(r.details['month'])}" if r.details["month"] else ""
    text = f"The bill includes a fuel price adjustment (FPA/FCA) of {pkr(r.value)}{month}."
    if not r.details["month"]:
        text += " The bill does not state which month it relates to."
    if r.details["in_charges_list"]:
        label = next((i.label for i in f.line_items if i.type == "fpa"), "FPA")
        line_total = sum(c.amount for c in l1.charges if c.type == "fpa")
        if abs(line_total - r.value) <= 0.5:
            text += f" It is listed in the charges as \"{label}\"."
        else:  # e.g. a "Total FPA" that also includes the taxes charged on the FPA
            text += (f" The charge line \"{label}\" is {pkr(line_total)}; the bill's total FPA of {pkr(r.value)} "
                     "also includes the taxes charged on it.")
    elif None not in (l1.current_bill, l1.payable_within_due_date):
        total = l1.current_bill + (l1.arrears or 0) + r.value
        if abs(total - l1.payable_within_due_date) <= 1:
            text += (f" It is shown separately from the charge lines and added on top of the current bill: "
                     f"{pkr(l1.current_bill)} + {pkr(r.value)} = {pkr(l1.payable_within_due_date)} payable.")
        else:
            text += " It is shown separately from the charge lines."
    return Answer(text, [r])


def q4(f: BillFacts) -> Answer:
    r = a.late_payment(f)
    l1 = f.level1
    due = f" ({day(l1.due_date)})" if l1.due_date else ""
    if l1.payable_within_due_date is not None and l1.payable_within_due_date <= 0:
        return Answer(f"No late payment surcharge should apply: the amount payable is {pkr(l1.payable_within_due_date)}"
                      + (" (a credit)." if l1.payable_within_due_date < 0 else "."), [r])
    if not r.inputs.get("surcharges") and not r.inputs.get("late_amounts"):
        return Answer(f"The bill does not print any late payment surcharge or late amount, so I cannot say what would be added.", [r])
    lps, late = r.inputs["surcharges"], r.inputs["late_amounts"]
    text = f"If you pay after the due date{due}, a late payment surcharge is added to the {pkr(l1.payable_within_due_date)} due."
    if len(lps) >= 2 and len(late) >= 2:
        text += (f" The bill shows two stages: first {pkr(lps[0])} (you would pay {pkr(late[0])}), "
                 f"then {pkr(lps[-1])} if you pay later still (you would pay {pkr(late[-1])}).")
    elif lps:
        text += f" The surcharge is {pkr(lps[0])}" + (f", making it {pkr(late[-1])}." if late else ".")
    else:
        text += f" The amount after the due date is {pkr(max(late))}."
    return Answer(text, [r])


def q5(f: BillFacts) -> Answer:
    r = a.yoy_same_month(f)
    if not r.ok:
        return Answer(declined("I cannot compare with last year", r), [r])
    d = r.details
    diff = r.value
    head = "Yes." if diff > 0 else ("No." if diff < 0 else "About the same.")
    change = (f"{units(abs(diff))} {'more' if diff > 0 else 'fewer'} ({pct(abs(d['difference_pct']))})"
              if diff else "the same number of units")
    return Answer(f"{head} You used {units(d['current_units'])} in {ml(d['current_month'])}, compared with "
                  f"{units(d['last_year_units'])} in {ml(d['last_year_month'])}: {change}." + net_note(f), [r])


def q6(f: BillFacts) -> Answer:
    r = a.average_units(f)
    if not r.ok:
        return Answer("The bill does not show monthly consumption history, so the average cannot be worked out.", [r])
    d = r.details
    text = (f"Your average over the {d['months_used']} history months shown is {units(r.value)} "
            f"({num(d['history_total'])} / {d['months_used']}).")
    if "current_units" in d:
        diff = d["difference"]
        rel = "above" if diff > 0 else ("below" if diff < 0 else "equal to")
        text += (f" This month ({ml(d['current_month'])}) you used {units(d['current_units'])}, "
                 + (f"{units(abs(diff))} ({pct(abs(d['difference_pct']))}) {rel} the average." if diff else "equal to the average."))
    return Answer(text + missing_sentence(r) + net_note(f), [r])


def q7(f: BillFacts) -> Answer:
    r = a.season_compare(f)
    if not r.ok:
        return Answer(declined("I cannot compare the seasons", r), [r])
    d, s, w = r.details, r.inputs["summer"], r.inputs["winter"]
    if d["complete"]:
        diff = r.value
        more = "more" if diff >= 0 else "fewer"
        text = (f"You used {units(d['summer_total'])} in summer ({series(s)}) and {units(d['winter_total'])} in winter "
                f"({series(w)}), so {units(abs(diff))} {more} in summer, about {units(abs(d['per_month_difference']))} "
                f"{more} per month. This uses the most recent June-August and December-February shown on the bill.")
    else:
        diff = r.value
        more = "more" if diff >= 0 else "fewer"
        text = (f"Not every summer and winter month is shown, so I compared monthly averages: summer averaged "
                f"{units(d['summer_avg'])} ({series(s)}) and winter {units(d['winter_avg'])} ({series(w)}), "
                f"about {units(abs(diff))} {more} per month in summer.")
    return Answer(text + missing_sentence(r) + net_note(f), [r])


def q8(f: BillFacts) -> Answer:
    r = a.payments_vs_bills(f)
    if not r.ok:
        return Answer(declined("The bill does not let me check this", r), [r])
    d = r.details
    n = d["months_checked"]
    if n < 12:
        text = (f"The bill shows billed amounts and payments for only {n} months "
                f"({', '.join(month_label(m) for m in r.inputs)}), so I cannot confirm all 12 months.")
    else:
        text = f"For the {n} months shown,"
    if d["partial"] or d["no_payment"]:
        parts = []
        if d["no_payment"]:
            parts.append("no payment is recorded for " + ", ".join(month_label(m) for m in d["no_payment"]))
        if d["partial"]:
            parts.append("less than the bill was paid in " + ", ".join(month_label(m) for m in d["partial"]))
        body = "; ".join(parts)
        text += (f" {body[0].upper() + body[1:]}." if n < 12 else f" not every bill was paid on its own: {body}.")
        text += (f" Across these months the bills total {pkr(d['total_billed'])} and payments total "
                 f"{pkr(d['total_paid'])}, a difference of {pkr(d['difference'])}"
                 + (" (some later payments cover earlier bills)." if d["difference"] >= 0 else "."))
    else:
        text += (" In those months every bill was paid in full." if n < 12 else
                 f" a payment covering the bill is recorded every month (bills {pkr(d['total_billed'])}, payments {pkr(d['total_paid'])}).")
        if n >= 12:
            text = "Yes. " + text
    return Answer(text, [r])


def q9(f: BillFacts) -> Answer:
    r = a.trend_last_n(f)
    if not r.ok:
        return Answer(declined("I cannot tell", r), [r])
    d = r.details
    path = " -> ".join(f"{month_label(m)} {num(v)}" for m, v in r.inputs.items())
    first = next(iter(r.inputs.values()))
    change = f"{'+' if d['change'] > 0 else ''}{num(d['change'])} units"
    if first > 0 and d["change_pct"] is not None:  # a % change from zero or exported (negative) units is meaningless
        change += f" or {pct(d['change_pct'])}"
    if r.value in ("up", "down"):
        text = f"Your units have gone {r.value} over the last 3 months: {path} ({change} overall)."
    elif r.value == "flat":
        text = f"Your units have stayed the same over the last 3 months: {path}."
    else:
        direction = "up" if d["change"] > 0 else ("down" if d["change"] < 0 else "level")
        text = f"Mixed, not a steady trend: {path}. From the first to the last month that is {change} ({direction} overall)."
    return Answer(text + " The 3 months end with the billed month." + missing_sentence(r) + net_note(f), [r])


def q10(f: BillFacts) -> Answer:
    r = a.forecast_next_month(f)
    if not r.ok:
        return Answer(declined("I cannot make an estimate", r), [r])
    return Answer(f"Estimate: about {units(r.details['rounded'])} in {month_label(r.details['forecast_month'])}. "
                  f"Method: {method(r)} This is an estimate; actual use depends on weather and habits.{missing_sentence(r)}" + net_note(f), [r])


def q11(f: BillFacts) -> Answer:
    r = a.monthly_set_aside(f)
    if not r.ok:
        return Answer(declined("I cannot estimate this", r), [r])
    d = r.details
    if d["basis"] == "billed amounts":
        if d["in_credit"]:
            return Answer(f"Your bills over the {len(r.inputs)} months shown add up to {pkr(d['annual_total'])}, a net credit, "
                          "so on this estimate you would not need to set anything aside." + missing_sentence(r), [r])
        return Answer(f"Set aside about {pkr(r.value)} a month. The {len(r.inputs)} bills shown total "
                      f"{pkr(d['annual_total'])}, and {pkr(d['annual_total'])} / {len(r.inputs)} = {pkr(r.value)}. "
                      "This is an estimate based on last year's bills." + missing_sentence(r), [r])
    return Answer(f"Estimate: about {pkr(r.value)} a month ({pkr(d['annual_total'])} a year). Method: {method(r)}", [r])


def q12(f: BillFacts) -> Answer:
    r = a.same_units_estimate(f)
    if not r.ok:
        return Answer(declined("I cannot estimate this", r), [r])
    d = r.details
    text = (f"Estimate: about {pkr(r.value)}. If \"last month\" means the billed month ({ml(d['current_month'])}, "
            f"{units(d['current_units'])}), the same usage would cost about what this bill shows, {pkr(d['current_bill'])}, "
            f"which works out to {pkr(d['cost_per_unit'])} per unit ({pkr(d['current_bill'])} / {units(d['current_units'])}).")
    if "previous_month" in d:
        text += (f" If you mean the month before ({ml(d['previous_month'])}, {units(d['previous_units'])}), at "
                 f"{pkr(d['cost_per_unit'])} per unit the estimate is about {pkr(d['previous_month_estimate'])}.")
    text += " Fuel and quarterly adjustments change from month to month, so the actual bill can differ."
    return Answer(text, [r])


TEMPLATES: dict[str, Callable[[BillFacts], Answer]] = {
    "Q1": q1, "Q2": q2, "Q3": q3, "Q4": q4, "Q5": q5, "Q6": q6,
    "Q7": q7, "Q8": q8, "Q9": q9, "Q10": q10, "Q11": q11, "Q12": q12,
}


def _scrubbed(answer: Answer) -> Answer:
    answer.text = scrub_text(answer.text)[0]
    return answer


def template_id_for(question: str) -> Optional[str]:
    """Match a question to a template by its exact text (case and spacing ignored)."""
    key = " ".join(question.lower().split())
    for qid, text in TEMPLATE_QUESTIONS.items():
        if " ".join(text.lower().split()) == key:
            return qid
    return None


def answer_template(facts: BillFacts, question_id: str) -> Answer:
    return _scrubbed(TEMPLATES[question_id](facts))


# --- grounding --------------------------------------------------------------------------------------

_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    return {float(m.replace(",", "")) for m in _NUM.findall(text)}


def grounded_numbers(facts: BillFacts, sources: list) -> set[float]:
    """Numbers an answer may use: anything in the facts or the calculation results, plus small counts,
    each also allowed rounded to 0-2 decimals and without its sign."""
    text = facts.model_dump_json() + json.dumps(sources, default=lambda o: o.to_dict() if hasattr(o, "to_dict") else str(o))
    out = set()
    for v in numbers_in(text) | set(range(0, 14)):
        for x in (v, abs(v)):
            out |= {round(x, 2), round(x, 1), float(round(x))}
    return out


def ungrounded(facts: BillFacts, text: str, sources: list) -> list[float]:
    allowed = grounded_numbers(facts, sources)
    return sorted(n for n in numbers_in(text) if n not in allowed and abs(n) not in allowed)


# --- free-form questions with tool calling (design D7) ------------------------------------------

ANSWER_PROMPT_VERSION = "answer_v1"
ANSWER_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / f"{ANSWER_PROMPT_VERSION}.md"
FALLBACK_TEXT = ("I couldn't answer that reliably from this bill. Try one of the suggested questions, "
                 "or ask about a specific amount, date or month shown on the bill.")
_NO_ARGS = {"type": "object", "properties": {}}


def safe_compute(expression: str) -> float:
    """Evaluate + - * / ( ) and numbers only, so the model's arithmetic is done in code."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return ev(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = ev(node.left), ev(node.right)
            return {ast.Add: left + right, ast.Sub: left - right, ast.Mult: left * right,
                    ast.Div: left / right if right else float("nan")}[type(node.op)]
        raise ValueError("only numbers and + - * / ( ) are allowed")
    if len(expression) > 200:
        raise ValueError("expression too long")
    result = ev(ast.parse(expression.replace(",", ""), mode="eval"))
    return round(result, 4)


def bill_tools(facts: BillFacts) -> list[Tool]:
    def calc(fn, *args):
        return lambda **kw: fn(facts, *args, **kw).to_dict()

    simple = [
        ("average_units", "Average monthly units over the history months and comparison with the billed month.", a.average_units),
        ("max_month", "Month with the highest units in the history.", a.max_month),
        ("same_month_last_year", "Billed month's units versus the same month last year.", a.yoy_same_month),
        ("trend_last_3_months", "Direction of units over the three most recent months.", a.trend_last_n),
        ("summer_vs_winter", "Units in June-August versus December-February.", a.season_compare),
        ("payments_vs_bills", "Whether each history month's bill was paid, with totals.", a.payments_vs_bills),
        ("forecast_next_month", "Estimate of next month's units from the history.", a.forecast_next_month),
        ("monthly_set_aside", "Estimate of a monthly amount to set aside to spread a year's bills evenly.", a.monthly_set_aside),
        ("same_units_estimate", "Estimated bill for the same units as the billed or previous month.", a.same_units_estimate),
        ("cost_per_unit", "This bill's effective cost per unit (current bill / units consumed).", a.effective_rate),
        ("tax_share", "Taxes as a share of the current bill, with the tax lines.", a.tax_share),
        ("net_metering_status", "Whether the connection is net-metered, with the evidence.", a.net_metering_status),
        ("fuel_adjustment", "Fuel price adjustment (FPA/FCA) amount and month.", a.fpa_info),
        ("late_payment", "Late payment surcharges and amounts payable after the due date.", a.late_payment),
    ]
    tools = [Tool(name, desc, _NO_ARGS, calc(fn)) for name, desc, fn in simple]
    tools.append(Tool(
        "months_above", "Count history months with more than `threshold` units.",
        {"type": "object", "properties": {"threshold": {"type": "number"}}, "required": ["threshold"]},
        lambda threshold: a.months_above(facts, float(threshold)).to_dict(),
    ))
    tools.append(Tool(
        "compute", "Evaluate arithmetic on numbers taken from the bill facts, e.g. '8027 - 10410'. Only + - * / ( ).",
        {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        lambda expression: {"expression": expression, "result": safe_compute(expression)},
    ))
    return tools


def _facts_for_prompt(facts: BillFacts) -> str:
    data = facts.model_dump(exclude={"notes"})
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def answer_question(facts: BillFacts, question: str, llm: "LLMClient | None" = None) -> Answer:
    """Template questions use the deterministic path; anything else goes to the model with tools."""
    qid = template_id_for(question)
    if qid:
        return answer_template(facts, qid)
    if llm is None:
        raise ValueError("a model client is needed for free-form questions")
    system = ANSWER_PROMPT_PATH.read_text(encoding="utf-8").replace("{facts}", _facts_for_prompt(facts))
    tools = bill_tools(facts)
    prompt = question.strip()[:500]
    for attempt in range(2):
        result = llm.chat_with_tools(system, prompt, tools)
        text = scrub_text(result.text)[0]  # identifiers are removed, not treated as ungrounded numbers
        stray = ungrounded(facts, text, [c["result"] for c in result.tool_calls])
        if text and not stray:
            return Answer(text, source="model", tool_calls=result.tool_calls)
        log.info("Free-form answer attempt %d not grounded (numbers %s); %s", attempt + 1, stray,
                 "regenerating" if attempt == 0 else "using fallback")
        prompt = (f"{question.strip()[:500]}\n\n(Your previous answer used numbers that are not in the bill facts or "
                  f"tool results: {stray}. Use tools for every calculation and only quote their results.)")
    return Answer(FALLBACK_TEXT, source="fallback")
