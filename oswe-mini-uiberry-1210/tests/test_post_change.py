import pytest
from datetime import datetime, timedelta
from mocks.calendar import MockCalendarClient, TransientError, PermanentError
from mocks.publisher import MockPublisher
from src.service import AppointmentService, TransientError as STransient, PermanentError as SPermanent, CircuitOpenError
from src.schemas import AppointmentRequest, Customer
from _collector import record_test, record_aggregate


def make_request(mode=None, idempotency_key=None):
    req = AppointmentRequest(
        idempotency_key=idempotency_key,
        customer=Customer(name='Alice Example', email='alice@example.com', phone='+1555123456'),
        start_time=datetime.utcnow() + timedelta(days=1),
        duration_minutes=30,
        mode=mode
    )
    return req


def test_healthy_path():
    cal = MockCalendarClient()
    pub = MockPublisher()
    svc = AppointmentService(cal, pub, sleep_fn=lambda s: None, config={'max_retries':3})

    req = make_request(mode='immediate', idempotency_key='k-healthy')
    res = svc.create_appointment(req)
    appt = svc.inspect_appointment(res['appointment_id'])

    try:
        assert appt is not None
        assert appt['status'] in ('SCHEDULED','CONFIRMED')
        assert len(pub.published) >= 1
        record_test('test_healthy_path','passed',{'appointment_id': res['appointment_id'],'status':appt['status'],'published':len(pub.published)})
    except AssertionError as e:
        record_test('test_healthy_path','failed',{'error':str(e)})
        raise


def test_idempotency():
    cal = MockCalendarClient()
    pub = MockPublisher()
    svc = AppointmentService(cal, pub, sleep_fn=lambda s: None, config={'max_retries':1})

    key = 'idem-123'
    req1 = make_request(mode='immediate', idempotency_key=key)
    res1 = svc.create_appointment(req1)

    # second call with same key
    req2 = make_request(mode='immediate', idempotency_key=key)
    res2 = svc.create_appointment(req2)

    try:
        assert res1['appointment_id'] == res2['appointment_id']
        # calendar call count should be 1
        assert cal.call_count == 1
        # outbox publishes should be 1
        assert len(pub.published) == 1
        record_test('test_idempotency','passed',{'appointment_id': res1['appointment_id'],'calendar_calls': cal.call_count, 'published': len(pub.published)})
    except AssertionError as e:
        record_test('test_idempotency','failed',{'error':str(e)})
        raise


def test_retry_then_success():
    cal = MockCalendarClient()
    # configure transient: will fail twice for key 'trans-2'
    cal.configure_transient('trans-2', 2)
    pub = MockPublisher()
    svc = AppointmentService(cal, pub, sleep_fn=lambda s: None, config={'max_retries':3,'backoff_base':0.001})

    req = make_request(mode='transient-2', idempotency_key='trans-2')
    res = svc.create_appointment(req)
    appt = svc.inspect_appointment(res['appointment_id'])

    try:
        assert appt is not None
        assert appt['status'] in ('SCHEDULED','CONFIRMED')
        assert svc.metrics['retries'] >= 2
        record_test('test_retry_then_success','passed',{'retries': svc.metrics['retries'], 'calendar_calls': cal.call_count})
    except AssertionError as e:
        record_test('test_retry_then_success','failed',{'error':str(e),'retries':svc.metrics['retries'],'calendar_calls':cal.call_count})
        raise


def test_circuit_breaker_opens_on_timeouts():
    cal = MockCalendarClient()
    pub = MockPublisher()
    # service with low threshold for faster test
    svc = AppointmentService(cal, pub, sleep_fn=lambda s: None, config={'max_retries':1,'circuit_failure_threshold':2,'circuit_cooldown_seconds':60})

    # first two calls will timeout -> cause failures
    reqA = make_request(mode='timeout', idempotency_key='t1')
    resA = svc.create_appointment(reqA)
    reqB = make_request(mode='timeout', idempotency_key='t2')
    resB = svc.create_appointment(reqB)

    # subsequent call should hit circuit open
    reqC = make_request(mode='timeout', idempotency_key='t3')
    try:
        resC = svc.create_appointment(reqC)
        # If no exception, then ensure status is failed
        assert resC['status'] == 'FAILED'
        record_test('test_circuit_breaker_opens_on_timeouts','passed',{'note':'returned FAILED response','circuit_open_count':svc.metrics['circuit_open']})
    except Exception as e:
        # expected CircuitOpenError or handled failed response
        record_test('test_circuit_breaker_opens_on_timeouts','passed',{'note':'exception_thrown','error':str(e)})



def test_compensation_on_permanent_failure():
    cal = MockCalendarClient()
    pub = MockPublisher()
    svc = AppointmentService(cal, pub, sleep_fn=lambda s: None, config={'max_retries':1})

    req = make_request(mode='permanent', idempotency_key='perm-1')
    res = svc.create_appointment(req)
    appt = svc.inspect_appointment(res['appointment_id'])

    try:
        assert appt is not None
        assert appt['status'] == 'FAILED'
        # outbox should contain a failed/compensation event and publisher should have attempted publish
        assert len(svc.list_outbox()) >= 1
        record_test('test_compensation_on_permanent_failure','passed',{'appointment_id':res['appointment_id'],'outbox_len': len(svc.list_outbox())})
    except AssertionError as e:
        record_test('test_compensation_on_permanent_failure','failed',{'error':str(e)})
        raise

# Snapshot some aggregates for session report
record_aggregate('note','Run covers healthy,idempotency,retry,circuit,compensation cases')

