# Tasks

## 1. Theme and developer chrome

- [x] 1.1 Create `source/.streamlit/config.toml` with the D1 tokens in `[theme.light]` and `[theme.dark]`: colours, Atkinson Hyperlegible via Google Fonts with a `sans-serif` fallback, base size, `baseRadius`, border and table-header colours. Add `[client] toolbarMode = "minimal"`. Verify by running `streamlit run app.py` from `source/` and checking, in light and dark (browser dev tools), that the fonts and colours apply and no "Deploy" control shows.
- [x] 1.2 Add the repo-root `.streamlit/config.toml` as a symlink to `source/.streamlit/config.toml` (D7). Verify `streamlit run source/app.py` from the repo root picks up the same theme.
- [x] 1.3 Add a test that the root config resolves to the same content as the source config, and record in the README that Community Cloud must be checked after the next push (the fallback in D7 if the symlink is ignored). Verify the test passes.

## 2. First screen

- [x] 2.1 Rework the top of `app.py` per D3: plain title, one-line intro, uploader, "Or try a sample bill", a one-sentence privacy caption plus a "What happens to my bill" expander, and a one-line missing-key caption. Verify with AppTest that the privacy sentence and the missing-key caption are present, and by eye at 390x844 that the uploader is visible without scrolling.

## 3. Bill headline and image preview

- [x] 3.1 Implement `render_headline(facts)` with the D2 cases (due, zero, credit, missing payable, missing due date) and scoped CSS for `.bill-headline` and `.due-marker`, and remove the four `st.metric` cards. Verify with AppTest: KESC_0008 shows "Pay PKR 3,430 by 21 April 2026" with PKR 3,716, 151 units and PKR 3,430.24 in the supporting text; LESCO_0005 shows the credit wording; a facts object with no due date shows "not shown on the bill".
- [x] 3.2 Replace the full-width image with a 320 px preview and a "View full size" control (D4). Verify with AppTest that one image is rendered after reading a bill, and by eye on a phone viewport that the preview takes no more than about half the screen.

## 4. Plain-language details

- [x] 4.1 Rework the Details tab per D5: a static readings/amounts table without the nested expander, charges and taxes as static "Line on your bill | Amount" tables, and extraction notes inside a collapsed "How this bill was read" expander. Verify with AppTest that no table cell contains a schema type name (e.g. "quarterly adjustment" for KESC_0008), that null fields still show "Not shown on bill", and that notes only appear inside the expander.
- [x] 4.2 Match the Explained, History and Compare tabs to the theme: Urdu block in Noto Nastaliq Urdu with line-height 2.2, chart colours Muted and Primary, Compare table with `hide_index`. Verify with AppTest that Urdu text and the chart still render and the Compare difference for KESC_0008 vs LESCO_0001 units is still "+37 (+24.5%)".

## 5. Question shortcuts

- [x] 5.1 Replace the 12 suggestion buttons with `st.pills` short labels mapped to Q1–Q12 (D6). Show chat history above the pills, and reset the selection after asking so a rerun doesn't ask twice. Verify with AppTest that choosing "Late payment" adds exactly one chat entry whose question is the full Q4 text, and that a typed free-form question still goes to the model path (missing-key error when no key).

## 6. Regression and review

- [x] 6.1 Update `tests/test_app.py` for the new structure without dropping any existing scenario (D8). Verify the full `pytest` suite passes and `tests/validate_csv.py` still reports 0 problems.
- [x] 6.2 Review screenshots at 390x844 and 1280x900, in light and dark, against the spec and the D1 review list: one loud element, no middle-dot meta strings, no schema names, no developer toolbar. Fix any issues and record the final pill labels. Verify by sharing the screenshots with the user.
- [x] 6.3 Hand over for local testing: give the user the run command and a short checklist, and **do not commit or push** until they confirm. Verify the user has tested locally and approved.

## Workflow follow-up

- After approval: commit, the user pushes, check the live app (including whether Community Cloud honours the config symlink), then archive the change.
