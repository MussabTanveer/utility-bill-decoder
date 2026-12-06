# Proposal

## Why

Electricity bills from K-Electric, LESCO and IESCO are hard to follow: they mix slabs, fuel adjustments, taxes and Urdu text in different layouts. Challenge 001 asks for an AI-powered decoder that extracts the bill's details (Level 1), answers grounded customer questions (Level 2), and offers a usable app. The CSVs it generates are scored on the 10 test bills.

## What Changes

- New Python solution under `source/` that reads a bill image (scan, screenshot or tilted phone photo) and, with one Gemini vision call, produces a structured `BillFacts` record. That record holds the 18 required Level 1 fields plus the history and extras that the answers need.
- Deterministic calculators and templated answers for the 12 template questions (Q1–Q12). The numbers always come from code, never from the model.
- Free-form questions in the app answered by Gemini using **function calling**: the calculators are exposed as tools over `BillFacts`, so the model chooses and phrases while code computes.
- Personal-data protection by **data minimisation**: the extraction schema has no field that can hold PII, and an output scrubber removes identifier patterns from every value and answer. **No OCR-based redaction** before the model call; the provider's own grey boxes are the only masking.
- Batch CLI that fills `test/csv` templates into `output/level1.csv` (10 rows) and `output/level2.csv` (120 rows), with an on-disk cache so re-runs spend no API quota.
- Streamlit app: upload with preview, extracted details, Q&A, CSV generation (local only), and clear error messages.
- Submission packaging: README (runtime, pinned dependencies, exact commands, AI usage, design decisions, limitations), `.env.example`, `prompts/`, `trajectory/`.
- Stretch goals from Guide §7.2, done only after the above is complete:
  - plain-English (or Urdu) explanation of each line item
  - a chart of the consumption history printed on the bill
  - comparing two bills side by side
  - a mobile-friendly view
  - public deployment with the link in the README

Out of scope: OCR redaction, meter-photo masking, local or self-hosted models, prohibited invoice-extraction services.

## Capabilities

### New Capabilities
- `bill-extraction`: Image intake and readability checks, the Gemini extraction call, the `BillFacts`/Level 1 schema, normalisation rules (dates, amounts, credits, nulls), provider mapping rules, and caching.
- `bill-answering`: Bill-history calculators, templated Q1–Q12 answers, and tool-calling free-form answers, including estimate labelling, stated interpretations and missing-data statements.
- `personal-data-protection`: A schema with no PII fields, the output scrubber, the privacy notice, and no persistence of raw images.
- `results-generation`: Batch run from template CSVs to the output CSVs, with format, ordering and no-empty-cell guarantees.
- `bill-app`: The web UI flow (upload, details, Q&A, generate results), user-facing error handling, and the stretch views (line-item explanations, history chart, two-bill comparison, mobile layout).

### Modified Capabilities
- None (no existing specs).

## Impact

- New code: `source/billdecoder/` package, `source/app.py`, `source/prompts/`, `source/tests/`.
- New outputs: `output/level1.csv`, `output/level2.csv`; new `trajectory/` folder.
- Dependencies: `google-genai`, `pydantic` v2, `pillow`, `opencv-python-headless`, `streamlit`, `pytest` (pinned in `requirements.txt`). RapidOCR is no longer needed.
- External service: Google Gemini API free tier. Bill images are sent as uploaded (with the provider's grey boxes), and unpaid-tier data may be used by Google to improve its products. This must be disclosed in the README and the app.
