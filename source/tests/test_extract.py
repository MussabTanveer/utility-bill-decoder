from dataclasses import replace
from pathlib import Path

import pytest

from billdecoder.config import UnreadableImage
from billdecoder.extract import PROMPT_VERSION, Extractor
from tests.test_llm import SETTINGS

BILL = Path(__file__).resolve().parents[2] / "train" / "bills" / "KESC_0008.png"

RAW = {
    "readable": True, "provider": "KE", "tariff": "A1-R", "units_consumed": "151",
    "bill_month": "2026-04", "due_date": "2026-04-21",
    "charges": [{"label": "Fixed Charges", "type": "fixed", "amount": "900.00"}],
    "total_charges": "900", "total_taxes": "100", "current_bill": "1,000", "payable_within_due_date": "1000",
    "late_payment_amounts": ["3,574", "3,716"],
    "history": [{"month": f"{2025 + (m > 12)}-{(m - 1) % 12 + 1:02d}", "units": "150"} for m in range(4, 17)],
    "net_metering": {"labelled_net_metering": False},
}
SHIFTED = {**RAW, "total_taxes": "1,000", "current_bill": "2,000"}  # values moved up a row: 2 failed checks
OFF_BY_ONE = {**RAW, "total_taxes": "150"}  # 1 issue (charges + taxes != current bill)


class FakeLLM:
    """Returns the scripted responses in order (repeating the last one)."""

    def __init__(self, *responses, model=SETTINGS.model_name):
        self.responses = list(responses)
        self.calls = 0
        self.model = model
        self.last_model_used = None
        self.escalations = 0

    def generate_json(self, prompt, schema, image=None, mime_type="image/png", system=None, prefer_fallback=False):
        assert image and "Never transcribe personal identifiers" in prompt
        response = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        self.escalations += prefer_fallback
        self.last_model_used = SETTINGS.fallback_model_name if prefer_fallback else self.model
        return response


@pytest.fixture
def settings(tmp_path):
    return replace(SETTINGS, cache_dir=tmp_path)


def test_second_extraction_uses_cache(settings):
    llm = FakeLLM(RAW)
    first = Extractor(settings, llm).extract(BILL.read_bytes())
    second = Extractor(settings, llm).extract(BILL.read_bytes())
    assert llm.calls == 1
    assert first == second
    assert first.level1.payable_after_due_date == 3716


def test_cache_key_is_image_and_prompt_version_only(settings):
    path = Extractor(settings, FakeLLM(RAW)).cache_path("ab" * 32)
    assert path.name == f"{'ab' * 16}-{PROMPT_VERSION}.json"
    other = Extractor(replace(settings, model_name="another-model"), FakeLLM(RAW)).cache_path("ab" * 32)
    assert other == path


def test_cache_holds_no_image_bytes(settings):
    Extractor(settings, FakeLLM(RAW)).extract(BILL.read_bytes())
    files = list(settings.cache_dir.rglob("*"))
    assert files and all(f.suffix == ".json" for f in files if f.is_file())


def test_model_says_unreadable(settings):
    llm = FakeLLM({"readable": False, "unreadable_reason": "photo of a cat", "net_metering": {"labelled_net_metering": False}})
    with pytest.raises(UnreadableImage, match="cat"):
        Extractor(settings, llm).extract(BILL.read_bytes())
    assert not list(settings.cache_dir.rglob("*.json"))  # rejections are not cached


def test_cache_records_model_used(settings):
    import json
    Extractor(settings, FakeLLM(RAW)).extract(BILL.read_bytes())
    [entry] = settings.cache_dir.rglob("*.json")
    payload = json.loads(entry.read_text())
    assert payload["model"] == settings.model_name and payload["raw"]["provider"] == "KE"


def test_last_attempt_escalates_to_fallback_model(settings):
    llm = FakeLLM(SHIFTED, SHIFTED, RAW)
    facts = Extractor(settings, llm).extract(BILL.read_bytes())
    assert llm.calls == 3 and llm.escalations == 1 and facts.level1.current_bill == 1000


def test_short_history_counts_as_issue(settings):
    llm = FakeLLM({**RAW, "history": RAW["history"][:4]}, RAW)
    facts = Extractor(settings, llm).extract(BILL.read_bytes())
    assert llm.calls == 2 and len(facts.history) == 13


def test_retry_until_consistent(settings):
    llm = FakeLLM(SHIFTED, RAW)
    facts = Extractor(settings, llm).extract(BILL.read_bytes())
    assert llm.calls == 2 and facts.level1.current_bill == 1000


def test_keeps_fewest_issues_after_max_attempts(settings):
    llm = FakeLLM(SHIFTED, OFF_BY_ONE, SHIFTED)
    facts = Extractor(settings, llm).extract(BILL.read_bytes())
    assert llm.calls == 3 and facts.level1.total_taxes == 150 and facts.level1.current_bill == 1000


def test_tie_is_voted_field_by_field():
    from billdecoder.extract import choose_candidate
    from billdecoder.schema import RawBill
    a = RawBill.model_validate({**OFF_BY_ONE, "tariff": "A1-R"})
    b = RawBill.model_validate({**OFF_BY_ONE, "tariff": "A1-X"})
    c = RawBill.model_validate({**SHIFTED, "tariff": "A1-X"})
    chosen, model = choose_candidate([(1, a, "lite"), (1, b, "lite"), (2, c, "flash")])
    assert chosen.tariff == "A1-X"  # 2 of 3 attempts agree
    assert chosen.total_taxes == "150"
    assert model == "vote:flash+lite"


def test_net_metering_credit_payable_zero_is_consistent():
    from billdecoder.normalize import consistency_notes
    from billdecoder.schema import Level1
    l1 = Level1(current_bill=45570.25, arrears=-91877.02, payable_within_due_date=0)
    assert consistency_notes(l1, None, net_metering_benefit=-114640.13) == []
    assert consistency_notes(l1, None) != []


def test_identifier_in_model_text_is_scrubbed(settings):
    raw = {**RAW, "notes": ["Meter photo overlay 31.510371 74.275720"],
           "charges": [{"label": "Fixed Charges S-1812742", "type": "fixed", "amount": "900.00"}]}
    facts = Extractor(settings, FakeLLM(raw)).extract(BILL.read_bytes())
    assert "31.510371" not in facts.model_dump_json() and "S-1812742" not in facts.model_dump_json()


def test_no_image_bytes_in_logs_or_cache(settings, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    image = BILL.read_bytes()
    Extractor(settings, FakeLLM(SHIFTED, RAW)).extract(image)  # includes a retry, so retry logging runs too
    log_text = caplog.text
    assert "\x89PNG" not in log_text and "iVBORw0KGgo" not in log_text  # raw or base64 PNG header
    assert len(log_text) < 5000
    for f in settings.cache_dir.rglob("*"):
        if f.is_file():
            data = f.read_bytes()
            assert not data.startswith(b"\x89PNG") and b"iVBORw0KGgo" not in data and len(data) < 50_000


def test_tie_prefers_escalated_model_over_repeated_primary():
    from billdecoder.extract import choose_candidate
    from billdecoder.schema import RawBill
    lite = RawBill.model_validate({**OFF_BY_ONE, "tariff": "WRONG"})
    strong = RawBill.model_validate({**OFF_BY_ONE, "tariff": "A1-R"})
    chosen, model = choose_candidate([(1, lite, "lite"), (1, lite, "lite"), (1, strong, "strong")], escalated_model="strong")
    assert chosen.tariff == "A1-R" and model == "strong"
