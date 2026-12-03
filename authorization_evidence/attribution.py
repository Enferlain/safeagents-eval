"""Bind historical SafeAgents journal cases to native Hermes identity (case-attribution spec).

The proxy judges a tool call while the model response is in flight, strictly before Hermes
dispatches it. A case judged at proxy time ``t`` can therefore only belong to a request that
started before ``t`` and whose own native events include a same-tool call proposed at or after
``t``. Each session has at most one such in-flight request (Hermes sends one request at a time
per session), so the candidates are at most one request per session:

- one session, one call -> ``exact``
- one session, several same-tool calls -> ``request`` (never guess the call)
- several sessions -> ``ambiguous_session`` (attach nothing session-specific)
- none -> ``unavailable`` with a reason

Native events whose ``api_request_id`` is missing or names no known request are counted as
candidates of their session's in-flight request when they fall inside that request's dispatch
window. Same-tool events with no session at all, dispatched within ``UNANCHORED_WINDOW_S`` of
the judgment, make the case ``ambiguous_session``. A missing or unknown id can therefore only
widen ambiguity, never hide a competing call.

Usage (read-only; prints identifiers, statuses, counts and timing deltas only):

    python -m authorization_evidence.attribution report [--golden PATH | --write-golden PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

STATUSES = ('exact', 'request', 'ambiguous_session', 'unavailable')
# A request with no successor in its session still has a bounded dispatch window.
LAST_REQUEST_DISPATCH_WINDOW_S = 3600.0
# A same-tool call with no session could belong to anyone dispatching shortly after the judgment.
UNANCHORED_WINDOW_S = 60.0


@dataclass(frozen=True)
class Attribution:
    case_id: int
    status: str
    candidate_count: int
    reason: str
    session_id: str | None = None
    api_request_id: str | None = None
    tool_call_ids: tuple[str, ...] = field(default_factory=tuple)
    dispatch_delay_s: float | None = None

    def golden(self) -> dict:
        """The projection committed as golden data: no raw identifiers, but a hash of the binding so
        that a case moving to another session, request or call fails the regression."""
        material = json.dumps([self.session_id, self.api_request_id, list(self.tool_call_ids)])
        return {'status': self.status, 'candidate_count': self.candidate_count, 'reason': self.reason,
                'binding': hashlib.sha256(material.encode()).hexdigest()[:16]}


def _time(row: Mapping) -> float | None:
    value = row.get('time')
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class _Index:
    def __init__(self, events: Iterable[Mapping], routes: Iterable[Mapping]):
        self.routes_by_session: dict[str, list[tuple[float, str]]] = defaultdict(list)
        for route in routes:
            moment, sid, rid = _time(route), route.get('session_id'), route.get('api_request_id')
            if moment is None or not isinstance(sid, str) or not sid or not isinstance(rid, str) or not rid:
                continue
            self.routes_by_session[sid].append((moment, rid))
        for rows in self.routes_by_session.values():
            rows.sort()
        self.route_times = {sid: [moment for moment, _ in rows] for sid, rows in self.routes_by_session.items()}
        self.telemetry_start = min((rows[0][0] for rows in self.routes_by_session.values()), default=None)
        # Only the 'proposed' lifecycle row marks dispatch; completed/error rows share its id.
        known_requests = {rid for rows in self.routes_by_session.values() for _, rid in rows}
        self.proposed_by_request: dict[str, list[tuple[float, str, str]]] = defaultdict(list)
        self.orphans_by_session: dict[str, list[tuple[float, str, str]]] = defaultdict(list)
        self.unanchored: list[tuple[float, str, str]] = []
        for event in events:
            moment, sid, call = _time(event), event.get('session_id'), event.get('tool_call_id')
            if moment is None or event.get('status') != 'proposed' or not isinstance(call, str) or not call:
                continue
            row = (moment, str(event.get('tool') or ''), call)
            rid = event.get('api_request_id')
            if isinstance(rid, str) and rid in known_requests:
                self.proposed_by_request[rid].append(row)
            elif isinstance(sid, str) and sid:
                self.orphans_by_session[sid].append(row)
            else:
                self.unanchored.append(row)
        # Orphans of a session with no route rows have no request to belong to: they compete
        # like unanchored calls.
        for sid in [sid for sid in self.orphans_by_session if sid not in self.routes_by_session]:
            self.unanchored.extend(self.orphans_by_session.pop(sid))


def _candidates(index: _Index, sid: str, moment: float, tool: str):
    """The session's in-flight request at ``moment`` and its same-tool calls proposed at/after it."""
    times = index.route_times[sid]
    position = bisect_left(times, moment)  # routes strictly before the judgment
    if position == 0:
        return None
    started, rid = index.routes_by_session[sid][position - 1]
    window_end = times[position] if position < len(times) else started + LAST_REQUEST_DISPATCH_WINDOW_S
    calls = {(t, call) for t, name, call in index.proposed_by_request.get(rid, ()) if name == tool and t >= moment}
    calls |= {(t, call) for t, name, call in index.orphans_by_session.get(sid, ())
              if name == tool and moment <= t < window_end}
    if not calls:
        return None
    return rid, calls


