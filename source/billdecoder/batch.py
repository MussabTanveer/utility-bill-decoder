"""Batch CLI: fill the CSV templates for a folder of bills (design D11).

    python -m billdecoder.batch --bills ../test/bills --templates ../test/csv --out ../output

Rows, column names and the bill_id/question_id/question values are copied from the templates
unchanged; only the json and answer cells are filled. A bill that fails gets an explanatory
message in its cells instead of an empty cell.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .answer import TEMPLATE_QUESTIONS, answer_question
from .config import BillDecoderError, Settings, load_settings
from .extract import Extractor
from .schema import BillFacts, Level1

log = logging.getLogger(__name__)

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG")


@dataclass
class BatchResult:
    level1_path: Path
    level2_path: Path
    bills: int = 0
    answers: int = 0
    errors: dict[str, str] = field(default_factory=dict)
    model_calls: int = 0


def find_bill(bills_dir: Path, bill_id: str) -> Optional[Path]:
    for suffix in IMAGE_SUFFIXES:
        path = bills_dir / f"{bill_id}{suffix}"
        if path.exists():
            return path
    return None


def _read_template(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _write(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def level1_cell(facts: Optional[BillFacts], error: Optional[str]) -> str:
    if facts is not None:
        data = facts.level1.to_json_dict()
    else:  # keep every key so the cell still parses as a complete record
        data = {**Level1().to_json_dict(), "error": error}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def run_batch(
    bills_dir: Path,
    templates_dir: Path,
    out_dir: Path,
    settings: Optional[Settings] = None,
    progress: Optional[Callable[[str, int, int], None]] = None,
) -> BatchResult:
    """Extract every bill named in the templates and write level1.csv and level2.csv to out_dir."""
    settings = settings or load_settings()
    extractor = Extractor(settings)
    h1, rows1 = _read_template(templates_dir / "level1.csv")
    h2, rows2 = _read_template(templates_dir / "level2.csv")
    result = BatchResult(out_dir / "level1.csv", out_dir / "level2.csv")

    bill_ids = list(dict.fromkeys([r["bill_id"] for r in rows1] + [r["bill_id"] for r in rows2]))
    facts: dict[str, BillFacts] = {}
    for i, bill_id in enumerate(bill_ids, 1):
        if progress:
            progress(bill_id, i, len(bill_ids))
        path = find_bill(bills_dir, bill_id)
        try:
            if path is None:
                raise FileNotFoundError(f"no image named {bill_id}.png or .jpg in {bills_dir}")
            facts[bill_id] = extractor.extract(path.read_bytes())
        except (BillDecoderError, FileNotFoundError) as exc:
            result.errors[bill_id] = str(exc)
            log.error("%s: %s", bill_id, exc)

    for row in rows1:
        bill_id = row["bill_id"]
        row["json"] = level1_cell(facts.get(bill_id), result.errors.get(bill_id))
    for row in rows2:
        bill_id, qid = row["bill_id"], row["question_id"]
        if bill_id in facts:
            question = row["question"] if qid not in TEMPLATE_QUESTIONS else TEMPLATE_QUESTIONS[qid]
            if question != row["question"]:
                log.warning("%s %s: question text differs from the known template", bill_id, qid)
            try:
                llm = extractor.llm if qid not in TEMPLATE_QUESTIONS else None
                row["answer"] = answer_question(facts[bill_id], row["question"], llm).text
            except BillDecoderError as exc:
                row["answer"] = f"Could not answer: {exc}"
        else:
            row["answer"] = f"Could not read this bill, so this question was not answered ({result.errors.get(bill_id)})."

    _write(result.level1_path, h1, rows1)
    _write(result.level2_path, h2, rows2)
    result.bills = len(rows1)
    result.answers = len(rows2)
    result.model_calls = extractor._llm.calls if extractor._llm is not None else 0
    return result


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate level1.csv and level2.csv for a folder of bills.")
    parser.add_argument("--bills", type=Path, required=True, help="folder of bill images (bill_id.png/.jpg)")
    parser.add_argument("--templates", type=Path, required=True, help="folder with level1.csv and level2.csv templates")
    parser.add_argument("--out", type=Path, required=True, help="output folder")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    for name in ("level1.csv", "level2.csv"):
        if not (args.templates / name).exists():
            print(f"FAIL: template {args.templates / name} not found.")
            return 1
    if not args.bills.is_dir():
        print(f"FAIL: bills folder {args.bills} not found.")
        return 1
    try:
        result = run_batch(args.bills, args.templates, args.out,
                           progress=lambda b, i, n: print(f"[{i}/{n}] {b}", flush=True))
    except BillDecoderError as exc:
        print(f"FAIL: {exc}")
        return 1
    print(f"Wrote {result.level1_path} ({result.bills} rows) and {result.level2_path} ({result.answers} rows); "
          f"{result.model_calls} model request(s).")
    for bill_id, err in result.errors.items():
        print(f"  {bill_id}: {err}")
    return 0 if not result.errors else 2


if __name__ == "__main__":
    sys.exit(main())
