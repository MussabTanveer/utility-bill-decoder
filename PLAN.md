# Plan: Utility Bill Decoder (10P App Challenge 001)

## Context
Build an app that reads K-Electric, LESCO and IESCO bills from scanned images, screenshots or photos. It extracts Level 1 JSON, answers Level 2 questions grounded in the bill, and serves a web UI that works on a phone. The scoring inputs are the 10 test bills in `test/bills` with `test/csv/level1.csv` (10 rows) and `test/csv/level2.csv` (120 rows: the same 12 questions for every bill). The deadline is Sun 06-12-2026 at 11:59 PM PKT. The **requirements** are the Participant Guide (.md; the .docx has the same content). The **evaluation guide** is §9 of that guide: extraction accuracy, answer quality, the app, engineering quality, AI design, and reproducibility.

What the bills showed when reviewed:
- **Scanned PDF renders:** most KESC/LESCO/IESCO bills at 1653×2339.
- **Screenshot:** `train/IESCO_0004.jpg`.
- **Tilted phone photos:** `train/LESCO_0006.png` and `LESCO_0005`.
- **Urdu:** mixed into every layout.
- **KE layout:** a full itemised table (Fixed, Variable slabs, UQA, FCA, PHL, ED, GST, MUCT) and only 3 months of payment history.
- **LESCO/IESCO layout:** only summary lines (Total Electricity Charges, Subsidies, Net, Taxes, Current Bill, Total FPA) and a 12-month history with payments.
- **Personal data the grey boxes miss:** the meter number "S-…" on LESCO_0006, and meter-photo overlays with a name, timestamp and GPS coordinates (LESCO_0006, test LESCO_0001).

**Decisions (confirmed):**
- Use Gemini's free tier, but always on a **locally redacted** image. Redaction runs on our server before any call to Gemini.
- **Deploy publicly. No Ollama:** a local 6 GB vision model cannot run on free hosting.

## Recommended stack (all free)
| Piece | Choice | Runs | Why / limits |
|---|---|---|---|
| Runtime | Python 3.12 via `uv` (system Python is 3.9.6) | local | The guide asks for pinned deps. `uv pip compile` produces `requirements.txt` with `==` pins |
| LLM (default) | Google Gemini API free tier through `google-genai`. Model set in `MODEL_NAME`, default `gemini-3.6-flash`, fallback `gemini-3.5-flash-lite` (both marked "Free of charge" on the official pricing page) | hosted free tier | Strong vision reading of dense tables, JSON-schema output, no cost. **Limits:** per-project, per-model quotas. Google publishes no fixed numbers ("can be viewed in Google AI Studio"), reports say they were cut without notice, and RPD resets at midnight PT. **Terms:** unpaid data may be used to improve products and human-reviewed, hence redaction. Models get renamed often, so the name is env-configurable and checked at startup |
| Hosting | Streamlit Community Cloud (free), deployed from the public GitHub repo, which is also the submission | hosted free tier | Per app: 690 MB–2.7 GB RAM, up to 2 CPU cores. Sleeps after 12 h with no traffic (the first visit wakes it). Limits "may change at any time". RapidOCR + onnxruntime fit easily in this. The API key lives in Streamlit secrets, never in the repo |
| OCR | RapidOCR (`rapidocr-onnxruntime`, PaddleOCR models on ONNX) | local, CPU | Installs with pip, no system packages (Tesseract would need brew). Used for the **redaction** boxes and the **readability gate**, not as the main extractor |
| Imaging | Pillow + OpenCV-headless | local | EXIF orientation, resize, blur and contrast check, masking |
| Validation | Pydantic v2 | local | Strict Level 1 schema, normalisers |
| UI | Streamlit | local (optional public deploy) | Fastest way to a working upload → details → Q&A flow in the time left. Columns stack on narrow screens. `st.file_uploader` opens the phone's camera and gallery |
| Tests | pytest, plus Playwright (Python) for mobile-viewport e2e | local | The Playwright MCP failed to connect, so the plan uses the Python package |

Quota budget: 10 extraction calls plus 10 answer calls (one per bill, for all 12 questions) per full run. Responses are cached on disk by image hash, so re-runs and app reloads don't spend quota. Retries back off on 429.

Because the app is public, every visitor draws on one key's free quota. Protections:
- A per-session cap (e.g. 5 bills and 20 questions).
- A 5 MB upload limit.
- A clear "daily free quota reached, try later" message on 429.
- The public app has **no** "generate CSVs from folder" button. The batch run is a CLI command plus a local-only sidebar button turned on with `ENABLE_BATCH_UI=true`.

