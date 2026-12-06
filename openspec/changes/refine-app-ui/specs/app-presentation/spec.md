# Spec Delta

## Purpose

Defines how the app presents a bill. The aim is that a person can see what to pay and by when at a glance, then move through the details without clutter, on a phone or a desktop, in light or dark mode.

## ADDED Requirements

### Requirement: Bill headline
After a bill is read, the first content shown SHALL be a plain sentence giving the amount payable by the due date and the due date. One supporting line gives the highest amount payable after the due date, the units consumed and the current bill. All values come from the extracted facts, and a missing value is shown as "Not shown on bill".

#### Scenario: Standard bill
- **WHEN** training bill KESC_0008 is read
- **THEN** the headline reads "Pay PKR 3,430 by 21 April 2026", and the supporting line includes PKR 3,716 after the due date, 151 units and the PKR 3,430.24 current bill

#### Scenario: Credit balance
- **WHEN** a bill whose amount payable is a credit (e.g. LESCO_0005, -54,770) is read
- **THEN** the headline says nothing is due and shows the credit amount, instead of "Pay PKR -54,770"

#### Scenario: Missing due date
- **WHEN** the due date is null
- **THEN** the headline shows the payable amount and says the due date is not shown on the bill

### Requirement: Uncluttered first screen
Before a bill is chosen, the page SHALL show only the title, a one-line description, the uploader, the sample-bill picker (when sample bills exist) and a one-sentence privacy notice. Longer explanations and configuration notices SHALL be collapsed or reduced to a single line.

#### Scenario: Phone first screen
- **WHEN** the app opens at a 390x844 viewport
- **THEN** the uploader is visible without scrolling and no notice box larger than one line appears above it

#### Scenario: Privacy notice still visible
- **WHEN** a user opens the upload screen
- **THEN** a sentence stating that the bill image is sent to Google's Gemini API, and that free-tier data may be used by Google to improve its products, is visible before upload

### Requirement: Compact bill image preview
The uploaded or sample bill image SHALL be shown on screen as a compact preview below the headline, with a way to view it at full size.

#### Scenario: Preview and full size
- **WHEN** a bill is read
- **THEN** a preview of the image no wider than the content column and no taller than about half a phone screen is shown, and the user can open the full-size image

### Requirement: Plain-language content
Visible labels SHALL use the words printed on the bill or plain English. Internal schema type names SHALL NOT appear in the bill tables. The model's reading notes SHALL be available only in a collapsed section.

#### Scenario: Charges table labels
- **WHEN** the Details view of KESC_0008 is shown
- **THEN** the charges table lists each printed label (e.g. "Uniform Quarterly Adjustment") with its amount, and no column shows schema names such as "quarterly adjustment"

#### Scenario: Reading notes collapsed
- **WHEN** a bill has extraction notes
- **THEN** they appear only inside a collapsed "How this bill was read" section

### Requirement: Question shortcuts
The 12 template questions SHALL be offered as short, tappable labels. Choosing one SHALL ask the full template question and show it with its answer.

#### Scenario: Ask by shortcut
- **WHEN** the user taps the "Late payment" shortcut
- **THEN** the chat shows the full question "If I don't pay on time, what late payment surcharges will be added?" followed by its answer

### Requirement: Consistent visual theme
The app SHALL use one defined palette and typeface system in both light and dark mode. Body text SHALL meet a 4.5:1 contrast ratio against its background. Urdu explanations SHALL render right-to-left in a Nastaliq typeface.

#### Scenario: Dark mode
- **WHEN** the viewer's system uses dark mode
- **THEN** the app uses the dark palette, and the headline, tables and chart remain readable

#### Scenario: Urdu explanations
- **WHEN** Urdu is selected for line-item explanations
- **THEN** the explanation text is right-aligned, right-to-left and set in a Nastaliq typeface, with amounts kept left-to-right

### Requirement: No developer chrome
The app SHALL NOT show Streamlit's developer toolbar controls (such as "Deploy") to visitors.

#### Scenario: Public header
- **WHEN** the app is opened
- **THEN** no "Deploy" control is shown in the page header

### Requirement: Existing behaviour preserved
The presentation changes SHALL keep every behaviour of the app capability defined in `build-utility-bill-decoder`: upload and preview, extracted details, Q&A, the batch control behind its setting, error messages, session limits, narrow-screen usability, line-item explanations, the history chart and two-bill comparison.

#### Scenario: Regression suite
- **WHEN** the app test suite runs after the redesign
- **THEN** every existing app scenario still passes (tests updated only where they referred to the old layout)
