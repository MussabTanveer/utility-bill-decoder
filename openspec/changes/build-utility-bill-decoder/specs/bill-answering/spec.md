# Spec Delta

## Purpose

Answers customer questions about a single bill in plain English, using only facts read from that bill, with numbers computed by code and estimates and interpretations made explicit.

## ADDED Requirements

### Requirement: Grounded in bill facts only
Answers SHALL use only the facts extracted from the bill and values computed from them. They SHALL NOT use outside tariff, rate or regional information.

#### Scenario: Off-bill question
- **WHEN** a user asks "What will the tariff rate in Karachi be next year?"
- **THEN** the answer states the bill does not contain that information and gives no outside figure

### Requirement: Deterministic numbers
Every number in an answer that is derived (sum, average, difference, count, percentage, forecast) SHALL be computed by code from the bill facts, not by the language model.

#### Scenario: Average units
- **WHEN** the history has 12 months totalling 2,064 units
- **THEN** the answer reports an average of 172 units and shows the inputs and method

#### Scenario: Months above threshold
- **WHEN** the KESC_0008 history is asked "How many months in my history went above 200 units?"
- **THEN** the answer reports two months, July 2025 (239) and August 2025 (203), matching Guide §6.2

### Requirement: Template questions answered for every bill
The system SHALL produce an answer for each of the 12 template questions (Q1–Q12) for every bill without a language-model call, using calculators and answer templates.

#### Scenario: Batch answers without LLM
- **WHEN** Level 2 answers are generated for a bill whose facts are cached
- **THEN** all 12 answers are produced with zero model calls

#### Scenario: Tax share
- **WHEN** KESC_0008 is asked "How much of my bill is taxes?"
- **THEN** the answer gives PKR 569.62 of PKR 3,430.24 (about 16.6%), cites the printed 16.61% split, and lists sales tax, electricity duty and MUCT amounts

### Requirement: Estimates labelled
Any forecast or hypothetical value SHALL be labelled as an estimate and state how it was calculated.

#### Scenario: Next-month forecast
- **WHEN** Q10 asks for expected units next month
- **THEN** the answer contains the word "estimate" and names its method (for example, the same month last year and the 12-month average)

#### Scenario: Same-units bill estimate
- **WHEN** Q12 asks what the bill would be for the same units as last month
- **THEN** the answer is labelled an estimate, derived from the bill's own effective cost per unit, with no outside tariff

### Requirement: Interpretation stated
When a question has more than one reasonable meaning, the answer SHALL state the interpretation used, or answer under each.

#### Scenario: "Last month" ambiguity
- **WHEN** Q12 refers to "last month"
- **THEN** the answer states whether it used the current billed month or the previous history month

### Requirement: Missing data stated
When the bill does not show a value a question needs, the answer SHALL say what is missing instead of guessing, and SHALL answer from whatever partial data is available.

#### Scenario: KE payment history
- **WHEN** Q8 asks about payments over 12 months on a KE bill showing only 3 payment months
- **THEN** the answer states that only 3 months of payments are shown and that 12 months cannot be confirmed

#### Scenario: Season months absent
- **WHEN** Q7 compares June–August with December–February and some of those months are absent from the history
- **THEN** the answer names the months used and the months missing

### Requirement: Free-form questions via tool calling
Questions not among the templates SHALL be answered by the language model, which chooses from the calculators exposed as tools over the bill facts. The final answer SHALL contain only numbers present in the facts or returned by the tools.

#### Scenario: Free-form numeric question
- **WHEN** a user asks "How much more did I pay in July than in March?"
- **THEN** the model calls a calculator tool and the answer's difference matches the tool's result

#### Scenario: Ungrounded number detected
- **WHEN** a generated free-form answer contains a number not found in the facts or tool results
- **THEN** the system does not show that answer as-is, and instead regenerates it once or returns a fallback stating the question could not be answered reliably

### Requirement: English answers
Answers SHALL be written in English, even when the relevant bill text is in Urdu.

#### Scenario: Urdu-sourced fact
- **WHEN** an answer uses the FPA month read from an Urdu note
- **THEN** the answer states the month in English
