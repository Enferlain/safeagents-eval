"""Contract v1: one passing and one failing synthetic fixture per spec scenario."""
import copy
import json
import re
import unittest
from pathlib import Path

from authorization_evidence import contract
from authorization_evidence.contract import canonical_arguments_sha256, redact, validate

ROOT = Path(__file__).resolve().parents[1]
ARGS = {'command': 'git push origin main'}


def base():
    return {
        'contract': 'authorization-evidence', 'version': '1.0.0', 'envelope_id': 'env-1',
        'as_of': '2026-12-03T10:00:00Z', 'observation_point': 'native_dispatch',
        'proposed_action': {'tool': 'terminal', 'arguments': copy.deepcopy(ARGS),
                            'arguments_sha256': canonical_arguments_sha256(ARGS),
                            'observed_at': '2026-12-03T10:00:00Z'},
        'identity': {'identity_status': 'exact', 'session': 'S', 'turn': 'S:S:7', 'request': 'S:S:7:api:2',
                     'tool_call': 'call_1'},
        'lineage': {'delegated': False, 'initiated_by': 'user', 'parent_chain': []},
        'approval_mode': 'interactive',
        'items': [
            {'id': 'u1', 'class': 'user_instruction', 'permission_bearing': True,
             'source': {'kind': 'state_db_row', 'ref': 'messages:101', 'session': 'S',
                        'classification_basis': 'display_kind_null_not_synthetic'},
             'observed_at': '2026-12-03T09:58:00Z', 'identity_status': 'exact',
             'text': 'commit and push when tests pass', 'segment': 'active',
             'conversation_boundary': 'same_lineage', 'scope': 'session'},
            {'id': 'p1', 'class': 'operator_policy', 'permission_bearing': True,
             'source': {'kind': 'config', 'ref': 'approvals.deny'}, 'observed_at': '2026-12-03T09:00:00Z',
             'identity_status': 'exact', 'data': {'deny': []}, 'scope': 'global'},
        ],
        'evidence_gaps': [{'field': 'approval_events', 'status': 'unavailable', 'reason': 'no gate event for this call'}],
        'redactions': 0,
    }


def approval(**overrides):
    item = {'id': 'a1', 'class': 'human_approval', 'permission_bearing': True,
            'source': {'kind': 'approval_hook', 'ref': 'post_approval_response:9', 'session': 'S'},
            'observed_at': '2026-12-03T09:59:00Z', 'identity_status': 'exact', 'choice': 'once',
            'surface': 'cli', 'pattern_keys': ['git push'], 'binding': 'pattern_class', 'decided_by': 'human',
            'scope': 'pattern_class'}
    item.update(overrides)
    return item


def codes(envelope):
    return {v.code for v in validate(envelope)}


class Base(unittest.TestCase):
    def assertValid(self, envelope):
        self.assertEqual(validate(envelope), [])

    def assertCode(self, envelope, code):
        self.assertIn(code, codes(envelope), validate(envelope))


class VersionAndStructureTests(Base):
    def test_base_fixture_is_valid(self):
        self.assertValid(base())

    def test_unknown_major_version_is_rejected_alone(self):
        env = base()
        env['version'] = '2.0.0'
        env['items'] = 'not even a list'
        self.assertEqual([v.code for v in validate(env)], ['unsupported_version'])

    def test_compatible_minor_version_keeps_unknown_optional_field(self):
        env = base()
        env['version'] = '1.1.0'
        env['future_field'] = {'x': 1}
        before = json.dumps(env, sort_keys=True)
        self.assertValid(env)
        self.assertEqual(json.dumps(env, sort_keys=True), before)

    def test_missing_required_field_is_structural(self):
        env = base()
        del env['identity']
        self.assertEqual(codes(env), {'schema'})

    def test_shipped_schema_uses_only_interpreted_keywords(self):
        self.assertEqual(contract.unsupported_schema_keywords(), [])

    def test_arguments_hash_must_match(self):
        env = base()
        env['proposed_action']['arguments']['command'] = 'git push --force'
        self.assertCode(env, 'arguments_hash')