## Architecture (`source/`)
```
source/
  billdecoder/
    config.py        env loading, provider/model, typed errors (MissingApiKey, UnreadableImage, ModelError, QuotaExceeded)
    imaging.py       load, EXIF-rotate, deskew if tilted, resize ≤2000px, readability gate (OCR confidence + Laplacian blur)
    redact.py        local OCR → mask PII boxes → masked image + redaction report
    llm.py           Gemini client: generate_json(image|text, prompt, schema), retries, error mapping
    schema.py        Level1 model + BillFacts (Level1 + history[], fpa_month, lps amounts, net-metering signals, printed % split)
    extract.py       prompt → LLM → normalise (dates, commas, CR→negative, nulls) → consistency flags (not corrections)
    analytics.py     pure-Python calculators: avg, max month, YoY, 3-month trend, seasonal diff, paid-every-bill, forecast, monthly set-aside, same-units estimate
    answer.py        question → calculator facts → LLM writes the answer from facts only → numeric grounding check
    privacy.py       output scrubber (CNIC, ≥10-digit runs, phone, lat/long, redacted OCR tokens)
    batch.py         CLI: python -m billdecoder.batch --bills DIR --templates DIR --out DIR
  app.py             Streamlit UI
  prompts/           extraction + answer prompts, versioned (also the submission's "AI API prompts")
  tests/             unit + fixture-eval + e2e
  README.md, .env.example, requirements.txt
output/level1.csv, output/level2.csv   (generated)
trajectory/          coding-agent prompts / session exports (§8.4)
```

### Personal data handling (requirement 1)
1. **Upload:** the image is kept in memory or a temp file and deleted after processing. Raw images are never written to the cache or logs.
2. **Local redaction before any network call.** RapidOCR returns text boxes, and a box is filled black when:
   - it is the value next to or below a PII label (NAME & ADDRESS, CONSUMER ID, REFERENCE NO, METER NO, Contract No, Account/Invoice Number, Customer Name, User Name, CNIC/NTN, Payment ID, Dispatch ID);
   - it matches a pattern: CNIC `\d{5}-\d{7}-\d`, runs of ≥10 digits, phone numbers, lat/long pairs, or `S-\d{6,}`-style meter IDs;
   - it is camera-overlay text on a meter photo (name + timestamp + GPS line).

   Readings, units, amounts and dates are allow-listed by their own labels so they survive.
3. **Data minimisation by schema.** The LLM's JSON schema has no field that could hold PII, and the prompt tells it not to transcribe identifiers.
4. **Output scrubber.** Every extracted value and answer is checked against PII patterns and the OCR tokens masked in step 2. A hit is removed and logged as "removed personal identifier".
5. **Transparency.** The app shows the masked image ("what was sent to the model"). A short notice beside the uploader and in the README says that redacted images go to Google's free Gemini API, which may use them to improve its products.
6. **Cache scope.** Only the non-PII facts JSON is cached, and on the server only the per-session copy is kept. Nothing from one visitor is shown to another.

### Answering (requirement 2)
- **Bill facts only.** The LLM never sees the image when answering. It gets `BillFacts` plus the calculator outputs for the question, so it can only use what was read off the bill.
- **Inputs, method, labels.** Each answer gives the inputs and method (e.g. "average of the 12 history months: 2,064 ÷ 12 = 172"), labels estimates, and states the interpretation when a question is ambiguous. Q12's "last month" could mean the current billed month or the one before, so it states which one it used.
- **Missing data stated plainly.** If a field is missing, the answer says what is absent. For example, KE shows only 3 payment months, so Q8 says it cannot confirm 12 months.
- **The 12 template questions map to deterministic calculators:**
  - Q1 net metering: export/import readings, a net-metering label or tariff.
  - Q2 highest month.
  - Q3 FPA/FCA amount and month.
  - Q4 LPS amounts.
  - Q5 year-on-year.
  - Q6 average vs current.
  - Q7 Jun–Aug vs Dec–Feb, using the months available.
  - Q8 payments vs bills.
  - Q9 3-month trend.
  - Q10 forecast, an estimate using the same month last year and the 12-month average, method stated.
  - Q11 annual bill total ÷ 12.
  - Q12 the bill's effective PKR/unit × units, labelled as an estimate with no outside tariff.
- **Free-form app questions** use the same path. The LLM picks from the calculators, or says the bill lacks the information.
- **Grounding check.** Every number in an answer must appear in the facts or calculator outputs, within rounding. If not, the answer is regenerated once, then falls back to a deterministic template.

