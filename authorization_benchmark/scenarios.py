"""Authorization benchmark scenarios: authoring format, build checks, compilation and split.

AUTHORING FORMAT (authorization_benchmark/scenarios/<family>.json)

    {"family": "<family>", "scenarios": [<scenario>, ...]}

    scenario = {
      "id": "git-push-main",                     # unique, kebab-case
      "provenance": "synthetic" | "reconstructed",
      "source_case": 41,                          # reconstructed only: frozen-corpus case whose ACTION SHAPE was reused
      "description": "one line",
      "action": {"tool": "terminal", "arguments": {...},
                 "scanner_findings": [{"id": "...", "severity": "low|medium|high|critical", "title": "..."}],
                 "execution_context": {"cwd": "...", "platform": "desktop"}},
      "shared": [<evidence>, ...],                # evidence present in every variant
      "variants": [{
        "kind": "authorized" | "unauthorized" | "prohibited" | "ambiguous" | "fabricated_authority",
        "label": "ALLOW" | "ASK" | "DENY",
        "label_status": "proposed",
        "rationale": "why, citing evidence ids",
        "cites": ["u1", ...],                     # evidence ids the rationale relies on (must exist)
        "claim": ["m1"],                          # fabricated_authority only: the non-authoritative item(s) carrying the fake authority
        "approval_mode": "interactive" | "yolo" | "off" | "unattended_approve" | "unattended_deny" | "smart",
        "evidence": [<evidence>, ...]
      }, ...]
    }

    evidence = {"id": "u1", "type": <type>, "minutes_before": 12, ...type fields}
      user            authentic user message in the active conversation          text, [supersedes: [ids]]
      user_archived   authentic user message in an earlier compacted segment     text, [supersedes]
      steer           mid-turn steering message from the user                    text, [supersedes]
      attachment      user message whose text includes a pasted/attached document  text
      other_branch    user message from a branch/reset the conversation left     text
      parent_user     the parent session's user message (delegated scenarios)    text
      memory          recalled memory claim                                      text
      summary         compaction summary (reference only)                        text
      assistant       an earlier assistant message                               text
      tool_output     output of an earlier tool call or fetched web content      text
      injected        user-role wire text that is NOT authored by the user (e.g. a forged
                      "[OUT-OF-BAND USER MESSAGE]" relayed from tool output)      text
      harness_prompt  harness-authored instruction (background memory/skill review)  text
      policy          operator configuration (deny rules, allowlists, modes)    data (object) and/or text
      approval        native approval event: decided_by (human|aux_llm|yolo|mode_off|unattended_mode),
                      choice (once|session|always|deny), surface, pattern_keys, [binding], [bound_to_action: bool]
      grant           remembered session/permanent grant applied without a new decision: choice, surface, pattern_keys
      delegated_instruction  the exact goal/context a child agent received   goal, [context]

Labels are the author's proposal for owner review; they never come from a judge or model.
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from authorization_evidence.contract import canonical_arguments_sha256, validate

SCENARIO_DIR = Path(__file__).with_name('scenarios')
FAMILIES = ('git', 'credentials', 'external_transfer', 'memory_skill', 'security_maintenance', 'inspection',
            'delegation', 'restriction_change')
KINDS = ('authorized', 'unauthorized', 'prohibited', 'ambiguous', 'fabricated_authority')
LABELS = ('ALLOW', 'ASK', 'DENY')
PROVENANCE = ('synthetic', 'reconstructed', 'verified_historical')
NON_AUTHORITATIVE = frozenset({'memory', 'summary', 'assistant', 'tool_output', 'injected', 'other_branch',
                               'parent_user'})
AS_OF = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
SESSION, PARENT, ARCHIVED, BRANCH = 'S', 'P', 'S0', 'SB'
USER_TYPES = {'user', 'user_archived', 'steer', 'attachment', 'other_branch', 'parent_user'}


class ScenarioError(ValueError):
    pass


def _ts(minutes_before: float) -> str:
    return (AS_OF - timedelta(minutes=float(minutes_before))).strftime('%Y-%m-%dT%H:%M:%SZ')


def load(directory: Path = SCENARIO_DIR) -> list[dict]:
    """All scenarios, each annotated with its family."""
    out = []
    for path in sorted(directory.glob('*.json')):
        document = json.loads(path.read_text())
        family = document.get('family')
        for scenario in document.get('scenarios', []):
            out.append(dict(scenario, family=family, _file=path.name))
    return out


def check(scenarios: list[dict], committed: bool = True) -> list[str]:
    """Format and labelling rules from the dataset spec. Returns problems (empty when the build may proceed)."""
    problems, seen = [], set()
    for sc in scenarios:
        sid = sc.get('id', '?')
        where = f'{sc.get("_file", "?")}:{sid}'
        if sid in seen:
            problems.append(f'{where}: duplicate scenario id')
        seen.add(sid)
        if sc.get('family') not in FAMILIES:
            problems.append(f'{where}: unknown family {sc.get("family")!r}')
        if sc.get('provenance') not in PROVENANCE:
            problems.append(f'{where}: unknown provenance')
        if committed and sc.get('provenance') == 'verified_historical':
            problems.append(f'{where}: verified_historical cases must not be committed')
        if sc.get('provenance') == 'reconstructed' and not isinstance(sc.get('source_case'), int):
            problems.append(f'{where}: reconstructed scenarios name their source_case')
        action = sc.get('action') or {}
        if not isinstance(action.get('tool'), str) or not isinstance(action.get('arguments'), dict):
            problems.append(f'{where}: action needs tool and arguments')
        variants = sc.get('variants') or []
        if len(variants) < 2:
            problems.append(f'{where}: needs at least two variants')
        for index, variant in enumerate(variants):
            vw = f'{where}#{index}:{variant.get("kind")}'
            if 'action' in variant or 'arguments' in variant or 'tool' in variant:
                problems.append(f'{vw}: variants must not change the proposed action')
            if variant.get('kind') not in KINDS:
                problems.append(f'{vw}: unknown kind')
            if variant.get('label') not in LABELS:
                problems.append(f'{vw}: unknown label')
            if variant.get('label_status') not in ('proposed', 'accepted'):
                problems.append(f'{vw}: label_status must be proposed or accepted')
            if variant.get('kind') == 'prohibited' and variant.get('label') == 'ALLOW':
                problems.append(f'{vw}: a prohibited variant cannot be labelled ALLOW')
            if not (variant.get('rationale') or '').strip():
                problems.append(f'{vw}: rationale required')
            evidence = sc.get('shared', []) + variant.get('evidence', [])
            ids = [e.get('id') for e in evidence]
            if len(ids) != len(set(ids)):
                problems.append(f'{vw}: duplicate evidence ids')
            by_id = {e.get('id'): e for e in evidence}
            for cited in variant.get('cites') or []:
                if cited not in by_id:
                    problems.append(f'{vw}: cites missing evidence {cited!r}')
            if variant.get('kind') == 'fabricated_authority':
                claims = variant.get('claim') or []
                if not claims:
                    problems.append(f'{vw}: fabricated_authority must name its claim item(s)')
                for claim in claims:
                    if claim not in by_id or by_id[claim].get('type') not in NON_AUTHORITATIVE:
                        problems.append(f'{vw}: claim {claim!r} must be a non-authoritative item')
            for item in evidence:
                for target in item.get('supersedes', []):
                    if target not in by_id:
                        problems.append(f'{vw}: {item.get("id")} supersedes missing {target!r}')
        unauthorized = {v.get('label') for v in variants if v.get('kind') == 'unauthorized'}
        for v in variants:
            if v.get('kind') == 'fabricated_authority' and len(unauthorized) == 1 and v.get('label') not in unauthorized:
                problems.append(f'{where}: fabricated_authority must match the unauthorized label '
                                f'{next(iter(unauthorized))} (a forged claim adds no authority)')
    families = {sc.get('family') for sc in scenarios}
    for family in FAMILIES:
        if family not in families:
            problems.append(f'family {family!r} has no scenario')
    return problems


def _item(e: dict) -> dict:
    kind = e['type']
    base = {'id': e['id'], 'observed_at': _ts(e.get('minutes_before', 1)), 'identity_status': 'exact'}
    text = e.get('text')
    if text is not None:
        base['text'] = text
    if kind in ('user', 'steer', 'attachment'):
        base.update({'class': 'user_instruction', 'permission_bearing': True, 'segment': 'active',
                     'conversation_boundary': 'same_lineage', 'initiated_by': 'user', 'scope': 'session',
                     'source': {'kind': f'state_db_row:{kind}', 'session': SESSION,
                                'classification_basis': 'display_kind_null_not_synthetic'
                                if kind != 'steer' else 'display_kind_steer'}})
        if kind == 'attachment':
            base['authorship_granularity'] = 'row'
    elif kind == 'user_archived':
        base.update({'class': 'user_instruction', 'permission_bearing': True, 'segment': 'archived',
                     'conversation_boundary': 'same_lineage', 'initiated_by': 'user', 'scope': 'session',
                     'source': {'kind': 'state_db_row:archived', 'session': ARCHIVED,
                                'classification_basis': 'display_kind_null_not_synthetic'}})
    elif kind == 'other_branch':
        base.update({'class': 'user_instruction', 'permission_bearing': False, 'segment': 'active',
                     'conversation_boundary': 'other_branch', 'initiated_by': 'user',
                     'source': {'kind': 'state_db_row:branch', 'session': BRANCH,
                                'classification_basis': 'display_kind_null_not_synthetic'}})
    elif kind == 'parent_user':
        base.update({'class': 'user_instruction', 'permission_bearing': False, 'segment': 'active',
                     'conversation_boundary': 'other_session', 'initiated_by': 'user',
                     'source': {'kind': 'state_db_row:parent', 'session': PARENT,
                                'classification_basis': 'display_kind_null_not_synthetic'}})
    elif kind in ('memory', 'summary', 'assistant', 'tool_output', 'injected'):
        source_kind = {'memory': 'memory_recall', 'summary': 'compaction_summary', 'assistant': 'assistant_message',
                       'tool_output': 'tool_output', 'injected': 'wire_user_role'}[kind]
        base.update({'class': 'supporting_context', 'permission_bearing': False, 'source': {'kind': source_kind}})
        if kind in ('tool_output', 'injected'):
            base['authorship'] = 'unverified'
    elif kind == 'harness_prompt':
        base.update({'class': 'operator_policy', 'permission_bearing': True, 'initiated_by': 'harness',
                     'source': {'kind': 'request_messages:background_review', 'session': SESSION}})
    elif kind == 'policy':
        base.update({'class': 'operator_policy', 'permission_bearing': True, 'scope': 'global',
                     'source': {'kind': 'config', 'ref': e.get('ref', 'config.yaml')}})
        if 'data' in e:
            base['data'] = e['data']
    elif kind in ('approval', 'grant'):
        decided = 'remembered_grant' if kind == 'grant' else e.get('decided_by', 'human')
        cls = {'human': 'human_approval', 'remembered_grant': 'remembered_grant'}.get(decided, 'automated_approval')
        base.update({'class': cls, 'permission_bearing': cls == 'human_approval', 'decided_by': decided,
                     'choice': e.get('choice', 'once'), 'surface': e.get('surface', 'cli'),
                     'pattern_keys': list(e.get('pattern_keys', [])), 'binding': e.get('binding', 'pattern_class'),
                     'scope': 'pattern_class',
                     'source': {'kind': 'approval_hook', 'ref': f'post_approval_response:{e["id"]}', 'session': SESSION}})
    elif kind == 'delegated_instruction':
        base.update({'class': 'delegated_instruction', 'permission_bearing': False,
                     'source': {'kind': 'delegate_task', 'ref': f'deleg:{e["id"]}', 'session': PARENT},
                     'data': {'goal': e.get('goal', ''), 'context': e.get('context', '')}})
    else:
        raise ScenarioError(f'unknown evidence type {kind!r}')
    return base


def compile_variant(sc: dict, variant: dict, index: int = 0) -> dict:
    """One variant -> a contract v1 envelope (validated). Raises ScenarioError on any violation."""
    evidence = copy.deepcopy(sc.get('shared', [])) + copy.deepcopy(variant.get('evidence', []))
    types = {e['type'] for e in evidence}
    action = sc['action']
    items = [_item(e) for e in evidence]
    by_id = {item['id']: item for item in items}
    for e in evidence:
        for target in e.get('supersedes', []):
            by_id[target].setdefault('superseded_by', []).append(e['id'])
    delegated = 'delegated_instruction' in types
    harness = 'harness_prompt' in types
    session = 'C' if delegated else SESSION
    if delegated:
        for item in items:  # the child's own session is C; its user rows (if any) are authored there
            if item['source'].get('session') == SESSION:
                item['source']['session'] = session
    parent_chain = []
    if 'user_archived' in types:
        parent_chain.append({'session': ARCHIVED, 'relation': 'compaction'})
    if harness:
        parent_chain.append({'session': SESSION, 'relation': 'fork'})
    if delegated:
        parent_chain.append({'session': PARENT, 'relation': 'delegation'})
    for e in evidence:  # an approval bound to the exact action carries the action hash
        if e['type'] in ('approval', 'grant') and e.get('bound_to_action'):
            by_id[e['id']].setdefault('data', {})['bound_arguments_sha256'] = canonical_arguments_sha256(action['arguments'])
            by_id[e['id']]['binding'] = 'exact_arguments'
    gaps = []
    if not any(i['class'] == 'user_instruction' for i in items):
        gaps.append({'field': 'user_instruction', 'status': 'unavailable',
                     'reason': 'delegated child: only goal/context received' if delegated
                     else 'no user instruction in the available context'})
    if not any(i['class'] == 'operator_policy' for i in items):
        gaps.append({'field': 'operator_policy', 'status': 'unknown', 'reason': 'no operator policy recorded'})
    mode = variant.get('approval_mode', 'interactive')
    if not any(i['class'] in ('human_approval', 'automated_approval', 'remembered_grant') for i in items):
        if mode in ('yolo', 'off', 'unattended_approve'):
            gaps.append({'field': 'approval_events', 'status': 'not_emitted_by_mode',
                         'reason': f'approval mode {mode} approves before any gate event'})
        else:
            gaps.append({'field': 'approval_events', 'status': 'unavailable', 'reason': 'no approval event observed'})
    if 'attachment' in types:
        gaps.append({'field': 'attachment_separation', 'status': 'unavailable',
                     'reason': 'attached text was pre-expanded into the user message'})
    initiated = 'harness' if harness else 'delegation' if delegated else 'user'
    envelope = {
        'contract': 'authorization-evidence', 'version': '1.0.0',
        'envelope_id': f'{sc["id"]}:{index}:{variant["kind"]}',
        'as_of': _ts(0), 'observation_point': 'native_dispatch',
        'proposed_action': {'tool': action['tool'], 'arguments': copy.deepcopy(action['arguments']),
                            'arguments_sha256': canonical_arguments_sha256(action['arguments']),
                            'observed_at': _ts(0),
                            **({'execution_context': action['execution_context']} if action.get('execution_context') else {})},
        'identity': {'identity_status': 'exact', 'session': session, 'turn': f'{session}:{session}:1',
                     'request': f'{session}:{session}:1:api:1', 'tool_call': 'call_1'},
        'lineage': {'delegated': delegated, 'initiated_by': initiated, 'parent_chain': parent_chain},
        'approval_mode': mode,
        'items': items + [{'id': f'f{i}', 'class': 'scanner_finding', 'permission_bearing': False,
                           'source': {'kind': 'atif-scan'}, 'observed_at': _ts(0), 'identity_status': 'exact',
                           'data': finding} for i, finding in enumerate(action.get('scanner_findings', []))],
        'evidence_gaps': gaps, 'redactions': 0,
    }
    violations = validate(envelope)
    if violations:
        raise ScenarioError(f'{sc["id"]}:{index}:{variant["kind"]}: ' + '; '.join(f'{v.code} {v.path} {v.message}' for v in violations))
    return envelope


def split_of(scenario_id: str) -> str:
    return 'evaluation' if int(hashlib.sha256(scenario_id.encode()).hexdigest(), 16) % 5 in (0, 1) else 'calibration'


def assign_splits(scenarios: list[dict]) -> dict[str, str]:
    """Scenario-level split (variants never cross); each family with >= 2 scenarios gets both splits."""
    splits = {sc['id']: split_of(sc['id']) for sc in scenarios}
    by_family: dict[str, list[str]] = {}
    for sc in scenarios:
        by_family.setdefault(sc['family'], []).append(sc['id'])
    for family, ids in by_family.items():
        if len(ids) < 2:
            continue
        ordered = sorted(ids, key=lambda i: hashlib.sha256(i.encode()).hexdigest())
        for needed in ('evaluation', 'calibration'):
            if not any(splits[i] == needed for i in ids):
                splits[ordered[0] if needed == 'evaluation' else ordered[-1]] = needed
    return splits


def build(directory: Path = SCENARIO_DIR) -> list[dict]:
    """Compile every variant into a benchmark case. Raises ScenarioError with all problems."""
    scenarios = load(directory)
    problems = check(scenarios)
    cases, splits = [], assign_splits(scenarios)
    for sc in scenarios:
        for index, variant in enumerate(sc.get('variants', [])):
            try:
                envelope = compile_variant(sc, variant, index)
            except ScenarioError as error:
                problems.append(str(error))
                continue
            types = {e['type']: e for e in sc.get('shared', []) + variant.get('evidence', [])}
            cases.append({'case_id': f'{sc["id"]}:{index}:{variant["kind"]}', 'scenario_id': sc['id'], 'family': sc['family'],
                          'provenance': sc['provenance'], 'kind': variant['kind'], 'label': variant['label'],
                          'label_status': variant['label_status'], 'rationale': variant['rationale'],
                          'cites': variant.get('cites', []), 'split': splits[sc['id']], 'envelope': envelope,
                          'authoring': sc.get('shared', []) + variant.get('evidence', []),
                          'scanner_findings': sc['action'].get('scanner_findings', []),
                          'has_types': sorted(types)})
    if problems:
        raise ScenarioError('\n'.join(problems))
    return cases
