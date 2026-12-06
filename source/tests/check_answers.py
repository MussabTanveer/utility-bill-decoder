"""Check Level 2 answers against the Guide 6.1 rules, using cached bill facts (no API calls).

    python tests/check_answers.py            # check Q1-Q12 for every cached bill and print the answers
    python tests/check_answers.py KESC_0008  # one bill

Rules checked per answer: every number traces to the bill facts or a calculator result (within
rounding); estimate questions say "estimate"; missing data is named; Q12 states how it read "last
month"; no personal identifiers.
"""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

from billdecoder.answer import TEMPLATE_QUESTIONS, Answer, answer_template, ungrounded  # noqa: E402
from billdecoder.privacy import find_identifiers  # noqa: E402
from billdecoder.schema import BillFacts  # noqa: E402

BILL_DIRS = [SOURCE.parent / "train" / "bills", SOURCE.parent / "test" / "bills"]
ESTIMATE_QUESTIONS = {"Q10", "Q11", "Q12"}
MISSING_WORDS = ("only", "not shown", "not in", "cannot", "does not", "not every", "note:", "not printed", "blank")
def check_answer(facts: BillFacts, qid: str, answer: Answer) -> list[str]:
    problems = []
    text = answer.text
    stray = ungrounded(facts, text, answer.calcs)
    if stray:
        problems.append(f"numbers not traceable to the bill or a calculation: {stray}")
    declined = text.lower().startswith(("i cannot", "the bill does not", "no "))
    if qid in ESTIMATE_QUESTIONS and not declined and "estimate" not in text.lower():
        problems.append("estimate is not labelled as an estimate")
    if any(c.missing for c in answer.calcs) and not declined and not any(w in text.lower() for w in MISSING_WORDS):
        problems.append(f"missing data not mentioned: {[m for c in answer.calcs for m in c.missing]}")
    if qid == "Q12" and not declined and "last month" not in text.lower():
        problems.append("Q12 does not state its interpretation of 'last month'")
    if find_identifiers(text):
        problems.append(f"personal identifiers in answer: {find_identifiers(text)}")
    return problems


def cached_facts() -> dict[str, BillFacts]:
    from billdecoder.config import load_settings
    from billdecoder.extract import Extractor

    settings = load_settings()
    extractor = Extractor(settings)
    facts = {}
    for d in BILL_DIRS:
        for path in sorted(d.glob("*")):
            import hashlib
            if extractor.cache_path(hashlib.sha256(path.read_bytes()).hexdigest()).exists():
                facts[path.stem] = extractor.extract(path.read_bytes())
    return facts


def main(argv: list[str]) -> int:
    facts = cached_facts()
    selected = {k: v for k, v in facts.items() if not argv or k in argv}
    failures = 0
    for bill_id, f in selected.items():
        print(f"\n=== {bill_id}")
        for qid in TEMPLATE_QUESTIONS:
            ans = answer_template(f, qid)
            problems = check_answer(f, qid, ans)
            failures += bool(problems)
            print(f"{'ERR' if problems else 'ok '} {qid}: {ans.text}")
            for p in problems:
                print(f"      -> {p}")
    total = len(selected) * len(TEMPLATE_QUESTIONS)
    print(f"\n{total - failures}/{total} answers pass the checks")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
