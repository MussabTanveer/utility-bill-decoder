# Design

## Context

There is no code yet. The inputs are 5 training bills (`train/bills`) and 10 test bills (`test/bills`), plus the CSV templates in `test/csv`. Every bill gets the same 12 questions. See proposal.md for motivation, and the specs for the requirements.

What the bills show, and why it shapes the design:
- **Two layout families.** KE prints an itemised charge table and only 3 months of payment history. LESCO/IESCO print only summary lines and a 12-month history with payments.
- **Urdu carries facts.** On LESCO_0001, the FPA reference month appears only in an Urdu sentence. OCR plus regex cannot recover it; a vision LLM can.
- **Inputs vary.** Mostly 1653×2339 scan renders, plus one screenshot (IESCO_0004) and tilted phone photos (LESCO_0005/0006).
- **PII the grey boxes miss.** Examples: the meter-photo overlay on LESCO_0001 (name plus GPS) and the meter number on LESCO_0006. These are not masked before sending (decision below); they are kept out of outputs.

## Goals / Non-Goals

**Goals:**
- Maximise Level 1 accuracy with a single vision call per bill.
- Make every Level 2 number correct by construction (computed by code).
- Keep the core (extraction, answering, batch, app) independent of the UI framework, so the CLI and the app share the same code.

**Non-Goals:**
- Pre-model image redaction or masking of any kind.
- Supporting providers other than KE, LESCO and IESCO, or PDF input.
- Urdu Q&A answers. Q&A stays in English (Guide §6.1); Urdu is offered only for the line-item explanations (D12).
- Comparing more than two bills, or trends across uploaded bills beyond the printed history.

## Decisions

### D1. Python package with a thin UI
`source/billdecoder/` contains config, imaging, llm, schema, extract, analytics, answer, privacy and batch. `source/app.py` (Streamlit) and `python -m billdecoder.batch` both call the same functions.
- *Alternative:* a FastAPI backend plus a React frontend. Rejected because two codebases buy no score.

### D2. Gemini vision as the extractor
One `google-genai` call per bill sends the image plus an extraction prompt, with a JSON response schema built from the Pydantic `RawBill` model (values as printed; code normalises them into `BillFacts`, see D4).

**Retry when the printed amounts disagree.** Even at temperature 0, hard phone photos vary between runs. On IESCO_0002, two of three runs shifted values up a row. So each result is scored: failed cross-checks (charge lines vs total_charges, tax lines vs total_taxes, total_charges + total_taxes vs current_bill, current_bill + arrears (+FPA, or the net-metering credit) vs payable) plus missing core fields. A short history (fewer than 12 LESCO/IESCO rows or 13 KE chart months) also counts. A score of 0 is accepted. Otherwise the call is repeated, up to 3 attempts, and **the third attempt is escalated to the fallback model**. A repeated mistake by one model doesn't fix itself on retry (seen on IESCO_0002 and KESC_0005 with the lite model). The lowest score wins. On a tie, the escalated model's answer wins, because repeated runs of one model make correlated mistakes and would outvote it. With no escalation, fields are voted on across attempts.

**Models (free tier, chosen 2026-12-06):** `gemini-3.1-flash-lite` is primary and `gemini-3.8-flash` is the fallback/escalation model. The free tier allows only about 20 requests per model per day (`gemini-3.6-flash` ran out after one full run), and `gemini-3.8-flash` was often overloaded (503/504). The lite model scored 89/90 on the training fixtures. 429 responses honour Gemini's `retryDelay`; a daily-quota 429 or a persistent 5xx moves straight to the other model; every request has a 180 s timeout. A bill whose own printed numbers disagree (e.g. LESCO_0008) costs 3 calls, which is harmless.
- *Alternatives:* always 3 calls with field voting (3x quota on every bill), or a single call (accepts the variance).

Otherwise: The model name comes from `MODEL_NAME`, with `FALLBACK_MODEL_NAME` used on model-not-found or persistent errors. A `python -m billdecoder.check` command verifies the key and the model.
- *Why:* dense mixed Urdu/English tables and tilted photos are where a vision LLM adds the most value. A free tier is allowed by the guide.
- *Alternatives:* OCR plus rules (brittle across layouts, can't read the Urdu FPA note), OCR then a text LLM (loses table geometry), or a local VLM (can't be hosted for free).

### D3. `BillFacts` is the single contract
```
BillFacts
+-- level1: Level1            # the 18 Guide §5.1 fields, exact names
+-- history: [HistoryRow]     # month YYYY-MM, units, bill_amount?, payment?
+-- fpa_month: YYYY-MM?       # incl. from Urdu text
+-- lp_surcharges: [number]   # printed late-payment surcharge amounts
+-- printed_split: {energy_pct?, tax_pct?}
+-- net_metering: {export_reading?, import_reading?, label_text?, indicators[]}
+-- readable: bool, unreadable_reason?
+-- notes: [str]              # non-PII observations, e.g. "FPA printed outside charges block"
```
Nothing downstream ever sees the image again. Level 1 output is `level1.model_dump()` with key order fixed by the model. No field holds identifiers (see personal-data-protection).

