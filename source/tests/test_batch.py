import csv
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from billdecoder.batch import run_batch
from tests.test_llm import SETTINGS
from tests.validate_csv import validate

REPO = Path(__file__).resolve().parents[2]
CACHE = REPO / "source" / ".cache"


@pytest.fixture
def small_run(tmp_path):
    """Templates for two test bills plus one bill whose image is missing; uses the committed cache."""
    templates = tmp_path / "templates"
    templates.mkdir()
    keep = {"KESC_0002", "LESCO_0001", "MISSING_0001"}
    with (REPO / "test/csv/level1.csv").open() as fh:
        rows1 = [r for r in csv.DictReader(fh) if r["bill_id"] in keep] + [{"bill_id": "MISSING_0001", "json": ""}]
    with (REPO / "test/csv/level2.csv").open() as fh:
        rows2 = [r for r in csv.DictReader(fh) if r["bill_id"] in keep]
    rows2 += [{**r, "bill_id": "MISSING_0001"} for r in rows2[:12]]
    for name, header, rows in (("level1.csv", ["bill_id", "json"], rows1),
                               ("level2.csv", ["bill_id", "question_id", "question", "answer"], rows2)):
        with (templates / name).open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=header)
            w.writeheader()
            w.writerows(rows)
    if not any((CACHE / "extract").glob("*.json")):
        pytest.skip("no committed extraction cache")
    settings = replace(SETTINGS, cache_dir=CACHE, api_key="")  # no key: cache only
    return templates, tmp_path / "out", run_batch(REPO / "test/bills", templates, tmp_path / "out", settings)


def test_failed_bill_still_fills_every_cell(small_run):
    templates, out, result = small_run
    assert result.model_calls == 0 and set(result.errors) == {"MISSING_0001"}
    rows1 = list(csv.DictReader((out / "level1.csv").open()))
    missing = json.loads(next(r for r in rows1 if r["bill_id"] == "MISSING_0001")["json"])
    assert missing["provider"] is None and "no image" in missing["error"]
    rows2 = list(csv.DictReader((out / "level2.csv").open()))
    assert all(r["answer"] for r in rows2) and len(rows2) == 36
    problems = validate(templates, out)
    assert problems and all("MISSING_0001" in p for p in problems)  # only the failed bill is flagged


def test_validator_catches_tampering(small_run, tmp_path):
    templates, out, _ = small_run
    tampered = tmp_path / "tampered"
    shutil.copytree(out, tampered)
    text = (tampered / "level2.csv").read_text()
    (tampered / "level2.csv").write_text(text.replace("Is this a net-metered", "Is this net-metered", 1))
    problems = validate(templates, tampered)
    assert any("question changed" in p for p in problems)
