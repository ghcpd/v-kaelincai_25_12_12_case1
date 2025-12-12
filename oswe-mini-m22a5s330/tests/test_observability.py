import json
import time


def test_logs_have_appointment_ids():
    # ensure logfile exists and contains JSON lines
    time.sleep(0.1)
    with open('logs/log_post.txt') as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith('#')]
    assert len(lines) > 0
    parsed = [json.loads(l) for l in lines]
    # at least one log should reference appointment_id or idempotency_key
    found = any('appointment_id' in p.get('payload', {}) or 'idempotency_key' in p.get('payload', {}) for p in parsed)
    assert found


def test_sensitive_masking():
    # structured_log masks sensitive fields; simulate an entry
    from src.logging import structured_log
    log = structured_log('INFO', 'test', ssn='123-45-6789', user='u')
    assert log['payload']['ssn'] == '***REDACTED***'
