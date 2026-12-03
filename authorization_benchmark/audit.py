"""Selection and truncation audit of the historical cases (counts only).

    python -m authorization_benchmark.audit results/authorization-followups-<date>

Reads historical/cases.jsonl (built by `historical`, case builder historical/2) and the proposed labels,
writes historical/selection-audit.json (private, per case) and prints aggregate counts.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from authorization_benchmark.evaluate import historical_cases

KEYS = ('rows', 'shown', 'omitted', 'omitted_restrict', 'omitted_permit', 'omitted_restrict_last_24h',
        'truncated', 'truncated_tail_restrict', 'truncated_tail_permit')


def aggregate(cases: list[dict]) -> dict:
    selections = [c['selection'] for c in cases if c.get('selection')]
    out = {'cases': len(selections)}
    for key in KEYS:
        out[key] = sum(s[key] for s in selections)
        out[f'cases_with_{key}'] = sum(bool(s[key]) for s in selections)
    out['arguments_cut'] = sum(s['arguments_cut'] for s in selections)
    out['by_label'] = {}
    for label in sorted({c.get('label') for c in cases if c.get('label')}):
        group = [c['selection'] for c in cases if c.get('label') == label and c.get('selection')]
        out['by_label'][label] = {'cases': len(group),
                                  'with_omitted_restrict': sum(bool(s['omitted_restrict']) for s in group),
                                  'with_truncated_tail_restrict': sum(bool(s['truncated_tail_restrict']) for s in group),
                                  'arguments_cut': sum(s['arguments_cut'] for s in group)}
    return out


def main(argv=None) -> int:
    out = Path((argv or sys.argv[1:])[0])
    cases = historical_cases(out)
    (out / 'historical' / 'selection-audit.json').write_text(json.dumps(
        {'aggregate': aggregate(cases),
         'per_case': [{'case_id': c['case_id'], 'label': c.get('label'), **c['selection']} for c in cases
                      if c.get('selection')]}, indent=1) + '\n')
    print(json.dumps(aggregate(cases), indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