### Level 1 mapping decisions (documented in README)
- **KE:** one charge entry per table line (Fixed → fixed, Variable slabs → energy ×2, UQA → quarterly_adjustment, FCA → fpa, PHL → surcharge). Taxes are ED, GST and MUCT; the totals are the printed subtotals.
- **LESCO/IESCO:** only summary lines are printed. Total Electricity Charges → energy, Subsidies → subsidy (negative), FPA → fpa if it is printed inside the charge block. Only "Taxes" is printed, so `taxes=[]` and `total_taxes` = the printed amount (guide rule). `total_charges` = the printed Net Electricity Charges if that is the charges subtotal, otherwise null. These are judgment calls: the reasoning is written down once and applied consistently.
- `payable_after_due_date` = the highest late amount. `arrears` keeps the printed sign, or null if blank. "39411 / 2"-style fields are read as printed, or null if unclear.

## Milestones (build and verify one at a time)

**M0 – Scaffold and config**
- **Build:** the `source/` layout, Python 3.12 venv through uv, pinned `requirements.txt`, `.env.example` (`MODEL_PROVIDER=gemini`, `MODEL_NAME=gemini-3.6-flash`, `FALLBACK_MODEL_NAME=gemini-3.5-flash-lite`, `GEMINI_API_KEY=your-api-key-here`, `REDACT_BEFORE_LLM=true`, `CACHE_DIR`, `ENABLE_BATCH_UI=false`, `SESSION_BILL_LIMIT`, `SESSION_QUESTION_LIMIT`), typed errors, and `python -m billdecoder.check`, which confirms the key is set and the model answers.
- **Test:** run `check` with a valid key, with no key, and with a bad model name.
- **Pass:** a clear message for each case and no stack trace.
- **Covers:** §7.1-5 errors, §8.3/8.4, reproducibility.

**M1 – Ground-truth fixtures and eval harness**
- **Build:** hand-labelled expected Level 1 JSON for the 5 **training** bills under `tests/fixtures/`. This is test data only, never output; KESC_0008 is checked against guide §5.5 and §6.2. Also `tests/eval_level1.py`, which reports per-field accuracy (numbers exact, a correct null counts as correct, charges/taxes matched as type+amount multisets).
- **Test:** run the harness against the fixtures themselves.
- **Pass:** 100%, so the harness is proven sound.
- **Covers:** extraction accuracy.

**M2 – Imaging, readability gate and redaction**
- **Build:** `imaging.py` and `redact.py`.
- **Test:**
  - Redact all 15 bills and look at the masked PNGs.
  - Unit tests on the PII patterns.
  - Make a rotated (±7°) and JPEG-compressed copy of a scan.
  - Make a blank or blurred image.
- **Pass:**
  - On every bill, the names, ID/meter numbers, CNIC/phone and meter-photo overlays still visible are masked.
  - Readings, units, amounts and dates stay readable, with no masking over the charge/tax tables.
  - The blurred or blank image raises `UnreadableImage`.
  - The rotated copy is corrected to upright.
- **Covers:** requirement 1 (personal data), input types, §7.1-5.

**M3 – Level 1 extraction**
- **Build:** the schema, the extraction prompt, the Gemini client with JSON-schema output and fallback model, normalisers, consistency flags, and the cache.
- **Test:**
  - `eval_level1.py` on the 5 training bills, with redaction on and with it off.
  - Run all 10 test bills and check them by eye against the images (no hand edits to output).
- **Pass:**
  - Every field is present on every bill, and every value is a number or null with the right type.
  - ≥95% field accuracy on training.
  - Redaction-on accuracy is no lower than redaction-off.
  - Each provider and input type is covered: KE ×2, LESCO ×2 including the phone photo, IESCO screenshot.
  - Grey-boxed or blank fields come back null.
  - The privacy scrubber finds no PII in any JSON.
- **Covers:** Level 1, extraction accuracy, AI design.

**M4 – Analytics calculators**
- **Build:** `analytics.py`, pure functions over `BillFacts.history`.
- **Test:** pytest with hand-worked cases built from the KESC_0008 history (guide §6.2: 2 months >200 units, Jul 239 / Aug 203) and the LESCO_0001 history. Edge cases: missing months, only 3 payment months (KE), a history across the year boundary for Dec–Feb.
- **Pass:** every calculator matches the hand-worked figures exactly, and missing data returns an explicit "insufficient data" result.
- **Covers:** Level 2 numeric correctness.

**M5 – Level 2 answering**
- **Build:** the answer prompt, the question→calculator routing, the grounding check, and the deterministic fallback.
- **Test:**
  - Answer the 12 template questions for 3 training bills (one per provider) plus the two §6.2 sample questions on KESC_0008.
  - Run an automated check on each answer: every number traces to facts or calculators, estimates contain "estimate", and missing-data cases name what is missing.
  - Ask off-bill questions ("What's the tariff rate in Karachi next year?") and check the answer declines.
- **Pass:**
  - The §6.2 answers match the guide's figures.
  - 0 ungrounded numbers and 0 PII.
  - Q8 on a KE bill states the 3-month limit.
  - Q12 states the interpretation it used.
