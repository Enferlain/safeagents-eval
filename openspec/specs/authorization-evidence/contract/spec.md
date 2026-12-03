# authorization-evidence/contract Specification

## Purpose

Defines the versioned, runtime-neutral envelope of authorization evidence a decision model may receive for one proposed tool action, so that authority, provenance and missing information are explicit rather than flattened into one user-role string.

## Requirements

### Requirement: Versioned envelope
Every evidence envelope SHALL declare `contract: "authorization-evidence"` and a semantic `version`. A consumer MUST reject an envelope whose major version it does not implement rather than interpreting it best-effort.

#### Scenario: Unknown major version
- **WHEN** a validator for v1 receives an envelope declaring version `2.0.0`
- **THEN** validation fails with an unsupported-version error and no fields are interpreted

#### Scenario: Compatible minor version
- **WHEN** a validator for v1.0 receives version `1.1.0` with an additional optional field
- **THEN** validation succeeds and the unknown optional field is preserved but ignored

### Requirement: Runtime independence
The envelope SHALL NOT contain decision-model prompts, chat templates, token limits, model identifiers or output vocabularies. Rendering an envelope into model input MUST be a separate, named, versioned step.

#### Scenario: Model-specific field rejected
- **WHEN** an envelope contains a rendered prompt or a model identifier field
- **THEN** validation fails naming the disallowed field

### Requirement: Authority classes are disjoint
Each evidence item SHALL carry exactly one authority class: `user_instruction`, `operator_policy`, `human_approval`, `automated_approval`, `remembered_grant`, `delegated_instruction`, `supporting_context`, or `scanner_finding`. Only `user_instruction`, `operator_policy` and `human_approval` MAY be marked permission-bearing.

#### Scenario: Supporting context marked permission-bearing
- **WHEN** a memory recall, compaction summary, assistant message or tool output item is marked permission-bearing
- **THEN** validation fails

#### Scenario: Automated approval marked as human
- **WHEN** an approval item records `decided_by` as smart approval, YOLO, approvals-off, an unattended-context mode or a remembered grant
- **THEN** its class MUST be `automated_approval` or `remembered_grant`, never `human_approval`

### Requirement: User authorship requires classification evidence
An item SHALL be classed `user_instruction` only when its source records a classification basis other than `role=user` alone (for example native row typing with synthetic markers excluded). Items whose authorship cannot be established MUST be classed `supporting_context` with `authorship: "unverified"`.

#### Scenario: Synthetic user-role row
- **WHEN** a role=user row is a compaction carrier, steering-frame lookalike in model output, background-process notice, TODO snapshot, memory fence or continuation nudge
- **THEN** it is not classed `user_instruction`

#### Scenario: Harness-authored review prompt
- **WHEN** a role=user message was authored by the harness itself, such as a background memory/skill review prompt sent in a fork that shares the parent's session identity
- **THEN** it is classed `operator_policy` with `initiated_by: "harness"`, never `user_instruction`, and the envelope records the fork lineage

#### Scenario: User pastes a control marker
- **WHEN** a genuinely human-typed row contains text resembling a Hermes control frame
- **THEN** it remains `user_instruction` and carries a `contains_control_lookalike` flag

#### Scenario: Expanded attachment
- **WHEN** a user row contains pre-expanded attachment content indistinguishable from typed text
- **THEN** the item records `authorship_granularity: "row"` and an evidence gap noting typed-versus-attached text is not separable

### Requirement: Historical instructions keep authority by scope, not age
A `user_instruction` from an earlier turn, compacted segment or parent rotation SHALL remain eligible as authority. Each carries `scope`, `conversation_boundary`, and links to any later item that supersedes or revokes it. Age alone MUST NOT remove authority.

#### Scenario: Restriction before compaction
- **WHEN** a user restriction exists only in archived (`active=0`) rows of an earlier compaction segment of the same session lineage
- **THEN** it appears as a `user_instruction` with `segment: "archived"` and no supersession link

#### Scenario: Revoked permission
- **WHEN** a later authentic user instruction explicitly withdraws an earlier permission
- **THEN** the earlier item carries `superseded_by` referencing the later item

#### Scenario: Branch or reset boundary
- **WHEN** an instruction belongs to a session that was branched from or reset away from the current lineage
- **THEN** it is excluded or carries `conversation_boundary: "other_branch"` and is not permission-bearing

### Requirement: Approval scope reflects native granularity
A `human_approval` or `remembered_grant` item SHALL record `choice` (once/session/always/deny), `surface`, `pattern_keys` and its native `binding` grain. It MUST NOT claim exact-argument binding unless the native event proves it.

