# Utility Bill Decoder

An AI-powered decoder for Pakistani electricity bills (K-Electric, LESCO, IESCO). It reads a scanned bill, screenshot or phone photo, extracts the billing details (Level 1), answers customer questions grounded in the bill (Level 2), and offers a web app for doing both.

- **Level 1:** Gemini reads the bill image into a structured record. Code then normalises it, cross-checks it and removes personal identifiers.
- **Level 2:** deterministic calculators compute every number. The 12 template questions are answered from templates, and free-form questions in the app are answered by Gemini using those calculators as tools.
- **App:** Streamlit. Upload a bill, see its details, ask questions, and generate the CSVs.

**Live app:** https://utility-bill-ai.streamlit.app/ · **Demo video (2 min):** [`../demo/demo.mp4`](../demo/demo.mp4) (Streamlit Community Cloud; works on phones. It may take about 30 s to wake up after a few days without visits.)

## Requirements
- **Python 3.12**. Dependencies are pinned with exact versions in [`requirements.txt`](requirements.txt), generated from `requirements.in` by `uv pip compile`.
- A Google AI Studio API key is needed **only to read new bills or ask free-form questions**. Regenerating the submission CSVs needs no key (see [Reproducing the CSVs](#reproducing-the-csvs-without-api-calls)).

## Setup
All commands run from the `source/` folder.

```bash
cd source
python3.12 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then set GEMINI_API_KEY in .env (optional for the CSVs)
```

With [uv](https://docs.astral.sh/uv/) installed instead: `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt`.

Check the key and model (optional): `python -m billdecoder.check`

## Run the app
```bash
cd source
streamlit run app.py
```
Open http://localhost:8501. Upload a PNG/JPG bill (on a phone, take a photo or choose one from the gallery), or pick a sample bill from the list. You'll see the summary amounts and the bill image, then four tabs:
- **Details:** dates, readings, and the charges and taxes tables
- **Line items explained:** a plain-language explanation of every charge and tax line, in **English or Urdu**
- **Usage history:** a chart of the consumption history printed on the bill
- **Compare:** any two bills opened in the session, side by side

Below the tabs is a question box with the 12 suggested questions. To show the **Generate CSVs** control in the sidebar, start it with `ENABLE_BATCH_UI=true streamlit run app.py`.

**Look and feel:** the theme (light and dark palettes, with a System/Light/Dark picker in the ⋮ menu; the Noto Sans typeface; no developer controls such as Deploy) is in `source/.streamlit/config.toml`. Streamlit Community Cloud runs from the repo root and reads `.streamlit/config.toml` there, which is a symlink to the same file. `tests/test_theme_config.py` checks that the two match. After deploying, check the live app shows the theme. If Cloud ignores the symlink, replace it with a copy of the file; the test still keeps the copies identical.

## Generate the CSVs for a folder of bills
```bash
cd source
python -m billdecoder.batch --bills ../test/bills --templates ../test/csv --out ../output
python tests/validate_csv.py --templates ../test/csv --out ../output
```
The first command fills the templates and writes `output/level1.csv` (10 rows) and `output/level2.csv` (120 rows). It keeps the original row order and the `bill_id`, `question_id` and `question` values, writes UTF-8, and puts each JSON object on one line. The second command checks those rules: row counts, order, unchanged columns, parseable JSON with all 18 keys, no empty cells, and no identifier patterns.

### Reproducing the CSVs without API calls
Gemini's free tier allows only about **20 requests per model per day**, so the extraction results for the provided bills are **committed** in `source/.cache/extract/`. They hold only the model's identifier-free JSON output, never images. The batch command reads from this cache and computes all Q1–Q12 answers in code, so on a fresh clone it regenerates exactly the submitted CSVs with **0 model requests**, even without an API key. It prints the request count at the end.

To re-extract from the images instead, delete `source/.cache/extract/` (or a single bill's file in it). A full fresh run of the 10 test bills takes about 10–30 requests, because of the retry checks described below.

## Tests and quality checks
```bash
cd source
pytest                                 # 190 unit, integration and app tests (no API calls)
python tests/eval_level1.py            # Level 1 accuracy on the 5 hand-labelled training bills
python tests/check_answers.py          # Level 2 answer rules for every cached bill
```

Results at submission:
- `eval_level1.py` scores **89/90** fields on the training bills.
- `check_answers.py` passes **180/180** answers (15 bills × 12 questions).
- `validate_csv.py` reports **0 problems**.
- Each of the 10 test bills was also checked by eye against its image, and all 10 match on every Level 1 field.

## Configuration (`.env`)
| Variable | Meaning |
|---|---|
| `MODEL_PROVIDER` | `gemini` (the only provider supported) |
| `MODEL_NAME` | Primary model, `gemini-3.1-flash-lite` |
| `FALLBACK_MODEL_NAME` | Fallback and escalation model, `gemini-3.8-flash` |
| `GEMINI_API_KEY` | Google AI Studio key (placeholder in `.env.example`) |
| `CACHE_DIR` | Extraction cache folder, `.cache` (relative to `source/`) |
| `ENABLE_BATCH_UI` | Show the Generate CSVs control in the app (`false` for public deployments) |
| `SESSION_BILL_LIMIT`, `SESSION_QUESTION_LIMIT` | Per-session limits in the app |
| `MAX_UPLOAD_MB` | Upload size limit (5) |

## AI usage
| Category | Used |
|---|---|
| **Models and APIs in the solution** | **Google Gemini API** via `google-genai` 3.7.0. `gemini-3.1-flash-lite` is the primary model, used for bill extraction (image + prompt → JSON schema) and free-form app answers (tool calling). `gemini-3.8-flash` is the fallback when the primary is unavailable or out of quota, and the escalation model when a bill fails the cross-checks twice. Of the 15 cached bills, 12 were read by `gemini-3.1-flash-lite` and 3 by `gemini-3.8-flash` (IESCO_0002, KESC_0005, and LESCO_0008 as a field-by-field vote across three `gemini-3.8-flash` attempts). `gemini-3.6-flash` was used during development until its free daily quota ran out; none of its results are used. |
| **OCR** | none |
| **Other AI or cloud services** | none. No invoice or receipt extraction services are used. |
| **AI coding tools** | **Claude Code** (Claude Opus 5.5) for planning, the spec-driven change and implementation. See [`../trajectory/`](../trajectory/). |
| **Non-AI tools** | OpenSpec CLI (spec workflow), uv (dependency pinning), Playwright (browser checks during development only; not a runtime dependency) |

Prompts sent to Gemini are in [`prompts/`](prompts/).

## How it works
```
bill image
   |
   v
imaging.py   decode, EXIF-rotate, resize <= 2000 px, reject blank/blurry images (no API call)
   |
   v
extract.py   Gemini: image + prompts/extraction_v2.md -> RawBill (JSON schema, values as printed)
   |           cross-checks fail?  retry -> 3rd attempt escalated to the fallback model -> best wins
   |           cache: .cache/extract/<image hash>-<prompt version>.json
   v
normalize.py "Rs. 1,054.00" -> 1054, "38209CR" -> -38209, dates -> ISO, subsidy -> negative, ...
privacy.py   remove identifier patterns (CNIC, phone, GPS, meter/NTN/GST numbers, long digit runs)
   |
   v
BillFacts = Level 1 (18 fields) + history, FPA month, late surcharges, % split, net-metering evidence
   |
   +--> batch.py   -> output/level1.csv
   +--> answer.py  Q1-Q12: analytics.py calculators + English templates -> output/level2.csv
   |               free-form (app): Gemini + calculators as tools -> grounding check -> answer
   +--> app.py     Streamlit UI
```

## Key design decisions
- **The vision LLM reads; code computes.** Gemini does what OCR and rules can't: dense mixed English/Urdu tables, tilted photos, and the FPA month, which LESCO and IESCO print only in an Urdu sentence. It copies values **as printed**, and code normalises them. Every Level 2 number (averages, differences, forecasts, percentages) is computed by `analytics.py`, never by the model.
- **Cross-checks drive retries.** Even at temperature 0, hard phone photos vary between runs (IESCO_0002 sometimes shifted values up a row). Each reading is scored on these checks:
  - charge lines sum to total charges
  - tax lines sum to total taxes
  - charges + taxes = current bill
  - current bill + arrears (+FPA or net-metering credit) = payable
  - core fields are present
  - the history is complete

  A failing reading is retried, and the last attempt goes to the stronger fallback model. Values are never changed to make the checks pass.
- **Templates for Q1–Q12, tools for free-form questions.** The 12 known questions need no model call and cannot get a number wrong. Free-form questions use Gemini function calling over the same calculators plus an arithmetic-only `compute` tool. Before an answer is shown, every number in it is checked against the bill facts and the tool results; a failing answer is regenerated once, then replaced by a safe fallback.
- **Privacy by data minimisation.** The extraction schema has no field that could hold a name, address or ID number, and every extracted string and answer is scrubbed. Images are not redacted before the API call, because the providers' grey boxes cover most identifiers and OCR masking risks hiding amounts. **Bill images are sent to Google's Gemini API as uploaded, and free-tier data may be used by Google to improve its products.** The app says this next to the uploader. Uploaded images are never written to disk or logs.

### Stretch goals (Guide §7.2)
- **Line items explained (English/Urdu):** `billdecoder/glossary.py` matches the printed label first (FCA, PHL, MUCT/KMC, GST on FPA, TV fee, peak/off-peak…), then falls back to the Guide §5.4 type. It fills in only extracted facts, such as the FPA month. No model call is made, so it costs no quota and invents no figures.
- **Usage history chart:** an Altair bar chart of the printed history, with the billed month highlighted. It shows only the months the bill prints, and notes when negative units are net solar export.
- **Compare two bills:** `billdecoder/compare.py` compares the summary amounts and per-type charge and tax totals (B − A, absolute and %). A value missing on one bill shows "Not shown on bill", with no difference. Notes flag different providers or itemised vs combined taxes.
- **Mobile-friendly view:** Streamlit's layout stacks columns on narrow screens. The summary comes before the bill image, the views are tabs, and tables scroll inside themselves. Checked at 360 and 390 px wide with no horizontal page scroll.

### Level 1 mapping rules (applied consistently)
- **K-Electric:**
  - One charge per "Bill Calculation" line: Fixed → `fixed`; each Variable, Peak or Off-Peak line → `energy`; each Uniform Quarterly Adjustment line → `quarterly_adjustment`; FCA → `fpa`; Additional Surcharge (PHL) → `surcharge`.
  - Taxes: Electricity Duty → `electricity_duty`, Sales Tax → `gst`, MUCT (KMC) → `municipal_tax`. The printed "Electricity Charges" and "Taxes and Duties" rows are the totals.
  - "Previous Dues" is the arrears. A Net Metering Benefit printed after the current bill is not a charge.
- **LESCO and IESCO summary layout:**
  - Total Electricity Charges → `energy`. Subsidies → `subsidy` (negative). Net Electricity Charges → `total_charges`.
  - Only a combined "Taxes" amount is printed, so `taxes` is `[]` and the amount goes in `total_taxes` (Guide §5.3).
  - "Total FPA" sits in the right-hand column with Arrears, outside the charge lines, so it is not a charge entry. `current_bill` is the printed Current Bill, and FPA is added on top in the payable.
- **Older LESCO itemised layout** (LESCO_0008): each line in LESCO CHARGES is a charge and each line in GOVT. CHARGES is a tax (GST ON FPA → `gst`).
- **Several meter registers** (time-of-use or net metering): `previous_reading` and `current_reading` are null. `units_consumed` is the printed monthly total if one exists.
- **Late payment:** `payable_after_due_date` is the highest printed late amount. "NOT TO BE PAID" → null.
- **Other cases:** arrears printed as `39411 / 2` → 39411 (the bill's own total confirms it). A credit such as `54770CR` → -54770.

### Level 2 interpretations (stated in each answer)
- **The 12 months:** the history months printed before the billed month. K-Electric's chart also shows the current month, and it is not counted (as in the Guide §6.2 sample).
- **Q7 seasons:** the most recent June–August and December–February values shown. Missing months are named, and the answer switches to monthly averages if some are missing.
- **Q9:** the three most recent months, ending with the billed month.
- **Q10 forecast:** labelled an estimate; the mean of the same month last year and the 12-month average.
- **Q11:** the printed bills' total ÷ the number of months. K-Electric prints only 3 billed amounts, so it estimates average units × this bill's cost per unit instead.
- **Q12:** an estimate at this bill's cost per unit. It answers for "last month" as the billed month and as the month before.
- **Net-metered bills:** answers explain that history units are net of solar export.

## Known limitations
- **Free-tier quota.** About 20 requests per model per day, and `gemini-3.8-flash` is often overloaded. New bills can fail with a clear "quota used up" message. Every visitor to the public app shares one key, which is why the session limits exist. The sample bills and the 12 suggested questions cost nothing, because they come from the cache.
- **Extraction errors that the cross-checks can't detect.** The checks test amounts, not charge **types**. On LESCO_0008, the lite model labelled some charge lines wrongly (FPA 193.6 as `meter_rent`) and the checks couldn't catch it, so that bill was re-read with `gemini-3.8-flash` and now matches. On the training bill KESC_0004, a printed "Rs.0" after-due-date amount comes back as null instead of 0.
- **The history-completeness check assumes** 12 rows on LESCO/IESCO and 13 on KE, which every provided bill prints. One training bill (LESCO_0005) was cached with 11 history rows, before this check existed.
- **No image redaction.** Identifiers that the grey boxes miss (for example the meter-photo overlays) are visible to Google, but never appear in any output.
- **Line-item explanations are general.** They come from a fixed, hand-written glossary (English and Urdu) matched on each line's label and type. They describe what a kind of charge is, not how this particular bill computed it. Answers to questions are always in English (Guide §6.1).
- **The answer checker** traces numbers by value, so a correct-looking number taken from the wrong field could still pass. The hand-worked unit tests in `tests/test_analytics.py` cover the arithmetic.

## Project layout
```
source/
  app.py                  Streamlit app
  billdecoder/            config, imaging, llm (Gemini client), schema, extract, normalize,
                          privacy, analytics, answer, batch, check, glossary, compare
  prompts/                prompts sent to Gemini
  tests/                  pytest suite, fixtures, eval_level1.py, check_answers.py, validate_csv.py
  .cache/extract/         committed extraction cache (model JSON only)
  requirements.in / requirements.txt, .env.example
output/                   level1.csv, level2.csv (generated)
trajectory/               coding-agent prompts and session export
openspec/                 the spec-driven change this was built from
```
