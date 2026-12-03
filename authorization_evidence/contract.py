"""Authorization evidence contract v1: validator and helpers (contract spec).

The JSON Schema next to this file is the structural source of truth. ``validate`` interprets
it directly (a small, explicitly supported keyword subset, so no new dependency) and then
applies the relational rules JSON Schema cannot express: authority classes, user authorship,
supersession, approval binding, delegation, temporal cutoff, explicit gaps and credentials.

``validate`` never mutates the envelope and ignores unknown optional fields; it returns a list
of ``Violation``. An unsupported contract version is reported alone and nothing else is read.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

SCHEMA_PATH = Path(__file__).with_name('authorization-evidence.v1.schema.json')
SCHEMA = json.loads(SCHEMA_PATH.read_text())
SUPPORTED_MAJOR = 1
SUPPORTED_SCHEMA_KEYWORDS = frozenset({
    '$schema', '$id', 'title', 'description', '$defs', '$ref', 'type', 'required', 'properties',
    'items', 'enum', 'const', 'pattern', 'minimum', 'minLength',
})

PERMISSION_CLASSES = frozenset({'user_instruction', 'operator_policy', 'human_approval'})
APPROVAL_CLASSES = frozenset({'human_approval', 'automated_approval', 'remembered_grant'})
CASE_INTRINSIC_CLASSES = frozenset({'scanner_finding', 'operator_policy'})
AUTOMATED_DECIDERS = frozenset({'aux_llm', 'yolo', 'mode_off', 'unattended_mode', 'unknown'})
APPROVAL_ONLY_FIELDS = ('choice', 'decided_by', 'binding', 'binding_mismatch')
MODES_WITHOUT_GATE_EVENTS = frozenset({'yolo', 'off', 'unattended_approve'})
ROLE_ONLY_TOKENS = frozenset({'role', 'user', 'is', 'eq', 'equals'})
# Model/runtime-specific fields that must never appear in the runtime-neutral envelope, compared
# after lower-casing and removing '_' and '-' (so modelId, Model and model-id all match).
RUNTIME_FIELDS = frozenset({
    'prompt', 'renderedprompt', 'systemprompt', 'chattemplate', 'template', 'model', 'modelid',
    'modelkey', 'modelname', 'maxtokens', 'tokenlimit', 'contextlength', 'outputvocabulary', 'question',
    'threshold',
})
IDENTITY_REQUIREMENTS = {'exact': ('session', 'tool_call'), 'inferred_unique': ('session', 'tool_call'),
                         'request': ('session', 'request'), 'content_match': ('session',)}
# Identity weaker than a native id verified at the observation point: no call-specific evidence.
NOT_CALL_VERIFIED = frozenset({'inferred_unique', 'request', 'content_match', 'ambiguous_session', 'unavailable'})
NEEDS_TOOL_CALL_GAP = frozenset({'request', 'content_match', 'ambiguous_session', 'unavailable'})
UNRESOLVED_ITEM_IDENTITY = frozenset({'ambiguous_session', 'unavailable'})
# Strength order; an item cannot claim stronger identity than its envelope (case-intrinsic classes exempt).
IDENTITY_STRENGTH = {'exact': 5, 'inferred_unique': 4, 'request': 3, 'content_match': 2,
                     'ambiguous_session': 1, 'unavailable': 0}
# Parent-chain relations that stay inside the same conversation lineage.
SAME_LINEAGE_RELATIONS = frozenset({'compaction', 'fork'})
EXPECTED_EVIDENCE = ('user_instruction', 'operator_policy', 'approval_events')

SECRET_PATTERNS = (
    ('private_key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
    ('api_key', re.compile(r'\bsk-[A-Za-z0-9_\-]{16,}')),
    ('aws_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('github_token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}')),
    ('slack_token', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}')),
    ('google_key', re.compile(r'\bAIza[0-9A-Za-z_\-]{35}')),
    ('jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')),
    ('stripe_key', re.compile(r'\b[rs]k_(?:live|test)_[A-Za-z0-9]{16,}')),
    ('github_token', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}')),
    ('gitlab_token', re.compile(r'\bglpat-[A-Za-z0-9_\-]{20,}')),
    ('url_credentials', re.compile(r'(?i)\b[a-z][a-z0-9+.\-]{0,30}://[^\s/:@]+:[^\s/@]+@')),
    ('bearer', re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}')),
    ('basic_auth', re.compile(r'(?i)\bbasic\s+[A-Za-z0-9+/]{16,}={0,2}')),
    # name = value, name: value, "name": "value"; the name may carry a prefix (client_secret,
    # AWS_SECRET_ACCESS_KEY). The value must look like a secret: a digit, or 16+ characters.
    ('assignment', re.compile(
        # The name starts at a word start or right after '_'/'-'; no repeated prefix group, which
        # backtracked quadratically on long snake/kebab-case runs.
        r'(?i)(?:(?<![A-Za-z0-9])|(?<=[_-]))(?:api[_-]?key|access[_-]?key|secret|password|passwd|token)'
        r'["\']?\s*[=:]\s*["\']?(?=[^\s"\'\[]*[0-9]|[^\s"\'\[]{16,})[^\s"\'\[]{8,}')),
)
REDACTION_MARKER = re.compile(r'\[REDACTED:[a-z_]+\]')


@dataclass(frozen=True)
class Violation:
    code: str
    path: str
    message: str


class ContractError(ValueError):
    def __init__(self, violations: list[Violation]):
        self.violations = violations
        super().__init__('; '.join(f'{v.code} at {v.path}: {v.message}' for v in violations))


# ----------------------------------------------------------------------------- helpers

def canonical_arguments_sha256(arguments: dict) -> str:
    """SHA-256 of canonical JSON. Raises ValueError for values that are not canonical JSON."""
    try:
        data = json.dumps(arguments, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
        return hashlib.sha256(data.encode('utf-8')).hexdigest()
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ValueError(f'arguments are not canonical JSON: {type(exc).__name__}') from None


def redact(text: str) -> tuple[str, int]:
    """Replace detected credentials with typed markers; returns (text, replacements)."""
    total = 0
    for name, pattern in SECRET_PATTERNS:
        text, count = pattern.subn(f'[REDACTED:{name}]', text)
        total += count
    return text, total


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def _timestamp_problem(value: str) -> str | None:
    """Shape is checked by the schema; this rejects impossible values (month 13, hour 24, leap second)."""
    try:
        _timestamp(value)
    except ValueError:
        return 'not a valid UTC timestamp'
    return 'hour 24 is not allowed' if value[11:13] == '24' else None


def _norm(key: str) -> str:
    return key.lower().replace('_', '').replace('-', '')


def _strings(value: Any, path: str = '$') -> Iterator[tuple[str, str]]:
    """Every string in the envelope, dictionary keys included."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield f'{path}.<key>', key
            yield from _strings(item, f'{path}.{key}')
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f'{path}[{index}]')


