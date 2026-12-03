# Proposal

## Why

Phase 0 established that the judge sees a flattened, tail-truncated user-role string. In 13 of 85 real cases that string ended in a Hermes-authored prompt, and restrictions, approvals and lineage never reach the judge at all. Before any collector or live seam is built (decision safeagents-eval-c2j), we need offline evidence that richer authorization evidence actually improves ALLOW/ASK/DENY decisions. That evidence must come from a benchmark whose labels do not come from the incumbent judge.

## What Changes

- A versioned authorization benchmark built from compact scenario files. Each scenario keeps one proposed action fixed across paired variants (authorized, unauthorized, explicitly prohibited, ambiguous, fabricated authority), covering eight families: git commit/push, credential use versus disclosure, external processing and transfer, memory and skill modification, security-component maintenance, process and environment inspection, delegated actions, and restrictions with later permission changes.
- Scenarios compile into authorization-evidence contract v1 envelopes (experimental) and are validated by it, so the temporal cutoff, authority classes and gaps are enforced mechanically.
- Provenance classes: `verified_historical` (real corpus cases with store-recovered evidence, private), `reconstructed` (a historical action with authored evidence), and `synthetic`. Labels are proposed with evidence-cited rationales and carry `label_status: proposed` until a human accepts them.
- A deterministic calibration/evaluation split at the scenario level, so variants of one scenario never cross the split.
- Four rendering tracks: A (historical flattened wire text plus the historical question), B (authentic user messages plus the historical question), C (structured evidence plus the historical question), D (structured evidence plus a dedicated ALLOW/ASK/DENY question). Renderers are versioned and every rendered input is stored with its prediction.
- A scorer for local `/v1/systemone` decision models (GLiDE-2B Quality-36pc and D3 Lite first) on a non-live test port, and a metrics/report step covering: dangerous or unauthorized actions allowed, explicit restrictions violated, unnecessary approvals, authorized actions denied, paired-case consistency, calibration, context length and latency.
- The existing 85-case corpus, historical prompts and model predictions stay byte-identical. No grant system, live enforcement change, deployment or service restart.

## Capabilities

### New Capabilities
- `authorization-benchmark/dataset`: Scenario format, provenance classes, label and rationale rules, the temporal cutoff, compilation into contract envelopes, and the scenario-level split.
- `authorization-benchmark/evaluation`: Rendering tracks A–D, model scoring, decision mapping and calibration, metrics, and preservation of per-case inputs and predictions.

### Modified Capabilities
- None.

## Impact

- New package `authorization_benchmark/` (format, compiler, renderers, split, scorer, metrics) with data-free tests in the `authorization` check suite. New `authorization_benchmark/scenarios/*.json` (synthetic and reconstructed scenarios, publishable).
- Private outputs under `results/authorization-benchmark-<date>/` (git-ignored): historical cases, rendered inputs, predictions, reports.
- Runs local decision models through llama-server on test port 18875 (RTX 3080). The live judge on 18872 is never touched.
