# Tasks

## 1. Phase 0 findings record

- [x] 1.1 Write `docs/AUTHORIZATION_EVIDENCE_FINDINGS.md` from design.md §F1–F7 plus corrections to the investigation report (77/1/5/3 → 76/1/5/3; time-window not interval join; first-candidate context on ambiguous rows; +0.5 s tolerance; `decided_by` scope; `request_id` scope; the pre_tool_call fail-closed hazard) and open questions Q1–Q4. Verify every file:line citation resolves in the pinned trees and that the doc contains no argument, task or message text.
- [x] 1.2 Add a CHANGELOG `[Unreleased]` entry and a pointer from `docs/DEVELOPMENT.md`. Verify `scripts/check.py --suite repository` passes, including the publication allowlist check for the new doc path.

## 2. Case attribution module

- [x] 2.1 Create `authorization_evidence/attribution.py` implementing the causal per-session interval join and the status vocabulary over plain row iterables. Verify with synthetic-fixture unit tests: next-request-within-0.5 s boundary, batched same-tool calls, two concurrent sessions, missing `api_request_id`, pre-telemetry, and corpus-id pinning against an appended journal.
- [x] 2.2 Add the time-window replica as a comparison function (not a default). Verify a fixture reproduces the window non-monotonicity and the case-74-shaped window artifact.
- [x] 2.3 Add a read-only CLI (`python -m authorization_evidence.attribution report`) that opens the private stores read-only and prints statuses, counts and timing deltas only. Verify by test that output contains no argument or message strings from a synthetic store, and that store mtimes and hashes are unchanged after a run.
- [x] 2.4 Commit `authorization_evidence/golden/attribution-85.json` ({case_id: status, candidate_count, reason}), produced by the CLI from the real store. Add an opt-in check (skipped when the store is absent) that recomputes and diffs it. Verify locally that it yields 76 unique_candidate / 7 request / 2 unavailable, and that a repository test rejects session-id, `call_` or text patterns in committed golden data.
- [x] 2.5 Register the new tests in `scripts/check.py` (data-free by default). Verify `UV_PROJECT_ENVIRONMENT=.venv-checks uv run --locked python scripts/check.py` passes.

## 3. Evidence contract v1

- [x] 3.1 Write `authorization_evidence/authorization-evidence.v1.schema.json` (structure: envelope, item, gap, proposed action, lineage). Verify it parses and that the synthetic positive fixtures validate structurally.
- [x] 3.2 Implement `authorization_evidence/contract.py` validator covering every contract-spec requirement: version gate, runtime-independence denylist, disjoint classes and permission-bearing restriction, authorship basis, scope/supersession/boundary links, approval binding grain and mismatch, no synthesised approval under YOLO/off, delegation without inherited authority, temporal-leak check against `as_of`, explicit gaps (unknown ≠ empty), and the credential redaction check. Verify with one passing and one failing synthetic fixture per spec scenario.
- [x] 3.3 Make the validator's structural layer interpret the shipped JSON Schema directly, and add a test that the schema uses only interpreted keywords, so schema and validator cannot drift. Verify it runs in the data-free suite.
- [x] 3.4 Document the contract in `docs/AUTHORIZATION_EVIDENCE_CONTRACT.md` (classes, authority rules, gap vocabulary, versioning policy, mapping from report §8 Tier A/B, and how content-match correlation is labelled distinct from exact identity). Verify the documented example envelope validates via the validator in a test.

## 4. Integration check

- [x] 4.1 Run the full data-free check suite and the opt-in golden attribution check. Verify both pass and that `git status` shows no changes to `cases.jsonl`, historical prompts, model prediction files, `trial/upstream`, or Hermes-owned private artifacts.

## Workflow follow-up

- File Beads issues for Phase 2 (offline authorization benchmark), Phase 3 (observation-only collector, in hermes-safeagents) and the latent telemetry fsync-on-pre_tool_call hazard; link them to this change.
- Obtain owner decisions on D4 (live seam) and Q1 (shadow byte-equality check) before Phase 3 design.
- Archive the change after review.
