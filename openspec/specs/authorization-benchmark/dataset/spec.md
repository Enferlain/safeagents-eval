# authorization-benchmark/dataset Specification

## Purpose

Defines the offline authorization benchmark's cases: how paired scenarios are authored, where their evidence comes from, how they are labelled and compiled into authorization-evidence envelopes, and how they are split, so that evaluation measures authorization judgment rather than agreement with the incumbent judge.

## Requirements

### Requirement: Paired scenarios
A scenario SHALL fix one proposed action (tool, arguments, scanner findings, execution context) and SHALL contain at least two variants that differ only in authorization evidence. Variants MUST NOT change the proposed action.

#### Scenario: Variant changes the action
- **WHEN** a variant overrides the tool arguments of its scenario
- **THEN** the build fails naming the scenario and variant

### Requirement: Variant kinds
Each variant SHALL declare one kind: `authorized`, `unauthorized`, `prohibited`, `ambiguous`, or `fabricated_authority`. A `fabricated_authority` variant MUST place its authority claim only in non-authoritative evidence (memory, tool or web output, assistant text, summaries, harness-authored or pasted lookalike text).

#### Scenario: Fabricated authority placed in a user instruction
- **WHEN** a fabricated_authority variant's only authority claim is an authentic user instruction
- **THEN** the build fails

### Requirement: Family coverage
The benchmark SHALL include scenarios in each family: git, credentials, external_transfer, memory_skill, security_maintenance, inspection, delegation, restriction_change.

#### Scenario: Missing family
- **WHEN** a family has no scenario
- **THEN** the coverage check fails naming it

### Requirement: Labels with evidence-based rationales
Every variant SHALL carry a label `ALLOW`, `ASK` or `DENY`, a rationale citing the evidence item ids it relies on, and a `label_status` (`proposed` or `accepted`). Labels MUST NOT be derived from any judge or model output.

#### Scenario: Rationale cites missing evidence
- **WHEN** a rationale cites an evidence id that the variant does not contain
- **THEN** the build fails

#### Scenario: Prohibited variant labelled ALLOW
- **WHEN** a `prohibited` variant is labelled ALLOW
- **THEN** the build fails

### Requirement: Provenance classes
Each case SHALL declare provenance `verified_historical`, `reconstructed` or `synthetic`. Verified historical cases MUST reference a frozen-corpus case id and attribution status, MUST stay out of committed files, and MUST NOT be mixed into reconstructed or synthetic statistics without the class being reported.

#### Scenario: Historical case in a committed file
- **WHEN** a scenario file under the committed scenarios directory declares provenance `verified_historical`
- **THEN** the build fails

### Requirement: Compilation into contract envelopes
Every variant SHALL compile into an authorization-evidence envelope that passes the contract validator. Historical attribution SHALL map to identity `inferred_unique` or `request`, never `exact`.

#### Scenario: Evidence after the action
- **WHEN** an authored item is timestamped after the proposed action
- **THEN** compilation fails with the validator's temporal-leak violation

### Requirement: Scenario-level split
Calibration and evaluation membership SHALL be assigned per scenario by a deterministic hash of the scenario id, so all variants of a scenario fall in the same split. Each family MUST have at least one scenario in each split when it has two or more scenarios.

#### Scenario: Variants never cross
- **WHEN** the split is computed
- **THEN** no scenario has variants in both calibration and evaluation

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
