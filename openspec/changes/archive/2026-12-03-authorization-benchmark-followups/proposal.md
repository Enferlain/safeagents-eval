# Proposal

## Why

A review of the benchmark and of the proposed dispatch seam raised six points:

1. **Argument cuts.** 14 of 83 historical cases render only a 4,000-character head of their arguments, and nothing in the case says so. The journal keeps the full arguments, so the hashes are of the complete action. That was verified.
2. **User-row selection.** Selection drops earlier rows and cuts long rows. How often omitted rows carry restriction or permission language was never measured, and the omissions are not stated as gaps.
3. **The D\* rule.** D\* maps only P(ALLOW). A rule that thresholds P(ALLOW) and P(DENY) independently, with ASK as the uncertain middle, was never compared.
4. **Calibration source.** The thresholds were fitted only on pooled calibration data. Synthetic-only and historical-only fits were never compared, even though the historical set is small.
5. **Rewritten arguments.** Arguments can change after `pre_tool_call`. Enforcement at that seam must ensure that the judged action is the executed one.
6. **Track C in shadow.** Track C ranks real cases better than D for D3 Lite and Mica, so it should run in shadow beside D/D\*.

## What Changes

- The historical builder (case builder `historical/2`) states the following as gaps, using the same field names and wording as the hermes-safeagents shadow envelope:
  - argument cuts;
  - omitted user rows, with the count matching restriction or permission language;
  - truncated user rows;
  - unknown supersession;
  - undecodable journal arguments.
- `authorization_benchmark.audit` measures selection and truncation loss per case. It writes private per-case detail and aggregate counts.
- `authorization_benchmark.followups` computes:
  - the dual-threshold rule (D2) against D\*;
  - the calibration-source comparison (synthetic / historical / pooled), with independent evaluation splits and session-clustered bootstrap intervals.

  It runs on the frozen baseline predictions and on a re-scored copy.
- The rebuilt historical cases are scored into a new results directory. The 2026-12-03 baseline (cases, predictions, metrics) stays unchanged.
- The docs gain an argument-rewrite section with an enforcement requirement, Track C in the shadow plan, and the results.

## Capabilities

### Modified Capabilities
- `authorization-benchmark/dataset`: explicit gaps for selection and truncation in historical cases.
- `authorization-benchmark/evaluation`: dual-threshold rule and calibration-source comparison as additional, non-default analyses.

## Impact

`authorization_benchmark/historical.py`, plus the new `audit.py` and `followups.py`, tests, and docs. Model runs use test port 18875 only. Nothing is deployed, and no judge behavior, threshold or enforcement changes.