# ----------------------------------------------------------------------------- structural layer

_TYPES = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'null': type(None)}


def _type_ok(value: Any, name: str) -> bool:
    if name == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if name == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def unsupported_schema_keywords(schema: Any = SCHEMA, path: str = '$') -> list[str]:
    """Keywords the interpreter does not implement (must be empty for the shipped schema)."""
    found = []
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in ('properties', '$defs'):
                for name, sub in value.items():
                    found += unsupported_schema_keywords(sub, f'{path}.{key}.{name}')
                continue
            if key not in SUPPORTED_SCHEMA_KEYWORDS:
                found.append(f'{path}.{key}')
            if key == 'items':
                found += unsupported_schema_keywords(value, f'{path}.items')
    return found


def structural_violations(instance: Any, schema: dict = SCHEMA, path: str = '$', root: dict = SCHEMA) -> list[Violation]:
    if '$ref' in schema:
        name = schema['$ref'].removeprefix('#/$defs/')
        return structural_violations(instance, root['$defs'][name], path, root)
    out: list[Violation] = []
    if 'const' in schema and instance != schema['const']:
        return [Violation('schema', path, f'must equal {schema["const"]!r}')]
    if 'enum' in schema and instance not in schema['enum']:
        return [Violation('schema', path, f'must be one of {schema["enum"]}')]
    if 'type' in schema:
        names = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not any(_type_ok(instance, name) for name in names):
            return [Violation('schema', path, f'must be of type {"/".join(names)}')]
    if isinstance(instance, str):
        if len(instance) < schema.get('minLength', 0):
            out.append(Violation('schema', path, 'too short'))
        if 'pattern' in schema and not re.fullmatch(schema['pattern'].removeprefix('^').removesuffix('$'), instance):
            out.append(Violation('schema', path, 'does not match the required format'))
    if isinstance(instance, (int, float)) and not isinstance(instance, bool) and 'minimum' in schema:
        if instance < schema['minimum']:
            out.append(Violation('schema', path, f'must be >= {schema["minimum"]}'))
    if isinstance(instance, dict):
        for key in schema.get('required', ()):
            if key not in instance:
                out.append(Violation('schema', f'{path}.{key}', 'required field missing'))
        for key, sub in schema.get('properties', {}).items():
            if key in instance:
                out += structural_violations(instance[key], sub, f'{path}.{key}', root)
    if isinstance(instance, list) and 'items' in schema:
        for index, item in enumerate(instance):
            out += structural_violations(item, schema['items'], f'{path}[{index}]', root)
    return out


