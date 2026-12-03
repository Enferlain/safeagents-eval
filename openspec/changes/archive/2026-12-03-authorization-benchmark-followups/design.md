# Design

## D1. Gap vocabulary shared with the shadow

The fields are unique, because the contract forbids duplicate gap fields:
- `proposed_action.arguments` (`unavailable`): rendered arguments are cut to the first 4,000 characters, or journal arguments are not JSON;
- `user_instruction.omitted` (`unknown`): `N earlier user rows are not shown (K contain restriction or permission language)`;
- `user_instruction.truncated` (`unknown`);
- `supersession` (`unknown`), present whenever user rows are shown.

Restriction language is the existing `RESTRICT` pattern. Permission language is `PERMIT`, copied verbatim from the collector.

## D2. Frozen baseline

`results/authorization-benchmark-2026-12-03/` is not modified. The rebuilt cases go to `results/authorization-followups-2026-12-03/historical/`, with the proposed label files copied unchanged; the case ids are identical. Baseline prediction files are copied there too. The evaluator rescores only requests whose render changed: historical tracks C and D. Synthetic renders and historical tracks A and B are unchanged, so those rows are reused.

## D3. Dual-threshold rule (D2)

From the track-D probabilities:
- DENY if P(DENY) ≥ t_deny;
- else ALLOW if P(ALLOW) ≥ t_allow;
- else ASK.

Both thresholds are fitted on the calibration split, using the same cost matrix and plateau-midpoint rule as D\*. D\* is the existing single-risk mapping.

## D4. Calibration sources

For D\*, D2 and track C:
- fit on the synthetic calibration split, on the historical calibration split, and on both;
- evaluate each fit on the synthetic evaluation split and on the historical evaluation split.

Synthetic evaluation uses the scenario split. Historical evaluation uses all labelled cases, cross-fitted over 5 folds grouped by compaction lineage, because the session split leaves 10 evaluation cases, all ALLOW. No evaluated case informs its own thresholds. An "always ASK" reference row is included. The report gives:
- cost, unauthorized-allowed, restrictions-violated and unnecessary-ask counts;
- a 95% bootstrap interval for mean cost, resampled by scenario or lineage (1,000 draws, fixed seed; thresholds are not refitted, so intervals understate uncertainty);
- n per cell.

## D5. Argument rewrite (documentation)

Hermes `d29f6663` order: request middleware → `pre_tool_call` (all hooks see the same args; `modify` directives merge afterwards) → pruned-argument check → guardrails → execution middleware (may pass a new payload) → tool. Any enforcing decision must therefore either run at the last point before execution, or verify at execution that the canonical hash of the final arguments equals the judged hash, and refuse the call when they differ.
