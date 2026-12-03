# authorization-evidence/case-attribution Specification

## Purpose

Defines how a historical SafeAgents journal case is bound to native Hermes session, request and tool-call identity, and guarantees that evidence is attached only at the granularity actually established, never from a guessed session or call.

## Requirements

### Requirement: Causal request binding
A case judged at proxy time `t` SHALL bind only to a native request that started strictly before `t`, that was its session's latest request at `t`, and that contains a same-tool call proposed at or after `t`. No positive tolerance after `t` is permitted.

#### Scenario: Next request starts just after judgment
- **WHEN** a session's following request starts 0.3 s after the judgment time
- **THEN** the case binds to the earlier in-flight request, not the following one

### Requirement: Attribution status vocabulary
Each case SHALL receive exactly one status: `unique_candidate` (one candidate session, one same-tool call; an inference, never verified identity), `request` (one session and request, several same-tool calls), `ambiguous_session` (several in-flight sessions qualify), or `unavailable` (with reason, such as pre-telemetry or no candidate).

#### Scenario: Batched same-tool calls
- **WHEN** the bound request contains three same-tool calls proposed after the judgment
- **THEN** the status is `request` with candidate count 3, regardless of how many fall inside any time window

#### Scenario: Concurrent sessions
- **WHEN** two sessions each have an in-flight request with a qualifying same-tool call
- **THEN** the status is `ambiguous_session` and no session-specific evidence is attached

### Requirement: Evidence granularity follows status
Session- or turn-level evidence SHALL be attached only for `unique_candidate` and `request`. Call-level evidence SHALL NOT be attached on the strength of historical attribution; `unique_candidate` maps to contract identity `inferred_unique`. For `ambiguous_session` and `unavailable`, only case-intrinsic data (journal row, scanner signals) MAY be used.

#### Scenario: No first-candidate fallback
- **WHEN** a case is `ambiguous_session`
- **THEN** no user instructions, approvals or session metadata from any candidate are attached

### Requirement: Golden corpus regression
Attribution over the frozen 85-case corpus SHALL be pinned by case id. Any change in a case's status or bound call MUST fail the regression until the golden file is updated with a stated reason.

#### Scenario: Status change detected
- **WHEN** a code change turns case 74 from `request` into `unique_candidate`
- **THEN** the regression fails naming case 74 and both statuses

### Requirement: Read-only, metadata-only operation
Attribution SHALL open private stores read-only, never modify them, and emit only identifiers, statuses, counts and timing deltas to standard output. Argument, task or message text MUST NOT be printed.

#### Scenario: Run over the private store
- **WHEN** the attribution report runs against the live private store
- **THEN** the store's files are unchanged and the output contains no argument or message text

### Requirement: Corpus pinning against growing stores
Attribution SHALL select cases by the frozen corpus's case ids, not by the current journal length, so that journal rows appended after the freeze do not change results.

#### Scenario: Journal has grown
- **WHEN** the live journal holds 86 rows and the corpus 85
- **THEN** attribution evaluates exactly the 85 corpus ids

### Requirement: Request instances
A route row SHALL define a request instance owning the window from its start to its session's next route. An `api_request_id` reissued later in the same session MUST be treated as a separate instance, and an event SHALL be bound only to the instance whose window contains it.

#### Scenario: Reissued request id
- **WHEN** a session reuses an api_request_id 30 s after a different request
- **THEN** calls dispatched in the later instance are not candidates for a case judged in the earlier one

### Requirement: Inconsistent telemetry is never silently dropped
Events that reference a request owned by another session, a request id no route records, or fall outside their request instance's window SHALL either compete as candidates or be excluded by dispatch-window reasoning, and SHALL be counted in the report's telemetry anomalies.

#### Scenario: Session does not own the referenced request
- **WHEN** an event of session B names a request recorded for session A
- **THEN** the event competes as an unanchored call, so a case it could match is `ambiguous_session`, and a `session_request_mismatch` anomaly is counted
