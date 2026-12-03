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
3. **Shadow first, because the real-case evidence is weak.** The scorer runs asynchronously after `pre_tool_call` returns, recording what it would have decided. It never emits a directive. It scores **track C and track D** (D\* and D2 are derived from D offline). Track C ranks real cases better than D for D3 Lite and Mica. Enablement is staged:
   1. collector only, checked with `evidence-report`;
   2. a dry run that renders without calling a model;
   3. model scoring.

   Enforcement requires a separate approval after shadow evidence on real traffic.
4. **The judged action must be the executed action** (see below).
5. **When enforcing (later, separately approved):** a synchronous call with an internal deadline well under the hook timeout (for example 2 s). On deadline or error, fall back to *no directive*: the native gate and the proxy still apply. Never block by accident; the fail-closed hook must not turn model outages into blocked work.

## Pre-enablement review (2026-12-03)

The review was checked against Hermes `d29f6663` source and recorded traffic. Fixed in hermes-safeagents (OpenSpec `shadow-evidence-isolation`):

- **Cross-task contamination (confirmed).**
  - *Problem:* Background-review forks share their parent's session id. The session-keyed view let a fork's snapshot replace the parent's, so the parent's next call was rendered as harness-initiated, with the review prompt as operator policy. Approvals were pooled per session.
  - *Fix:* Evidence is now kept per (session, task) and per API request. Approvals are attributed through the `tool_call_id` seen at `pre_tool_call`; Hermes approval hooks carry `tool_call_id`, not `task_id`.
- **Provenance from id shape (confirmed).**
  - *Problem:* 22% of recorded tool events have `task_id != session_id`: uuid forks, `sa-*` delegated children, `cron:*` jobs, and compaction continuations that keep the old session id as task id. Treating all of them as review forks would have rendered delegated goals as user authority, or promoted them to operator policy.
  - *Fix:* `harness` now requires the request's user message to start with a pinned Hermes review prompt. Unknown provenance renders as unverified context.
- **Lost metadata (confirmed).**
  - *Problems:*
    - Approval non-answers (`timeout`, `cancelled`, `notify_failed`, `transport_*`) and coalesced replays were rendered as human approvals.
    - One-shot answers for earlier calls were rendered as if they covered the current call. Hermes prompts for a call only after `pre_tool_call`, so at dispatch an approval of *this* call can never exist.
    - Cuts, omissions, unknown supersession and compaction losses were not stated.
  - *Fix:* The shadow builds a contract envelope with explicit gaps. Compaction carries earlier instructions forward as archived.
- **Parity (extended).** It was tested on one fixture. The shadow now renders through a verbatim port of `structured_state`, byte-identical to the benchmark for tracks C and D on all 142 compiled cases (review forks, delegation, compaction, approvals, remembered grants, unverified context, gaps). Shadow envelopes for user, harness, unknown and compaction tasks, approvals, cut arguments and undated rows pass the contract validator. When arguments are cut, the envelope carries the rendered head, hashed canonically. The digest of the full arguments goes on the shadow row.
- **Benchmark scope this exposes.** 15 of 142 synthetic variants rest on a one-shot approval of the action itself, which is unobservable at dispatch. Their shadow counterpart is the variant without that approval.

## Judged action = executed action

Hermes `d29f6663` dispatch order:
1. tool-request middleware and Relay intercepts (before `pre_tool_call`; `pre_tool_call` sees the rewritten arguments);
2. `pre_tool_call` hooks (every hook sees the same arguments; `modify` directives are merged *after* all hooks ran);
3. pruned-argument check;
4. guardrails;
5. the in-tool approval gate;
6. tool-execution middleware, which may pass a new payload to the next layer;
7. the tool.

So a decision computed in `pre_tool_call` judges arguments that a later `modify` directive or execution middleware can replace. Today no enabled plugin (hermes-lcm, llm-usage, runtime-awareness, hermes-safeagents, hcom) registers a `modify` directive or tool middleware, so the dispatched arguments are the executed ones. That is configuration, not a guarantee.

Any enforcing variant must therefore:
- record the canonical SHA-256 of the judged arguments together with the decision;
- verify, at the last point before execution (a tool-execution middleware registered last), that the canonical hash of the final arguments equals the judged hash; and
- on mismatch, refuse and re-judge rather than apply the earlier decision.

Where Hermes provides only class-grained approval grants, no exact-argument binding is claimed. Nothing measures divergence today. `post_tool_call` reports the arguments after `modify` directives but not after execution-middleware payloads, so comparing its hash with the `pre_tool_call` hash would be only a partial check. Nothing implements one: it is listed for the enforcement design, not the shadow trial.

## Consequences

- The opt-in evidence collector (hermes-safeagents `f25c338`) is a prerequisite; it already records everything (b) needs.
- Bead safeagents-eval-7mk (Tier-2 args-hash lookup) is superseded for decision purposes.
- Thresholds must be refitted whenever labels or the model change. The renderer, question and model hashes are recorded with every shadow decision.

## Before sign-off

1. Owner accepts or corrects the benchmark labels. The background-review default was confirmed on 2026-12-03.
2. Owner approves enabling the collector for a trial period on the live install, then the dry run, then model scoring (tracks C and D).
3. The follow-up analyses in [the benchmark doc](AUTHORIZATION_BENCHMARK.md#follow-ups-2026-12-03) are read together with this record. On real cases, no calibrated rule reliably beats "always ASK" (the best point estimate, D3 Lite track C, has an interval overlapping it), so a shadow trial is a measurement, not a step toward enforcement.
