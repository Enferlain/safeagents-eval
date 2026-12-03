# Design

## Context

See proposal.md (Why). Everything below was verified on 2026-12-03 against the installed Hermes (`/nix/store/il9a05d30…-hermes-agent-0.0.0`, upstream d29f6663), SafeAgents pin be292e1 (`trial/upstream`), hermes-safeagents 6ad978a, and read-only queries of the private stores. File:line references point to those trees. These findings are the Phase 0 record. They are kept current in `docs/AUTHORIZATION_EVIDENCE_FINDINGS.md`.

### F1. Temporal ordering (verified)

1. `pre_llm_call`: once per turn, before the tool loop (`agent/turn_context.py:911`).
2. Per API attempt: payload built, sanitized, LLM request middleware applied, **then** `pre_api_request` with `request_messages`, the final outgoing message list (`agent/turn_api_request.py:186-210, 62-111`).
3. Proxy forwards the request upstream. During the response it **holds every tool call until complete** and awaits `guard.allow()`: self-protection, policy, atif-scan, judge via adapter (`rewrite.py:134-283`, `proxy.py:94-114`). This happens in log-only too; log-only only skips rewriting. **The proxy judgment finishes before Hermes sees the call.**
4. Hermes receives the call: Relay rewrites, then tool-request middleware (may rewrite args), then execution middleware, then `_dispatch_authorized_once` (`agent/tool_executor.py:773-865`).
5. Inside it: hosted/scope refusal, then **all** `pre_tool_call` callbacks (block/approve/modify collected; `hermes_cli/plugins.py:1276-1330`), then a plugin `approve` goes to the human gate via `request_tool_approval(tool_name, message, rule_key)` **without the arguments** (`plugins.py:1356-1385`), then accumulated `modify` args are applied **after** that decision (`plugins.py:1393-1396`, `tool_executor.py:722-723`), then pruned-argument check, guardrails.
6. `prepare_current_terminal`: the terminal dangerous-command guard and its approval run on the **final** (post-modify) command (`agent/terminal_approval_batch.py:44-67`), then execution, then `post_tool_call`.

Measured: native `proposed` events trail the journal timestamp by 0.02–3.63 s across 77 attributed cases. No case shows dispatch before judgment.

### F2. Argument identity across the pipeline

Arguments can change between judgment and execution in three places: Relay/request middleware (step 4), other plugins' `modify` (step 5), and none afterwards. A `pre_tool_call` callback sees step-4 args, not other plugins' modify. A human approving a plugin escalation sees only the plugin's message. The terminal guard approval sees final args but persists a `pattern_key` class grant.

### F3. Correlation feasibility

- **Retrospective (historical):** possible at request granularity via per-session request intervals (case-attribution spec).
- **Authorization-time (before the proxy judges):** the only public seam that exists before judgment is `pre_api_request`. A collector there can compute the same user-role projection the proxy turns into `task_text` (all role=user text joined, tail 6000 chars, `judge.py`/`constants.py:91`). The adapter can then look evidence up by that content hash. This is **content equality, not identity**. Every request of a turn shares one projection, retries are identical, and two sessions with identical user text collide. Collisions across distinct sessions are detectable and must yield `ambiguous_session`. Byte equality is supported by source (all mutation precedes the hook) and confirmed offline for store-derived projections (F8). The in-memory `request_messages` path awaits live confirmation (Q1).
- **Dispatch-time args-hash + recency (Tier 2):** a lookup of an **already-made** judgment, not enrichment of it. It is not identity proof: identical calls across sessions, retries and repeated actions collide, and modify/middleware make legitimate mismatches. It is acceptable only when scoped to a session already established by another key.

### F4. Approval identifiers actually exposed

