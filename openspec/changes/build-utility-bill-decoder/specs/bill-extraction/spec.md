# Spec Delta

## Purpose

Turns a K-Electric, LESCO or IESCO bill image into a validated, non-identifying structured record: the Level 1 fields plus the history and extras needed to answer questions.

## ADDED Requirements

### Requirement: Accepted bill inputs
The system SHALL accept PNG and JPEG bill images, including scanned renders, screenshots and tilted phone photos, and SHALL correct EXIF orientation before extraction.

#### Scenario: Tilted phone photo
- **WHEN** a phone photo of a LESCO bill taken at an angle is submitted
- **THEN** extraction completes and returns a record with provider LESCO

#### Scenario: Unsupported file
- **WHEN** a file that is not a decodable PNG or JPEG image is submitted
- **THEN** the system rejects it with an "unreadable image" error and makes no model call

### Requirement: Readability gate
The system SHALL reject images that are blank or too blurred to read, using a local check before any model call, and SHALL also reject images the model reports as not being a readable electricity bill.

#### Scenario: Blank image
- **WHEN** a uniformly blank or heavily blurred image is submitted
- **THEN** the system returns an "unreadable image" error without calling the model

#### Scenario: Not a bill
- **WHEN** a clear photo that is not an electricity bill is submitted
- **THEN** the system returns an "unreadable image" error stating the image does not appear to be a supported bill

### Requirement: Complete Level 1 record
For every successfully read bill, the system SHALL return a JSON object containing every Level 1 field defined in the Participant Guide §5.1, with numbers as JSON numbers, dates as YYYY-MM-DD, bill_month as YYYY-MM, and null for any value not printed, blank, grey-boxed or unreadable.

#### Scenario: All keys present
- **WHEN** a bill is extracted
- **THEN** the JSON contains all 20 Level 1 keys, even those whose value is null

#### Scenario: Grey-boxed value
- **WHEN** a field's value on the bill is covered by a grey box
- **THEN** that field is null rather than a guessed value

#### Scenario: Provider naming
- **WHEN** a K-Electric bill (file prefix KESC) is extracted
- **THEN** provider is "KE"

### Requirement: Values as printed
The system SHALL report amounts and readings as printed, without recalculating, rounding or correcting them. It SHALL remove currency labels and thousands separators, and SHALL record credits (CR) and subsidies as negative numbers.

#### Scenario: Comma-separated amount
- **WHEN** the bill prints "Rs. 19,964"
- **THEN** the value is 19964

#### Scenario: Credit amount
- **WHEN** the bill prints "38209CR"
- **THEN** the value is -38209

#### Scenario: Subsidy printed without sign
- **WHEN** a LESCO bill prints "Subsidies 566"
- **THEN** the charges list contains a subsidy entry with amount -566

#### Scenario: Printed totals disagree with line items
- **WHEN** printed line items do not sum to the printed subtotal
- **THEN** both the line items and the subtotal are reported as printed, and neither is altered

### Requirement: Charge and tax classification
The system SHALL emit one charges entry per non-blank, non-zero line in the charges section and one taxes entry per line in the tax section, classified by the section the line appears in and typed per Guide §5.4. Repeated types SHALL remain separate entries.

#### Scenario: KE itemised table
- **WHEN** a KE bill lists Fixed, two Variable slab lines, UQA, FCA, PHL, ED, GST and MUCT
- **THEN** charges contain fixed, energy, energy, quarterly_adjustment, fpa and surcharge entries, and taxes contain electricity_duty, gst and municipal_tax entries

#### Scenario: Combined tax only
- **WHEN** a LESCO or IESCO bill prints only a single "Taxes" amount
- **THEN** taxes is [] and total_taxes is that printed amount

#### Scenario: Zero line skipped
- **WHEN** a charge line is printed as 0
- **THEN** no entry is emitted for it

### Requirement: Late payment amount
payable_after_due_date SHALL be the highest of the late-payment amounts printed on the bill.

#### Scenario: Two late tiers
- **WHEN** the bill prints "Till 01-OCT 8,906" and "After 01-OCT 9,245"
- **THEN** payable_after_due_date is 9245

### Requirement: Bill facts for answering
Alongside Level 1, extraction SHALL capture the facts printed on the bill that answers rely on: the monthly history (month, units, bill amount, payment where printed), the FPA/FCA reference month (including when it appears only in Urdu text), late-payment surcharge amounts, any printed energy/tax percentage split, and net-metering indicators (export/import readings or labels).

#### Scenario: FPA month from Urdu note
- **WHEN** a LESCO bill states the FPA month only in an Urdu sentence (e.g. July 26)
- **THEN** the bill facts record the FPA month as 2026-07

#### Scenario: Short KE history
- **WHEN** a KE bill prints only 3 months of payment history
- **THEN** the bill facts contain exactly those 3 payment entries and no invented months

### Requirement: Extraction caching
The system SHALL cache extraction results keyed by a hash of the image bytes and the extraction prompt/model version, so the same bill is not re-sent to the model.

#### Scenario: Re-run uses cache
- **WHEN** the same image is extracted twice with the same prompt version and model
- **THEN** the second extraction makes no model call and returns the identical record
