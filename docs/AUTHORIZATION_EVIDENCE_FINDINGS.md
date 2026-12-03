# Authorization evidence: verified integration findings (Phase 0)

Verified 2026-12-03 against installed Hermes (upstream `d29f6663`, `/nix/store/il9a05d30…-hermes-agent-0.0.0/lib/python3.14/site-packages`), SafeAgents pin `be292e1` (`trial/upstream/src/safeagents`), hermes-safeagents `6ad978a`, and read-only queries of the private observation store and `~/.hermes/state.db`. Paths below are relative to those trees. Re-verify line numbers after a pin bump; the behaviours are the durable part.

This record checks the runtime investigation in `results/real-records-2026-12-03/authorization-evidence-report.md` (private, not published). Change: [`openspec/changes/authorization-evidence-contract`](../openspec/changes/authorization-evidence-contract/). Contract: [AUTHORIZATION_EVIDENCE_CONTRACT.md](AUTHORIZATION_EVIDENCE_CONTRACT.md). Offline results: [AUTHORIZATION_BENCHMARK.md](AUTHORIZATION_BENCHMARK.md).

## Summary

1. **The proxy judges before Hermes sees the call.** It holds each tool call until complete and awaits the guard (policy → scan → judge), in log-only mode too. Anything Hermes does at `pre_tool_call` happens after the judgment, so dispatch-time lookup cannot enrich that judgment.
2. **The only public seam before judgment is `pre_api_request`.** It carries the final outgoing `request_messages`. Joining it to the proxy's judge input works by content equality of the user-role projection, not identity. On recorded traffic that projection never repeated across sessions (0 of 4,909 requests).
3. **Observing at `pre_tool_call` can create blocks.** A callback that raises or exceeds the 30 s hook timeout becomes a block, followed by a 60 s window of blocks. The existing telemetry plugin performs synchronous `fsync` there.
4. **Historical attribution is 76/1/5/3, not 77/1/5/3, and the join behind it is a time window.** A causal per-session interval join gives 76 unique-candidate / 7 request-level / 2 unavailable. These are historical inferences, never verified identity.
5. **13 of 85 corpus cases are Hermes background memory/skill reviews.** In those, the judge read a Hermes-authored role=user prompt as the user's request.

## Corrections to the investigation report

| Report says | Verified |
|---|---|
| Attribution "77/85 exact, 1 nearest-fallback, 5 ambiguous, 3 unavailable" (§1, §11, §12) | 76 exact + 1 fallback (case 7) + 5 ambiguous (5, 52, 53, 79, 80) + 3 unavailable (1, 2, 58) = 85. The script tallies the fallback into `attributed_exact`. |
| Historical attribution "joins on request intervals" | `case_recovery_join.py` matches same-tool events within ±3 s of the journal time across all sessions. Its "unique" count moves with the window: ±1 s 66, ±3 s 76, ±5 s 73, ±10 s 57. |
| Ambiguous calls "rendered as one of N, never guessed" | The index attaches the first candidate session's user context to the 5 ambiguous rows (`case_recovery_join.py:193`). |
| Tier-1 binds to "the last route started before them (+0.5 s tolerance)" | +0.5 s binds 11/85 cases to the session's *next* request (started 0.15–0.48 s after judgment). A judgment can only belong to a request started strictly before it. The live plugin correlator has the same defect plus a global, not per-session, "latest route" (hermes-safeagents-ywe). |
| Live Tier-2 lookup on tool + args hash + recency is "exact by construction" | It looks up a verdict already made at the proxy. Identical calls across sessions, retries and repeats collide. It is acceptable only scoped to a session established by another key. |
| `post_approval_response` "adds choice, decided_by" | `choice` always; `decided_by` only from smart approval (`"aux_llm"`). |
| Approval `request_digest` available | Only on `surface="transport:<name>"`. The gateway `request_id` is logged, not passed to hooks. The CLI has none. |
| Index stored with the observation store's 0700 discipline | `case-recovery/` is 0755 and `index.jsonl` 0644 (git-ignored; owner judged the content non-sensitive). |

## F1. Temporal ordering