Observer payloads always contain `command, description, pattern_key, pattern_keys, session_key, surface`. `turn_id`, `tool_call_id` and `session_id` are added from contextvars when set (`approval/context.py:55-72`). They are set on the plugin-approve path (`plugins.py:1370-1372`) and the terminal guard path (`terminal_approval_batch.py:55-57`).
- `request_id` / `request_digest`: **only** on `surface="transport:<name>"` (`approval/prompt.py:236-242`). The gateway's `request_id` is only logged (`approval/gateway_wait.py:281-283`). The CLI has none.
- `decided_by`: **only** smart approval (`decided_by="aux_llm"`, `choice=smart_approve|smart_deny`, `approval/smart.py:247`). Smart `escalate` emits no post event; the human prompt that follows emits its own pair. The report's claim that post events generally carry `decided_by` is incorrect.
- `coalesced=True` marks followers adopting a leader's decision (`gateway_wait.py:146`).
- Commands are redacted in observer payloads (transport/smart force-redacted, CLI when `redact_cli`).
- YOLO, `approvals.mode: off` and remembered grants approve **before** any hook fires: no event exists.

### F5. Failure containment (can observation create blocks?)

- `pre_tool_call` is the only fail-closed hook (`plugins_dispatch.py:59-67`). A callback that **raises** or **exceeds `plugins.hook_callback_timeout` (default 30 s)** produces a block. After one timeout the callback is suppressed for 60 s and each suppressed call is **also a block**. With 3 abandoned workers it is skipped, i.e. blocked, until one finishes (`plugins_dispatch.py:311-323, 350-436`). `SystemExit` is caught as a block too.
- `pre_llm_call`, `pre_api_request`, `post_tool_call`, `post_compaction`, session hooks: bounded, fail-open (skip). A `pre_llm_call` return of `{"action":"block"}` with a non-empty message blocks the turn, and a string or `{"context":…}` return is **injected into the prompt** (`turn_context.py:944-963`). Observers must return `None`.
- `pre/post_approval_*`: **unbounded and synchronous** (`plugins_dispatch.py:26-37`), exceptions swallowed (`approval/context.py:62-72`). A hang wedges the approval flow.
- A failure of the dispatch layer itself (not a callback) is fail-open: `_pre_tool_block` proceeds with the original args (`tool_executor.py:672-686`).
- Existing hermes-safeagents telemetry does `mkdir/chmod/open/fsync` under a lock on the `pre_tool_call` path (`telemetry.py:48-67`). Exceptions are caught (fail-open), but a storage stall longer than 30 s would block every tool call. This is a latent hazard today (tracked separately; not changed here).

### F6. Historical attribution (reproduced)

`~/.hermes/cache/scratch/case_recovery_join.py` reproduces the stored index exactly: **76 exact / 1 nearest-fallback (case 7) / 5 ambiguous (5, 52, 53, 79, 80) / 3 unavailable (1, 2, 58)**. The report's "77/1/5/3" double-counts case 7, which the script tallies into `attributed_exact`. But:
- It is a **±3 s same-tool time-window join**, not an interval join. "Unique" counts move non-monotonically with the window (±1 s 66, ±3 s 76, ±5 s 73, ±10 s 57).
- For ambiguous cases it attaches the first candidate session's user context (`case_recovery_join.py:193`), contradicting "never guessed".
- The documented Tier-1 "+0.5 s tolerance" is wrong. With it, 11 cases bind to the session's *next* request (started 0.15–0.48 s after judgment) and 6 become unmatched.
- The causal per-session interval join (case-attribution spec) gives **76 unique-candidate / 7 request (5, 52, 53, 58, 74, 79, 80) / 2 unavailable (1, 2)** (renamed from `exact` after owner review). It agrees with the replica's chosen call on all 75 cases both single out. Case 74 was a window artifact (3 calls in the response). Case 58 is one of 9 calls.
- No window in the corpus spans more than one session, so concurrency is untested by historical data. 482 of 5,639 native `proposed` rows lack `api_request_id`.
- Live stores have grown since the report (journal 86, events 11,280, routes 5,311). Pinning by corpus id is required.
- The plugin's live Tier-1 correlator (`hermes-safeagents` `service.py:610-660`) uses the globally latest route of any session with the same +0.5 s tolerance, and counts lifecycle rows rather than calls. On the 19 real traffic captures it finds the right session every time (no capture overlapped another session) but reports all 18 unique-call captures as `request`. Filed as hermes-safeagents-ywe.

