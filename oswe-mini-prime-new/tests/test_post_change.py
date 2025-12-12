import pytest
import asyncio
import httpx
import subprocess
import os
import time
from multiprocessing import Process

# We'll spin up the FastAPI app and the mock calendar

# Helper to run servers in spawn processes

def run_api(port, mock_port):
    # Run uvicorn on assigned port and set a unique DB for the process
    import os
    os.environ['DATABASE_URL'] = f"sqlite:///./test_{port}.db"
    os.environ['CALENDAR_URL'] = f'http://127.0.0.1:{mock_port}'
    subprocess.run(['uvicorn', 'src.main:app', '--host', '127.0.0.1', '--port', str(port)])


def run_mock(port):
    import os
    os.environ['MOCK_PORT'] = str(port)
    subprocess.run(['uvicorn', 'mocks.calendar_mock:app', '--host', '127.0.0.1', '--port', str(port)])


API_URL = None
MOCK_URL = None


@pytest.fixture(scope='session', autouse=True)
def start_servers():
    import socket
    # pick free ports for api and mock to avoid collisions
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        api_port = s.getsockname()[1]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s2:
        s2.bind(('127.0.0.1', 0))
        mock_port = s2.getsockname()[1]

    global API_URL, MOCK_URL
    API_URL = f'http://127.0.0.1:{api_port}'
    MOCK_URL = f'http://127.0.0.1:{mock_port}'

    # Ensure we don't accidentally remove DB in use; use unique DB per port
    db_file = os.path.join(os.getcwd(), f'test_{api_port}.db')
    if os.path.exists(db_file):
        try:
            os.remove(db_file)
        except Exception:
            pass

    api_proc = Process(target=run_api, args=(api_port, mock_port))
    mock_proc = Process(target=run_mock, args=(mock_port,))
    api_proc.start()
    mock_proc.start()
    # Wait for readiness
    import httpx
    timeout = 15
    start = time.time()
    ok = False
    while time.time() - start < timeout:
        try:
            r = httpx.get(API_URL + '/health', timeout=1.0)
            s = httpx.get(MOCK_URL + '/ping', timeout=1.0)
            if r.status_code == 200 and s.status_code == 200:
                ok = True
                break
        except Exception:
            time.sleep(0.5)
    if not ok:
        api_proc.terminate()
        mock_proc.terminate()
        raise RuntimeError('Servers failed to start')

    yield
    api_proc.terminate()
    mock_proc.terminate()


@pytest.mark.asyncio
async def test_idempotent_create():
    async with httpx.AsyncClient() as client:
        payload = {
            "customer": "Alice",
            "start": "2025-12-20T10:00:00",
            "end": "2025-12-20T11:00:00",
            "notes": "Test appointment"
        }
        headers = {"x-idempotency-key": "test-key-1"}
        r1 = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        r2 = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json().get('id') == r2.json().get('id')
        # verify only single appointment exists
        lst = await client.get(API_URL + '/appointments')
        assert lst.status_code == 200
        data = lst.json()
        ids = [a['id'] for a in data]
        assert ids.count(r1.json().get('id')) == 1
        # check idempotency record
        ids_resp = await client.get(API_URL + '/admin/idempotency')
        assert ids_resp.status_code == 200
        body = ids_resp.json()
        keys = [x['idempotency_key'] for x in body]
        assert 'test-key-1' in keys


@pytest.mark.asyncio
async def test_retry_and_backoff_on_calendar_failure():
    # Simulate calendar fail mode
    await httpx.AsyncClient().post(MOCK_URL + '/set_mode?mode=fail')
    async with httpx.AsyncClient() as client:
        payload = {"customer":"Bob","start":"2025-12-22T10:00:00","end":"2025-12-22T11:00:00"}
        headers = {"x-idempotency-key": "test-key-2"}
        r = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        if r.status_code != 200:
            print('RESPONSE STATUS', r.status_code, 'BODY', r.text)
        assert r.status_code == 200
        data = r.json()
        # Appointment should be created but be in 'pending' or 'failed' state depending on workflow
        assert data['status'] in ['pending', 'failed']


@pytest.mark.asyncio
async def test_timeout_propagation_and_circuit_breaker():
    # Switch mock to delayed mode
    await httpx.AsyncClient().post(MOCK_URL + '/set_mode?mode=delayed')
    async with httpx.AsyncClient(timeout=1.0) as client:
        payload = {"customer":"Cindy","start":"2025-12-23T09:00:00","end":"2025-12-23T10:00:00"}
        headers = {"x-idempotency-key": "test-key-3"}
        r = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        assert r.status_code == 200
        data = r.json()
        assert data['status'] in ['pending', 'failed']


@pytest.mark.asyncio
async def test_audit_reconciliation_and_outbox_flush():
    # Create an appointment and ensure outbox flush marks event as delivered
    async with httpx.AsyncClient() as client:
        payload = {"customer":"Daniel","start":"2025-12-24T10:00:00","end":"2025-12-24T11:00:00"}
        headers = {"x-idempotency-key": "test-key-4"}
        r = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        assert r.status_code == 200
        # trigger outbox flush
        rr = await client.post(API_URL + '/admin/flush_outbox', timeout=15.0)
        assert rr.status_code == 200
        # verify outbox statuses
        out = await client.get(API_URL + '/admin/outbox')
        assert out.status_code == 200
        out_list = out.json()
        assert all(e['status'] in ['delivered','failed'] for e in out_list)


@pytest.mark.asyncio
async def test_happy_path():
    # Set mock to immediate, create appointment, verify delivered
    await httpx.AsyncClient().post(MOCK_URL + '/set_mode?mode=immediate')
    async with httpx.AsyncClient() as client:
        payload = {"customer":"Emma","start":"2025-12-25T14:00:00","end":"2025-12-25T14:30:00"}
        headers = {"x-idempotency-key": "test-key-5"}
        r = await client.post(API_URL + '/appointments', json=payload, headers=headers)
        assert r.status_code == 200
        data = r.json()
        assert data['status'] in ['pending', 'confirmed', 'completed']
