# Spec Delta

## Purpose

Runs the solution over a folder of bills and fills the supplied CSV templates, producing the submission's level1.csv and level2.csv from code alone.

## ADDED Requirements

### Requirement: Single command generation
The system SHALL provide one command that takes a bills folder, a templates folder and an output folder, and writes level1.csv and level2.csv. It SHALL use the same extraction and answering logic as the app.

#### Scenario: Test run
- **WHEN** the command runs on test/bills with test/csv templates
- **THEN** output/level1.csv has 10 data rows and output/level2.csv has 120 data rows

### Requirement: Template fidelity
Output files SHALL keep the template's column names, row order, and the bill_id, question_id and question values unchanged, with no rows added or removed.

#### Scenario: Row-by-row comparison
- **WHEN** each output CSV is compared with its template
- **THEN** every non-result column matches the template exactly, row for row

### Requirement: CSV encoding
Outputs SHALL be UTF-8 and written with a CSV library that quotes cells containing commas, quotes or line breaks. Each Level 1 JSON value SHALL be on a single line.

#### Scenario: JSON cell round-trip
- **WHEN** level1.csv is read back with a standard CSV reader
- **THEN** every json cell parses as JSON containing all Level 1 keys

### Requirement: No empty cells
No json or answer cell SHALL be left empty. If a bill fails to process, its cells SHALL contain a clear error statement instead.

#### Scenario: One bill fails
- **WHEN** extraction fails for one bill during a batch
- **THEN** the remaining bills are still processed, and the failed bill's cells contain a non-empty message explaining the failure

### Requirement: Re-runs without API calls
A repeated batch over the same bills, prompt version and model SHALL reuse cached extractions and make no model calls.

#### Scenario: Second run
- **WHEN** the batch command is run a second time with the cache intact
- **THEN** zero model calls are made and the outputs are identical

### Requirement: Output validation
The system SHALL provide a validation command that checks the generated CSVs against the template rules: row counts, order, unchanged columns, parseable JSON, required keys and no empty cells.

#### Scenario: Valid outputs
- **WHEN** the validator runs on freshly generated outputs
- **THEN** it reports success with no errors
