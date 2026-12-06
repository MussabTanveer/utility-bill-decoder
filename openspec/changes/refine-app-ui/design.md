# Design

## Context

See proposal.md for motivation. Today `source/app.py` renders in this order:
- title (with emoji), intro paragraph, a "missing key" box (local only), a three-sentence privacy box
- uploader and sample picker, then the session switcher
- `st.metric` cards ×4, then the full-width image in an expanded expander, then "Note from reading the bill" captions
- tabs: Details, Line items explained, Usage history, Compare. Details holds an expander with a Field/Value table, plus charges and taxes `st.dataframe`s that include a schema "Type" column.
- Q&A: an expander with 12 full-width buttons, then the chat input

There is no theme file, so Streamlit's defaults apply, including the "Deploy" toolbar. Constraints:
- Streamlit 1.68 supports `[theme]`, `[theme.light]`, `[theme.dark]`, Google Fonts via `"Name:url"` and `st.pills`.
- Locally the app runs from `source/`, but Community Cloud runs from the repo root.
- `tests/test_app.py` drives the real script with AppTest.

**Subject, audience, job.** The app serves a Pakistani household reading its own K-Electric, LESCO or IESCO bill, mostly on a phone, often in mixed English and Urdu. Its first job is to answer "how much, by when?". Its second is to explain where the money goes.

## Goals / Non-Goals

**Goals:**
- One memorable element, the bill headline. Everything else stays quiet.
- A first screen and a bill view that fit a phone without crowding.
- One visual system in `config.toml`, light and dark, with as little CSS as possible.

**Non-Goals:**
- Moving off Streamlit, or building custom components.
- New features or changes to extraction, answers or CSVs.
- Animations. Streamlit's own expand and collapse transitions are the only motion.

## Decisions

### D1. Visual system (tokens)

**Palette.** The **10Pearls colours** from the App Challenge post. *(Changed after the user's review: the first draft used a bill-ink blue palette.)* The post itself shows both moods, white cards on an indigo canvas, so light and dark both use brand colours and only swap roles. Only the colours are used: no logo or brand name, and the app keeps its own title.

| Token | Light | Dark | Use | Contrast |
|---|---|---|---|---|
| Ink / text | `#201941` | `#FFFFFF` | body text | 14.5:1 / 11.5:1 |
| Page | `#FFFFFF` | `#37288A` (brand indigo) | background | — |
| Panel | `#F3F1FA` (brand paper) | `#45369A` | secondary background, table headers | 13.0:1 / 9.3:1 |
| Muted | `#5A5478` | `#CBC3EE` | supporting line, captions | 7.1:1 / 6.9:1 |
| Headline | `#37288A` (indigo) | `#BCDCCC` (brand mint) | the bill headline | 11.5:1 / 7.7:1 |
| Primary | `#5D47D8` (brand violet) | `#BCDCCC` (mint) | buttons, active tab, links, chips | 6.3:1 / 7.7:1 |
| Marker | `#F7D181` (brand yellow) | same | **only** behind the due date, ink text on it | 9.9:1 |
| Border | `#D8D2F2` (brand lavender) | `#5A4BA8` | borders | — |
| Credit | `#1C7A4E` | `#BCDCCC` | "nothing due / in credit" headline | 5.3:1 / 7.7:1 |

The chart uses lavender history bars (`#A59AE6` light, `#D8D2F2` dark), with the billed month in Primary.

**Type.**
- **Noto Sans** for everything Latin. It has plain, open figures for amounts and dates. It's also the Latin companion of Noto Nastaliq Urdu, so English and Urdu read as one family. *(Changed after the user's review: Atkinson Hyperlegible, the first choice, has a slashed zero that looked odd in amounts.)*
- **Noto Nastaliq Urdu** for the Urdu explanations, in the script readers expect.
- No second display face. The headline gets its character from size and weight instead.

