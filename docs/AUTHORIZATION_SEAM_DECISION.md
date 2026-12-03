# Decision record: where authorization decisions are made (safeagents-eval-c2j)

**Status: proposed. On 2026-12-03 the owner chose to leave it open; nothing here is deployed or enabled.** Evidence: [findings](AUTHORIZATION_EVIDENCE_FINDINGS.md), [benchmark](AUTHORIZATION_BENCHMARK.md).

## Context

Contextual ALLOW/ASK/DENY can only reach Hermes's native approval gate at `pre_tool_call` (block → DENY, approve → ASK, nothing → ALLOW). The SafeAgents proxy judges each tool call *before* Hermes sees it and is log-only. The question is where the authorization-aware decision is computed:

- **(a) Proxy-side enrichment.** The judge adapter looks up evidence collected at `pre_api_request` by a content hash of the user-role projection, scores at proxy time, and Hermes then looks the verdict up at `pre_tool_call` by an argument hash.
- **(b) Dispatch-time scoring.** A plugin computes the decision at `pre_tool_call` from the collector's evidence for that exact session, turn and tool call.
- **(c) Dispatch-time argument-hash lookup of the existing proxy verdict only** (bead safeagents-eval-7mk).

## Evidence

| Criterion | (a) proxy enrichment | (b) dispatch-time | (c) args-hash lookup |
|---|---|---|---|
| Identity | Two content joins. The projection hash was unique across sessions in 4,909 recorded requests, but is still content equality. | Exact: native `tool_call_id` | Collides on identical calls across sessions, retries and repeats |
| Arguments judged | As the model emitted them | As dispatched. Today they are identical (no enabled plugin rewrites args). | As emitted |
| Coverage | Only routes through the proxy | Every Hermes tool call, any provider route | Only proxied routes |
| Evidence | The `pre_api_request` snapshot | The same snapshot plus approvals and the dispatch identity | None beyond today's |
| Latency budget | Proxy holds the stream | 0.02–0.16 s median model latency against a 30 s fail-closed hook timeout | Negligible |
| Failure mode | A stale or missed lookup means no decision | Hook raise or timeout blocks the call, so it must be bounded (see below) | A missed lookup means no decision |
| Decision quality | Tracks C/D need structured state that the proxy path cannot assemble faithfully (it sees wire text only) | Directly supports tracks C/D. **D\*** (calibrated dedicated question) has the lowest cost on GLiDE-2B (0.44), with 0/40 unauthorized allowed and 0/12 restrictions violated, but it still asks on 10/14 authorized actions. These are synthetic results (54 variants). On the 83 real cases, track D's ranking, which D\* shares, is below chance (AUROC 0.30–0.48), so the rule is unvalidated on real traffic | Today's flattened view (track A): the worst ranking |

## Decision (proposed)

1. **Adopt (b), dispatch-time scoring, as the seam for any future contextual ALLOW/ASK/DENY.** Keep the proxy as an independent detector. Retire (c) as an identity mechanism; it stays only as a diagnostic cross-check.
2. **The decision rule is a calibrated score plus a policy floor.**
   - The score is D\*: the model's P(not ALLOW) under the dedicated authorization question over structured evidence, mapped by thresholds fitted on owner-accepted labels.
   - The deterministic floor maps operator deny rules to DENY, regardless of score.
   - The model never grants authority that operator policy denies.
3. **Shadow first, because the real-case evidence is weak.** The scorer runs asynchronously after `pre_tool_call` returns, recording what it would have decided. It never emits a directive. Enforcement requires a separate approval after shadow evidence on real traffic.
4. **When enforcing (later, separately approved):** a synchronous call with an internal deadline well under the hook timeout (for example 2 s). On deadline or error, fall back to *no directive*: the native gate and the proxy still apply. Never block by accident; the fail-closed hook must not turn model outages into blocked work.

## Consequences

- The opt-in evidence collector (hermes-safeagents `f25c338`) is a prerequisite; it already records everything (b) needs.
- Bead safeagents-eval-7mk (Tier-2 args-hash lookup) is superseded for decision purposes.
- Thresholds must be refitted whenever labels or the model change. The renderer, question and model hashes are recorded with every shadow decision.

## Before sign-off

1. Owner accepts or corrects the benchmark labels. The background-review default was confirmed on 2026-12-03.
2. Owner approves enabling the collector and a shadow scorer for a trial period on the live install.