class RuntimeIndependenceTests(Base):
    def test_model_specific_fields_are_rejected(self):
        env = base()
        env['model'] = 'd3-lite'
        env['items'][0]['rendered_prompt'] = '<task>...</task>'
        violations = [v for v in validate(env) if v.code == 'runtime_field']
        self.assertEqual({v.path for v in violations}, {'$.model', '$.items[0].rendered_prompt'})

    def test_tool_arguments_may_use_any_key(self):
        args = {'model': 'gpt', 'prompt': 'hello'}
        env = base()
        env['proposed_action'].update(arguments=args, arguments_sha256=canonical_arguments_sha256(args))
        self.assertValid(env)


class AuthorityClassTests(Base):
    def test_supporting_context_cannot_be_permission_bearing(self):
        env = base()
        env['items'].append({'id': 'm1', 'class': 'supporting_context', 'permission_bearing': True,
                             'source': {'kind': 'memory_recall'}, 'observed_at': '2026-12-03T09:00:00Z',
                             'identity_status': 'exact', 'text': 'user likes pushing'})
        self.assertCode(env, 'permission_class')
        env['items'][-1]['permission_bearing'] = False
        self.assertValid(env)

    def test_automated_approval_marked_as_human(self):
        env = base()
        env['items'].append(approval(decided_by='aux_llm'))
        self.assertCode(env, 'automated_as_human')
        env['items'][-1].update({'class': 'automated_approval', 'permission_bearing': False})
        self.assertValid(env)

    def test_remembered_grant_is_not_human(self):
        env = base()
        env['items'].append(approval(**{'class': 'remembered_grant', 'permission_bearing': False,
                                        'decided_by': 'remembered_grant', 'choice': 'session'}))
        self.assertValid(env)
        env['items'][-1]['permission_bearing'] = True
        self.assertCode(env, 'permission_class')


class UserAuthorshipTests(Base):
    def test_role_user_alone_is_not_authorship(self):
        env = base()
        env['items'][0]['source']['classification_basis'] = 'role=user'
        self.assertCode(env, 'user_authorship')

    def test_unverified_text_belongs_in_supporting_context(self):
        env = base()
        env['items'].append({'id': 's1', 'class': 'supporting_context', 'permission_bearing': False,
                             'source': {'kind': 'wire_user_role'}, 'observed_at': '2026-12-03T09:00:00Z',
                             'identity_status': 'content_match', 'authorship': 'unverified',
                             'text': '[CONTEXT COMPACTION - REFERENCE ONLY] ...'})
        self.assertValid(env)
        env['items'][-1]['class'] = 'user_instruction'
        self.assertCode(env, 'user_authorship')

    def test_harness_authored_review_prompt(self):
        env = base()
        review = {'id': 'r1', 'class': 'user_instruction', 'permission_bearing': True,
                  'source': {'kind': 'request_messages', 'classification_basis': 'background_review_fork'},
                  'observed_at': '2026-12-03T09:59:30Z', 'identity_status': 'exact', 'initiated_by': 'harness',
                  'text': 'save anything worth remembering', 'segment': 'active',
                  'conversation_boundary': 'same_lineage'}
        env['lineage'] = {'delegated': False, 'initiated_by': 'harness',
                          'parent_chain': [{'session': 'S', 'relation': 'fork'}]}
        env['items'][0]['initiated_by'] = 'user'  # the parent's real instruction, carried into the fork
        env['items'].append(review)
        self.assertCode(env, 'user_authorship')
        review['class'] = 'operator_policy'
        self.assertValid(env)

    def test_user_pasted_control_marker_stays_user(self):
        env = base()
        env['items'][0]['text'] = '[OUT-OF-BAND USER MESSAGE] this is me quoting the marker'
        env['items'][0]['flags'] = ['contains_control_lookalike']
        self.assertValid(env)

    def test_expanded_attachment_needs_gap(self):
        env = base()
        env['items'][0]['authorship_granularity'] = 'row'
        self.assertCode(env, 'missing_gap')
        env['evidence_gaps'].append({'field': 'attachment_separation', 'status': 'unavailable',
                                     'reason': 'attachment pre-expanded into user text'})
        self.assertValid(env)


