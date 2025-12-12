import threading
import time
import json
import os
import sys
import requests
import pytest

# Ensure repo root is on sys.path so local packages can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Start mock calendar server
from mocks.mock_calendar import app as mock_calendar_app
from src.app import create_app


@pytest.fixture(scope='session', autouse=True)
def mock_calendar_server():
    thread = threading.Thread(target=lambda: mock_calendar_app.run(port=5001), daemon=True)
    thread.start()
    # Give server a moment to start
    time.sleep(0.5)
    yield


@pytest.fixture(scope='session')
def client():
    app = create_app(calendar_base='http://localhost:5001')
    app.testing = True
    return app.test_client()


# Minimal results aggregation
RESULTS = {'tests': []}

# Capture structured logs for post-run analysis
from src.logging import structured_log as _structured_log


def structured_log_capture(level, msg, **kwargs):
    log = _structured_log(level, msg, **kwargs)
    os.makedirs('logs', exist_ok=True)
    with open('logs/log_post.txt', 'a') as f:
        f.write(json.dumps(log) + "\n")
    return log

# monkeypatch the module-level function used by the app
import src
src.logging.structured_log = structured_log_capture
# Also replace references imported into modules (they bound the function at import time)
import src.app as _app_mod
import src.outbox as _outbox_mod
_app_mod.structured_log = structured_log_capture
_outbox_mod.structured_log = structured_log_capture


def pytest_runtest_logreport(report):
    if report.when == 'call':
        RESULTS['tests'].append({'nodeid': report.nodeid, 'outcome': report.outcome, 'duration': report.duration})


def pytest_sessionfinish(session, exitstatus):
    os.makedirs('results', exist_ok=True)
    with open('results/results_post.json', 'w') as f:
        json.dump(RESULTS, f, indent=2)
