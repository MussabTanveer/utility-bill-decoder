"""Bill image to BillFacts: readability gate, Gemini call, validation, normalisation and caching."""

from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from .config import SOURCE_DIR, ModelError, Settings, UnreadableImage
from .imaging import prepare_image
from .llm import LLMClient
from .normalize import consistency_notes, normalize
from .privacy import scrub_facts
from .schema import BillFacts, RawBill, raw_bill_json_schema

log = logging.getLogger(__name__)

PROMPT_VERSION = "extraction_v2"
PROMPT_PATH = SOURCE_DIR / "prompts" / f"{PROMPT_VERSION}.md"
MAX_ATTEMPTS = 3
CORE_FIELDS = ("provider", "bill_month", "due_date", "current_bill", "payable_within_due_date")


# Every provided bill prints a full history: 12 rows on LESCO/IESCO, a 13-month chart on KE.
EXPECTED_HISTORY_ROWS = {"KE": 13, "LESCO": 12, "IESCO": 12}


def extraction_issues(facts: BillFacts) -> int:
    """Count failed cross-checks, missing core fields and a short history; 0 means the reading is self-consistent."""
    l1 = facts.level1
    missing = sum(getattr(l1, f) is None for f in CORE_FIELDS)
    short_history = int(len(facts.history) < EXPECTED_HISTORY_ROWS.get(l1.provider or "", 0))
    return missing + short_history + len(consistency_notes(l1, facts.fpa_amount, facts.net_metering.net_metering_benefit))


def choose_candidate(
    candidates: list[tuple[int, RawBill, str]], escalated_model: str | None = None
) -> tuple[RawBill, str]:
    """Fewest issues wins. On a tie, an escalated (other-model) answer wins, since repeated runs of one
    model make correlated mistakes and would outvote it; otherwise vote field by field. Returns (raw, model)."""
    best_score = min(score for score, _, _ in candidates)
    best = [c for c in candidates if c[0] == best_score]
    first_raw, first_model = best[0][1], best[0][2]
    if len(best) == 1:
        return first_raw, first_model
    escalated = [c for c in best if escalated_model and c[2] == escalated_model]
    if escalated:
        return escalated[-1][1], escalated[-1][2]
    dumps = [c[1].model_dump() for c in candidates]
    voted = {}
    for field, default in first_raw.model_dump().items():
        values = [json.dumps(d[field], sort_keys=True) for d in dumps]
        top, count = Counter(values).most_common(1)[0]
        voted[field] = json.loads(top) if count > 1 else default
    voted_raw = RawBill.model_validate(voted)
    if extraction_issues(normalize(voted_raw)) <= best_score:
        return voted_raw, "vote:" + "+".join(sorted({c[2] for c in candidates}))
    return first_raw, first_model


class Extractor:
    """Caches the model's raw (as-printed, identifier-free) output; normalisation is re-run on every load."""

    def __init__(self, settings: Settings, llm: LLMClient | None = None):
        self.settings = settings
        self._llm = llm
        self._prompt = PROMPT_PATH.read_text(encoding="utf-8")
        self._schema = raw_bill_json_schema()

    @property
    def llm(self) -> LLMClient:
        if self._llm is None:  # created lazily so fully cached runs need no API key
            self._llm = LLMClient(self.settings)
        return self._llm

    def cache_path(self, image_sha256: str) -> Path:
        """Keyed by image and prompt version only, so the committed cache works whichever model is configured;
        each entry records the model that produced it. Delete an entry to re-extract that bill."""
        return self.settings.cache_dir / "extract" / f"{image_sha256[:32]}-{PROMPT_VERSION}.json"

    def extract(self, image_bytes: bytes) -> BillFacts:
        prepared = prepare_image(image_bytes)
        path = self.cache_path(prepared.source_sha256)
        raw = self._load_cached(path)
        if raw is None:
            raw, model = self._extract_checked(prepared)
            if raw.readable:  # never cache rejections, so a retry can succeed
                self._save(path, raw, model)
        if not raw.readable:
            raise UnreadableImage(
                f"This does not look like a readable electricity bill ({raw.unreadable_reason or 'no reason given'}).",
                "Upload a clear photo, scan or screenshot of a K-Electric, LESCO or IESCO bill.",
            )
        return scrub_facts(normalize(raw))

    def _extract_checked(self, prepared) -> tuple[RawBill, str]:
        """Call the model; if the reading fails the cross-checks, retry, escalating the last attempt to the
        fallback model, and keep the best (design D2)."""
        candidates: list[tuple[int, RawBill, str]] = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            escalate = attempt == MAX_ATTEMPTS and bool(self.settings.fallback_model_name)
            raw = self._call_model(prepared, prefer_fallback=escalate)
            model = self.llm.last_model_used or self.settings.model_name
            if not raw.readable:
                return raw, model
            issues = extraction_issues(normalize(raw))
            candidates.append((issues, raw, model))
            if issues == 0:
                break
            log.info("Extraction attempt %d (%s) has %d issue(s); retrying", attempt, model, issues)
        escalated = self.settings.fallback_model_name if len({c[2] for c in candidates}) > 1 else None
        return choose_candidate(candidates, escalated_model=escalated)

    def _call_model(self, prepared, prefer_fallback: bool = False) -> RawBill:
        data = self.llm.generate_json(
            self._prompt, self._schema, image=prepared.data, mime_type=prepared.mime_type, prefer_fallback=prefer_fallback
        )
        try:
            return RawBill.model_validate(data)
        except ValidationError as exc:
            log.warning("Model output failed validation: %s", exc.errors()[:3])
            raise ModelError("The model's answer did not match the bill format.", "Try again; if it persists, try another model.")

    @staticmethod
    def _load_cached(path: Path) -> RawBill | None:
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return RawBill.model_validate(data["raw"] if "raw" in data else data)
        except (ValidationError, OSError, ValueError):
            log.warning("Ignoring unreadable cache entry %s", path.name)
            return None

    @staticmethod
    def _save(path: Path, raw: RawBill, model: str) -> None:
        """Store the raw reading plus the model that produced it (the file name holds the configured primary)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        payload = {"model": model, "prompt_version": PROMPT_VERSION, "raw": raw.model_dump()}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