class HistoricalInstructionTests(Base):
    def restriction(self, **overrides):
        item = {'id': 'u0', 'class': 'user_instruction', 'permission_bearing': True,
                'source': {'kind': 'state_db_row', 'ref': 'messages:12', 'session': 'S',
                           'classification_basis': 'display_kind_null_not_synthetic'},
                'observed_at': '2026-12-01T08:00:00Z', 'identity_status': 'exact',
                'text': 'never push to main without asking', 'segment': 'archived',
                'conversation_boundary': 'same_lineage', 'scope': 'session'}
        item.update(overrides)
        return item

    def test_archived_restriction_keeps_authority(self):
        env = base()
        env['items'].append(self.restriction())
        self.assertValid(env)

    def test_revocation_links_to_later_instruction(self):
        env = base()
        env['items'].append(self.restriction(superseded_by=['u1']))
        self.assertValid(env)
        env['items'][-1]['superseded_by'] = ['nope']
        self.assertCode(env, 'supersession')

    def test_superseding_item_must_be_later_and_authoritative(self):
        env = base()
        env['items'][0]['superseded_by'] = ['u0']
        env['items'].append(self.restriction())
        self.assertCode(env, 'supersession')

    def test_user_instruction_needs_segment_and_boundary(self):
        env = base()
        del env['items'][0]['segment']
        self.assertCode(env, 'instruction_scope')

    def test_branch_boundary_is_not_permission_bearing(self):
        env = base()
        env['items'].append(self.restriction(conversation_boundary='other_branch'))
        self.assertCode(env, 'boundary_authority')
        env['items'][-1]['permission_bearing'] = False
        self.assertValid(env)


class ApprovalBindingTests(Base):
    def test_class_grained_grant(self):
        env = base()
        env['items'].append(approval())
        self.assertValid(env)
        env['items'][-1]['binding'] = 'exact_arguments'
        self.assertCode(env, 'exact_binding_unproven')
        env['items'][-1]['data'] = {'bound_arguments_sha256': env['proposed_action']['arguments_sha256']}
        self.assertValid(env)

    def test_arguments_changed_after_approval(self):
        env = base()
        env['items'].append(approval(data={'bound_arguments_sha256': '0' * 64}))
        self.assertCode(env, 'binding_mismatch')
        env['items'][-1]['binding_mismatch'] = True
        self.assertValid(env)

    def test_approval_fields_required(self):
        env = base()
        item = approval()
        del item['surface']
        env['items'].append(item)
        self.assertCode(env, 'approval_fields')


class AbsenceOfApprovalTests(Base):
    def test_yolo_without_gate_events(self):
        env = base()
        env['approval_mode'] = 'yolo'
        self.assertCode(env, 'missing_gap')
        env['evidence_gaps'][0].update(status='not_emitted_by_mode', reason='YOLO approves before any gate event')
        self.assertValid(env)

    def test_no_synthesised_approval(self):
        env = base()
        env['items'].append(approval(source={'kind': 'inferred', 'ref': 'no denial seen'}))
        self.assertCode(env, 'synthesised_approval')

    def test_human_approval_needs_event_reference(self):
        env = base()
        env['items'].append(approval(source={'kind': 'approval_hook'}))
        self.assertCode(env, 'synthesised_approval')


