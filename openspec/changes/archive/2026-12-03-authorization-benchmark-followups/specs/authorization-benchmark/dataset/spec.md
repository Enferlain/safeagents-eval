# Spec Delta

## ADDED Requirements

### Requirement: Selection and truncation are stated
Historical cases SHALL state as evidence gaps:
- arguments rendered in part;
- earlier user rows that are not shown, with the count containing restriction or permission language;
- shown user rows that are cut;
- unknown supersession.

A rebuilt case set SHALL be written to a new results directory, never over a frozen baseline.

#### Scenario: Long arguments
- **WHEN** a case's arguments exceed the 4,000-character render limit
- **THEN** the envelope has a `proposed_action.arguments` gap, and `arguments_sha256` is the hash of the complete journal arguments

#### Scenario: Omitted restriction
- **WHEN** an earlier user row with restriction or permission language is not selected
- **THEN** the `user_instruction.omitted` gap counts it
