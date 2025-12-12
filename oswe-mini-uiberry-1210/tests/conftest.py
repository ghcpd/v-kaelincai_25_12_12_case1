import json, os
import pytest
from _collector import snapshot


def pytest_sessionfinish(session, exitstatus):
    """Write session snapshot to results/results_post.json"""
    os.makedirs('results', exist_ok=True)
    out = snapshot()
    out['exitstatus'] = exitstatus
    with open('results/results_post.json','w',encoding='utf-8') as f:
        json.dump(out,f,indent=2)
    print('\nWrote results/results_post.json')