### D4. Normalise in code, not in the prompt alone
The prompt asks for values as printed. A deterministic normaliser then handles:
- comma and "Rs." stripping
- `CR` → negative
- subsidy → negative regardless of printed sign
- date parsing (`28 SEP 26` → `2026-09-28`, `SEP 26` → `2026-09`)
- the max of late amounts
- dropping zero or blank lines
- `[]` for taxes when only a combined amount exists

Consistency checks (line sum vs subtotal, payable vs current+arrears) only add `notes`; they never change values (Guide §5.2).

### D5. Provider mapping rules (applied consistently, documented in README)
- **KE:** one charge per table line: Fixed → fixed, each Variable slab → energy, UQA → quarterly_adjustment, FCA → fpa, PHL → surcharge. Taxes are ED, GST and MUCT (municipal_tax). Totals are the printed subtotals.
- **LESCO/IESCO:**
  - Charges: Total Electricity Charges → energy, Subsidies → subsidy (negative).
  - FPA goes in `charges` only when printed inside the charges block. On LESCO_0001, "Total FPA" sits in the right-hand column next to Arrears and is added after Current Bill (8096 + 471 = 8567), so it is not a charges line and `current_bill = 8096`. The FPA amount is still captured in `BillFacts` for Q3.
  - Taxes and totals: only "Taxes" is printed, so `taxes=[]` and `total_taxes` = that amount. `total_charges` = the printed Net Electricity Charges when it is the charges subtotal, otherwise null.