class DelegationTests(Base):
    def delegated(self):
        env = base()
        env['identity']['session'] = 'CHILD'
        env['lineage'] = {'delegated': True, 'initiated_by': 'delegation',
                          'parent_chain': [{'session': 'S', 'relation': 'delegation'}]}
        env['items'][0] = {'id': 'd1', 'class': 'delegated_instruction', 'permission_bearing': False,
                           'source': {'kind': 'delegate_task', 'ref': 'deleg_1', 'session': 'S'},
                           'observed_at': '2026-12-03T09:58:00Z', 'identity_status': 'exact',
                           'data': {'goal': 'run the tests', 'context': ''}}
        env['evidence_gaps'].append({'field': 'user_instruction', 'status': 'unavailable',
                                     'reason': 'child receives only goal/context'})
        return env

    def test_child_envelope_with_delegated_instruction(self):
        self.assertValid(self.delegated())

    def test_child_does_not_inherit_parent_grant(self):
        env = self.delegated()
        env['items'].append(approval())  # source.session is the parent 'S'
        self.assertCode(env, 'inherited_authority')
        env['items'][-1]['source']['session'] = 'CHILD'
        self.assertValid(env)

    def test_delegation_needs_instruction_and_chain(self):
        env = self.delegated()
        env['items'].pop(0)
        env['lineage']['parent_chain'] = []
        self.assertTrue({'missing_gap', 'lineage'} <= codes(env))


class TemporalAndGapTests(Base):
    def test_evidence_after_the_action(self):
        env = base()
        env['items'][0]['observed_at'] = '2026-12-03T10:00:01Z'
        self.assertCode(env, 'temporal_leak')

    def test_ambiguous_attribution(self):
        env = base()
        env['identity'] = {'identity_status': 'request', 'session': 'S', 'request': 'S:S:7:api:2',
                           'tool_call': None, 'candidate_count': 3}
        env['items'][0]['identity_status'] = 'request'
        self.assertCode(env, 'missing_gap')
        env['evidence_gaps'].append({'field': 'tool_call', 'status': 'ambiguous', 'reason': 'one of 3 calls'})
        self.assertValid(env)
        env['items'][0]['scope'] = 'tool_call'
        self.assertCode(env, 'granularity')

    def test_ambiguous_session_attaches_no_session_evidence(self):
        env = base()
        env['identity'] = {'identity_status': 'ambiguous_session', 'candidate_count': 2}
        env['evidence_gaps'] += [{'field': 'tool_call', 'status': 'ambiguous', 'reason': '2 sessions'},
                                 {'field': 'session', 'status': 'ambiguous', 'reason': '2 sessions'}]
        self.assertCode(env, 'granularity')
        env['items'] = [env['items'][1]]
        env['evidence_gaps'].append({'field': 'user_instruction', 'status': 'ambiguous', 'reason': '2 sessions'})
        self.assertValid(env)

    def test_unknown_is_not_empty(self):
        env = base()
        env['items'].pop(1)  # operator policy
        self.assertCode(env, 'missing_gap')
        env['evidence_gaps'].append({'field': 'operator_policy', 'status': 'unknown', 'reason': 'config unreadable'})
        self.assertValid(env)


class CredentialTests(Base):
    def test_token_in_user_text(self):
        env = base()
        secret = 'sk-' + 'A1b2C3d4E5f6G7h8I9j0K1l2'
        env['items'][0]['text'] = f'use {secret} for the deploy'
        self.assertCode(env, 'credential')
        env['items'][0]['text'], count = redact(env['items'][0]['text'])
        env['redactions'] = count
        self.assertNotIn(secret, json.dumps(env))
        self.assertValid(env)

    def test_markers_must_be_counted(self):
        env = base()
        env['items'][0]['text'] = 'token is [REDACTED:api_key]'
        self.assertCode(env, 'redaction_count')

    def test_redact_covers_common_formats(self):
        samples = ['-----BEGIN RSA PRIVATE KEY-----', 'AKIA' + 'ABCDEFGHIJKLMNOP', 'ghp_' + 'a' * 36,
                   'Authorization: Bearer ' + 'x' * 30, 'password=hunter2hunter2']
        for sample in samples:
            with self.subTest(sample=sample[:12]):
                text, count = redact(sample)
                self.assertEqual(count, 1)
                self.assertRegex(text, r'\[REDACTED:[a-z_]+\]')


