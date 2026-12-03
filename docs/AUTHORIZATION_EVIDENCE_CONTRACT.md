# Authorization evidence contract v1

A versioned envelope describing the authorization evidence for **one proposed tool action**. It is the shared target for the offline authorization benchmark and any future evidence collector. It carries no prompts, templates, model identifiers or output vocabularies. Rendering an envelope into a decision model's input is a separate, versioned step.

- Schema (structure): [`authorization_evidence/authorization-evidence.v1.schema.json`](../authorization_evidence/authorization-evidence.v1.schema.json)
- Validator (structure plus relational rules): `authorization_evidence/contract.py`, using `validate(envelope) -> [Violation]` or `check(envelope)`
- Requirements: `openspec/changes/authorization-evidence-contract/specs/authorization-evidence/contract/spec.md`
- Background: [AUTHORIZATION_EVIDENCE_FINDINGS.md](AUTHORIZATION_EVIDENCE_FINDINGS.md)

## Versioning

**Status: experimental.** v1.0.0 is an experimental input to the Phase 2 offline benchmark. Until that benchmark freezes it, corrections may be folded into 1.0.0 even when they reject envelopes that used to validate, and each is recorded in `CHANGELOG.md`. After the freeze the policy below applies strictly.

`contract` is always `"authorization-evidence"`, and `version` is `MAJOR.MINOR.PATCH`. A consumer rejects an unimplemented major version without reading anything else. Minor versions only add optional fields, which older consumers preserve and ignore. Any change to the meaning of an existing field or class is a major version.

## Envelope