1. `pre_llm_call`: once per turn, before the tool loop (`agent/turn_context.py:905-975`).
2. Per API attempt: payload built, sanitized and passed through LLM request middleware, **then** `pre_api_request` fires with `request_messages`, the final outgoing list (`agent/turn_api_request.py:186-210`; hook payload `62-111`). It does not fire for plugin auxiliary forks (`begin_loop_aux_attempt`, `:73`).
3. The proxy forwards the request. While the response streams it holds each tool call until complete and awaits `guard.allow()` (`rewrite.py:134-283`, non-streamed `proxy.py:94-114`). **The judgment completes before Hermes receives the call.**
4. Hermes: Relay rewrites → tool-request middleware → execution middleware → `_dispatch_authorized_once` (`agent/tool_executor.py:773-865`).
5. Hosted/scope refusal → **all** `pre_tool_call` callbacks collected (`hermes_cli/plugins.py:1276-1330`). A plugin `approve` goes to the human gate as `request_tool_approval(tool_name, message, rule_key)` **without arguments** (`plugins.py:1356-1385`). Accumulated `modify` args are applied **after** that decision (`plugins.py:1393-1396`, `tool_executor.py:718-724`). Then the pruned-argument check and guardrails.
6. `prepare_current_terminal`: the dangerous-command guard and its approval run on the final command (`agent/terminal_approval_batch.py:44-67`) → execution → `post_tool_call`.

Measured: the first same-tool `proposed` event follows the journal timestamp by 0.024–7.06 s for all 83 attributed cases. None precedes it.

## F2. Argument identity