**Type scale.** Base size 16 px. Headline 2.25 rem / weight 700 (1.9 rem under 480 px). Supporting line 1.05 rem in Muted. Section headings 1.25 rem / 700. Captions 0.875 rem. Urdu at line-height 2.2, since Nastaliq needs vertical room.

**Shape.** Base radius 6 px (`baseRadius`), with borders in the panel tone. There's no shadow anywhere, and no cards nested inside cards.

**Layout.** A single left-aligned column at Streamlit's centered width. Everything reads top to bottom with no side-by-side columns: on a phone they would only stack anyway, and on a desktop a single column keeps reading order obvious.

```
Before a bill                      After a bill (phone, 390 px)
+------------------------------+   +------------------------------+
| Utility Bill Decoder         |   | Your LESCO bill for Sept 2026|  <- muted, small
| Read your electricity bill   |   | Pay PKR 8,567                |  <- headline
| in plain words.              |   | by [28 September 2026]       |  <- marker behind date
| [  Upload a bill image     ] |   | After the due date you'd pay |
| Or try a sample   [ v ]      |   | up to PKR 9,245. You used 188|
| Your bill image is sent to   |   | units; current bill PKR 8,096|
| Google's Gemini API to read  |   | [ preview image ] Full size  |
| it... (Read more)            |   | Details | Explained | ...    |
+------------------------------+   | ...                          |
                                   | Ask about this bill          |
                                   | (Highest month)(Late payment)|
                                   | (vs last year)(Fuel adj.) ...|
                                   | [ Type a question...       ] |
                                   +------------------------------+
```

**Principles.**
- The headline is the one loud thing.
- Anything else on screen is something the person will read or tap; no decoration.
- Words come from the bill or from plain English.
- Every view keeps one job.

**Review against the brief (what I changed after a second pass):**
1. *Supporting line built from "A · B · C" joined with middle dots.* That is template chrome. It becomes a real sentence: "After the due date you'd pay up to PKR 9,245. This month you used 188 units; the current bill is PKR 8,096."
2. *"LESCO · September 2026" above the headline.* Same tell, and it looks like an eyebrow label. It becomes plain text: "Your LESCO bill for September 2026".
3. *The headline as "big number + small label".* That's the default hero. I kept the big amount, because for a bill the amount *is* the most characteristic thing, but made it a sentence ("Pay … by …"). The highlighter marker on the date is the single distinctive gesture, and it echoes how people mark due dates on paper bills.
4. *An accent colour for everything.* I dropped the idea of tinting section headings in Primary. Primary appears only on things you can interact with. The brand mint and indigo colour only the headline, as mint does in the post.
5. *Numbered steps ("1 Upload, 2 Read, 3 Ask").* Rejected: the flow isn't a strict sequence, and numbering would be decoration.

### D2. Bill headline component
`render_headline(facts)` builds the sentence from Level 1, using the same `pkr()` and `day()` formatters as the answers, and emits one `st.markdown` with a scoped class (`.bill-headline`, `.due-marker`). Cases:
- **Due:** `Pay PKR X by <date>`.
- **Payable ≤ 0:** in Credit colour, "Nothing to pay this month" (zero) or "Your account is in credit by PKR X" (negative).
- **Payable null:** "The amount payable is not shown on this bill."
- **Due date null:** "…; the due date is not shown on the bill."

The four `st.metric` calls are removed. Their values now appear in the sentence and in the Details table, so the spec's "summary amounts" are still on screen.

### D3. First screen
- The title is plain text with no emoji.
- The intro shrinks to one line.
- The privacy text becomes a single caption sentence under the uploader, followed by an `st.expander("What happens to my bill")` holding the full text.
- The missing-key notice becomes a one-line `st.caption` warning (still above the uploader, local runs only).
- The sample picker is labelled "Or try a sample bill".

### D4. Image preview
`st.image(..., width=320)` inside the flow. A "View full size" toggle (a `st.popover` or an expander) holds the full-width image. On a 390 px phone, 320 px is about 40% of the screen height for a portrait bill.