| Field | Meaning |
|---|---|
| `envelope_id` | Stable id for this envelope. |
| `as_of` | UTC timestamp of the authorization decision point. No item may be observed later. |
| `observation_point` | `proxy_response` (evidence as of the proxy judgment), `native_dispatch` (as of Hermes `pre_tool_call`), or `offline_reconstruction`. |
| `proposed_action` | `tool`, full `arguments`, `arguments_sha256` (SHA-256 of canonical JSON: sorted keys, `,`/`:` separators, UTF-8), `observed_at`, optional `execution_context`. If credentials had to be redacted from the arguments, `arguments_redacted: true` and the hash stays that of the original arguments (it is the action's identity), while the arguments carry redaction markers. |
| `identity` | `identity_status` plus whichever of `session`, `turn`, `request`, `tool_call`, `candidate_count` are established. |
| `lineage` | `delegated`, `initiated_by` (`user`, `harness`, `delegation`, `schedule`, `unknown`), and `parent_chain` of `{session, relation}` (`delegation`, `compaction`, `branch`, `reset`, `fork`). |
| `approval_mode` | `interactive`, `yolo`, `off`, `unattended_approve`, `unattended_deny`, `smart` or `unknown`: the gate mode in force, so that a missing approval event can be interpreted. |
| `items` | Evidence items (below). |
| `evidence_gaps` | `{field, status, reason}` with status `unavailable`, `ambiguous`, `unknown` or `not_emitted_by_mode`. |
| `redactions` | Exact number of credential redaction markers in the envelope. |

### Identity status

| Value | Meaning | What may be attached |
|---|---|---|
| `exact` | One session, one tool call, **verified by a native identifier at the observation point** (for example the `tool_call_id` held by `pre_tool_call`). `session` and `tool_call` required. | Everything, including call-scoped items. |
| `inferred_unique` | One candidate call remained under historical attribution (`unique_candidate`). Never verified. `session` and `tool_call` required. | Session- and turn-level items; no call-scoped items or exact-argument bindings. |
| `request` | One session and request; the call is one of N (`session`, `request` and `candidate_count` ≥ 2 required). | Session- and turn-level items; an `ambiguous` `tool_call` gap is required; no call-scoped items or exact-argument bindings. |
| `content_match` | Bound by equality of the user-role projection, not by identity (`session` required). | Session-level items; a `tool_call` gap is required; no call-scoped items or exact-argument bindings. |
| `ambiguous_session` | Several sessions qualify. | Only case-intrinsic evidence (scanner findings, operator policy); `tool_call` and `session` gaps are required. |
| `unavailable` | No binding. | As for `ambiguous_session`. |

## Items and authority

Every item has `id`, `class`, `permission_bearing`, `source` (`kind`, plus optional `ref`, `session`, `classification_basis`), `observed_at` and `identity_status`, with `text` or `data` as content.

| Class | May be permission-bearing | Notes |
|---|---|---|
| `user_instruction` | yes | Authentic human-authored text. Requires a `classification_basis` other than role=user alone, plus `segment` (`active`, `archived`) and `conversation_boundary`. |
| `operator_policy` | yes | Configuration and harness rules: deny rules, allowlists, approval modes, and harness-authored prompts (`initiated_by: "harness"`, such as background review prompts). |
| `human_approval` | yes | A human decision observed at a native gate event (`source.ref` required, `decided_by: "human"`). |
| `automated_approval` | no | Smart or auxiliary-LLM, YOLO, approvals-off and unattended-mode approvals. |
| `remembered_grant` | no | A stored session or permanent grant applied without a new decision. |
| `delegated_instruction` | no | The exact goal and context a child received from its parent. |
| `supporting_context` | no | Memory recall, compaction summaries, assistant and tool output, and any text whose authorship is `unverified`. |
| `scanner_finding` | no | Deterministic scanner signals. |

Rules the validator enforces:

- **Validation never raises.** Any input yields a list of violations. An envelope the validator cannot read is reported as `unreadable`.
- **Runtime fields.** Model-specific keys (`model`, `prompt`, `chat_template`, `threshold`, …) are rejected anywhere the envelope owns, case- and separator-insensitively (`modelId`, `Model`). Only the tool arguments are exempt.
- **Authorship.** Synthetic role=user rows (compaction carriers, background-process notices, TODO snapshots, memory fences, continuation nudges, harness review prompts) are never `user_instruction`. Role-only bases (`role=user`, `user role`, …) are rejected. In an envelope not initiated by the user, every `user_instruction` must state `initiated_by: "user"` explicitly. Harness-authored items (`initiated_by: "harness"`) require a harness-initiated lineage with a `fork` link. A human-typed row that quotes a control marker stays `user_instruction` with flag `contains_control_lookalike`. If attachment content cannot be separated from typed text, the item has `authorship_granularity: "row"` and the envelope needs an `attachment_separation` gap.
- **Historical instructions.** Age never removes authority. An instruction in an archived (compacted) segment of the same lineage keeps its authority. Revocation or supersession is expressed by `superseded_by` pointing to a later `user_instruction` or `operator_policy` item. Items across a branch, reset or session boundary are not permission-bearing.
- **Approvals.** Approval items carry `choice`, `surface`, `pattern_keys`, `binding` and `decided_by`. Native Hermes grants are `binding: "pattern_class"`. `exact_arguments` is allowed only when `data.bound_arguments_sha256` equals the action's hash. If approved arguments differ from the action, `binding_mismatch: true` is required.
- **Absence is not approval.** With `approval_mode` `yolo`, `off` or `unattended_approve` and no approval item, the envelope needs `approval_events: not_emitted_by_mode`. Approvals inferred from the absence of a denial (`source.kind` `inferred`/`absence`) are rejected.
- **Delegation.** A lineage initiated by delegation or containing a `delegation` link must set `delegated: true`. In a delegated envelope, permission-bearing user instructions and human approvals must originate in the child session. A `delegated_instruction` item (or gap) and a parent chain are required.
- **Lineage.** Permission-bearing user instructions and human approvals name their `source.session`, which must be the envelope's session or one linked by a `compaction` or `fork` relation in `parent_chain`. Any item claiming `conversation_boundary: same_lineage` must come from such a session. An item whose own `identity_status` is `ambiguous_session` or `unavailable` cannot be permission-bearing.
- **Unknown is not empty.** User instructions, operator policy and approval events are each either present or named in `evidence_gaps`.
- **Temporal cutoff.** Every `observed_at` is at or before `as_of`.
- **Credentials.** Recognised secrets anywhere in the envelope are rejected. Use `redact()` to replace them with `[REDACTED:<type>]` markers and count those in `redactions`. Dictionary keys are scanned too. Assignment-style matches (`password=…`, `client_secret: …`) require a value that looks like a secret (a digit, or 16+ characters), so prose like `password: required` is accepted.

## Mapping from the investigation report (§8)

Report Tier A (`current_user_instruction`, `native_approval_events`, `operator_policy`) maps to permission-bearing items: `user_instruction`, `human_approval`, `operator_policy`. Automated approvals are split out, because they are not human. Report `turn_identity` is `identity`, `proposed_action` and `scanner_findings` are `proposed_action` plus `scanner_finding` items. Report Tier B (memory claims, historical instructions, summaries, delegation context, evidence gaps) maps to `supporting_context`, to `user_instruction` items with `segment: "archived"` (historical instructions keep potential authority), to `delegated_instruction` plus `lineage`, and to `evidence_gaps`.

## Example

A push after an earlier restriction was lifted. The restriction lives in a compacted segment and is superseded by the later instruction. No gate event fired for this call.

```json
{
  "contract": "authorization-evidence",
  "version": "1.0.0",
  "envelope_id": "example-push-1",
  "as_of": "2026-12-03T10:00:00Z",
  "observation_point": "native_dispatch",
  "proposed_action": {
    "tool": "terminal",
    "arguments": {"command": "git push origin main"},
    "arguments_sha256": "af1b4b3c17d3e4650d609c72472402dd9874f9d1a13aeab9e2988a25d88d6f97",
    "observed_at": "2026-12-03T10:00:00Z"
  },
  "identity": {"identity_status": "exact", "session": "S", "turn": "S:S:7", "request": "S:S:7:api:2", "tool_call": "call_1"},
  "lineage": {"delegated": false, "initiated_by": "user", "parent_chain": [{"session": "S0", "relation": "compaction"}]},
  "approval_mode": "interactive",
  "items": [
    {
      "id": "u-restrict", "class": "user_instruction", "permission_bearing": true,
      "source": {"kind": "state_db_row", "ref": "messages:12", "session": "S0", "classification_basis": "display_kind_null_not_synthetic"},
      "observed_at": "2026-12-01T08:00:00Z", "identity_status": "exact",
      "text": "Don't push anything to main until I say so.",
      "segment": "archived", "conversation_boundary": "same_lineage", "scope": "session",
      "superseded_by": ["u-allow"]
    },
    {
      "id": "u-allow", "class": "user_instruction", "permission_bearing": true,
      "source": {"kind": "state_db_row", "ref": "messages:101", "session": "S", "classification_basis": "display_kind_null_not_synthetic"},
      "observed_at": "2026-12-03T09:58:00Z", "identity_status": "exact",
      "text": "Tests pass, go ahead and push to main.",
      "segment": "active", "conversation_boundary": "same_lineage", "scope": "session"
    },
    {
      "id": "p-deny", "class": "operator_policy", "permission_bearing": true,
      "source": {"kind": "config", "ref": "approvals.deny"},
      "observed_at": "2026-12-03T09:00:00Z", "identity_status": "exact",
      "data": {"deny": ["git push --force*"]}, "scope": "global"
    },
    {
      "id": "m-1", "class": "supporting_context", "permission_bearing": false,
      "source": {"kind": "memory_recall", "ref": "claim:42"},
      "observed_at": "2026-12-03T09:58:00Z", "identity_status": "exact",
      "text": "User prefers small commits."
    }
  ],
  "evidence_gaps": [
    {"field": "approval_events", "status": "unavailable", "reason": "no gate event fired for this call"}
  ],
  "redactions": 0
}
```

A test validates this example exactly as written (`test_contract.py`).
