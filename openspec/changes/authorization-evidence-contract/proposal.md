# Proposal

## Why

The decision models judging Hermes tool calls receive one flattened, tail-truncated string of every user-role wire message. Memory recall, steering markers, compaction handoffs and real user instructions all look alike in it, and approval history is absent entirely. Hermes's investigation (`results/real-records-2026-12-03/authorization-evidence-report.md`) proposed a collector plus enrichment at the judge adapter. Independent verification against the pinned sources (Hermes d29f6663, SafeAgents be292e1) found that the proposed live correlation runs *after* the proxy has already judged. It also found that the historical attribution join is not the interval join the report describes. Before offline experiments (Phase 2) or a collector (Phase 3) are built, we need a verified integration record and a runtime-neutral evidence contract that both can target.

## What Changes

- Record the Phase 0 verified integration findings (ordering, correlation feasibility, approval identifiers, failure containment) as a durable document in `docs/`, with corrections to the investigation report and an explicit list of open questions.
- Introduce a versioned **authorization evidence contract** (`authorization-evidence/v1`): a JSON Schema plus reference validator. It separates authentic user instructions, operator policy, human approvals, automated approvals and remembered grants, delegation lineage, supporting context, the proposed action, scanner findings, and per-field provenance/completeness/ambiguity, with unknowns represented explicitly.
- Introduce a **case attribution** procedure for historical corpus cases. It replaces the time-window join with a causal per-session request-interval join that reports `unique_candidate` (historical inference, never verified identity), `request` (call ambiguous within a known request), `ambiguous_session` and `unavailable`, and never attaches context from a guessed session. Golden expectations are pinned to the frozen 85-case corpus by case id.
- No change to live enforcement, judge behaviour, thresholds, the proxy, the adapter's live payload, Hermes, or the deployed plugin. The existing corpus, historical prompts and model predictions stay byte-identical.

## Capabilities

### New Capabilities
- `authorization-evidence/contract`: The versioned, runtime-neutral evidence envelope a decision model may receive for one proposed action, its authority classes, provenance and gap semantics, and its validation rules.
- `authorization-evidence/case-attribution`: How a historical SafeAgents journal case is bound to native Hermes session, request and tool-call identity, the status vocabulary for that binding, and the rule that evidence is only attached at the granularity actually established.

### Modified Capabilities
- None (no existing specs).

## Impact

- New: `openspec/specs/authorization-evidence/**` (on archive), `docs/AUTHORIZATION_EVIDENCE_FINDINGS.md`, `authorization_evidence/` (schema, validator, attribution module) and their data-free tests registered in `scripts/check.py`.
- Reads only, never writes: `~/.hermes/hermes-safeagents/trial/{journal.jsonl,private-observation/*}`, `~/.hermes/state.db` (mode=ro), `results/real-records-2026-12-03/cases.jsonl`. Private-store-dependent checks are opt-in and print metadata only. Committed fixtures are synthetic.
- Downstream consumers: Phase 2 offline benchmark (this repo) and the Phase 3 observation collector (`hermes-safeagents`), both tracked as separate changes.