### D5. Plain-language tables
- Details uses `st.table` (static, no toolbar) for readings and amounts, with no nested expander.
- Charges and Taxes are static tables with two columns, "Line on your bill" and "Amount", and no Type column.
- The Compare table stays an `st.dataframe`, since it is wide and needs horizontal scroll inside itself, but with `hide_index`.
- Extraction notes move into `st.expander("How this bill was read")` at the end of Details.

### D6. Question shortcuts
`st.pills` (single select, `key` per bill, reset after each ask) offers 12 short labels mapped to the template IDs:

| | | | |
|---|---|---|---|
| Q1 Solar or standard? | Q2 Highest month | Q3 Fuel adjustment | Q4 Late payment |
| Q5 Vs last year | Q6 Vs my average | Q7 Summer vs winter | Q8 Paid every bill? |
| Q9 Last 3 months | Q10 Next month | Q11 Monthly set-aside | Q12 Same units cost |

Selecting a pill calls the existing `ask()` with the full question text, so the chat shows the full question. The chat history appears **above** the pills, so a new answer appears right where the person tapped.

### D7. Theme files and developer chrome
`source/.streamlit/config.toml` holds `[theme.light]`, `[theme.dark]`, the fonts, `baseRadius` and `[client] toolbarMode = "viewer"`. That keeps the viewer menu with the System/Light/Dark theme picker and hides developer options such as Deploy. *(Changed after the user's review: `"minimal"` also removed the theme picker.)* Community Cloud reads `.streamlit/` from the repo root, so a root `.streamlit/config.toml` is a **symlink** to the source file, giving one source of truth. Task 1.3 verifies that Cloud follows the symlink. If it doesn't, the fallback is a copy plus a test asserting the two files are identical. Scoped CSS stays under about 30 lines: headline, marker, Urdu block and the image preview.

### D8. Tests
`tests/test_app.py` is updated where it asserted the old layout: metrics, button labels and dataframe indexes. Every scenario stays covered (upload/sample, details, null handling, Q&A via a pill and via typing, the missing-key error, limits, batch visibility, tabs, explanations, chart, comparison and the switcher). New assertions cover the headline cases (due, credit, missing date), the absence of schema type names, and the notes being collapsed. There is no Playwright automation; layout is checked by eye at 390 px and on desktop, in light and dark.

## Risks / Trade-offs

- [Google Fonts unreachable] → Font stacks fall back to `sans-serif`. The Urdu fallback is the system Nastaliq or Naskh face, still readable and right-to-left.
- [Streamlit theme options change between versions] → `streamlit==1.68.0` is pinned, and the theme only uses documented `config.toml` keys.
- [Pills widget state re-triggers an ask on rerun] → Reset the pill selection after handling it (or handle it in `on_change`). Covered by a test that asks once and checks a single chat entry.
- [Symlink not honoured on Community Cloud] → The fallback in D7.
- [A shorter first screen hides the privacy detail] → The required disclosure stays as a visible sentence. Only the longer explanation is collapsed.

## Migration Plan

Changes are local until the user tests them (no commit or push before then). After the user's approval: commit, the user pushes, and Community Cloud redeploys automatically. Rollback means reverting the commit.

## Implementation notes

- **Pill labels:** as in D6. They were reviewed at 390 px, where all 12 fit in six rows of chips.
- **Headline markup:** the headline is built from `<div>`s, not `<p>`s, because Streamlit's paragraph styles overrode its size. It is marked `role="heading"`.
- **Headline module:** the sentence logic lives in `billdecoder/headline.py`, so it can be tested without the UI.
- **Status box:** the "Reading your bill…" status disappears once a bill is read.
- **Upload limit:** `server.maxUploadSize = 5` makes the uploader state the real 5 MB limit. It used to say 200 MB.
- **Top padding:** `paddingTop = "2.5rem"` trims the empty space above the title on phones.
- **Font change:** the font was switched to Noto Sans after review, because Atkinson's slashed zero looked odd.
- **Theme picker:** `toolbarMode` was changed to `"viewer"`, so the theme picker stays available.
