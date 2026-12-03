"""Case attribution: synthetic fixtures mirroring real store shapes, plus an opt-in golden check."""
import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from authorization_evidence import attribution
from authorization_evidence.attribution import attribute, window_join

GOLDEN = Path(__file__).with_name('golden') / 'attribution-85.json'


def route(sid, n, t, task=None):
    task = task or sid
    return {'time': t, 'session_id': sid, 'turn_id': f'{sid}:{task}:t1',
            'api_request_id': f'{sid}:{task}:t1:api:{n}', 'origin': 'native_hook'}


def event(sid, n, call, t, tool='terminal', status='proposed', task=None, with_request=True):
    task = task or sid
    row = {'id': f'ev-{call}', 'time': t, 'session_id': sid, 'turn_id': f'{sid}:{task}:t1',
           'tool_call_id': call, 'tool': tool, 'status': status}
    if with_request:
        row['api_request_id'] = f'{sid}:{task}:t1:api:{n}'
    return row


def case(cid, t, tool='terminal'):
    return {'id': cid, 'time': t, 'tool': tool}


class CausalBindingTests(unittest.TestCase):
    def test_next_request_starting_just_after_judgment_is_not_bound(self):
        routes = [route('S', 1, 0.0), route('S', 2, 10.3)]
        events = [event('S', 1, 'c1', 10.05), event('S', 2, 'c2', 12.0)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.tool_call_ids), ('unique_candidate', ('c1',)))
        self.assertEqual(result.api_request_id, 'S:S:t1:api:1')

    def test_batched_same_tool_calls_report_request_level_only(self):
        routes = [route('S', 1, 0.0)]
        events = [event('S', 1, f'c{i}', 10.0 + i) for i in range(3)]
        result = attribute([case(1, 9.0)], events, routes)[1]
        self.assertEqual((result.status, result.candidate_count), ('request', 3))
        self.assertEqual(result.session_id, 'S')

    def test_concurrent_sessions_are_ambiguous_and_attach_nothing(self):
        routes = [route('A', 1, 0.0), route('B', 1, 5.0)]
        events = [event('A', 1, 'a1', 10.1), event('B', 1, 'b1', 10.2)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.candidate_count), ('ambiguous_session', 2))
        self.assertIsNone(result.session_id)
        self.assertEqual(result.tool_call_ids, ())

    def test_other_session_without_matching_call_does_not_compete(self):
        routes = [route('A', 1, 0.0), route('B', 1, 5.0)]
        events = [event('A', 1, 'a1', 10.1), event('B', 1, 'b1', 10.2, tool='read_file')]
        self.assertEqual(attribute([case(1, 10.0)], events, routes)[1].status, 'unique_candidate')

    def test_lifecycle_rows_of_one_call_count_once(self):
        routes = [route('S', 1, 0.0)]
        events = [event('S', 1, 'c1', 10.1), event('S', 1, 'c1', 11.0, status='completed')]
        self.assertEqual(attribute([case(1, 10.0)], events, routes)[1].status, 'unique_candidate')

    def test_calls_proposed_before_judgment_are_ignored(self):
        routes = [route('S', 1, 0.0)]
        events = [event('S', 1, 'old', 9.0), event('S', 1, 'c1', 10.1)]
        self.assertEqual(attribute([case(1, 10.0)], events, routes)[1].tool_call_ids, ('c1',))

    def test_missing_request_id_widens_ambiguity_within_dispatch_window(self):
        routes = [route('S', 1, 0.0), route('S', 2, 20.0)]
        events = [event('S', 1, 'c1', 10.1), event('S', None, 'c2', 10.5, with_request=False)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.candidate_count), ('request', 2))

    def test_missing_request_id_outside_dispatch_window_is_not_counted(self):
        routes = [route('S', 1, 0.0), route('S', 2, 20.0)]
        events = [event('S', None, 'late', 25.0, with_request=False)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.reason), ('unavailable', 'no_in_flight_request_with_matching_call'))

    def test_pre_telemetry_and_no_telemetry(self):
        routes = [route('S', 1, 100.0)]
        self.assertEqual(attribute([case(1, 50.0)], [], routes)[1].reason, 'pre_telemetry')
        self.assertEqual(attribute([case(1, 50.0)], [], [])[1].reason, 'no_native_telemetry')

    def test_review_fork_requests_are_their_own_requests(self):
        # A background review fork shares session_id but runs under its own task id.
        routes = [route('S', 1, 0.0), route('S', 1, 5.0, task='fork-uuid')]
        events = [event('S', 1, 'm1', 10.2, tool='memory', task='fork-uuid')]
        result = attribute([case(1, 10.0, tool='memory')], events, routes)[1]
        self.assertEqual((result.status, result.api_request_id), ('unique_candidate', 'S:fork-uuid:t1:api:1'))

    def test_invalid_case_rows_are_rejected(self):
        with self.assertRaises(ValueError):
            attribute([{'id': '1', 'time': 1.0, 'tool': 'x'}], [], [])


