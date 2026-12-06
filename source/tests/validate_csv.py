"""Validate generated CSVs against their templates and the Guide 8.2 rules.

    python tests/validate_csv.py --templates ../test/csv --out ../output

Checks: UTF-8; same header and row count/order as the template; bill_id, question_id and question
unchanged; every json cell is one-line JSON with all Level 1 keys and numeric types; no empty json
or answer cell; no personal-identifier patterns.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

from billdecoder.privacy import find_identifiers  # noqa: E402
from billdecoder.schema import LEVEL1_KEYS  # noqa: E402

NUMERIC = {"sanctioned_load_kw", "previous_reading", "current_reading", "units_consumed", "total_charges",
           "total_taxes", "current_bill", "arrears", "payable_within_due_date", "payable_after_due_date"}


def _read(path: Path) -> tuple[list[str], list[dict[str, str]], str]:
    raw = path.read_bytes()
    text = raw.decode("utf-8")  # raises if not UTF-8
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    return list(rows[0].keys()) if rows else [], rows, text


def _same_structure(name: str, template: Path, output: Path, fixed: list[str], filled: str) -> list[str]:
    errors = []
    t_header, t_rows, _ = _read(template)
    o_header, o_rows, _ = _read(output)
    if o_header != t_header:
        errors.append(f"{name}: header {o_header} differs from template {t_header}")
    if len(o_rows) != len(t_rows):
        errors.append(f"{name}: {len(o_rows)} rows, template has {len(t_rows)}")
    for i, (t, o) in enumerate(zip(t_rows, o_rows), 2):
        for col in fixed:
            if t.get(col) != o.get(col):
                errors.append(f"{name} line {i}: {col} changed from {t.get(col)!r} to {o.get(col)!r}")
        if not (o.get(filled) or "").strip():
            errors.append(f"{name} line {i}: empty {filled} cell")
        elif find_identifiers(o[filled]):
            errors.append(f"{name} line {i}: personal identifier pattern {find_identifiers(o[filled])}")
    return errors


def _check_json(rows: list[dict[str, str]]) -> list[str]:
    errors = []
    for i, row in enumerate(rows, 2):
        cell = row.get("json") or ""
        if "\n" in cell:
            errors.append(f"level1 line {i}: JSON spans several lines")
        try:
            data = json.loads(cell)
        except json.JSONDecodeError as exc:
            errors.append(f"level1 line {i} ({row.get('bill_id')}): invalid JSON ({exc})")
            continue
        missing = [k for k in LEVEL1_KEYS if k not in data]
        if missing:
            errors.append(f"level1 line {i} ({row['bill_id']}): missing keys {missing}")
        if "error" in data:
            errors.append(f"level1 line {i} ({row['bill_id']}): extraction failed: {data['error']}")
        for key in NUMERIC & data.keys():
            if data[key] is not None and not isinstance(data[key], (int, float)):
                errors.append(f"level1 line {i} ({row['bill_id']}): {key} is not a number: {data[key]!r}")
        for section in ("charges", "taxes"):
            for item in data.get(section) or []:
                if not isinstance(item.get("amount"), (int, float)) or "type" not in item:
                    errors.append(f"level1 line {i} ({row['bill_id']}): bad {section} entry {item}")
    return errors


def validate(templates: Path, out: Path) -> list[str]:
    errors = []
    for name in ("level1.csv", "level2.csv"):
        if not (out / name).exists():
            return [f"{out / name} not found"]
    errors += _same_structure("level1", templates / "level1.csv", out / "level1.csv", ["bill_id"], "json")
    errors += _same_structure("level2", templates / "level2.csv", out / "level2.csv",
                              ["bill_id", "question_id", "question"], "answer")
    errors += _check_json(_read(out / "level1.csv")[1])
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--templates", type=Path, default=SOURCE.parent / "test" / "csv")
    parser.add_argument("--out", type=Path, default=SOURCE.parent / "output")
    args = parser.parse_args()
    errors = validate(args.templates, args.out)
    for e in errors:
        print("ERROR", e)
    _, rows1, _ = _read(args.out / "level1.csv")
    _, rows2, _ = _read(args.out / "level2.csv")
    print(f"{'OK' if not errors else 'FAIL'}: level1.csv {len(rows1)} rows, level2.csv {len(rows2)} rows, "
          f"{len(errors)} problem(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