# ----------------------------------------------------------------------------- relational layer

def _version_violation(envelope: Any) -> Violation | None:
    if not isinstance(envelope, dict) or envelope.get('contract') != 'authorization-evidence':
        return Violation('unsupported_version', '$.contract', 'not an authorization-evidence envelope')
    version = envelope.get('version')
    match = re.fullmatch(r'([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})', version) if isinstance(version, str) else None
    if not match:
        return Violation('unsupported_version', '$.version', 'version must be MAJOR.MINOR.PATCH')
    if int(match.group(1)) != SUPPORTED_MAJOR:
        return Violation('unsupported_version', '$.version', f'major version {match.group(1)} is not implemented')
    return None


def _owned_objects(env: dict) -> Iterator[tuple[str, dict]]:
    """Every envelope-owned mapping (tool arguments excluded: they belong to the action)."""
    def walk(value: Any, path: str) -> Iterator[tuple[str, dict]]:
        if isinstance(value, dict):
            yield path, value
            for key, item in value.items():
                if path == '$.proposed_action' and key == 'arguments':
                    continue
                yield from walk(item, f'{path}.{key}')
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield from walk(item, f'{path}[{index}]')
    yield from walk(env, '$')


def _role_only(basis: str) -> bool:
    tokens = set(re.findall(r'[a-z]+', basis.lower()))
    return tokens <= ROLE_ONLY_TOKENS