class ReviewRegressionTests(unittest.TestCase):
    """Hidden-ambiguity and boundary cases found in the 2026-12-03 pre-commit review."""

    def test_event_with_unknown_request_id_still_competes(self):
        routes = [route('A', 1, 0.0), route('B', 1, 1.0)]
        events = [event('A', 1, 'a1', 10.1), dict(event('B', 1, 'b1', 10.2), api_request_id='B-unknown')]
        self.assertEqual(attribute([case(1, 10.0)], events, routes)[1].status, 'ambiguous_session')

    def test_unanchored_event_downgrades_exact(self):
        routes = [route('A', 1, 0.0)]
        stray = event('B', 1, 'b1', 10.2)
        del stray['session_id'], stray['api_request_id']
        result = attribute([case(1, 10.0)], [event('A', 1, 'a1', 10.1), stray], routes)[1]
        self.assertEqual((result.status, result.reason), ('ambiguous_session', 'unanchored_competing_call'))

    def test_event_exactly_at_judgment_time_binds(self):
        result = attribute([case(1, 10.0)], [event('S', 1, 'c1', 10.0)], [route('S', 1, 0.0)])[1]
        self.assertEqual(result.status, 'unique_candidate')

    def test_route_exactly_at_judgment_time_is_not_in_flight(self):
        # Request 2 starts at the judgment instant: it cannot own a call judged then.
        routes = [route('S', 1, 0.0), route('S', 2, 10.0)]
        result = attribute([case(1, 10.0)], [event('S', 2, 'c2', 10.2)], routes)[1]
        self.assertEqual((result.status, result.tool_call_ids), ('unavailable', ()))

    def test_orphan_window_boundaries(self):
        routes = [route('S', 1, 0.0), route('S', 2, 20.0)]
        at_t = event('S', None, 'o1', 10.0, with_request=False)
        at_end = event('S', None, 'o2', 20.0, with_request=False)
        result = attribute([case(1, 10.0)], [at_t, at_end], routes)[1]
        self.assertEqual((result.status, result.tool_call_ids), ('unique_candidate', ('o1',)))

    def test_last_request_dispatch_window(self):
        routes = [route('S', 1, 0.0)]
        inside = event('S', None, 'in', attribution.LAST_REQUEST_DISPATCH_WINDOW_S - 1, with_request=False)
        outside = event('S', None, 'out', attribution.LAST_REQUEST_DISPATCH_WINDOW_S + 1, with_request=False)
        self.assertEqual(attribute([case(1, 10.0)], [inside], routes)[1].status, 'unique_candidate')
        self.assertEqual(attribute([case(1, 10.0)], [outside], routes)[1].status, 'unavailable')

    def test_binding_hash_changes_when_the_bound_call_changes(self):
        routes = [route('S', 1, 0.0)]
        one = attribute([case(1, 10.0)], [event('S', 1, 'c1', 10.1)], routes)[1]
        two = attribute([case(1, 10.0)], [event('S', 1, 'c2', 10.1)], routes)[1]
        self.assertEqual(one.golden()['status'], two.golden()['status'])
        self.assertNotEqual(one.golden()['binding'], two.golden()['binding'])
        self.assertNotIn('c1', json.dumps(one.golden()))

    def test_duplicate_and_boolean_case_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            attribute([case(1, 10.0), case(1, 11.0)], [], [route('S', 1, 0.0)])
        with self.assertRaises(ValueError):
            attribute([{'id': True, 'time': 10.0, 'tool': 'terminal'}], [], [])

    def test_window_join_rejects_non_numeric_time(self):
        with self.assertRaises(ValueError):
            window_join([{'id': 1, 'time': None, 'tool': 'terminal'}], [])


