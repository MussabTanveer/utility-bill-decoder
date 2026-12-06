import json

import pytest

from billdecoder.answer import FALLBACK_TEXT, answer_question, bill_tools, safe_compute
from billdecoder.llm import ToolChatResult
from tests.samples import kesc_0008, lesco_0001


class FakeToolLLM:
    """Runs the requested tools for real, then returns scripted texts."""

    def __init__(self, texts, calls=()):
        self.texts, self.calls, self.prompts = list(texts), list(calls), []

    def chat_with_tools(self, system, user_text, tools, max_rounds=4):
        assert "Never do arithmetic yourself" in system and '"bill_month":"2026-09"' in system
        self.prompts.append(user_text)
        by_name = {t.name: t for t in tools}
        done = [{"name": n, "args": a, "result": by_name[n].func(**a)} for n, a in self.calls]
        return ToolChatResult(text=self.texts.pop(0), tool_calls=done)


def test_grounded_answer_from_tool_is_accepted():
    llm = FakeToolLLM(["You paid PKR 2,383 less in July 2026 than in March 2026 (PKR 8,027 vs PKR 10,410)."],
                      calls=[("compute", {"expression": "10410 - 8027"})])
    ans = answer_question(lesco_0001(), "How much more did I pay in July than in March?", llm)
    assert ans.source == "model" and "2,383" in ans.text and ans.tool_calls[0]["result"]["result"] == 2383


def test_made_up_number_triggers_one_regeneration_then_accepts():
    llm = FakeToolLLM(["Taxes are about PKR 1,400.", "Taxes are PKR 1,314, or 16.23% of the bill."],
                      calls=[("tax_share", {})])
    ans = answer_question(lesco_0001(), "How much tax am I paying?", llm)
    assert ans.text.startswith("Taxes are PKR 1,314") and len(llm.prompts) == 2
    assert "1400" in llm.prompts[1] or "1400.0" in llm.prompts[1]


def test_twice_ungrounded_falls_back():
    llm = FakeToolLLM(["Karachi rates will be PKR 70 per unit.", "Expect PKR 75 per unit."])
    ans = answer_question(lesco_0001(), "What's the tariff rate in Karachi next year?", llm)
    assert ans.source == "fallback" and ans.text == FALLBACK_TEXT


def test_decline_without_numbers_is_accepted():
    llm = FakeToolLLM(["The bill does not show future tariff rates, so I can't tell you next year's rate."])
    ans = answer_question(lesco_0001(), "What's the tariff rate in Karachi next year?", llm)
    assert ans.source == "model" and "does not show" in ans.text


def test_template_question_never_calls_model():
    ans = answer_question(lesco_0001(), "Am I consuming more units than in the same month last year?", llm=None)
    assert ans.source == "template" and "179 units in September 2025" in ans.text


def test_identifiers_scrubbed_from_model_answer():
    llm = FakeToolLLM(["Your meter S-1812742 shows 188 units."])
    ans = answer_question(lesco_0001(), "How many units did I use?", llm)
    assert "S-1812742" not in ans.text and "188 units" in ans.text


def test_tools_run_and_serialise():
    tools = {t.name: t for t in bill_tools(kesc_0008())}
    assert tools["months_above"].func(threshold=200)["value"] == 2
    assert tools["tax_share"].func()["value"] == 16.61
    for t in tools.values():
        if t.name not in ("months_above", "compute"):
            json.dumps(t.func())


@pytest.mark.parametrize("expr,expected", [("10410 - 8027", 2383), ("(569.62 / 3430.24) * 100", 16.6058),
                                           ("1,877 / 12", 156.4167), ("-0.53 + 1", 0.47)])
def test_safe_compute(expr, expected):
    assert safe_compute(expr) == expected


@pytest.mark.parametrize("expr", ["__import__('os')", "a + 1", "2 ** 10", "[1][0]"])
def test_safe_compute_rejects_non_arithmetic(expr):
    with pytest.raises((ValueError, SyntaxError)):
        safe_compute(expr)