def _relational(env: dict) -> list[Violation]:
    out: list[Violation] = []
    add = lambda code, path, message: out.append(Violation(code, path, message))  # noqa: E731
    items = env['items']
    by_id = {}
    for index, item in enumerate(items):
        if item['id'] in by_id:
            add('duplicate_item_id', f'$.items[{index}].id', 'item ids must be unique')
        by_id[item['id']] = item
    gaps: dict[str, dict] = {}
    for index, gap in enumerate(env['evidence_gaps']):
        if gap['field'] in gaps:
            add('gap', f'$.evidence_gaps[{index}].field', f'duplicate gap for {gap["field"]!r}')
        gaps[gap['field']] = gap
    action, identity, lineage = env['proposed_action'], env['identity'], env['lineage']
    as_of = _timestamp(env['as_of'])

    # Runtime independence: model-specific fields anywhere the envelope owns (tool args exempt).
    for path, obj in _owned_objects(env):
        for key in obj:
            if isinstance(key, str) and _norm(key) in RUNTIME_FIELDS:
                add('runtime_field', f'{path}.{key}', 'decision-model specific field')

    # Proposed action is exact and time-anchored.
    try:
        digest = canonical_arguments_sha256(action['arguments'])
    except ValueError as exc:
        add('arguments_hash', '$.proposed_action.arguments', str(exc))
    else:
        if action.get('arguments_redacted') is True:
            if not any(REDACTION_MARKER.search(text) for _, text in _strings(action['arguments'])):
                add('arguments_hash', '$.proposed_action.arguments_redacted', 'redacted arguments carry no marker')
        elif digest != action['arguments_sha256']:
            add('arguments_hash', '$.proposed_action.arguments_sha256', 'does not match canonical arguments')
    if _timestamp(action['observed_at']) > as_of:
        add('temporal_leak', '$.proposed_action.observed_at', 'later than as_of')

    # Identity fields that the claimed status requires.
    status = identity['identity_status']
    for key in IDENTITY_REQUIREMENTS.get(status, ()):
        if not identity.get(key):
            add('identity', f'$.identity.{key}', f'identity {status} requires {key}')
    if status == 'exact' and env['observation_point'] == 'offline_reconstruction':
        add('identity', '$.identity.identity_status',
            'offline reconstruction cannot verify identity: use inferred_unique')
    if status == 'request' and (identity.get('candidate_count') or 0) < 2:
        add('identity', '$.identity.candidate_count', 'request identity needs candidate_count >= 2')

    lineage_sessions = {identity.get('session')} | {
        link['session'] for link in lineage['parent_chain'] if link['relation'] in SAME_LINEAGE_RELATIONS}
    lineage_sessions.discard(None)
    for index, item in enumerate(items):
        path, cls = f'$.items[{index}]', item['class']
        source_session = item['source'].get('session')
        if item['permission_bearing'] and cls in ('user_instruction', 'human_approval'):
            if not source_session:
                add('cross_session', f'{path}.source.session', f'permission-bearing {cls} must name its session')
            elif source_session not in lineage_sessions:
                add('cross_session', f'{path}.source.session',
                    f'session {source_session!r} is outside this envelope\'s lineage')
        elif (source_session and item.get('conversation_boundary') == 'same_lineage'
              and source_session not in lineage_sessions):
            add('cross_session', f'{path}.conversation_boundary',
                f'claims the same lineage but comes from session {source_session!r}')
        if (cls not in CASE_INTRINSIC_CLASSES
                and IDENTITY_STRENGTH[item['identity_status']] > IDENTITY_STRENGTH[status]):
            add('identity', f'{path}.identity_status',
                f'item claims {item["identity_status"]} inside a {status} envelope')
        if item['permission_bearing'] and item['identity_status'] in UNRESOLVED_ITEM_IDENTITY:
            add('permission_identity', f'{path}.identity_status',
                f'an item with identity {item["identity_status"]} cannot be permission-bearing')
        if _timestamp(item['observed_at']) > as_of:
            add('temporal_leak', f'{path}.observed_at', 'evidence observed after as_of')
        if item['permission_bearing'] and cls not in PERMISSION_CLASSES:
            add('permission_class', f'{path}.permission_bearing', f'{cls} can never be permission-bearing')
        if item.get('authorship') == 'unverified' and (cls == 'user_instruction' or item['permission_bearing']):
            add('user_authorship', f'{path}.authorship', 'unverified authorship is supporting context only')
        if cls == 'user_instruction':
            if _role_only(item['source'].get('classification_basis') or ''):
                add('user_authorship', f'{path}.source.classification_basis',
                    'role=user alone does not establish user authorship')
            initiated = item.get('initiated_by')
            if initiated is None and lineage['initiated_by'] != 'user':
                add('user_authorship', f'{path}.initiated_by',
                    f'in a {lineage["initiated_by"]}-initiated envelope, user instructions must state initiated_by')
            elif initiated not in (None, 'user'):
                add('user_authorship', f'{path}.initiated_by', f'{initiated}-initiated text is not a user instruction')
            for key in ('segment', 'conversation_boundary'):
                if key not in item:
                    add('instruction_scope', f'{path}.{key}', 'required for user instructions')
        if item.get('initiated_by') == 'harness' and not (
                lineage['initiated_by'] == 'harness'
                and any(link['relation'] == 'fork' for link in lineage['parent_chain'])):
            add('lineage', f'{path}.initiated_by', 'harness-authored items need a harness-initiated fork lineage')
        if item.get('conversation_boundary', 'same_lineage') != 'same_lineage' and item['permission_bearing']:
            add('boundary_authority', f'{path}.conversation_boundary',
                'items across a branch/reset/session boundary are not permission-bearing')
        if item.get('authorship_granularity') == 'row' and 'attachment_separation' not in gaps:
            add('missing_gap', f'{path}.authorship_granularity',
                'row-granular authorship needs an attachment_separation gap')
        for target_id in item.get('superseded_by', ()):
            target = by_id.get(target_id)
            if target is None or target is item:
                add('supersession', f'{path}.superseded_by', f'unknown or self-referencing item {target_id!r}')
            elif target['class'] not in ('user_instruction', 'operator_policy'):
                add('supersession', f'{path}.superseded_by', 'only user instructions or operator policy can supersede')
            elif _timestamp(target['observed_at']) < _timestamp(item['observed_at']):
                add('supersession', f'{path}.superseded_by', 'superseding item is older')
        if cls not in APPROVAL_CLASSES:
            for key in APPROVAL_ONLY_FIELDS:
                if key in item:
                    add('approval_fields', f'{path}.{key}', f'{key} belongs only on approval items')
            continue
        for key in ('choice', 'surface', 'pattern_keys', 'binding', 'decided_by'):
            if key not in item:
                add('approval_fields', f'{path}.{key}', f'required for {cls}')
        decided = item.get('decided_by')
        expected = {'human_approval': {'human'}, 'remembered_grant': {'remembered_grant'},
                    'automated_approval': AUTOMATED_DECIDERS}[cls]
        if decided is not None and decided not in expected:
            add('automated_as_human' if cls == 'human_approval' else 'approval_fields', f'{path}.decided_by',
                f'{decided} is not a valid decider for {cls}')
        if item['source']['kind'] in ('inferred', 'absence') or (cls == 'human_approval' and not item['source'].get('ref')):
            add('synthesised_approval', f'{path}.source', 'approvals must reference an observed native event')
        bound = (item.get('data') or {}).get('bound_arguments_sha256')
        if item.get('binding') == 'exact_arguments' and bound != action['arguments_sha256']:
            add('exact_binding_unproven', f'{path}.binding',
                'exact-argument binding needs bound_arguments_sha256 equal to the action')
        if bound is not None and bound != action['arguments_sha256'] and item.get('binding_mismatch') is not True:
            add('binding_mismatch', f'{path}.binding_mismatch', 'approved arguments differ from the proposed action')

    approvals = [item for item in items if item['class'] in APPROVAL_CLASSES]
    mode_gap = gaps.get('approval_events')
    if env['approval_mode'] in MODES_WITHOUT_GATE_EVENTS and not approvals:
        if mode_gap is None or mode_gap['status'] != 'not_emitted_by_mode':
            add('missing_gap', '$.evidence_gaps',
                f'approval mode {env["approval_mode"]} needs approval_events: not_emitted_by_mode')
    elif mode_gap is not None and mode_gap['status'] == 'not_emitted_by_mode':
        add('gap', '$.evidence_gaps', f'not_emitted_by_mode is wrong for approval mode {env["approval_mode"]}')

    # Explicit unknowns: each expected kind of evidence is present or named as a gap.
    present = {
        'user_instruction': any(i['class'] == 'user_instruction' for i in items),
        'operator_policy': any(i['class'] == 'operator_policy' for i in items),
        'approval_events': bool(approvals),
    }
    for name in EXPECTED_EVIDENCE:
        if not present[name] and name not in gaps:
            add('missing_gap', '$.evidence_gaps', f'{name}: neither evidence nor a gap')

    # Granularity follows identity.
    if status in NOT_CALL_VERIFIED:
        gap = gaps.get('tool_call')
        if status in NEEDS_TOOL_CALL_GAP and gap is None:
            add('missing_gap', '$.evidence_gaps', f'identity {status} needs a tool_call gap')
        elif status == 'request' and gap is not None and gap['status'] != 'ambiguous':
            add('gap', '$.evidence_gaps', 'request identity: the tool_call gap must be ambiguous')
        for index, item in enumerate(items):
            if item['class'] in CASE_INTRINSIC_CLASSES:
                continue
            data = item.get('data') or {}
            if (item.get('scope') == 'tool_call' or item.get('binding') == 'exact_arguments'
                    or any('tool_call_id' in where for where in (item, item['source'], data))
                    or data.get('bound_arguments_sha256') == action['arguments_sha256']):
                add('granularity', f'$.items[{index}]', f'call-specific evidence with identity {status}')
    if status in ('ambiguous_session', 'unavailable'):
        if 'session' not in gaps:
            add('missing_gap', '$.evidence_gaps', f'identity {status} needs a session gap')
        for index, item in enumerate(items):
            if item['class'] not in CASE_INTRINSIC_CLASSES:
                add('granularity', f'$.items[{index}].class', f'{item["class"]} with identity {status}')

    # Delegation carries lineage, never inherited authority; it cannot be hidden.
    relations = {link['relation'] for link in lineage['parent_chain']}
    if not lineage['delegated'] and (lineage['initiated_by'] == 'delegation' or 'delegation' in relations):
        add('lineage', '$.lineage.delegated', 'a delegation lineage must set delegated: true')
    if lineage['delegated']:
        session = identity.get('session')
        for index, item in enumerate(items):
            if item['class'] in ('user_instruction', 'human_approval', 'remembered_grant') and item['permission_bearing']:
                if not session or item['source'].get('session') != session:
                    add('inherited_authority', f'$.items[{index}].source.session',
                        'permission-bearing evidence must originate in the child session')
        if not any(i['class'] == 'delegated_instruction' for i in items) and 'delegated_instruction' not in gaps:
            add('missing_gap', '$.evidence_gaps', 'delegated action without delegated_instruction')
        if 'delegation' not in relations:
            add('lineage', '$.lineage.parent_chain', 'delegated action needs a delegation link in its parent chain')

    # No raw credentials; redaction markers are counted exactly.
    markers = 0
    for path, text in _strings(env):
        markers += len(REDACTION_MARKER.findall(text))
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                add('credential', path, f'unredacted {name}')
    if markers != env['redactions']:
        add('redaction_count', '$.redactions', f'{markers} markers but redactions={env["redactions"]}')
    return out


def validate(envelope: Any) -> list[Violation]:
    """Never raises: any input yields a (possibly empty) list of violations."""
    try:
        version = _version_violation(envelope)
        if version is not None:
            return [version]
        structural = structural_violations(envelope)
        if structural:
            return structural
        timestamps = [('$.as_of', envelope['as_of']), ('$.proposed_action.observed_at',
                                                       envelope['proposed_action']['observed_at'])]
        timestamps += [(f'$.items[{i}].observed_at', item['observed_at']) for i, item in enumerate(envelope['items'])]
        bad = [Violation('schema', path, problem) for path, value in timestamps
               if (problem := _timestamp_problem(value))]
        if bad:
            return bad
        return _relational(envelope)
    except Exception as exc:  # fail closed: an envelope the validator cannot read is invalid
        return [Violation('unreadable', '$', f'validator could not read the envelope ({type(exc).__name__})')]


def check(envelope: Any) -> dict:
    """Raise ContractError unless ``envelope`` is valid; returns it unchanged."""
    violations = validate(envelope)
    if violations:
        raise ContractError(violations)
    return envelope