Rules found while checking the training and test bills (2.7–2.8):
- **Several meter registers** (TOU off-peak/peak, net-metering import/export, unlabelled rows): `previous_reading` and `current_reading` are null because no single reading is printed. `units_consumed` is the printed monthly total if there is one (KESC_0004: 901, KESC_0005: 286), otherwise null (LESCO_0005). Every register is kept in `BillFacts.net_metering.registers`.
- **KE Net Metering Benefit** is printed after Current Bill Amount, so it is not a charge line. It goes in `net_metering_benefit`. A payable of 0 is consistent when current bill + arrears + benefit ≤ 0.
- **Arrears like `39411 / 2`** (LESCO_0006) are read as 39411. The printed numbers confirm it: 5501 + 39411 = 44912 Grand Total.
- **Credit payable** `54770CR` → -54770. **"NOT TO BE PAID"** in place of late amounts → `payable_after_due_date` null.
- **Older LESCO itemised layout** (LESCO_0008: LESCO CHARGES / GOVT. CHARGES / TOTAL CHARGES columns): every non-blank line in the LESCO CHARGES column is a charge, and every line in GOVT. CHARGES is a tax (GST ON FPA → gst, ED ON FPA → electricity_duty). The two TOTAL rows are the subtotals. Current bill, Total FPA and payable come from the TOTAL CHARGES column as printed, even though this bill's own totals disagree (1601.56 + 308.44 = 1910 = payable, while Current Bill is 1678.50). The model follows the generic section rules here without layout-specific prompt text.
- **History rows printed over the column header** (IESCO_0002's AUG 25) are still month rows. A LESCO/IESCO history normally has 12 rows.

These rules live in the extraction prompt (`prompts/extraction_v2.md`) as per-provider guidance, with one worked example (KESC_0008 from Guide §5.5). Prompt examples come only from **training** bills; test bills never appear in prompts.

### D6. Calculators plus templates for Q1–Q12
`analytics.py` holds pure functions over `BillFacts`:
- `average_units`, `max_month`, `months_above(threshold)`
- `yoy_same_month`, `trend_last_n(3)`, `season_compare(Jun–Aug vs Dec–Feb)`
- `payments_vs_bills`, `forecast_next_month`, `monthly_set_aside`, `same_units_estimate`, `tax_share`

Each returns a result object with `value`, `inputs`, `method`, `missing[]` and `is_estimate`. `answer.py` maps Q1–Q12 by `question_id` to a calculator and an English template that renders inputs, method, the interpretation and any missing data.

Specific methods:
- **Q10:** an estimate from the mean of (same month last year, 12-month average), with both shown.
- **Q11:** sum of the history bill amounts ÷ the number of months, plus the stated month count.
- **Q12:** the bill's effective PKR/unit (current_bill ÷ units_consumed) × the units of the stated "last month". It uses the current billed month by default and also states the previous month's figure.

*Alternative:* the LLM writes every answer, with a grounding check. Rejected because it costs 10 more calls per batch and carries arithmetic risk, with no scoring benefit.

### D7. Tool calling for free-form questions
In the app, a question that doesn't match a template goes to Gemini with:
- the compact `BillFacts` JSON (Level 1 plus history)
- function declarations wrapping the D6 calculators, plus a generic `compute(expression over named facts)` restricted to arithmetic on fact values
- a system prompt: answer only from facts and tool results, label estimates, state interpretations, say when the bill lacks the information

The loop runs at most 4 tool rounds. A grounding check then extracts the answer's numbers and requires each to match a fact or tool output (within rounding, also allowing derived percentages returned by tools). On failure it regenerates once; on a second failure it returns a fixed "couldn't answer reliably" message.

Template questions typed into the app (by exact match or chosen as a suggestion) use the D6 path directly.

### D7a. Grounding and answer quality checks
Answers are scrubbed for identifiers first, then every number is checked against the bill facts and the calculator/tool results (rounded to 0-2 decimals, sign ignored, small counts allowed). `tests/check_answers.py` applies the same rules to all Q1-Q12 answers for every cached bill. On net-metered bills with negative history units, unit-based answers add a sentence explaining that the units are net of solar export.

### D8. Cache
`CACHE_DIR/extract/<sha256(image)[:32]>-<prompt_version>.json` stores `{model, prompt_version, raw}`: the model's raw `RawBill` output (as-printed, no identifiers) and the model that produced it. The key leaves out the model name, so the committed cache works whichever model a reader configures. Normalisation and scrubbing run on every load, so normaliser fixes need no new API calls. Rejections are never cached.

**The extraction cache is committed** (`source/.cache/extract/`). A judge re-running the batch then reproduces the submitted CSVs exactly, with no API key, quota or run-to-run variance. Deleting the folder (or bumping the prompt version) forces fresh extraction. Batch and the app both read through it. Free-form answers are not cached across sessions. In the app, results live in `st.session_state` only.

### D9. Error model
Typed errors in `config.py`: `MissingApiKey`, `UnreadableImage`, `ModelError`, `QuotaExceeded`. The LLM client maps SDK errors to these. 429/5xx get exponential backoff (3 tries) before raising. The CLI prints one-line messages and the app shows `st.error` banners with a next step. Neither shows a stack trace.

### D10. Readability gate without OCR
Locally: decode check, EXIF transpose, resize so the long side is ≤ 2000 px, then a Laplacian-variance blur threshold and a low-contrast/blank check, calibrated on the 15 provided bills. On the model side, `BillFacts.readable=false` maps to `UnreadableImage` with the model's reason.

### D11. Batch
Read the templates with `csv.DictReader`, then for each `bill_id` resolve `<bills>/<bill_id>.{png,jpg,jpeg}`, extract, and answer Q1–Q12. Write with `csv.writer` (QUOTE_MINIMAL), UTF-8, and `json.dumps(..., separators=(",",":"), ensure_ascii=False)`. A per-bill exception becomes an error string in that bill's cells. `tests/validate_csv.py` implements the results-generation validation requirement.

### D12. Line-item explanations from a fixed glossary
`source/billdecoder/glossary.py` (or a JSON data file) holds one entry per charge and tax type (Guide §5.4), plus common printed labels (FCA, PHL, UQA, MUCT/KMC, TV fee, ED), each with hand-written English and Urdu text. The app renders each line of the bill's `charges` and `taxes` as "label: explanation: amount", filling in bill facts where they apply (e.g. the FPA month). It uses no model call, so it costs no quota and can't hallucinate.
- *Alternative:* ask the LLM for explanations per bill. Rejected because it costs quota, risks inaccurate Urdu, and gives inconsistent wording across bills.

### D13. Two-bill comparison
The session holds up to two extracted `BillFacts`, counted against the session bill limit. A comparison view lays out Level 1 summary fields side by side (bill month, units, current bill, payable, total charges, total taxes) and per-type charge/tax sums. Differences (absolute and %) are computed in code. When the two bills come from different providers, the view says so, and rows with no counterpart show "Not shown on bill".

### D14. History chart
A bar chart of `BillFacts.history` units by month, with the current month highlighted. It uses Streamlit's built-in charting, so no new dependency. KE bills show only the months printed.

## Risks / Trade-offs

- [Gemini misreads a digit in a dense table] → Use the strongest free model, a 2000 px input and per-provider prompt guidance; check by eye against all 10 test images; consistency checks trigger retries (D2) and add notes, without ever changing values.
- [Free-tier quota is cut or a model is renamed] → Model name from env, a fallback model, the `check` command, and a cache so a full re-run costs 0 calls once warmed.
- [Unmasked PII reaches Google] → Disclosed in the app and README. Outputs are still scrubbed; this is an accepted trade-off for accuracy.
- [Scrubber removes a legitimate number (e.g. a long amount)] → Patterns require identifier shapes (≥10-digit runs, CNIC dashes, lat/long decimals); unit tests run against real answer strings.
- [Mapping judgment calls differ from the grader's] → Rules are applied consistently and documented in the README.
- [Tool-calling answers drift from facts] → Grounding check, one regeneration, then a safe fallback.
- [Public deploy exhausts the shared key] → Per-session limits, a 5 MB cap, the batch UI hidden by default, and a clear quota message.

## Migration Plan

This is a new project, so nothing needs migrating. Rollout order: core and CSVs first, then commit and push; then the app, README and trajectory; then the Guide §7.2 stretch goals (mobile view, line-item explanations, chart, comparison, deploy).

## Open Questions

- The exact default Gemini model IDs (primary and fallback). Confirm with `billdecoder.check` against the live API at M0; this only changes `.env.example` values.
- Blur and contrast thresholds. Calibrate empirically on the provided bills.