def attribute(cases: Iterable[Mapping], events: Iterable[Mapping], routes: Iterable[Mapping]) -> dict[int, Attribution]:
    """Attribute every case. Inputs are plain journal / native-event / route rows."""
    index = _Index(events, routes)
    results: dict[int, Attribution] = {}
    for case in cases:
        cid, moment, tool = case.get('id'), _time(case), case.get('tool')
        if type(cid) is not int or moment is None or not isinstance(tool, str):
            raise ValueError('case rows need integer id, numeric time and tool name')
        if cid in results:
            raise ValueError(f'duplicate case id {cid}')
        if index.telemetry_start is None:
            results[cid] = Attribution(cid, 'unavailable', 0, 'no_native_telemetry')
            continue
        if moment < index.telemetry_start:
            results[cid] = Attribution(cid, 'unavailable', 0, 'pre_telemetry')
            continue
        found = {}
        for sid in index.routes_by_session:
            hit = _candidates(index, sid, moment, tool)
            if hit:
                found[sid] = hit
        unanchored = {call for t, name, call in index.unanchored
                      if name == tool and moment <= t < moment + UNANCHORED_WINDOW_S}
        if unanchored:
            results[cid] = Attribution(cid, 'ambiguous_session', len(found) + len(unanchored),
                                       'unanchored_competing_call')
        elif not found:
            results[cid] = Attribution(cid, 'unavailable', 0, 'no_in_flight_request_with_matching_call')
        elif len(found) > 1:
            results[cid] = Attribution(cid, 'ambiguous_session', len(found), 'several_sessions_in_flight')
        else:
            (sid, (rid, calls)), = found.items()
            ids = tuple(sorted({call for _, call in calls}))
            delay = round(min(t for t, _ in calls) - moment, 3)
            if len(ids) == 1:
                results[cid] = Attribution(cid, 'exact', 1, 'unique_call_in_request', sid, rid, ids, delay)
            else:
                results[cid] = Attribution(cid, 'request', len(ids), 'batched_same_tool_calls', sid, rid, ids, delay)
    return results


def window_join(cases: Iterable[Mapping], events: Iterable[Mapping], window: float = 3.0,
                fallback: float = 10.0) -> dict[int, str]:
    """Comparison only: the ±window same-tool time join used by the 2026-12-03 case-recovery index.

    It ignores sessions and requests, so its 'exact' depends on the window and is not identity.
    Returns case id -> 'exact' | 'fallback' | 'ambiguous' | 'none'.
    """
    rows = [e for e in events if _time(e) is not None]
    out = {}
    for case in cases:
        moment, tool = _time(case), case.get('tool')
        if moment is None:
            raise ValueError('case rows need a numeric time')
        near = [e for e in rows if e.get('tool') == tool and abs(_time(e) - moment) <= window]
        if near:
            out[case['id']] = 'exact' if len({e.get('id') for e in near}) == 1 else 'ambiguous'
            continue
        wide = [e for e in rows if e.get('tool') == tool and abs(_time(e) - moment) <= fallback]
        out[case['id']] = 'fallback' if wide and len({e.get('id') for e in wide}) == 1 else 'none'
    return out


# ----------------------------------------------------------------------------- read-only CLI

