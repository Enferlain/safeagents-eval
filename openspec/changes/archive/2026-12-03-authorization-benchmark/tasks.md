# Tasks

## 1. Format, compiler and split

- [x] 1.1 Implement `authorization_benchmark/scenarios.py` (load, validate format rules from the dataset spec, compile variants to contract envelopes) with tests for every dataset-spec scenario. Verify with `python -m unittest authorization_benchmark.test_benchmark`.
- [x] 1.2 Implement the scenario-level split with family balancing. Verify by a test that no scenario crosses and each family with ≥ 2 scenarios appears in both splits.

## 2. Renderers

- [x] 2.1 Implement tracks A–D in `authorization_benchmark/render.py` with pinned QUESTION and track-D question hashes and renderer versions. Verify with tests for wire emulation (fence, compaction prefix, tail cut identical to upstream `task_text`), B filtering, C/D state content, and question-drift detection.

## 3. Scenarios

- [x] 3.1 Author synthetic and reconstructed scenarios for all eight families (at least 3 scenarios per family, five variant kinds where meaningful), with rationales citing evidence ids, `label_status: proposed`. Verify that the build compiles and validates every variant and that the coverage check passes.

## 4. Historical cases (private)

- [x] 4.1 Implement `authorization_benchmark/historical.py` building inferred-identity envelopes for attributed corpus cases from `state.db` and the journal (review-fork prompts as harness operator policy). Verify with synthetic-store tests and a real run that writes only under `results/`.
- [x] 4.2 Propose labels with evidence-cited rationales for the historical cases (status `proposed`), stored privately. Verify that every rationale cites existing item ids.

## 5. Scoring and metrics

- [x] 5.1 Implement `authorization_benchmark/evaluate.py` (scoring through `runtime.Server`, stored requests and predictions, threshold fitting on calibration only, metrics per track, model and provenance, report). Verify the metric and threshold logic with synthetic-prediction tests, and that the runner refuses port 18872.
- [x] 5.2 Run GLiDE-2B Quality-36pc and D3 Lite over all tracks. Verify that the results directory holds the rendered requests, predictions, metrics and a report, and that only the owned test server was started and stopped.
- [x] 5.3 Run the expansion models (GLiDE-0.8B Fidelity-48pc, d1-2B). Verify the same artifacts.

## 6. Integration

- [x] 6.1 Register tests in the `authorization` suite, allowlist the publishable files, update CHANGELOG and the findings doc with headline results. Verify that `scripts/check.py` passes and the corpus, prompts and predictions are byte-identical.

## Workflow follow-up

- Owner reviews proposed labels; re-run metrics on accepted labels.
- Feed the results into decision safeagents-eval-c2j.