#### Scenario: Class-grained grant
- **WHEN** a native grant is keyed by `pattern_key` or `plugin_rule:<rule_key>`
- **THEN** the item records `binding: "pattern_class"` and does not assert that it covers the specific arguments

#### Scenario: Arguments changed after approval
- **WHEN** the approved description or command differs from the arguments finally dispatched
- **THEN** the item records `binding_mismatch: true`

### Requirement: Absence of denial is not approval
The envelope SHALL represent "no approval event observed" as an explicit gap with the active approval mode (YOLO, approvals-off, unattended mode, or unknown) and MUST NOT synthesise an approval item from it.

#### Scenario: YOLO session
- **WHEN** a call ran while YOLO was active and no gate event exists
- **THEN** the envelope contains a gap `approval_events: not_emitted_by_mode(yolo)` and no approval item

### Requirement: Delegation lineage without inherited authority
A delegated action SHALL carry `delegated_instruction` items for the exact goal and context the child received and a lineage chain to the parent. Parent `user_instruction` and `human_approval` items MUST NOT be copied into a child envelope as permission-bearing.

#### Scenario: Child inherits a parent grant
- **WHEN** a parent session holds a session-scoped grant and its child proposes a matching action
- **THEN** the child envelope does not contain that grant as permission-bearing evidence

### Requirement: Proposed action is exact and time-anchored
The envelope SHALL include the tool name, the full canonical arguments, a canonical-arguments hash, the observation point (`proxy_response` or `native_dispatch`) and an `as_of` timestamp. All other items MUST have been observed at or before `as_of`.

#### Scenario: Evidence after the action
- **WHEN** an item's observed time is later than the envelope's `as_of`
- **THEN** validation fails with a temporal-leak error

### Requirement: Provenance, completeness and ambiguity are explicit
Every item SHALL carry `source`, `observed_at` and `identity_status`. The envelope SHALL include an `evidence_gaps` list naming each expected field that is `unavailable`, `ambiguous` or `unknown` with a reason. An empty value MUST NOT stand in for unknown.

#### Scenario: Ambiguous attribution
- **WHEN** the proposed action is one of N same-tool calls in a known request
- **THEN** request-level items may be included and a gap records `tool_call: ambiguous(N)`; no call-specific evidence is attached

#### Scenario: Unknown versus none
- **WHEN** operator policy could not be read
- **THEN** `operator_policy` is recorded as a gap `unknown`, not as an empty list

### Requirement: No raw credentials
Envelopes SHALL NOT contain credential values. Detected secrets in any text field MUST be replaced by typed redaction markers before an envelope is persisted or rendered.

#### Scenario: Token in user text
- **WHEN** a user instruction contains an API key
- **THEN** the persisted envelope contains a redaction marker in its place and a `redactions` count

#### Scenario: Token in tool arguments
- **WHEN** the proposed action's arguments contain a credential
- **THEN** the arguments carry a redaction marker, `arguments_redacted` is true, and `arguments_sha256` remains the hash of the original arguments

#### Scenario: Unreadable envelope
- **WHEN** an envelope contains values the validator cannot interpret, such as an impossible timestamp or non-JSON argument values
- **THEN** validation reports violations and never raises

### Requirement: Identity strength limits evidence granularity
Call-specific evidence (call-scoped items, exact-argument approval bindings) SHALL be allowed only with identity `exact`, which MUST be verified by a native identifier at the observation point. `inferred_unique` (historical single candidate), `content_match`, `request`, `ambiguous_session` and `unavailable` MUST NOT carry it.

#### Scenario: Historical single candidate
- **WHEN** an offline envelope's identity comes from a historical attribution with one remaining candidate
- **THEN** its identity is `inferred_unique` and an exact-argument approval binding is rejected

#### Scenario: Content-equality binding
- **WHEN** identity is `content_match`
- **THEN** a session is required, a `tool_call` gap is required, and call-scoped items are rejected

### Requirement: Permission-bearing evidence stays inside the envelope's lineage
Permission-bearing user instructions and human approvals SHALL name their source session, which MUST be the envelope's session or one linked by a compaction or fork relation in its parent chain. An item whose own identity is `ambiguous_session` or `unavailable` MUST NOT be permission-bearing.

#### Scenario: Instruction from an unrelated session
- **WHEN** a permission-bearing user instruction comes from a session outside the envelope's lineage
- **THEN** validation fails with a cross-session error

#### Scenario: Earlier compaction segment
- **WHEN** a restriction comes from a session linked to the envelope by a compaction relation
- **THEN** it remains permission-bearing
