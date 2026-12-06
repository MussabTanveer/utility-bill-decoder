# Spec Delta

## Purpose

Keeps personal identifiers out of every output the system produces and makes clear to users what happens to their bill image.

## ADDED Requirements

### Requirement: No identifier fields
The structured record requested from the model SHALL contain no field intended for names, addresses, CNIC, account, reference, consumer, meter, contract or payment-ID numbers, and the extraction instructions SHALL tell the model not to transcribe them.

#### Scenario: Schema inspection
- **WHEN** the extraction schema is inspected
- **THEN** none of its fields is designed to hold a personal identifier

### Requirement: Output scrubbing
Every extracted string value and every answer SHALL be checked against identifier patterns (CNIC format, digit runs of 10 or more, phone numbers, latitude/longitude pairs, meter-ID patterns), and any match SHALL be removed before the value is shown or written.

#### Scenario: GPS coordinates in model output
- **WHEN** a model-produced string contains "31.510371 74.275720"
- **THEN** the coordinates are removed before the value is displayed or written to CSV

#### Scenario: Amounts preserved
- **WHEN** an answer contains amounts such as "PKR 8,567" or dates such as "2026-09-28"
- **THEN** the scrubber leaves them unchanged

### Requirement: Outputs free of identifiers
The generated level1.csv and level2.csv SHALL contain no personal identifiers.

#### Scenario: Output scan
- **WHEN** both generated CSVs are scanned with the identifier patterns
- **THEN** there are zero matches

### Requirement: No raw image persistence
The system SHALL NOT write uploaded bill images to the cache or to logs, and SHALL NOT log image bytes. Only the non-identifying extracted facts may be cached.

#### Scenario: After an app upload
- **WHEN** a user uploads a bill in the app and processing finishes
- **THEN** no copy of the image exists in the cache directory or logs

### Requirement: Session isolation
In the app, one visitor's bill facts and answers SHALL NOT be shown to another visitor.

#### Scenario: Two sessions
- **WHEN** two users upload different bills in separate sessions
- **THEN** each sees only their own bill's details and answers

### Requirement: Disclosure
The app and README SHALL state that the bill image is sent, as uploaded, to Google's Gemini API, and that free-tier data may be used by Google to improve its products.

#### Scenario: Notice beside uploader
- **WHEN** a user opens the upload screen
- **THEN** the privacy notice is visible before they upload
