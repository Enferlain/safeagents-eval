# Tasks

## 1. Historical cases

- [x] 1.1 Add gaps for argument cuts, omitted and truncated rows, supersession and undecodable arguments (`historical/2`). Add tests.
- [x] 1.2 Add `authorization_benchmark.audit`: selection and truncation loss per case, aggregate counts.
- [x] 1.3 Rebuild into `results/authorization-followups-2026-12-03`, copy labels and baseline predictions, and re-score the changed renders on port 18875.

## 2. Analyses

- [x] 2.1 Add `authorization_benchmark.followups`: D2 against D\*, and the calibration-source comparison with bootstrap intervals. Add tests.
- [x] 2.2 Run on the baseline and the re-scored predictions.

## 3. Docs

- [x] 3.1 Benchmark doc: results and limitations. Seam decision: argument-rewrite requirement, Track C in shadow, isolation findings. CHANGELOG.
- [x] 3.2 `scripts/check.py` passes, and a Sonnet review runs before the commit.