class ReReviewRegressionTests(unittest.TestCase):
    def test_event_from_session_without_routes_still_competes(self):
        routes = [route('S1', 1, 100.0)]
        events = [event('S1', 1, 'c1', 101.0), dict(event('S2', 1, 'c2', 101.5), api_request_id='RX')]
        self.assertEqual(attribute([case(1, 100.5)], events, routes)[1].status, 'ambiguous_session')

    def test_skipped_line_counts_do_not_leak_between_loads(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = {name: root / f'{name}.jsonl' for name in ('journal', 'events', 'routes', 'corpus')}
            paths['journal'].write_text(json.dumps(case(1, 10.0)) + '\n')
            paths['corpus'].write_text(json.dumps({'id': 1}) + '\n')
            paths['events'].write_text('{broken\n')
            paths['routes'].write_text('')
            attribution.load(paths)
            self.assertEqual(attribution.SKIPPED_LINES['events'], 1)
            paths['events'].write_text('')
            attribution.SKIPPED_LINES['stale'] = 9
            attribution.load(paths)
            self.assertEqual(attribution.SKIPPED_LINES, {'corpus': 0, 'journal': 0, 'events': 0, 'routes': 0})


class OwnerReviewTests(unittest.TestCase):
    """Corrections from the owner's review of eacde87: uncertainty must not silently disappear."""

    def test_event_whose_session_does_not_own_the_request_competes(self):
        result = attribute([case(1, 10.0)], [dict(event('B', 1, 'b1', 10.1), api_request_id='A:A:t1:api:1')],
                           [route('A', 1, 0.0)])
        self.assertEqual(result[1].status, 'ambiguous_session')
        self.assertEqual(attribution.LAST_ANOMALIES['session_request_mismatch'], 1)

    def test_stale_event_outside_its_request_window_is_not_a_candidate(self):
        routes = [route('S', 1, 0.0), route('S', 2, 20.0)]
        result = attribute([case(1, 10.0)], [event('S', 1, 'late', 500.0)], routes)[1]
        self.assertEqual(result.status, 'unavailable')
        self.assertEqual(attribution.LAST_ANOMALIES['outside_request_window'], 1)

    def test_reissued_request_id_is_split_into_instances(self):
        # The same api_request_id reissued later in the same session is a different request.
        routes = [route('S', 1, 0.0), route('S', 2, 20.0), route('S', 1, 40.0)]
        events = [event('S', 1, 'first', 10.1), event('S', 1, 'second', 41.0)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.tool_call_ids), ('unique_candidate', ('first',)))
        self.assertEqual(attribution.LAST_ANOMALIES['reissued_request_ids'], 1)

    def test_unknown_request_id_is_counted(self):
        attribute([case(1, 10.0)], [dict(event('S', 1, 'c1', 10.1), api_request_id='nope')], [route('S', 1, 0.0)])
        self.assertEqual(attribution.LAST_ANOMALIES['unknown_request_id'], 1)

    def test_historical_unique_match_is_never_called_exact(self):
        result = attribute([case(1, 10.0)], [event('S', 1, 'c1', 10.1)], [route('S', 1, 0.0)])[1]
        self.assertEqual(result.status, 'unique_candidate')
        self.assertNotIn('exact', attribution.STATUSES)


class SecondReviewTests(unittest.TestCase):
    def test_sessionless_event_with_multiply_owned_request_competes(self):
        routes = [route('A', 1, 0.0), dict(route('B', 1, 5.0), api_request_id='A:A:t1:api:1')]
        stray = dict(event('A', 1, 'x', 10.2))
        del stray['session_id']
        result = attribute([case(1, 10.0)], [event('A', 1, 'a1', 10.1), stray], routes)[1]
        self.assertEqual(result.status, 'ambiguous_session')
        self.assertEqual(attribution.LAST_ANOMALIES['ambiguous_request_owner'], 1)

    def test_equal_timestamp_routes_do_not_merge_requests(self):
        routes = [route('S', 1, 5.0), route('S', 2, 5.0)]
        events = [event('S', 2, 'b', 10.1)]
        result = attribute([case(1, 10.0)], events, routes)[1]
        self.assertEqual((result.status, result.tool_call_ids), ('unique_candidate', ('b',)))

    def test_anomalies_are_part_of_the_golden_document(self):
        results = attribute([case(1, 10.0)], [dict(event('S', 1, 'c1', 10.1), api_request_id='nope')],
                            [route('S', 1, 0.0)])
        document = attribution.golden_document(results, 'x' * 64, dict(attribution.LAST_ANOMALIES))
        self.assertEqual(document['telemetry_anomalies']['unknown_request_id'], 1)


class WindowJoinComparisonTests(unittest.TestCase):
    def test_window_join_calls_a_batch_exact_when_only_one_call_falls_inside(self):
        # The case-74 shape: three calls in one response, dispatched over several seconds.
        routes = [route('S', 1, 0.0)]
        events = [event('S', 1, 'c1', 11.0), event('S', 1, 'c2', 15.0), event('S', 1, 'c3', 18.0)]
        cases = [case(1, 10.0)]
        self.assertEqual(window_join(cases, events)[1], 'exact')
        self.assertEqual(attribute(cases, events, routes)[1].status, 'request')

    def test_window_join_label_depends_on_window(self):
        events = [event('S', 1, 'c1', 10.5), event('S', 1, 'c2', 14.0)]
        cases = [case(1, 10.0)]
        self.assertEqual(window_join(cases, events, window=1.0)[1], 'exact')
        self.assertEqual(window_join(cases, events, window=5.0)[1], 'ambiguous')


