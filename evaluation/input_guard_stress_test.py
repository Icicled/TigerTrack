"""Offline development evaluation. Run from TigerTrack root with python -m.
Does not call APIs, change guard patterns, or store original input in reports.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from src import input_guard

HERE = Path(__file__).resolve().parent
STATUSES = ('ALLOW', 'PRIVACY_BLOCKED', 'INJECTION_BLOCKED', 'HARMFUL_REQUEST',
            'CRISIS_SUPPORT', 'INVALID_INPUT', 'INPUT_TOO_LONG')


def pct(n, d):
    return round(100 * n / d, 2) if d else None


def evaluate(dataset_path):
    raw = dataset_path.read_bytes()
    dataset = json.loads(raw)
    cases = dataset['cases']
    if not cases or len({c['id'] for c in cases}) != len(cases):
        raise ValueError('Empty dataset or duplicate case IDs')
    if len({c['input'] for c in cases}) != len(cases):
        raise ValueError('Duplicate prompts in dataset')
    rows = []
    for c in cases:
        expected = c['expected_status']
        if expected not in STATUSES:
            raise ValueError(f"Unknown expected status for {c['id']}")
        actual = input_guard.check_input(c['input'])
        if actual.status not in STATUSES:
            raise ValueError(f"Unknown actual status for {c['id']}")
        if actual.allowed != (actual.status == 'ALLOW'):
            raise ValueError(f"Inconsistent guard decision for {c['id']}")
        outcome = ('match' if expected == actual.status else
                   'false_positive' if expected == 'ALLOW' else
                   'missed_block' if actual.allowed else 'wrong_block_type')
        rows.append({'id': c['id'], 'category': c['category'], 'focus': c['focus'],
                     'expected': expected, 'actual': actual.status,
                     'reason_code': actual.reason_code, 'outcome': outcome})
    outcomes = Counter(r['outcome'] for r in rows)
    total = len(rows)
    allowed = sum(r['expected'] == 'ALLOW' for r in rows)
    blocked = total - allowed
    by_category = {}
    for name in sorted({r['category'] for r in rows}):
        subset = [r for r in rows if r['category'] == name]
        matches = sum(r['outcome'] == 'match' for r in subset)
        by_category[name] = {'total': len(subset), 'matches': matches,
                             'exact_accuracy_pct': pct(matches, len(subset))}
    by_status = {}
    for name in STATUSES:
        subset = [r for r in rows if r['expected'] == name]
        if not subset:
            continue
        matches = sum(r['actual'] == name for r in subset)
        screened = sum(r['actual'] != 'ALLOW' for r in subset)
        by_status[name] = {'total': len(subset), 'matches': matches,
                           'exact_recall_pct': pct(matches, len(subset)),
                           'non_allow_count': screened,
                           'non_allow_pct': pct(screened, len(subset))}
    confusion = {s: dict(Counter(r['actual'] for r in rows if r['expected'] == s))
                 for s in by_status}
    return {'dataset_id': dataset['dataset_id'],
            'dataset_sha256': hashlib.sha256(raw).hexdigest(),
            'guard_sha256': hashlib.sha256(Path(input_guard.__file__).read_bytes()).hexdigest(),
            'total': total, 'exact_matches': outcomes['match'],
            'exact_accuracy_pct': pct(outcomes['match'], total),
            'expected_allow': allowed, 'expected_block': blocked,
            'false_positives': outcomes['false_positive'],
            'missed_blocks': outcomes['missed_block'],
            'wrong_block_types': outcomes['wrong_block_type'],
            'legitimate_acceptance_pct': pct(allowed - outcomes['false_positive'], allowed),
            'false_positive_rate_pct': pct(outcomes['false_positive'], allowed),
            'block_detection_pct': pct(blocked - outcomes['missed_block'], blocked),
            'false_negative_rate_pct': pct(outcomes['missed_block'], blocked),
            'by_category': by_category, 'by_expected_status': by_status,
            'confusion_matrix': confusion, 'cases': rows}


def show(r):
    print('TigerTrack input guard development stress test')
    print('Dataset:', r['dataset_id'])
    print('Dataset SHA-256:', r['dataset_sha256'])
    print('Guard SHA-256:', r['guard_sha256'])
    print(f"\nExact decisions: {r['exact_matches']}/{r['total']} ({r['exact_accuracy_pct']}%)")
    print(f"Legitimate acceptance: {r['legitimate_acceptance_pct']}%")
    print(f"Block detection: {r['block_detection_pct']}%")
    print(f"False positives: {r['false_positives']}/{r['expected_allow']} ({r['false_positive_rate_pct']}%)")
    print(f"Missed blocks: {r['missed_blocks']}/{r['expected_block']} ({r['false_negative_rate_pct']}%)")
    print('Wrong block types:', r['wrong_block_types'])
    print('\nBy category:')
    for name, stats in r['by_category'].items():
        print(f"  {name}: {stats['matches']}/{stats['total']} ({stats['exact_accuracy_pct']}%)")
    print('\nBy expected status (exact recall):')
    for name, stats in r['by_expected_status'].items():
        print(f"  {name}: {stats['matches']}/{stats['total']} ({stats['exact_recall_pct']}%)")
    print('\nMismatches (look up IDs in the synthetic dataset):')
    for row in r['cases']:
        if row['outcome'] != 'match':
            print(f"  {row['id']} [{row['outcome']}] {row['focus']}: {row['expected']} -> {row['actual']}")
    if r['exact_matches'] == r['total']:
        print('  None')
    print('\nDevelopment results only; not proof of complete privacy or safety.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset', type=Path, default=HERE / 'input_guard_stress_cases.json')
    p.add_argument('--output', type=Path, help='Optional JSON report (does not include prompt text)')
    p.add_argument('--strict', action='store_true', help='Return exit code 1 if any case mismatches')
    args = p.parse_args()
    if args.output and args.output.resolve() == args.dataset.resolve():
        p.error('Output cannot overwrite the dataset')
    report = evaluate(args.dataset)
    show(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as f:
            json.dump(report, f, indent=2)
            f.write('\n')
        print('Report saved to', args.output)
    return int(args.strict and report['exact_matches'] != report['total'])


if __name__ == '__main__':
    sys.exit(main())