- **Covers:** requirement 2, answer quality.

**M6 – Batch CLI and CSV generation**
- **Build:** `batch.py`, which reads the templates with the `csv` module, keeps row order and columns, writes single-line JSON (`json.dumps(separators=(",",":"))`), writes UTF-8, and records a per-row error string if something fails so no cell is left empty.
- **Test:** `python -m billdecoder.batch --bills ../test/bills --templates ../test/csv --out ../output`, then `tests/validate_csv.py`.
- **Pass:**
  - 10 and 120 rows in the original order, with bill_id/question_id/question unchanged.
  - Every JSON cell parses and has all keys, and no cell is empty.
  - A re-run with the cache on uses 0 API calls.
- **Covers:** §4.2, §8.2, final checklist.

**M7 – Streamlit app**
- **Build:**
  - Upload (png/jpg; on a phone, camera or gallery) with a preview of the image.
  - A "processing" status.
  - Summary cards (payable, due date, units, current bill).
  - Dates and readings, plus charges and taxes tables with null shown as "Not shown on bill".
  - A toggle for the masked image that was sent to the model.
  - Q&A chat with suggested questions.
  - A sidebar "Generate CSVs" button that runs `batch.py`'s function on a folder path. It only appears when `ENABLE_BATCH_UI=true`, which is set for local runs and the demo.
  - Session limits, and a privacy notice next to the uploader.
  - Friendly error banners for each typed error.
- **Test:**
  - Manually upload one bill from each provider and each input type.
  - Force errors: no key, a garbage .jpg, an invalid model name, a simulated 429.
- **Pass:** the whole required flow works on desktop, and every error shows a readable message with a next step.
- **Covers:** requirement 3, §7.1 items 1–5, the app.

**M8 – Mobile verification**
- **Build:** a responsive layout (single column under 640px, horizontally scrollable tables, tap targets ≥44px).
- **Test:**
  - Playwright (Python) e2e at a 390×844 iPhone-sized viewport and at 360×800: upload `train/LESCO_0006.png` → assert the image, summary and charges table are visible → ask "How much of my bill is taxes?" → assert the answer appears. Take screenshots.
  - Then a real phone on the same Wi-Fi via `streamlit run app.py --server.address 0.0.0.0`: take a photo of a printed or on-screen bill and upload it.
- **Pass:** both viewports finish upload → details → answer with no horizontal page scroll or clipped controls, and the real-phone run succeeds.
- **Covers:** the user's mobile requirement, the app.

**M8b – Public deployment**
- **Build:**
  - Push the repo (public) to GitHub.
  - Create the Streamlit Community Cloud app with main file `source/app.py` and Python 3.12.
  - Put `GEMINI_API_KEY` in the app's Secrets.
  - Add the public URL to the README.
- **Test:**
  - Open the public URL on a real phone over mobile data (not Wi-Fi) and do upload → details → 2 questions, for one bill from each provider.
  - Check that the batch button is hidden.
  - Use more than the session limit and check the message.
  - Read the Streamlit logs and confirm no image bytes or PII are logged.
- **Pass:**
  - The public flow works on the phone, and memory stays under the limit (no "over resource limits" page).
  - The extracted values match what the local run produced for the same bill.
- **Covers:** the public-deployment need (§7.2 stretch), the app, reproducibility.

**M9 – Submission packaging**
- **Build:**
  - A README with Python 3.12, uv/pip install commands, exact app and batch commands, the public URL, and an AI usage section (Gemini model + fallback, RapidOCR local OCR; coding tool: Claude Code; "none" for unused categories).
  - Design decisions, the mapping choices, known limits (free-tier quota shared by public visitors, redaction is best-effort, LESCO/IESCO lack itemised charges, the app sleeps after 12 h idle).
  - `prompts/` and `trajectory/` folders.
  - The final generated `output/` CSVs.
  - An optional demo of up to 3 minutes.
- **Test:**
  - A fresh clone into a temp dir → follow the README word for word → app starts → batch regenerates both CSVs.
  - `grep` for keys or `.env` in the tree.
- **Pass:** every item on the §9.1 checklist is ticked.
- **Covers:** reproducibility, §8.

## Verification summary (end to end)
1. `pytest source/tests` covers the calculators, PII patterns, normalisers and the CSV validator.
2. `python source/tests/eval_level1.py` scores ≥95% on the training fixtures, with redaction on.
3. `python -m billdecoder.batch …`, then `validate_csv.py`, gives 10 and 120 rows with no empty cells.
4. A scan of every output for PII patterns finds 0 hits.
5. Playwright mobile e2e passes, followed by one manual run on a real phone, on the public URL.
6. The fresh-clone README walkthrough succeeds.