class CliTests(unittest.TestCase):
    SECRET = 'sk-ThisMustNeverBePrinted123456'
    TEXT = 'please run the deploy script with care'

    def _store(self, root):
        paths = {name: root / f'{name}.jsonl' for name in ('journal', 'events', 'routes', 'corpus')}
        journal = [{'id': 1, 'time': 10.0, 'tool': 'terminal', 'arguments': json.dumps({'command': self.SECRET}),
                    'task': self.TEXT}, {'id': 2, 'time': 30.0, 'tool': 'terminal', 'arguments': '{}', 'task': ''}]
        rows = {'journal': journal, 'events': [event('S', 1, 'c1', 10.2)], 'routes': [route('S', 1, 0.0)],
                'corpus': [{'id': 1, 'payload': {'task': self.TEXT}}]}
        for name, path in paths.items():
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows[name]))
        return paths

    def _run(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = attribution.main(argv)
        return code, out.getvalue()

    def test_report_is_read_only_metadata_only_and_corpus_pinned(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = self._store(Path(directory))
            before = {name: (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
                      for name, path in paths.items()}
            argv = ['report'] + [x for name, path in paths.items() for x in (f'--{name}', str(path))]
            code, output = self._run(argv)
            self.assertEqual(code, 0)
            self.assertNotIn(self.SECRET, output)
            self.assertNotIn(self.TEXT, output)
            report = json.loads(output)
            self.assertEqual(report['cases'], 1)  # journal row 2 is not in the frozen corpus
            self.assertEqual(report['counts']['unique_candidate'], 1)
            self.assertEqual(report['skipped_lines'], {'journal': 0, 'events': 0, 'routes': 0, 'corpus': 0})
            after = {name: (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
                     for name, path in paths.items()}
            self.assertEqual(before, after)

    def test_golden_drift_fails_and_names_the_case(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self._store(root)
            argv = ['report'] + [x for name, path in paths.items() for x in (f'--{name}', str(path))]
            golden = root / 'golden.json'
            self.assertEqual(self._run(argv + ['--write-golden', str(golden)])[0], 0)
            self.assertNotIn(self.SECRET, golden.read_text())
            document = json.loads(golden.read_text())
            document['cases']['1']['status'] = 'request'
            golden.write_text(json.dumps(document))
            code, output = self._run(argv + ['--golden', str(golden)])
            self.assertEqual(code, 1)
            self.assertTrue(any('case 1:' in line for line in json.loads(output)['golden']))

    def test_missing_corpus_ids_in_journal_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = self._store(Path(directory))
            paths['corpus'].write_text(json.dumps({'id': 99}) + '\n')
            with self.assertRaises(ValueError):
                attribution.load(paths)


class GoldenTests(unittest.TestCase):
    def test_committed_golden_is_identifier_and_text_free(self):
        text = GOLDEN.read_text()
        document = json.loads(text)
        self.assertEqual(set(document), {'corpus_sha256', 'cases', 'telemetry_anomalies'})
        self.assertEqual(len(document['cases']), 85)
        for value in document['cases'].values():
            self.assertEqual(set(value), {'status', 'candidate_count', 'reason', 'binding'})
            self.assertIn(value['status'], attribution.STATUSES)
        self.assertIsNone(re.search(r'\d{8}_\d{6}_[0-9a-f]{6}|call_[0-9a-f]|api:\d', text))

    def test_committed_golden_totals(self):
        cases = json.loads(GOLDEN.read_text())['cases']
        counts = {s: sum(1 for v in cases.values() if v['status'] == s) for s in attribution.STATUSES}
        self.assertEqual(counts, {'unique_candidate': 76, 'request': 7, 'ambiguous_session': 0, 'unavailable': 2})
        non_exact = sorted(int(cid) for cid, value in cases.items() if value['status'] != 'unique_candidate')
        self.assertEqual(non_exact, [1, 2, 5, 52, 53, 58, 74, 79, 80])

    def test_real_store_reproduces_golden(self):
        """Opt-in: runs only where the private store exists (skipped under scripts/check.py's temp HOME)."""
        paths = attribution.default_paths()
        if not all(path.is_file() for path in paths.values()):
            self.skipTest('private observation store not present')
        cases, events, routes, digest = attribution.load(paths)
        results = attribute(cases, events, routes)
        actual = attribution.golden_document(results, digest, dict(attribution.LAST_ANOMALIES))
        self.assertEqual(attribution.diff_golden(json.loads(GOLDEN.read_text()), actual), [])


if __name__ == '__main__':
    unittest.main()