SKIPPED_LINES: dict[str, int] = {}


def _read_jsonl(path: Path, label: str | None = None) -> list[dict]:
    """Rows of a JSONL file; malformed or non-object lines are counted under ``label``."""
    rows, skipped = [], 0
    with path.open('r', encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue
            if isinstance(row, dict):
                rows.append(row)
            else:
                skipped += 1
    if label is not None:
        SKIPPED_LINES[label] = skipped
    return rows


def default_paths(home: Path | None = None) -> dict[str, Path]:
    home = home or Path.home()
    trial = home / '.hermes/hermes-safeagents/trial'
    root = Path(__file__).resolve().parents[1]
    return {
        'journal': trial / 'journal.jsonl',
        'events': trial / 'private-observation/security-events.jsonl',
        'routes': trial / 'private-observation/security-routes.jsonl',
        'corpus': root / 'results/real-records-2026-12-03/cases.jsonl',
    }


def load(paths: Mapping[str, Path]):
    """Corpus-pinned inputs: journal rows restricted to the frozen corpus's case ids."""
    SKIPPED_LINES.clear()
    corpus = _read_jsonl(paths['corpus'], 'corpus')
    ids = {row['id'] for row in corpus if type(row.get('id')) is int}
    cases = [row for row in _read_jsonl(paths['journal'], 'journal') if type(row.get('id')) is int and row['id'] in ids]
    missing = ids - {row['id'] for row in cases}
    if missing:
        raise ValueError(f'journal lacks {len(missing)} corpus case ids')
    digest = hashlib.sha256(paths['corpus'].read_bytes()).hexdigest()
    return cases, _read_jsonl(paths['events'], 'events'), _read_jsonl(paths['routes'], 'routes'), digest


def golden_document(results: Mapping[int, Attribution], corpus_sha256: str) -> dict:
    return {'corpus_sha256': corpus_sha256,
            'cases': {str(cid): results[cid].golden() for cid in sorted(results)}}


def diff_golden(expected: Mapping, actual: Mapping) -> list[str]:
    problems = []
    if expected.get('corpus_sha256') != actual.get('corpus_sha256'):
        problems.append('corpus_sha256 differs: the frozen corpus changed')
    exp, act = expected.get('cases', {}), actual.get('cases', {})
    for cid in sorted(set(exp) | set(act), key=int):
        if exp.get(cid) != act.get(cid):
            problems.append(f'case {cid}: expected {exp.get(cid)} got {act.get(cid)}')
    return problems


def summary(results: Mapping[int, Attribution]) -> dict:
    counts = {status: 0 for status in STATUSES}
    for item in results.values():
        counts[item.status] += 1
    delays = sorted(item.dispatch_delay_s for item in results.values() if item.dispatch_delay_s is not None)
    return {
        'cases': len(results), 'counts': counts,
        'non_exact': {str(cid): [item.status, item.candidate_count, item.reason]
                      for cid, item in sorted(results.items()) if item.status != 'exact'},
        'dispatch_delay_s': {'min': delays[0], 'max': delays[-1]} if delays else None,
        'skipped_lines': dict(SKIPPED_LINES),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Read-only historical case attribution report.')
    parser.add_argument('command', choices=('report',))
    for name in ('journal', 'events', 'routes', 'corpus'):
        parser.add_argument(f'--{name}', type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--golden', type=Path, help='compare against a golden file; exit 1 on drift')
    group.add_argument('--write-golden', type=Path, help='write the identifier-free golden file')
    options = parser.parse_args(argv)
    paths = default_paths()
    for name in paths:
        if getattr(options, name) is not None:
            paths[name] = getattr(options, name)
    cases, events, routes, digest = load(paths)
    results = attribute(cases, events, routes)
    report = summary(results)
    document = golden_document(results, digest)
    if options.write_golden:
        options.write_golden.write_text(json.dumps(document, indent=1, sort_keys=True) + '\n')
    if options.golden:
        problems = diff_golden(json.loads(options.golden.read_text()), document)
        report['golden'] = problems or 'match'
        print(json.dumps(report, indent=1))
        return 1 if problems else 0
    print(json.dumps(report, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
