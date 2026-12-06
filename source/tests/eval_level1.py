"""Score Level 1 extraction against the hand-labelled training fixtures.

    python tests/eval_level1.py              # extract the training bills (cached) and score them
    python tests/eval_level1.py --self-test  # score the fixtures against themselves (must be 100%)

Scoring: one point per Level 1 key per bill. Numbers must match exactly (to the cent), a correct
null counts as correct, and charges/taxes must match as multisets of (type, amount).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

from billdecoder.schema import LEVEL1_KEYS  # noqa: E402

FIXTURES = SOURCE / "tests" / "fixtures"
TRAIN_BILLS = SOURCE.parent / "train" / "bills"


def _norm(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value), 2)
    return value


def _lines(items):
    return Counter((i["type"], _norm(i["amount"])) for i in items or [])


def compare(expected: dict, predicted: dict) -> dict[str, tuple]:
    """Return {key: (expected, predicted)} for every mismatching key."""
    misses = {}
    for key in LEVEL1_KEYS:
        exp, got = expected.get(key), predicted.get(key, "<missing>")
        if key in ("charges", "taxes"):
            ok = got != "<missing>" and _lines(exp) == _lines(got)
        else:
            ok = _norm(exp) == _norm(got)
        if not ok:
            misses[key] = (exp, got)
    return misses


def score(pairs: dict[str, tuple[dict, dict]]) -> float:
    total = correct = 0
    for bill_id, (expected, predicted) in sorted(pairs.items()):
        misses = compare(expected, predicted)
        total += len(LEVEL1_KEYS)
        correct += len(LEVEL1_KEYS) - len(misses)
        status = "OK " if not misses else "ERR"
        print(f"{status} {bill_id}: {len(LEVEL1_KEYS) - len(misses)}/{len(LEVEL1_KEYS)}")
        for key, (exp, got) in misses.items():
            print(f"      {key}: expected {json.dumps(exp)}  got {json.dumps(got)}")
    accuracy = correct / total if total else 0.0
    print(f"\nField accuracy: {correct}/{total} = {accuracy:.1%}")
    return accuracy


def load_fixtures() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(FIXTURES.glob("*.json"))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--self-test", action="store_true", help="compare fixtures with themselves")
    parser.add_argument("--min", type=float, default=0.95, help="exit non-zero below this accuracy")
    args = parser.parse_args()

    fixtures = load_fixtures()
    if args.self_test:
        pairs = {k: (v, v) for k, v in fixtures.items()}
    else:
        from billdecoder.config import BillDecoderError, load_settings
        from billdecoder.extract import Extractor

        extractor = Extractor(load_settings())
        pairs = {}
        for bill_id, expected in fixtures.items():
            path = next(TRAIN_BILLS.glob(f"{bill_id}.*"))
            try:
                predicted = extractor.extract(path.read_bytes()).level1.to_json_dict()
            except BillDecoderError as exc:
                print(f"ERR {bill_id}: {exc}")
                predicted = {}
            pairs[bill_id] = (expected, predicted)
    return 0 if score(pairs) >= args.min else 1


if __name__ == "__main__":
    sys.exit(main())
