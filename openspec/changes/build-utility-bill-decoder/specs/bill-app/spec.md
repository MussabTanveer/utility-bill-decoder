# Spec Delta

## Purpose

Gives a person a web interface to upload their bill, read its extracted details, and ask questions about it, with clear messages when something goes wrong.

## ADDED Requirements

### Requirement: Upload and preview
The app SHALL let a user select or upload a PNG or JPEG bill image, including from a phone's camera or gallery, and SHALL display the image on screen.

#### Scenario: Upload a bill
- **WHEN** a user uploads train/bills/KESC_0008.png
- **THEN** the image is displayed and processing begins with a visible progress indicator

### Requirement: Extracted details display
The app SHALL show the Level 1 fields in a readable layout: summary amounts (payable, due date, units, current bill), dates, readings, and tables of charges and taxes. Null values SHALL be shown as "Not shown on bill".

#### Scenario: Details after extraction
- **WHEN** extraction completes for a bill
- **THEN** the summary, dates, readings, charges table and taxes table are visible

#### Scenario: Null field
- **WHEN** arrears is null for the bill
- **THEN** the arrears field shows "Not shown on bill"

### Requirement: Ask questions
The app SHALL let a user type a question about the uploaded bill and see a Level 2-style answer, and SHALL offer the template questions as suggestions.

#### Scenario: Free-form question
- **WHEN** a user asks "How much of my bill is taxes?"
- **THEN** a grounded answer is displayed below the question

#### Scenario: Suggested question
- **WHEN** a user taps a suggested question
- **THEN** its answer is displayed

### Requirement: Generate results from the app environment
Results generation SHALL be available as a command, and additionally as an app control that is shown only when explicitly enabled by configuration.

#### Scenario: Batch control disabled by default
- **WHEN** the app runs without the batch option enabled
- **THEN** no control for generating CSVs from a folder is shown

#### Scenario: Batch control enabled
- **WHEN** the batch option is enabled and the user starts generation on a bills folder
- **THEN** level1.csv and level2.csv are written and the app reports where

### Requirement: Clear error handling
The app SHALL show a readable message with a suggested next step, and no stack trace, for: unreadable image, missing API key, invalid model name or model error, and quota exhaustion.

#### Scenario: Missing API key
- **WHEN** the app starts without an API key configured
- **THEN** it shows a message naming the missing setting and how to provide it

#### Scenario: Garbage image
- **WHEN** a user uploads a corrupt or non-bill image
- **THEN** the app shows an "unreadable image" message and asks for a clearer photo

#### Scenario: Quota exhausted
- **WHEN** the model returns a rate-limit or quota error after retries
- **THEN** the app shows that the free quota is reached and to try again later

### Requirement: Usage limits
The app SHALL limit the number of bills and questions per session (configurable) and SHALL reject uploads larger than 5 MB.

#### Scenario: Session limit reached
- **WHEN** a user exceeds the configured number of questions in a session
- **THEN** the app declines further questions with a clear message

### Requirement: Line-item explanations
The app SHALL explain each charge and tax line of the uploaded bill in plain language, showing the line's label and amount, and SHALL let the user switch the explanations between English and Urdu.

#### Scenario: English explanation
- **WHEN** a KE bill with an FCA line is displayed
- **THEN** that line shows a plain-English explanation of fuel cost adjustment alongside its amount

#### Scenario: Switch to Urdu
- **WHEN** the user selects Urdu for explanations
- **THEN** every line-item explanation is shown in Urdu, with amounts unchanged

#### Scenario: Unrecognised line
- **WHEN** a line's type is "other" or "other_tax"
- **THEN** a generic explanation for that category is shown rather than an invented one

### Requirement: Consumption history chart
The app SHALL show a chart of the consumption history printed on the bill, by month, with the current month distinguished.

#### Scenario: 12-month history
- **WHEN** a LESCO bill with 12 history months is displayed
- **THEN** a chart shows 12 monthly unit values plus the current month

#### Scenario: Short history
- **WHEN** a bill prints fewer months
- **THEN** the chart shows only the printed months and does not fill in missing ones

### Requirement: Two-bill comparison
The app SHALL let a user add a second bill and see the two side by side, with key amounts and units and their differences computed from the extracted values.

#### Scenario: Compare two bills
- **WHEN** a user uploads two bills for comparison
- **THEN** a side-by-side view shows bill month, units, current bill, payable, total charges and total taxes for each, with the difference for each row

#### Scenario: Field missing on one bill
- **WHEN** a value is null on one of the bills
- **THEN** that cell shows "Not shown on bill" and no difference is computed for that row

### Requirement: Narrow-screen usability
The app SHALL remain usable at phone widths (360–390 px): the upload, details and question flow SHALL complete without horizontal page scroll or clipped controls.

#### Scenario: Phone viewport
- **WHEN** the app is used at a 390x844 viewport
- **THEN** upload, details and an answer are all reachable and readable without horizontal page scrolling
