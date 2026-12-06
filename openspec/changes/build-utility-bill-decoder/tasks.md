# Tasks

## 1. Scaffold and configuration

- [x] 1.1 Create the `source/billdecoder/` package layout (config, imaging, llm, schema, extract, analytics, answer, privacy, batch), plus `source/app.py`, `source/prompts/`, `source/tests/` and the top-level `output/` and `trajectory/`. Verify the tree matches design D1.
- [x] 1.2 Create a Python 3.12 virtual environment (uv if available, otherwise a python.org or Homebrew 3.12) and pin dependencies in `source/requirements.txt` with `==` versions. Verify `pip install -r requirements.txt` succeeds in a fresh venv.
- [x] 1.3 Add `source/.env.example` listing every variable the code reads (MODEL_PROVIDER, MODEL_NAME, FALLBACK_MODEL_NAME, GEMINI_API_KEY placeholder, CACHE_DIR, ENABLE_BATCH_UI, SESSION_BILL_LIMIT, SESSION_QUESTION_LIMIT, MAX_UPLOAD_MB), plus `.gitignore` entries for `.env`, the cache and the venv. Verify `git status` shows no `.env`.
- [x] 1.4 Implement config loading and the typed errors (MissingApiKey, UnreadableImage, ModelError, QuotaExceeded) per design D9. Verify with a unit test that a missing key raises MissingApiKey with a readable message.
- [x] 1.5 Implement the Gemini client wrapper (structured JSON output, image input, function-calling support, retry/backoff, SDK-error mapping, fallback model) and `python -m billdecoder.check`. Verify that check prints a clear one-line result for a valid key, no key, and a bad model name, with no stack trace. Record the confirmed model IDs in `.env.example`.

## 2. Bill extraction

- [x] 2.1 Implement `imaging.py`: decode, EXIF transpose, resize to a long side ≤ 2000 px, and the blur/blank readability gate. Calibrate thresholds so all 15 provided bills pass. Verify with unit tests that all 15 bills pass and that a blank and a heavily blurred synthetic image raise UnreadableImage.
- [x] 2.2 Define the Pydantic `Level1` and `BillFacts` models (design D3) with the exact Guide §5.1 field names and order, and no identifier fields. Verify with a unit test that a dump has all 18 Level 1 keys and that the schema contains no identifier-named fields.
- [x] 2.3 Implement normalisers (amounts, CR → negative, subsidy sign, dates, max late amount, drop zero lines, combined-tax rule) and the consistency notes (design D4). Verify with unit tests covering every scenario in specs/bill-extraction "Values as printed", "Late payment amount" and the combined-tax scenario.
- [x] 2.4 Write the versioned extraction prompt in `source/prompts/` with the per-provider mapping rules (design D5), the Urdu FPA-month instruction, the no-identifiers instruction and the KESC_0008 worked example. Verify that the prompt file exists and that its version string is used in the cache key.
- [x] 2.5 Implement `extract.py` (gate → Gemini call → validate → normalise → notes → readable check) with the on-disk cache (design D8). Verify that a second extraction of the same image makes zero model calls (mocked-client test).
- [x] 2.6 Hand-label the expected Level 1 JSON for KESC_0008 (from Guide §5.5) and the other 4 training bills under `source/tests/fixtures/`. Write `source/tests/eval_level1.py` (numbers exact, a correct null counts as correct, charges/taxes compared as type+amount multisets). Verify the harness scores 100% when fixtures are compared with themselves.
- [x] 2.7 Run extraction on the 5 training bills and iterate on the prompt and normalisers until `eval_level1.py` reaches ≥ 95% field accuracy. Verify from the harness report.
- [x] 2.8 Run extraction on all 10 test bills and check each record by eye against its image, without hand-editing output. Verify that every field is present and typed, grey-boxed fields are null, and LESCO_0001 gives fpa_month 2026-07, subsidy -566, current_bill 8096 and payable_after_due_date 9245.

## 3. Personal-data protection

- [x] 3.1 Implement the `privacy.py` scrubber (CNIC, ≥10-digit runs, phone, lat/long pairs, meter-ID patterns) and apply it to every extracted string and every answer. Verify with unit tests that "31.510371 74.275720" and a CNIC are removed, while "PKR 8,567" and "2026-09-28" survive.
- [x] 3.2 Make sure no raw image bytes reach the cache or logs (the app holds images in memory only). Verify that after a test extraction the cache directory contains only facts JSON, and that a grep of the logs finds no image data.

## 4. Analytics calculators

- [x] 4.1 Implement the `analytics.py` calculators (design D6), each returning value, inputs, method, missing and is_estimate. Verify with pytest cases worked by hand from the KESC_0008 and LESCO_0001 histories (e.g. months above 200 = Jul 2025 239 and Aug 2025 203; LESCO_0001 same-month YoY Sep 2025 179 vs 188).
- [x] 4.2 Cover the edge cases: missing months, a KE history with only 3 payment months, Dec–Feb spanning a year boundary, a null bill amount. Verify with pytest that each returns an explicit missing-data result instead of raising or guessing.

## 5. Level 2 answering