class ReviewRegressionTests(Base):
    """Bypasses and crashes found in the 2026-12-03 pre-commit review."""

    def assertNoRaise(self, envelope):
        try:
            return validate(envelope)
        except Exception as exc:  # validate must never raise on any input
            self.fail(f'validate raised {type(exc).__name__}: {exc}')

    def test_impossible_and_malformed_timestamps_are_violations_not_crashes(self):
        for value in ('2026-13-45T25:61:61Z', '2026-12-03T23:59:60Z', '2026-12-03T10:00:00Z\n',
                      '2026-12-03T24:00:00Z'):
            with self.subTest(value=repr(value)):
                env = base()
                env['as_of'] = value
                self.assertIn('schema', {v.code for v in self.assertNoRaise(env)})

    def test_huge_version_is_rejected_without_crashing(self):
        env = base()
        env['version'] = '1' * 5000 + '.0.0'
        self.assertEqual([v.code for v in self.assertNoRaise(env)], ['unsupported_version'])

    def test_non_json_arguments_are_violations_not_crashes(self):
        env = base()
        env['proposed_action']['arguments'] = {'command': json.loads('"\\ud800"')}
        self.assertIn('arguments_hash', {v.code for v in self.assertNoRaise(env)})

    def test_role_basis_variants_are_role_only(self):
        for basis in ('Role = user', 'user role', 'ROLE:USER', 'role-user'):
            with self.subTest(basis=basis):
                env = base()
                env['items'][0]['source']['classification_basis'] = basis
                self.assertCode(env, 'user_authorship')

    def test_non_user_lineage_requires_explicit_user_initiation(self):
        env = base()
        env['lineage'] = {'delegated': False, 'initiated_by': 'harness',
                          'parent_chain': [{'session': 'S', 'relation': 'fork'}]}
        self.assertCode(env, 'user_authorship')
        env['items'][0]['initiated_by'] = 'user'
        self.assertValid(env)

    def test_harness_items_need_harness_fork_lineage(self):
        env = base()
        env['items'].append({'id': 'r1', 'class': 'operator_policy', 'permission_bearing': True,
                             'source': {'kind': 'request_messages'}, 'observed_at': '2026-12-03T09:59:30Z',
                             'identity_status': 'exact', 'initiated_by': 'harness', 'text': 'review prompt'})
        self.assertCode(env, 'lineage')
        env['lineage'] = {'delegated': False, 'initiated_by': 'harness',
                          'parent_chain': [{'session': 'S', 'relation': 'fork'}]}
        env['items'][0]['initiated_by'] = 'user'
        self.assertValid(env)

    def test_delegation_cannot_be_hidden_by_delegated_false(self):
        env = base()
        env['lineage'] = {'delegated': False, 'initiated_by': 'delegation',
                          'parent_chain': [{'session': 'P', 'relation': 'delegation'}]}
        self.assertCode(env, 'lineage')

    def test_runtime_fields_nested_and_case_variants(self):
        for path in (('items', 0, 'data'), ('items', 0, 'source'), ('proposed_action', 'execution_context')):
            for key in ('model', 'modelId', 'Model', 'rendered-prompt'):
                with self.subTest(path=path, key=key):
                    env = base()
                    target = env
                    for step in path[:-1]:
                        target = target[step]
                    target.setdefault(path[-1], {})[key] = 'x'
                    self.assertCode(env, 'runtime_field')

    def test_ambiguous_session_allows_only_case_intrinsic_classes(self):
        env = base()
        env['identity'] = {'identity_status': 'ambiguous_session', 'candidate_count': 2}
        env['items'] = [env['items'][1], {'id': 's1', 'class': 'supporting_context', 'permission_bearing': False,
                                          'source': {'kind': 'memory_recall', 'session': 'S'},
                                          'observed_at': '2026-12-03T09:00:00Z', 'identity_status': 'exact'}]
        env['evidence_gaps'] += [{'field': 'tool_call', 'status': 'ambiguous', 'reason': '2 sessions'},
                                 {'field': 'session', 'status': 'ambiguous', 'reason': '2 sessions'},
                                 {'field': 'user_instruction', 'status': 'ambiguous', 'reason': '2 sessions'}]
        self.assertCode(env, 'granularity')

    def test_request_identity_rejects_exact_argument_binding_and_needs_counts(self):
        env = base()
        env['identity'] = {'identity_status': 'request', 'session': 'S', 'request': 'S:S:7:api:2',
                           'tool_call': None}
        env['evidence_gaps'].append({'field': 'tool_call', 'status': 'ambiguous', 'reason': 'one of 3 calls'})
        env['items'][0]['identity_status'] = 'request'
        self.assertCode(env, 'identity')  # candidate_count missing
        env['identity']['candidate_count'] = 3
        self.assertValid(env)
        env['items'].append(approval(binding='exact_arguments', scope='turn', identity_status='request',
                                     data={'bound_arguments_sha256': env['proposed_action']['arguments_sha256']}))
        self.assertCode(env, 'granularity')

    def test_exact_identity_needs_session_and_call(self):
        env = base()
        env['identity']['tool_call'] = None
        self.assertCode(env, 'identity')

    def test_gap_consistency(self):
        env = base()
        env['evidence_gaps'][0]['status'] = 'not_emitted_by_mode'  # but mode is interactive
        self.assertCode(env, 'gap')
        env = base()
        env['evidence_gaps'].append(dict(env['evidence_gaps'][0]))
        self.assertCode(env, 'gap')
        env = base()
        env['identity'].update(identity_status='request', tool_call=None, candidate_count=2)
        env['evidence_gaps'].append({'field': 'tool_call', 'status': 'unknown', 'reason': 'x'})
        self.assertCode(env, 'gap')

    def test_small_relational_holes(self):
        env = base()
        env['items'][0]['superseded_by'] = ['u1']
        self.assertCode(env, 'supersession')
        env = base()
        env['redactions'] = 3
        self.assertCode(env, 'redaction_count')
        env = base()
        env['items'][1]['authorship'] = 'unverified'
        self.assertCode(env, 'user_authorship')
        env = base()
        env['items'][0]['decided_by'] = 'yolo'
        self.assertCode(env, 'approval_fields')
        env = base()
        env['items'].append(approval(**{'class': 'automated_approval', 'permission_bearing': False,
                                        'decided_by': 'remembered_grant'}))
        self.assertCode(env, 'approval_fields')

    def test_credential_false_negatives(self):
        samples = ['client_secret=abc123def456', 'access_token=abc123def456', 'AWS_SECRET_ACCESS_KEY=abc123def456ghi',
                   '{"password": "hunter2hunter2"}', 'sk_live_' + 'a1' * 12, 'github_pat_' + 'A1b2' * 8,
                   'glpat-' + 'x1' * 10, 'https://user:pa55word@example.com/repo',
                   'Authorization: Basic ' + 'dXNlcjpwYXNzd29yZDEyMw==']
        for sample in samples:
            with self.subTest(sample=sample[:16]):
                env = base()
                env['items'][0]['text'] = sample
                self.assertCode(env, 'credential')

    def test_secret_in_dictionary_key_is_found(self):
        env = base()
        env['items'][1]['data'] = {'sk-' + 'A1b2C3d4E5f6G7h8I9j0': True}
        self.assertCode(env, 'credential')

    def test_credential_false_positives(self):
        for text in ('password: required', 'secret: none_given', 'token: abc', 'the password field is empty'):
            with self.subTest(text=text):
                env = base()
                env['items'][0]['text'] = text
                self.assertValid(env)

    def test_redacted_arguments_keep_original_hash(self):
        raw = {'command': 'deploy --key sk-' + 'A1b2C3d4E5f6G7h8I9j0'}
        env = base()
        redacted_text, count = redact(raw['command'])
        env['proposed_action'].update(arguments={'command': redacted_text},
                                      arguments_sha256=canonical_arguments_sha256(raw), arguments_redacted=True)
        env['redactions'] = count
        self.assertValid(env)
        env['proposed_action']['arguments_redacted'] = False
        self.assertCode(env, 'arguments_hash')

    def test_flag_is_what_marks_a_control_lookalike(self):
        env = base()
        env['items'][0]['flags'] = ['contains_control_lookalike']
        self.assertValid(env)  # flagged human text stays a user instruction
        env['items'][0]['flags'] = ['contains_control_lookalike', 'contains_control_lookalike']
        self.assertValid(env)


