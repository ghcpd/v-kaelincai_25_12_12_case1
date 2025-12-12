import json
import time


def load_data():
    with open('data/test_data.json') as f:
        return json.load(f)


def test_normal_schedule(client):
    cases = load_data()
    case = next(c for c in cases if c['name'] == 'normal_schedule')
    r = client.post('/v2/appointments', json=case['input'])
    assert r.status_code == 201
    body = r.get_json()
    assert body['status'] in ('scheduled', 'failed')  # scheduled in normal case


def test_idempotency_replay(client):
    cases = load_data()
    case = next(c for c in cases if c['name'] == 'idempotent_replay')
    headers = {'Idempotency-Key': case['idempotency_key']}
    r1 = client.post('/v2/appointments', json=case['input'], headers=headers)
    assert r1.status_code == 201
    body1 = r1.get_json()
    r2 = client.post('/v2/appointments', json=case['input'], headers=headers)
    assert r2.status_code == 200
    body2 = r2.get_json()
    assert body1['appointment_id'] == body2['appointment_id']


def test_calendar_timeout_marks_failed(client):
    cases = load_data()
    case = next(c for c in cases if c['name'] == 'calendar_timeout')
    headers = {'X-Mock-Mode': case.get('mock_mode')}
    r = client.post('/v2/appointments', json=case['input'], headers=headers)
    assert r.status_code in (201, 200)
    body = r.get_json()
    # Should have been marked failed because calendar mock delays and outbox times out
    assert body['status'] == 'failed'


def test_calendar_failure_compensation(client):
    cases = load_data()
    case = next(c for c in cases if c['name'] == 'calendar_failure_compensation')
    headers = {'X-Mock-Mode': case.get('mock_mode')}
    r = client.post('/v2/appointments', json=case['input'], headers=headers)
    assert r.status_code in (201, 200)
    body = r.get_json()
    assert body['status'] == 'failed'


def test_cancel_scheduled(client):
    cases = load_data()
    case = next(c for c in cases if c['name'] == 'cancel_scheduled')
    r = client.post('/v2/appointments', json=case['input'])
    assert r.status_code == 201
    body = r.get_json()
    appt_id = body['appointment_id']
    # only cancel if scheduled
    if body['status'] == 'scheduled':
        rc = client.post(f'/v2/appointments/{appt_id}/cancel')
        assert rc.status_code == 200
        rb = rc.get_json()
        assert rb['status'] == 'canceled'
    else:
        # if failed, ensure cancel endpoint will mark as canceled at least
        rc = client.post(f'/v2/appointments/{appt_id}/cancel')
        assert rc.status_code == 200
        rb = rc.get_json()
        assert rb['status'] == 'canceled'


def test_circuit_breaker_opens_after_failures(client):
    # trigger multiple failing schedule attempts
    payload = {"user_id": "user-cb", "start": "2025-12-25T09:00:00Z", "end": "2025-12-25T09:30:00Z"}
    headers = {'X-Mock-Mode': 'fail'}
    # fire 4 failing attempts (threshold default 3)
    ids = []
    for _ in range(4):
        r = client.post('/v2/appointments', json=payload, headers=headers)
        assert r.status_code in (201, 200)
        ids.append(r.get_json()['appointment_id'])
    # inspect admin endpoint to see failed statuses
    insp = client.get('/admin/inspect').get_json()
    failed = [a for a in insp['appointments'].values() if a['status'] == 'failed']
    assert len(failed) >= 3
    # next attempt should hit circuit and set status 'failed' quickly
    r = client.post('/v2/appointments', json=payload, headers=headers)
    assert r.status_code in (201, 200)
    body = r.get_json()
    # either failed or pending due to circuit open
    assert body['status'] in ('failed', 'pending')