- [x] 5.1 Implement the Q1–Q12 routing and English answer templates in `answer.py`, stating inputs, method, interpretation (Q12 "last month") and missing data, and labelling estimates. Verify that the generated answers for KESC_0008 match the two Guide §6.2 sample answers' figures, and that Q8 on a KE bill states the 3-month limit.
- [x] 5.2 Write an automated answer checker: every number traces to the facts or calculator outputs, estimate questions contain "estimate", missing-data cases name what is missing, and there are no scrubber hits. Verify it passes on Q1–Q12 for one training bill per provider.
- [x] 5.3 Implement free-form answering with Gemini function calling over the calculators plus a restricted `compute` tool (design D7), with the grounding check, one regeneration and the fallback. Store the system prompt in `source/prompts/`. Verify that "How much more did I pay in July than in March?" returns the tool-computed difference, and that "What's the tariff rate in Karachi next year?" declines.

## 6. Results generation

- [x] 6.1 Implement `python -m billdecoder.batch --bills DIR --templates DIR --out DIR` (design D11), with per-bill error strings so no cell is empty. Verify that it runs on `test/bills` + `test/csv` and writes `output/level1.csv` and `output/level2.csv`.
- [x] 6.2 Implement `source/tests/validate_csv.py` (row counts 10/120, order, unchanged columns, parseable single-line JSON with all keys, no empty cells, no PII-pattern hits). Verify that it reports success on the generated outputs.
- [x] 6.3 Re-run the batch with the cache intact. Verify that zero model calls are logged and the outputs are byte-identical.
- [x] 6.4 Commit the core plus the generated `output/` CSVs and push to the public GitHub repo as a safe submission point. Verify that the repo is reachable logged-out and shows `output/`.

## 7. Streamlit app

- [x] 7.1 Build the upload flow (png/jpg, camera/gallery on phones, 5 MB cap) with image preview, a processing status and the privacy notice beside the uploader. Verify by uploading train/bills/KESC_0008.png locally.
- [x] 7.2 Build the details view: summary cards (payable, due date, units, current bill), dates, readings, and charges and taxes tables, with null shown as "Not shown on bill". Verify on one bill per provider.
- [x] 7.3 Build Q&A: a chat input plus the 12 suggested questions (routed to templates), with free-form questions going to tool calling. Verify that "How much of my bill is taxes?" on KESC_0008 matches Guide §6.2.
- [x] 7.4 Add the batch control, shown only when ENABLE_BATCH_UI=true, plus per-session bill/question limits. Verify that the control is hidden by default, that it writes both CSVs when enabled, and that exceeding the question limit shows a message.
- [x] 7.5 Wire friendly error banners for each typed error. Verify manually with no key, a garbage .jpg, an invalid model name and a simulated 429: each shows a readable message with a next step and no stack trace.

## 8. Submission packaging

- [x] 8.1 Write `source/README.md`: Python 3.12, exact install, app and batch commands, the AI usage section (Gemini models plus fallback; coding tool Claude Code; "none" for unused categories), the privacy disclosure, design decisions, the provider mapping rules (design D5), and known limitations. Verify that every command in it runs as written.
- [x] 8.2 Populate `trajectory/` (coding-agent session exports and prompts, including PLAN.md and this OpenSpec change) and confirm `source/prompts/` holds the extraction and answering prompts. Verify that both folders are non-empty and referenced from the README.
- [x] 8.3 Clone fresh into a temp dir, follow the README word for word, start the app and regenerate both CSVs, then grep the tree for keys or `.env`. Verify that every item on the Guide §9.1 checklist is ticked.
- [x] 8.4 (Optional, encouraged) Record a demo of up to 3 minutes in `demo/demo.mp4` covering the Guide §8.6 flow: start the app, upload, Level 1 details, a few answers, CSV generation. Verify that it plays, all on-screen text is readable, and it runs ≤ 3:00.

## 9. Stretch goals (Guide §7.2, after group 8)

- [x] 9.1 Mobile-friendly view: single column under 640 px, horizontally scrollable tables, tap targets ≥ 44 px. Verify manually at 390x844 and 360x800 in browser dev tools and with one real-phone run over LAN. Optionally automate with a Playwright (Python) test that uploads train/bills/LESCO_0006.png, asserts the image, summary and charges table, asks a question and asserts an answer.
- [x] 9.2 Line-item explanations (design D12): write the English and Urdu glossary for every charge/tax type and common printed label, render an explanation beside each line, and add an English/Urdu toggle. Verify with a unit test that every type in Guide §5.4 has both texts, and by eye on one bill per provider in both languages.
- [x] 9.3 Consumption-history chart (design D14) from `BillFacts.history`, with the current month highlighted. Verify that it renders 12 months plus current for a LESCO bill and only the printed months for a KE bill.
- [x] 9.4 Two-bill comparison (design D13): let the session hold a second bill and show the side-by-side table with code-computed differences, "Not shown on bill" for nulls, and a note when the providers differ. Verify with a unit test of the diff function, and manually with two test bills.
- [x] 9.5 Deploy to Streamlit Community Cloud (main file `source/app.py`, key in Secrets) and add the public URL to the README. Verify on a phone over mobile data that upload → details → 2 questions works, that the batch control is hidden, and that the logs show no image bytes.

## Workflow follow-up

- Archive the change once the submission is final.