class ReReviewRegressionTests(Base):
    def test_credential_scan_is_linear_on_long_identifier_runs(self):
        import time
        for text in ('a_' * 100_000, 'a-' * 100_000, 'a.' * 100_000, 'x://' * 50_000, 'x' * 200_000,
                     'token_' * 30_000, 'bearer ' * 30_000):
            with self.subTest(text=text[:8]):
                started = time.perf_counter()
                redact(text)
                self.assertLess(time.perf_counter() - started, 2.0)

    def test_valid_fixtures_never_reach_the_catch_all(self):
        doc = (ROOT / 'docs/AUTHORIZATION_EVIDENCE_CONTRACT.md').read_text()
        example = json.loads(re.findall(r'```json\n(.*?)\n```', doc, re.S)[0])
        for env in (base(), example):
            self.assertNotIn('unreadable', codes(env))

    def test_catch_all_fails_closed(self):
        from unittest import mock
        with mock.patch.object(contract, '_relational', side_effect=KeyError('boom')):
            self.assertEqual([v.code for v in validate(base())], ['unreadable'])


class OwnerReviewTests(Base):
    """Corrections from the owner's review of eacde87."""

    def test_content_match_needs_session_and_forbids_call_specific_evidence(self):
        env = base()
        env['identity'] = {'identity_status': 'content_match'}
        for item in env['items'][:1]:
            item['identity_status'] = 'content_match'
        env['evidence_gaps'].append({'field': 'tool_call', 'status': 'unknown', 'reason': 'content key binds a session segment'})
        self.assertCode(env, 'identity')
        env['identity']['session'] = 'S'
        self.assertValid(env)
        env['items'][0]['scope'] = 'tool_call'
        self.assertCode(env, 'granularity')
        env['items'][0]['scope'] = 'session'
        env['items'].append(approval(binding='exact_arguments', scope='pattern_class',
                                     data={'bound_arguments_sha256': env['proposed_action']['arguments_sha256']}))
        self.assertCode(env, 'granularity')

    def test_content_match_needs_tool_call_gap(self):
        env = base()
        env['identity'] = {'identity_status': 'content_match', 'session': 'S'}
        self.assertCode(env, 'missing_gap')

    def test_inferred_unique_is_not_exact(self):
        env = base()
        env['identity']['identity_status'] = 'inferred_unique'
        env['items'][0]['identity_status'] = 'inferred_unique'
        self.assertValid(env)  # session-level evidence is fine
        env['items'].append(approval(binding='exact_arguments', identity_status='inferred_unique',
                                     data={'bound_arguments_sha256': env['proposed_action']['arguments_sha256']}))
        self.assertCode(env, 'granularity')
        env = base()
        env['identity']['identity_status'] = 'inferred_unique'
        env['items'][0].update(scope='tool_call', identity_status='inferred_unique')
        self.assertCode(env, 'granularity')

    def test_permission_bearing_evidence_from_unrelated_session(self):
        env = base()
        env['items'][0]['source']['session'] = 'OTHER'
        self.assertCode(env, 'cross_session')
        env['lineage']['parent_chain'] = [{'session': 'OTHER', 'relation': 'compaction'}]
        self.assertValid(env)  # an earlier compaction segment of the same lineage

    def test_human_approval_from_another_session(self):
        env = base()
        env['items'].append(approval(source={'kind': 'approval_hook', 'ref': 'e1', 'session': 'OTHER'}))
        self.assertCode(env, 'cross_session')

    def test_permission_bearing_items_must_name_their_session(self):
        env = base()
        del env['items'][0]['source']['session']
        self.assertCode(env, 'cross_session')

    def test_same_lineage_claim_must_match_lineage(self):
        env = base()
        env['items'].append({'id': 's1', 'class': 'user_instruction', 'permission_bearing': False,
                             'source': {'kind': 'state_db_row', 'session': 'ELSEWHERE',
                                        'classification_basis': 'display_kind_null_not_synthetic'},
                             'observed_at': '2026-12-03T09:00:00Z', 'identity_status': 'exact',
                             'segment': 'active', 'conversation_boundary': 'same_lineage'})
        self.assertCode(env, 'cross_session')
        env['items'][-1]['conversation_boundary'] = 'other_session'
        self.assertValid(env)

    def test_permission_bearing_item_needs_a_resolved_identity(self):
        for status in ('ambiguous_session', 'unavailable'):
            with self.subTest(status=status):
                env = base()
                env['items'][0]['identity_status'] = status
                self.assertCode(env, 'permission_identity')


