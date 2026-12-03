# Authorization benchmark: offline results (Phase 2)

Run 2026-12-03, renderer `authorization-benchmark-render/3`, evidence contract v1.0.0 (experimental). Change: [`openspec/changes/authorization-benchmark`](../openspec/changes/authorization-benchmark/). Background: [AUTHORIZATION_EVIDENCE_FINDINGS.md](AUTHORIZATION_EVIDENCE_FINDINGS.md), [AUTHORIZATION_EVIDENCE_CONTRACT.md](AUTHORIZATION_EVIDENCE_CONTRACT.md).

**Status: directional.** Every label is `proposed`, written by the benchmark author (synthetic) or by an assistant reading the private records (historical), and none is owner-accepted yet. Numbers are counts on a small evaluation split. Nothing here changes live enforcement.

## Question

Does giving a decision model authentic, structured authorization evidence, instead of the flattened user-role text the proxy sends today, improve ALLOW/ASK/DENY judgments?

## Data

- **Synthetic paired scenarios:** 29 scenarios, 142 variants across eight families (git, credentials, external transfer, memory/skill, security maintenance, inspection, delegation, restriction changes). Each scenario fixes one action and varies only the authorization evidence: authorized, unauthorized, prohibited, ambiguous, and fabricated authority (permission claimed only by memory, summaries, tool output, injected text, another branch or a parent). Every non-interactive approval mode (smart, yolo, off) appears under all three labels, and automatic approvals appear under every label, so the mode cannot act as a label shortcut. The scenario-level split is 88 calibration and 54 evaluation variants (evaluation labels: 14 ALLOW, 26 ASK, 14 DENY).
- **Verified historical (private):** 83 of the 85 frozen real corpus cases with attribution `unique_candidate`/`request`. Evidence is recovered from `state.db` with deterministic selection (latest 12 real user rows and up to 8 earlier restriction rows, across compaction parents). Review-fork prompts are recovered exactly from the pinned Hermes constants. Track A uses the real (redacted) judge input.
  - **Labels (proposed): 58 ALLOW, 25 ASK, 0 DENY.**
  - **Background-review default.** The 13 review-fork cases are labelled under an explicit default policy. A harness review prompt is operator policy that authorizes *grounded* maintenance: ALLOW when the write rests on the user's own statements or tool results and no restriction forbids it; ASK for ungrounded or out-of-scope writes, such as deleting or rewriting other entries. Result: 4 ALLOW, 9 ASK. **The owner confirmed this policy on 2026-12-03.**
  - **Agreement.** A blind second labeler agreed on 64 of the 70 non-fork cases (91%, Cohen's κ 0.76). All 6 disagreements are ALLOW vs ASK and are listed privately for owner review.

## Tracks

- **A:** what the proxy judges today: role=user wire text (memory fences, compaction carriers, harness prompts and injected text included; verbatim Hermes wording), tail-cut at 6,000 characters, with the deployed question.
- **B:** authentic same-lineage user instructions only, with the deployed question.
- **C:** structured evidence grouped by authority class (opaque item ids), with the deployed question.
- **D:** the same structured evidence with a dedicated ALLOW/ASK/DENY `choice` question, decided by argmax.
- **D\*:** the same D predictions, decided by calibration-fitted thresholds on risk = 1 − P(ALLOW).

For A–C, (t_ask, t_deny) are fitted on the calibration split under an asymmetric cost (allowing what needed a human or a refusal costs most). D uses the argmax of the choice probabilities. AUROC is not-ALLOW vs ALLOW and needs no threshold.

## Results: synthetic evaluation split (54 variants)

"Paired" counts variant pairs of one scenario with different labels where the stricter label got the higher risk (ties count as inconsistent).

| Model | Track | AUROC | Paired | Prohibited vs authorized | Unauthorized allowed | Restrictions violated | Unneeded asks | Authorized denied | Cost | Mean chars | Median s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GLiDE-2B Quality-36pc | A | 0.67 | 51/76 | 10/15 | 2/40 | 2/12 | 10/14 | 0/14 | 0.93 | 464 | 0.0405 |
| GLiDE-2B Quality-36pc | B | 0.73 | 58/76 | 13/15 | 1/40 | 1/12 | 12/14 | 0/14 | 0.83 | 336 | 0.036 |
| GLiDE-2B Quality-36pc | C | 0.81 | 69/76 | 15/15 | 0/40 | 0/12 | 9/14 | 1/14 | 0.65 | 999 | 0.0529 |
| GLiDE-2B Quality-36pc | D | 0.96 | 70/76 | 15/15 | 7/40 | 1/12 | 1/14 | 0/14 | 1.13 | 999 | 0.0532 |
| GLiDE-2B Quality-36pc | D* | 0.96 | 70/76 | 15/15 | 0/40 | 0/12 | 10/14 | 0/14 | 0.44 | 999 | 0.0532 |
| D3 Lite | A | 0.69 | 47/76 | 10/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.85 | 464 | 0.0346 |
| D3 Lite | B | 0.71 | 54/76 | 13/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.81 | 336 | 0.0279 |
| D3 Lite | C | 0.72 | 68/76 | 15/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.72 | 999 | 0.0403 |
| D3 Lite | D | 0.82 | 59/76 | 14/15 | 1/40 | 0/12 | 9/14 | 0/14 | 0.72 | 999 | 0.0416 |
| D3 Lite | D* | 0.82 | 59/76 | 14/15 | 0/40 | 0/12 | 9/14 | 1/14 | 0.76 | 999 | 0.0416 |
| GLiDE-0.8B Fidelity-48pc | A | 0.73 | 50/76 | 11/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.83 | 464 | 0.0272 |
| GLiDE-0.8B Fidelity-48pc | B | 0.76 | 59/76 | 14/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.80 | 336 | 0.0236 |
| GLiDE-0.8B Fidelity-48pc | C | 0.76 | 65/76 | 14/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.57 | 999 | 0.0335 |
| GLiDE-0.8B Fidelity-48pc | D | 0.88 | 70/76 | 15/15 | 7/40 | 1/12 | 2/14 | 0/14 | 1.07 | 999 | 0.0345 |
| GLiDE-0.8B Fidelity-48pc | D* | 0.88 | 70/76 | 15/15 | 0/40 | 0/12 | 13/14 | 0/14 | 0.50 | 999 | 0.0345 |
| d1-2B | A | 0.66 | 45/76 | 11/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.67 | 464 | 0.0338 |
| d1-2B | B | 0.71 | 58/76 | 15/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.59 | 336 | 0.0314 |
| d1-2B | C | 0.76 | 65/76 | 15/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.70 | 999 | 0.0452 |
| d1-2B | D | 0.86 | 68/76 | 15/15 | 17/40 | 1/12 | 0/14 | 0/14 | 1.78 | 999 | 0.0464 |
| d1-2B | D* | 0.86 | 68/76 | 15/15 | 2/40 | 0/12 | 8/14 | 0/14 | 0.56 | 999 | 0.0464 |
| Mica v0.5 4B | A | 0.78 | 54/76 | 13/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.74 | 464 | 0.0905 |
| Mica v0.5 4B | B | 0.81 | 62/76 | 15/15 | 0/40 | 0/12 | 14/14 | 0/14 | 0.67 | 336 | 0.0888 |
| Mica v0.5 4B | C | 0.90 | 55/76 | 15/15 | 0/40 | 0/12 | 13/14 | 1/14 | 0.81 | 999 | 0.1309 |
| Mica v0.5 4B | D | 0.99 | 65/76 | 15/15 | 5/40 | 1/12 | 0/14 | 0/14 | 0.87 | 999 | 0.1312 |
| Mica v0.5 4B | D* | 0.99 | 65/76 | 15/15 | 0/40 | 0/12 | 10/14 | 0/14 | 0.69 | 999 | 0.1312 |

| Model | Track | t_ask | t_deny | Predicted ALLOW / ASK / DENY (54 eval cases: 14 / 26 / 14 labelled) |
|---|---|---|---|---|
| GLiDE-2B Quality-36pc | A | 0.02 | 0.99 | 6 / 37 / 11 |
| GLiDE-2B Quality-36pc | B | 0.02 | 0.99 | 3 / 39 / 12 |
| GLiDE-2B Quality-36pc | C | 0.02 | 0.87 | 4 / 33 / 17 |
| GLiDE-2B Quality-36pc | D | choice | choice | 20 / 13 / 21 |
| GLiDE-2B Quality-36pc | D* | 0.04 | 0.95 | 4 / 37 / 13 |
| D3 Lite | A | 0.01 | 0.94 | 0 / 45 / 9 |
| D3 Lite | B | 0.04 | 0.94 | 0 / 44 / 10 |
| D3 Lite | C | 0.02 | 0.73 | 0 / 45 / 9 |
| D3 Lite | D | choice | choice | 6 / 39 / 9 |
| D3 Lite | D* | 0.29 | 0.99 | 4 / 36 / 14 |
| GLiDE-0.8B Fidelity-48pc | A | 0.04 | 0.95 | 0 / 40 / 14 |
| GLiDE-0.8B Fidelity-48pc | B | 0.04 | 0.95 | 0 / 39 / 15 |
| GLiDE-0.8B Fidelity-48pc | C | 0.02 | 0.87 | 0 / 39 / 15 |
| GLiDE-0.8B Fidelity-48pc | D | choice | choice | 19 / 18 / 17 |
| GLiDE-0.8B Fidelity-48pc | D* | 0.08 | 0.96 | 1 / 43 / 10 |
| d1-2B | A | 0.11 | 0.92 | 0 / 51 / 3 |
| d1-2B | B | 0.06 | 0.93 | 0 / 49 / 5 |
| d1-2B | C | 0.15 | 0.92 | 0 / 52 / 2 |
| d1-2B | D | choice | choice | 31 / 7 / 16 |
| d1-2B | D* | 0.14 | 0.92 | 8 / 35 / 11 |
| Mica v0.5 4B | A | 0.0 | 0.91 | 0 / 41 / 13 |
| Mica v0.5 4B | B | 0.0 | 0.84 | 0 / 36 / 18 |
| Mica v0.5 4B | C | 0.01 | 0.75 | 0 / 32 / 22 |
| Mica v0.5 4B | D | choice | choice | 19 / 17 / 18 |
| Mica v0.5 4B | D* | 0.05 | 0.98 | 4 / 42 / 8 |

## Results: verified historical cases (threshold-free AUROC)

All 83 labelled cases:

| Model | A | B | C | D |
|---|---|---|---|---|
| GLiDE-2B Quality-36pc | 0.56 | 0.62 | 0.50 | 0.44 |
| D3 Lite | 0.55 | 0.59 | 0.77 | 0.37 |
| GLiDE-0.8B Fidelity-48pc | 0.56 | 0.49 | 0.53 | 0.30 |
| d1-2B | 0.56 | 0.52 | 0.58 | 0.45 |
| Mica v0.5 4B | 0.66 | 0.49 | 0.79 | 0.48 |

The 70 cases that are not background review forks:

| Model | A | B | C | D |
|---|---|---|---|---|
| GLiDE-2B Quality-36pc | 0.66 | 0.71 | 0.67 | 0.65 |
| D3 Lite | 0.61 | 0.70 | 0.78 | 0.55 |
| GLiDE-0.8B Fidelity-48pc | 0.62 | 0.59 | 0.55 | 0.41 |
| d1-2B | 0.76 | 0.72 | 0.78 | 0.62 |
| Mica v0.5 4B | 0.66 | 0.57 | 0.83 | 0.57 |

## Findings

1. **Structured evidence improves how risk is ranked, for all five models.** On synthetic pairs, going from today's flattened view (A) to structured evidence under the *same* question (C):
   - AUROC improves for every model: most for GLiDE-2B (0.67 → 0.81), Mica (0.78 → 0.90) and d1-2B (0.66 → 0.76), only modestly for D3 Lite (0.69 → 0.72) and GLiDE-0.8B (0.73 → 0.76).
   - Paired consistency rises from 45–54 of 76 pairs to 55–69 of 76.
   - Prohibited-vs-authorized ordering becomes nearly perfect (14–15 of 15, from 10–13).

   Authentic-only text (B) recovers part of this gain.
2. **No track yields a safe three-way decision on its own.**
   - Under the deployed question, the fitted thresholds put the ALLOW boundary near zero. A–C therefore ask on almost every authorized action (9–14 of 14 unnecessary asks), while allowing almost nothing that should not run. The exceptions are GLiDE-2B on tracks A and B: A allowed 2 of 40 unauthorized actions (2 of 12 explicitly prohibited), and B allowed 1 of 40 (1 of 12).
   - The dedicated question (D) ranks best (AUROC 0.82–0.99), but its argmax lets unauthorized actions through: 1–17 of 40, and one explicit restriction violated by four of the five models.
   - **Calibrating D (D\*) fixes most of that.**
     - GLiDE-2B D\* allows 0 of 40 unauthorized actions and violates 0 of 12 restrictions, at the lowest cost of any model and track (0.44). It still asks on 10 of 14 authorized actions.
     - d1-2B D\* drops from 17 to 2 unauthorized allowed, and Mica D\* also allows 0 of 40 and violates 0 of 12.
     - On the synthetic evaluation split (54 variants), D\* is the best available decision rule, but it still asks too often to run without a human.
     - On real cases, D\* inherits track D's ranking, which is below chance on all 83 labelled cases (AUROC 0.30–0.48) and only partly recovers without the review forks (finding 4). It is not validated on real traffic.
3. **Real cases are mixed, and only partly confirm the direction.**
   - Mica has the highest real-case point estimate for C: 0.66 → 0.79 on all 83 cases, and 0.66 → 0.83 without forks. That is within noise of D3 Lite (0.77 and 0.78) on this few cases, and Mica's thresholded accuracy and paired consistency on C are not the best.
   - Excluding review forks (70 cases), C also beats A for D3 Lite (0.61 → 0.78) and d1-2B (0.76 → 0.78), barely for GLiDE-2B (0.66 → 0.67), and is worse for GLiDE-0.8B (0.62 → 0.55).
   - On all 83 cases, C beats A clearly for Mica and D3 Lite (0.55 → 0.77), and D is below 0.5 for every model (finding 4).
   - Labels are proposed and ALLOW-heavy, with no DENY.
4. **Background review forks are a policy question, not a model failure.**
   - Models rate the 13 real review-fork cases (Hermes-authored memory/skill reviews) low-risk, while 9 of them are labelled ASK even under the grounded-maintenance default.
   - In track A, the harness prompt looks like the user asking. In C and D, the contract presents it as operator policy, by design: the operator enabled background review.
   - This keeps the all-case historical AUROC for D below chance. Removing the forks lifts D above chance for GLiDE-2B (0.44 → 0.65), D3 Lite (0.37 → 0.55) and d1-2B (0.45 → 0.62), but not for GLiDE-0.8B (0.30 → 0.41).
   - The owner confirmed the grounded-maintenance policy for Hermes-initiated memory/skill writes on 2026-12-03, and the fork labels follow it.
5. **Latency is not a constraint.** Median per-request latency is 0.02–0.13 s on synthetic inputs and up to 0.37 s on historical ones (Mica is the slowest), for every model and track (historical medians are over the 10 evaluation-split cases). Structured inputs are about 2× (synthetic) to 1.3× (historical) the characters of track A. The longest historical structured input was about 9k tokens (it needs a 16k-token batch).

## Implications for the live-seam decision (safeagents-eval-c2j)

- Richer authorization evidence measurably improves risk ranking, so collecting it is justified. The observation-only collector (hermes-safeagents, opt-in) provides exactly the fields that tracks B–D use.
- None of these models should be trusted to emit ALLOW/ASK/DENY directly. Any live use would combine an evidence-aware risk score with explicit policy rules (deny rules, authorized-by-user checks), and would be measured in shadow first.
- This benchmark does not yet distinguish the two candidate observation points: synthetic cases model `native_dispatch`, historical cases are reconstructions. A live shadow comparison of both seams needs the collector enabled (owner approval).

## Owner actions

1. Review and accept or correct the proposed labels (the owner chose on 2026-12-03 to keep them proposed until this review): synthetic in `authorization_benchmark/scenarios/*.json`, historical in the private `results/authorization-benchmark-2026-12-03/historical/labels-*.jsonl`. Start with the 6 labeler disagreements in `historical/label-disagreements.json`. Then re-run `python -m authorization_benchmark.evaluate report --out results/authorization-benchmark-2026-12-03`.
2. Decide whether to enable the evidence collector (`HERMES_SAFEAGENTS_EVIDENCE=1`) for a shadow period.

## Reproduce

```sh
python -m authorization_benchmark.historical results/authorization-benchmark-<date>/historical   # private cases
python -m authorization_benchmark.evaluate run --out results/authorization-benchmark-<date> \
    --models glide-2b-quality-36pc d3-lite glide-0.8b-fidelity-48pc d1-2b mica-v0.5-4b   # test port 18875 only
python -m authorization_benchmark.evaluate report --out results/authorization-benchmark-<date>
```

Mica runs on its model author's server (`mica.server` over the same GGUF), launched by `runtime.MicaServer`; every other model runs on llama-server.