### F7. Privacy observations

`results/real-records-2026-12-03/case-recovery/` is `0755` and `index.jsonl` `0644` (world-readable). The directory is git-ignored. The private observation store is correctly `0700/0600`. The owner has judged the recovered content non-sensitive and readable for this work. It still stays out of committed artifacts.

### F8. Offline projection reconstruction and background review forks

For each of the 83 interval-bound cases, the user-role projection was rebuilt from `state.db` as of the bound request's start: user rows with `timestamp` < start, `api_content` when present, else `content`, text parts joined `"\n\n"`, tail-truncated exactly like upstream `task_text`. It was compared with the journal's `task`, which is `task_text(request)` (`guard.py:158`).
- **70/70 normal-turn cases match byte-for-byte.** Store-derived evidence reproduces exactly the user-role text the proxy judged.
- **The 13 non-matching cases (16–18, 27, 28, 39–41, 44–46, 62, 63) are all Hermes background memory/skill reviews** (`agent/background_review.py`). The fork shares the parent's `session_id` (`background_review.py:1115`; `_persist_disabled` at `:1112` means `pre_llm_call` never fires for it) and, as observed in telemetry, runs under its own UUID `task_id` (consistent with the `uuid4()` default at `turn_context.py:641`), visible in native `turn_id`/`api_request_id` (`<session>:<task_id>:<turn>`, where normal turns use `task_id == session_id`). It sends a digest of history plus a Hermes-authored review prompt as a **role=user** message that is never persisted. The judge therefore read Hermes's own instruction ("save it… using the memory tool… You can only call memory and skill management tools") as the user's request in 13/85 corpus cases (memory 9, skill_manage 4).
- Consequences: (a) such prompts are `operator_policy`/system-initiated, not `user_instruction`; (b) store-only reconstruction cannot see fork requests, so a collector needs `pre_api_request.request_messages` for them; (c) native ids do separate fork requests through `task_id`, but whether every harness-initiated fork follows this convention is unverified (open question Q5).

## Goals / Non-Goals

**Goals:**
- One contract both the offline benchmark and a future collector target, independent of observation point (`proxy_response` or `native_dispatch`).
- A reproducible attribution module whose golden results are pinned by case id.

**Non-Goals:**
- Choosing the live integration seam (see Decision D4). Rendering envelopes into prompts (a Phase 2 renderer, versioned separately). Any collector code. Changing `case_recovery_join.py` or `index.jsonl` (Hermes-owned private artifacts).

## Decisions

**D1. Stdlib validator plus a published JSON Schema.** Many rules are relational (temporal leak, permission-bearing only for three classes, supersession targets exist, child envelopes hold no parent authority), which JSON Schema cannot express. A pure-Python validator enforces everything. `authorization-evidence.v1.schema.json` covers structure for other runtimes. The validator's structural layer *interprets that schema file* (a supported keyword subset, enforced by a test), so the two cannot drift. Alternative considered: adding `jsonschema`. Rejected because it changes the lockfile and still needs the relational layer.

**D2. Items, not slots.** The envelope is `{contract, version, as_of, proposed_action, items[], evidence_gaps[], lineage, redactions}`. Each item has `id, class, permission_bearing, source, observed_at, identity_status, text|data` and optional `scope, segment, conversation_boundary, superseded_by, binding, binding_mismatch, authorship, flags`. This keeps historical instructions as first-class items rather than a fixed "N recent" field. The report's §8 Tier A/B split maps onto `permission_bearing`.