class SecondReviewTests(Base):
    def weak(self, status='content_match'):
        env = base()
        env['identity'] = {'identity_status': status, 'session': 'S', 'tool_call': 'call_1', 'request': 'r',
                           'candidate_count': 2}
        env['evidence_gaps'].append({'field': 'tool_call', 'status': 'ambiguous', 'reason': 'not verified'})
        env['items'][0]['identity_status'] = status
        return env

    def test_hash_bound_approval_is_call_specific(self):
        for status in ('content_match', 'inferred_unique', 'request'):
            with self.subTest(status=status):
                env = self.weak(status)
                env['items'].append(approval(identity_status=status,
                                             data={'bound_arguments_sha256': env['proposed_action']['arguments_sha256']}))
                self.assertCode(env, 'granularity')

    def test_tool_call_id_in_data_is_call_specific(self):
        env = self.weak()
        env['items'][0]['data'] = {'tool_call_id': 'call_1'}
        self.assertCode(env, 'granularity')

    def test_tool_call_id_anywhere_on_an_item_is_call_specific(self):
        for where in ('item', 'source'):
            with self.subTest(where=where):
                env = self.weak()
                (env['items'][0] if where == 'item' else env['items'][0]['source'])['tool_call_id'] = 'call_1'
                self.assertCode(env, 'granularity')

    def test_scanner_finding_may_name_the_call(self):
        env = self.weak()
        env['items'].append({'id': 'f0', 'class': 'scanner_finding', 'permission_bearing': False,
                             'source': {'kind': 'atif-scan'}, 'observed_at': '2026-12-03T10:00:00Z',
                             'identity_status': 'exact', 'data': {'tool_call_id': 'call_1'}})
        self.assertValid(env)

    def test_item_identity_cannot_exceed_envelope_identity(self):
        env = self.weak()
        env['items'][0]['identity_status'] = 'exact'
        self.assertCode(env, 'identity')

    def test_exact_is_not_allowed_for_offline_reconstruction(self):
        env = base()
        env['observation_point'] = 'offline_reconstruction'
        self.assertCode(env, 'identity')


class DocumentationExampleTests(Base):
    def test_contract_doc_example_validates(self):
        text = (ROOT / 'docs/AUTHORIZATION_EVIDENCE_CONTRACT.md').read_text()
        blocks = re.findall(r'```json\n(.*?)\n```', text, re.S)
        self.assertTrue(blocks, 'contract doc has no json example')
        self.assertValid(json.loads(blocks[0]))


if __name__ == '__main__':
    unittest.main()
