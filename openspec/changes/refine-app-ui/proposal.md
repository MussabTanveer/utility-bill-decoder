# Proposal

## Why

The app works, but it reads like a default Streamlit page. On a phone, which is how most people will check a bill:
- two large notice boxes push the uploader below the fold
- four oversized metric cards and a full-width bill image fill the screen before any detail appears
- internal model notes and schema type names (`quarterly adjustment`) show up as content
- twelve full-width question buttons crowd the Q&A

The challenge scores a "clear, usable UI", so the app should answer the person's first question at a glance ("how much do I pay, by when?") and stay quiet and easy to navigate after that.

## What Changes

- **A bill headline instead of four metric cards.** The first thing shown after reading a bill is a plain sentence of what to pay and by when ("Pay PKR 8,567 by 28 September 2026"), with the late amount, units and current bill on one supporting line.
- **A calmer first screen.** Only the title, a one-line purpose, the uploader, the sample picker and a one-sentence privacy notice appear before a bill is chosen. The full privacy explanation and setup notices move into small expandable text.
- **A compact bill image.** A small preview with an option to see the full image, instead of a full-width image that fills the phone screen.
- **Plain-language content only.** Internal type names leave the charges table, and the model's reading notes move into a collapsed "How this bill was read" section. Static tables replace data grids with toolbars for these short tables.
- **Compact suggested questions.** The 12 template questions become short, tappable chips ("Highest month", "Late payment"…), each asking the full question.
- **A deliberate visual theme** in `.streamlit/config.toml`: palette, typeface, sizes and radius, in light and dark, plus a Nastaliq face for the Urdu explanations. The public app hides Streamlit's developer toolbar.
- No change to extraction, answering, CSV output or the app's existing behaviour. The tabs (Details, Line items explained, Usage history, Compare), Q&A, batch control, limits and error messages keep working as they do now.

## Capabilities

### New Capabilities
- `app-presentation`: How the app presents a bill. This covers the bill headline, first-screen content, image preview, plain-language labels, compact question shortcuts, the visual theme (light/dark, contrast, Urdu typography) and hiding developer chrome.

### Modified Capabilities
- None. The app's functional requirements (`bill-app`) live in the in-flight `build-utility-bill-decoder` change and are not changed. This change only alters how they are presented, and their existing scenarios must still pass.

## Impact

- **Code:** `source/app.py` (layout and rendering only), new `source/.streamlit/config.toml` plus the repo-root `.streamlit/config.toml` that Streamlit Community Cloud reads, and small scoped CSS for the headline and Urdu text.
- **Tests:** `source/tests/test_app.py` (AppTest) is updated for the new structure, still covering every `bill-app` scenario.
- **Fonts:** Google Fonts loaded by the browser (Atkinson Hyperlegible, Noto Nastaliq Urdu). No new Python dependencies.
- **Deployment:** the live app at https://utility-bill-ai.streamlit.app/ picks this up only after the user tests it locally and pushes.
