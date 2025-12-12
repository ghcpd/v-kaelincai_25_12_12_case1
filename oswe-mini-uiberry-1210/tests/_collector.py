"""
Simple in-memory collector used by tests to record metrics and events for the session.
At the end of the pytest session conftest will persist this to results/results_post.json.
"""
from typing import Any, Dict, List

SESSION = {
    'tests': [],
    'metrics': {
        'total_tests': 0,
        'passed': 0,
        'failed': 0,
    },
    'aggregates': {}
}


def record_test(name: str, outcome: str, details: Dict[str, Any]):
    SESSION['tests'].append({'name': name, 'outcome': outcome, 'details': details})
    SESSION['metrics']['total_tests'] = len(SESSION['tests'])
    if outcome == 'passed':
        SESSION['metrics']['passed'] += 1
    else:
        SESSION['metrics']['failed'] += 1


def record_aggregate(key: str, value: Any):
    SESSION['aggregates'][key] = value


def snapshot():
    return SESSION