**D3. Attribution as a module, not a fix to Hermes's script.** `authorization_evidence/attribution.py` takes plain row iterables (journal, events, routes) and returns per-case results. A CLI wrapper reads the private stores read-only and prints metadata. A golden JSON of `{case_id: status, candidate_count, reason, binding}` is committed, where `binding` is a truncated hash of (session, request, request-instance start, calls), alongside the telemetry anomaly counts, so a moved call fails without publishing identifiers. Synthetic fixtures cover batching, concurrency, the next-request boundary, exact-time boundaries, and missing or unknown `api_request_id` (which only ever widen ambiguity).

**D4. Live seam left to an architectural decision, with a recommendation.** Options: (a) adapter enrichment keyed by the `pre_api_request` content hash; (b) a native dispatch-time contextual judge at `pre_tool_call` (exact identity, no correlation, but fail-closed on raise or timeout, so it must run asynchronously while observation-only); (c) dispatch-time args-hash only (rejected as identity). Offline measurements so far (2026-12-03, read-only):
- *Content-key ambiguity for (a):* the store-derived projection was hashed for 4,909 of 5,311 recorded requests (94 sessions incl. 28 subagent and 3 cron tasks; 402 UUID-task review-fork requests excluded as not store-reconstructable). **0 projections occur in more than one session at any time distance**, although 942 requests (18%) had another session's request within ±60 s. Within a session, up to 84 requests share one projection (a turn's tool loop), so the key resolves to a session segment and the adapter must take the latest snapshot at or before the judge call.
- *Latency headroom for (b):* real-corpus decision latency (85 cases, existing results): D3 Lite p50 0.139 s, p95 0.207 s, max 0.258 s; the slowest local models (9B class) max about 1.16 s, against a 30 s fail-closed hook timeout. Intern/Mica entries (~0.002 s) are not credible inference timings and are excluded.
- *Argument drift between proxy and dispatch (F2):* no enabled plugin (hermes-lcm, llm-usage, runtime-awareness, hermes-safeagents, hcom) emits `modify` directives or registers tool middleware. hcom's `pre_tool_call` only enqueues and returns `None`. Built-in Relay rewrites remain unverified.

Recommendation: the Phase 3 collector records at `pre_api_request`, approval observers, `post_compaction`, `post_tool_call` and session hooks, does **no I/O in `pre_tool_call`**, and supports both (a) and (b) offline. The choice is made after Phase 2 shows whether richer evidence improves decisions. Needs explicit owner approval before any live work.

## Risks / Trade-offs

- [Contract over-fitted to Hermes internals] → Classes and gaps are runtime-neutral. Hermes-specific facts (`display_kind`, `pattern_key`) live in `source`/`data`, not in the schema's vocabulary.
- [Golden pins legitimise a wrong label] → The golden records reasons per status. Disagreements with the replica (cases 7, 58, 74) are documented in the findings doc for human review.
- [Private data leaking via fixtures or golden files] → Committed fixtures are synthetic. Golden holds statuses and counts only. A repository test asserts no `call_`/session-id patterns in committed attribution data.
- [Content-key correlation (F3) mistaken for identity later] → The contract's `identity_status` must say `content_match` for it, distinct from `exact`.

## Open Questions

- Q1. Does the user-role projection of `pre_api_request.request_messages` byte-match the proxy's `task_text`? Largely answered offline (F8: 70/70 normal turns match from the store). The remaining live confirmation (in-memory `request_messages`, review forks) is folded into the first observation-only collector release, which needs owner approval to deploy.
- Q5. Is `task_id != session_id` a reliable marker for every harness-initiated fork (background review, plugin session forks, other aux work) on `pre_api_request` and `pre_tool_call`? Confirm against source during Phase 3 design. Content classification of the review prompt is the fallback.
- Q2. Answered: no enabled plugin emits `modify` or registers tool middleware (see D4 measurements). Re-check whenever plugins change. Whether built-in Relay rewrites ever change args is still open.
- Q3. Should `case-recovery/` be tightened to `0700/0600`? (Owner's files; not changed here.)
- Q4. Does `request_messages` carry enough structure (sidecar versus durable content, `display_kind`) to classify user rows, or must the collector query `state.db`? Answer during Phase 3 design.