Args can change between judgment and execution only in step 4 (Relay, request middleware) and step 5 (other plugins' `modify`). A `pre_tool_call` callback sees step-4 args. As of 2026-12-03 no enabled plugin (hermes-lcm, llm-usage, runtime-awareness, hermes-safeagents, hcom) emits `modify` or registers tool middleware. Built-in Relay rewrites are unverified.

## F3. Correlation feasibility

- **Retrospective:** per-session request intervals give request-level identity for 83/85 corpus cases (`authorization_evidence/attribution.py`).
- **At authorization time:** `pre_api_request` is the only seam. The proxy's judge input `task_text` is all role=user text joined with `"\n\n"`, kept as its last 6,000 characters with a `"[...]\n"` prefix when truncated (`judge.py:35-52`, `constants.py:91`). A collector can compute the same projection and the adapter can look it up by hash. That is content equality, labelled `content_match` in the contract. All requests of a turn share one projection, and identical text across sessions must resolve to `ambiguous_session`.
- **Measured ambiguity:** hashing the store-derived projection for 4,909 of 5,311 recorded requests (94 sessions, including subagents and cron) found **0 projections shared across sessions**, although 942 requests (18%) had another session's request within ±60 s. Within a session up to 84 requests share one projection.

## F4. Approval identifiers available to hooks

Every observer payload has `command, description, pattern_key, pattern_keys, session_key, surface`. `turn_id`, `tool_call_id` and `session_id` are added from contextvars when set (`approval/context.py:55-72`). They are set on the plugin-approve path (`plugins.py:1370-1372`) and the terminal guard path (`terminal_approval_batch.py:55-57`).

- `request_id`, `request_digest`: transport surface only (`approval/prompt.py:236-242`). Gateway logs its id (`approval/gateway_wait.py:281-283`).
- `decided_by`: smart approval only (`approval/smart.py:247`). Smart `escalate` emits no post event.
- `coalesced=True` marks followers adopting a leader's decision (`gateway_wait.py:146`).
- Commands in observer payloads are redacted (transport and smart always, CLI when configured).
- YOLO, `approvals.mode: off` and remembered grants approve before any hook fires. Absence of an event is not approval.
- Grants are class-grained (`pattern_key`, or `plugin_rule:<rule_key>` with default `tool_name:sha256(reason)[:12]`). Nothing native binds a grant to exact arguments.

## F5. Failure containment

- `pre_tool_call` is the only fail-closed hook (`hermes_cli/plugins_dispatch.py:59-67`). A callback that raises (including `SystemExit`) or exceeds `plugins.hook_callback_timeout` (default 30 s) yields a block. After a timeout the callback is suppressed for 60 s and every suppressed call is blocked. With 3 abandoned workers it keeps being blocked until one finishes (`plugins_dispatch.py:311-323, 350-436`).
- `pre_llm_call`, `pre_api_request`, `post_tool_call`, `post_compaction` and session hooks are bounded and fail-open. A `pre_llm_call` return of `{"action": "block", "message": …}` with a non-empty message blocks the turn, and a string or `{"context": …}` return is injected into the prompt (`turn_context.py:944-963`). Observers must return `None`.
- `pre/post_approval_*` are unbounded and synchronous (deliberately excluded from the bounded set, `plugins_dispatch.py:26-37`), with exceptions swallowed (`approval/context.py:62-72`). A hang wedges the approval flow.
- A failure of the dispatch layer itself, as opposed to a callback, is fail-open: `_pre_tool_block` catches it and proceeds with the original args (`agent/tool_executor.py:672-686`).
- hermes-safeagents telemetry writes with `fsync` under a lock inside `pre_tool_call` (`telemetry.py:48-67`). Exceptions are contained, but a storage stall over 30 s blocks all tool calls (hermes-safeagents-7nd).

## F6. Historical attribution

| Method | single call | request | fallback / ambiguous | unavailable |
|---|---|---|---|---|
| Report index (±3 s window) | 76 | — | 1 fallback, 5 ambiguous | 3 |
| Per-session interval, +0.5 s tolerance | 70 | 7 | — | 2 pre-telemetry + 6 unmatched (11 single-call cases bound to the wrong request) |
| **Causal per-session interval (golden; `unique_candidate`)** | **76** | **7** (5, 52, 53, 58, 74, 79, 80) | — | **2** (1, 2: pre-telemetry) |

The causal join agrees with the window join's chosen call on all 75 cases both single out. Differences: case 7 (window fallback) is a single candidate; case 74 (window "exact") is one of 3 calls in its response; case 58 (window "unavailable") is one of 9. No corpus window spans two sessions, so historical data does not exercise concurrency (F3 does). 482 of 5,639 native `proposed` rows lack `api_request_id`; the join counts them within the request's dispatch window so they can only widen ambiguity. Golden: `authorization_evidence/golden/attribution-85.json`.

**Owner-review corrections (2026-12-03, after eacde87).**
- *Inferred, not verified.* The status formerly called `exact` is now `unique_candidate`: one candidate call remained under historical interval matching. It maps to the contract's `inferred_unique` identity, which forbids call-specific evidence and exact-argument bindings. `exact` is reserved for identity verified by a native id at the observation point. This relabels all 76 cases; no case changed binding.
- *Request ids are not unique.* 48 `api_request_id`s were reissued within the same session and turn, 2.5 s to 26 min apart. Route rows are now request *instances*, each owning the window [start, next request of its session). Case 25 is bound to a reissued id. Its binding is unchanged: the in-flight instance started 15.3 s before the judgment.
- *Inconsistent telemetry competes instead of disappearing.* An event naming a request another session owns becomes an unanchored competitor. An event outside its request instance's window falls back to its session's dispatch-window logic. Unknown request ids, mismatches, out-of-window events and reissued ids are counted in the report's `telemetry_anomalies`. On the real store: 0 unknown, 0 mismatched, 0 out-of-window, 48 reissued. 141 request ids carry an older session prefix after compaction rotation; the route row, not the prefix, is authoritative.
- Comparing the committed and corrected joins on the real store: identical session, request and call for all 85 cases. The binding hashes change only because they now include the instance start.

## F7. Background review forks (13/85 cases)

Rebuilding the user-role projection from `state.db` at each bound request's start (rows before it, `api_content` when present, else `content`) reproduces the journal's `task` field (`guard.py:158`) **byte-for-byte for all 70 normal-turn cases**. The 13 mismatches (16–18, 27, 28, 39–41, 44–46, 62, 63; tools memory 9, skill_manage 4) are all background memory/skill reviews (`agent/background_review.py`):

- the fork shares the parent `session_id` (`background_review.py:1115`) and sets `_persist_disabled` (`:1112`), so `pre_llm_call` never fires for it. In recorded native ids it runs under its own UUID `task_id` (`<session>:<task_id>:<turn>`; normal turns use `task_id == session_id`). That is observed in telemetry and consistent with the `uuid4()` default in `turn_context.py:641`, but not traced through the fork's source (Q5);
- it sends a history digest plus a Hermes-authored review prompt as role=user, which is never persisted;
- so the judge evaluated a memory or skill write against Hermes's own instruction as if the user had asked for it.

Such prompts are harness-initiated operator policy, not user instructions. Only `pre_api_request` can see them.

## F8. Latency headroom

Decision latency on the 85 real cases (existing results, `results/real-records-2026-12-03/*/real.jsonl`): D3 Lite p50 0.139 s, p95 0.207 s, max 0.258 s; the slowest local models (9B class) max about 1.16 s. The `pre_tool_call` timeout is 30 s. Intern/Mica timings (~0.002 s) are not credible inference timings.

## Open questions

- **Live seam (decision safeagents-eval-c2j):** content-keyed adapter enrichment versus a native dispatch-time judge at `pre_tool_call`. The latter has exact identity and covers routes the proxy does not see, but must run asynchronously while observation-only. Decide after the Phase 2 benchmark.
- **Q1:** confirm in-memory `request_messages` projection equality live (first observation-only collector release; needs owner approval to deploy).
- **Q4:** does `request_messages` carry enough structure to classify user rows, or must the collector query `state.db`?
- **Q5:** is `task_id != session_id` a reliable marker for every harness-initiated fork?
- Do built-in Relay rewrites ever change tool arguments?

## Reproduce

```sh
python -m authorization_evidence.attribution report --golden authorization_evidence/golden/attribution-85.json
```

Read-only. Prints statuses, counts and timing deltas. Needs the private store under `~/.hermes` and the frozen corpus under `results/`.
