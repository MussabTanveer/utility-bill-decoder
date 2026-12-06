import pytest

from billdecoder.answer import TEMPLATE_QUESTIONS, answer_template, pkr, template_id_for
from tests.check_answers import cached_facts, check_answer
from tests.samples import kesc_0008, lesco_0001

SAMPLES = {"KESC_0008": kesc_0008(), "LESCO_0001": lesco_0001()}


@pytest.mark.parametrize("bill_id", SAMPLES)
@pytest.mark.parametrize("qid", TEMPLATE_QUESTIONS)
def test_sample_answers_pass_rules(bill_id, qid):
    facts = SAMPLES[bill_id]
    answer = answer_template(facts, qid)
    assert check_answer(facts, qid, answer) == []


def test_all_cached_bills_pass_rules():
    facts = cached_facts()
    if not facts:
        pytest.skip("no cached extractions")
    problems = {(b, q): p for b, f in facts.items() for q in TEMPLATE_QUESTIONS
                if (p := check_answer(f, q, answer_template(f, q)))}
    assert problems == {}


def test_ke_payment_history_limit_stated():
    text = answer_template(kesc_0008(), "Q8").text
    assert "only 3 months" in text and "cannot confirm all 12 months" in text


def test_q12_states_interpretation_and_both_readings():
    text = answer_template(lesco_0001(), "Q12").text
    assert text.startswith("Estimate:") and '"last month" means the billed month (September 2026' in text
    assert "month before (August 2026, 185 units)" in text and "PKR 7,966.10" in text


def test_guide_sample_figures_in_answers():
    q2 = answer_template(kesc_0008(), "Q2").text
    assert "July 2025" in q2 and "239 units" in q2
    q3 = answer_template(lesco_0001(), "Q3").text
    assert "PKR 471 for July 2026" in q3 and "PKR 8,096 + PKR 471 = PKR 8,567" in q3


def test_template_lookup_and_money_format():
    assert template_id_for("  is this a NET-METERED (solar) connection or a standard connection? How did you tell? ") == "Q1"
    assert template_id_for("How much of my bill is taxes?") is None
    assert (pkr(2612.8), pkr(3430), pkr(-0.53)) == ("PKR 2,612.80", "PKR 3,430", "PKR -0.53")


def test_q3_names_line_and_total_when_they_differ():
    from billdecoder.schema import Charge, LineItem
    f = lesco_0001()
    f.level1.charges = [Charge(type="energy", amount=938.5), Charge(type="fpa", amount=193.6)]
    f.line_items = [LineItem(section="charges", label="FUEL PRICE ADJUSTMENT", type="fpa", amount=193.6)]
    f.fpa_amount, f.fpa_month = 231.5, "2026-02"
    text = answer_template(f, "Q3").text
    assert '"FUEL PRICE ADJUSTMENT" is PKR 193.60' in text and "total FPA of PKR 231.50" in text
    assert "listed in the charges as" in answer_template(kesc_0008(), "Q3").text  # KE: line equals the FPA amount
