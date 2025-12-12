import uuid
import json
import time
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Callable

from .schemas import AppointmentRequest, Appointment

# Simple exceptions
class TransientError(Exception):
    pass

class PermanentError(Exception):
    pass

class CircuitOpenError(Exception):
    pass

class AppointmentService:
    def __init__(self, calendar_client, publisher, sleep_fn: Callable[[float], None]=time.sleep, config: Dict[str, Any]=None):
        self.calendar = calendar_client
        self.publisher = publisher
        self.sleep = sleep_fn
        self.config = config or {}
        self.db: Dict[str, Dict[str, Any]] = {}  # appointment_id -> record
        self.idempotency: Dict[str, str] = {}   # idempotency_key -> appointment_id
        self.outbox: Dict[str, Dict[str, Any]] = {}  # outbox_id -> event
        self.metrics: Dict[str, int] = {
            'created': 0,
            'scheduled': 0,
            'failed': 0,
            'retries': 0,
            'outbox_published': 0,
            'idempotency_hits': 0,
            'calendar_calls': 0,
            'circuit_open': 0,
        }
        # circuit-breaker state
        self._failure_count = 0
        self._failure_threshold = self.config.get('circuit_failure_threshold', 3)
        self._circuit_open_until: Optional[datetime] = None
        self._circuit_cooldown = timedelta(seconds=self.config.get('circuit_cooldown_seconds', 10))

    def _log(self, record: Dict[str, Any]):
        # append JSON line to logs/log_post.txt
        rec = dict(ts=datetime.utcnow().isoformat() + 'Z', service='appointment-api')
        rec.update(record)
        # mask simple sensitive fields
        payload = rec.get('payload')
        if payload and isinstance(payload, dict):
            if 'customer' in payload and isinstance(payload['customer'], dict):
                c = payload['customer']
                if 'email' in c and isinstance(c['email'], str):
                    parts = c['email'].split('@')
                    c['email'] = parts[0][:1] + '***@' + parts[1] if len(parts) == 2 else '***'
                if 'phone' in c and isinstance(c['phone'], str) and len(c['phone'])>2:
                    c['phone'] = '***' + c['phone'][-2:]
                rec['payload'] = payload
        with open('logs/log_post.txt','a',encoding='utf-8') as f:
            f.write(json.dumps(rec) + '\n')

    def _check_circuit(self):
        now = datetime.utcnow()
        if self._circuit_open_until and now < self._circuit_open_until:
            self.metrics['circuit_open'] += 1
            raise CircuitOpenError('circuit open')
        # else OK

    def _record_failure(self):
        self._failure_count += 1
        if self._failure_count >= self._failure_threshold:
            self._circuit_open_until = datetime.utcnow() + self._circuit_cooldown
            self._log({'level':'WARN','event':'circuit.open','payload':{'failure_count':self._failure_count,'open_until':self._circuit_open_until.isoformat()}})

    def _record_success(self):
        self._failure_count = 0
        self._circuit_open_until = None

    def create_appointment(self, req: AppointmentRequest) -> Dict[str, Any]:
        request_id = str(uuid.uuid4())
        idemp = req.idempotency_key
        if idemp and idemp in self.idempotency:
            self.metrics['idempotency_hits'] += 1
            existing_id = self.idempotency[idemp]
            appt = self.db[existing_id]
            self._log({'level':'INFO','event':'create.idempotent','request_id':request_id,'appointment_id':existing_id,'payload':{'idempotency_key':idemp}})
            return {'appointment_id': existing_id, 'status': appt['status'], 'request_id': request_id}

        # create local appointment record
        appt_id = str(uuid.uuid4())
        now = datetime.utcnow()
        record = {
            'appointment_id': appt_id,
            'status': 'NEW',
            'external_id': None,
            'created_at': now.isoformat() + 'Z',
            'updated_at': now.isoformat() + 'Z',
            'request': req.dict(),
        }
        self.db[appt_id] = record
        if idemp:
            self.idempotency[idemp] = appt_id
        self.metrics['created'] += 1

        self._log({'level':'INFO','event':'create.received','request_id':request_id,'appointment_id':appt_id,'payload':{'customer':req.customer.dict(),'start_time':str(req.start_time)}})

        # Attempt scheduling with retries and circuit-breaker
        try:
            self._check_circuit()
            max_retries = int(self.config.get('max_retries',3))
            backoff_base = float(self.config.get('backoff_base',0.05))
            attempt = 0
            last_exc = None
            while attempt <= max_retries:
                try:
                    self.metrics['calendar_calls'] += 1
                    self._log({'level':'INFO','event':'calendar.call.attempt','request_id':request_id,'appointment_id':appt_id,'payload':{'attempt':attempt}})
                    # calendar.schedule returns dict on success
                    res = self.calendar.schedule(req)
                    # success
                    record['status'] = res.get('status','SCHEDULED')
                    record['external_id'] = res.get('external_id')
                    record['updated_at'] = datetime.utcnow().isoformat() + 'Z'
                    self.db[appt_id] = record
                    self._record_success()
                    self.metrics['scheduled'] += 1
                    self._log({'level':'INFO','event':'calendar.call.success','request_id':request_id,'appointment_id':appt_id,'payload':{'external_id':record['external_id']}})
                    # push outbox event
                    outbox_id = str(uuid.uuid4())
                    event = {'outbox_id': outbox_id, 'appointment_id': appt_id, 'type': 'appointment.scheduled', 'payload': {'appointment_id': appt_id, 'external_id': record['external_id']}, 'status':'pending', 'created_at': datetime.utcnow().isoformat() + 'Z'}
                    self.outbox[outbox_id] = event
                    # attempt to publish immediately
                    self._publish_outbox_event(outbox_id)
                    return {'appointment_id': appt_id, 'status': record['status'], 'request_id': request_id}
                except Exception as e:
                    exc_name = e.__class__.__name__
                    # Treat adapter TransientError as transient
                    if isinstance(e, TransientError) or exc_name == 'TransientError':
                        last_exc = e
                        self.metrics['retries'] += 1
                        attempt += 1
                        self._log({'level':'WARN','event':'calendar.call.transient','request_id':request_id,'appointment_id':appt_id,'payload':{'attempt':attempt,'err':str(e)}})
                        sleep_for = backoff_base * (2 ** (attempt-1))
                        self.sleep(sleep_for)
                        continue
                    # Treat adapter PermanentError as permanent
                    if isinstance(e, PermanentError) or exc_name == 'PermanentError':
                        last_exc = e
                        self._record_failure()
                        self.metrics['failed'] += 1
                        record['status'] = 'FAILED'
                        record['updated_at'] = datetime.utcnow().isoformat() + 'Z'
                        self.db[appt_id] = record
                        self._log({'level':'ERROR','event':'calendar.call.permanent','request_id':request_id,'appointment_id':appt_id,'payload':{'err':str(e)}})
                        # create compensation/outbox to reconcile
                        outbox_id = str(uuid.uuid4())
                        comp_event = {'outbox_id': outbox_id, 'appointment_id': appt_id, 'type': 'appointment.failed', 'payload': {'appointment_id': appt_id, 'reason': str(e)}, 'status':'pending', 'created_at': datetime.utcnow().isoformat() + 'Z'}
                        self.outbox[outbox_id] = comp_event
                        self._publish_outbox_event(outbox_id)
                        return {'appointment_id': appt_id, 'status': 'FAILED', 'request_id': request_id, 'error': str(e)}
                    # Circuit open
                    if isinstance(e, CircuitOpenError) or exc_name == 'CircuitOpenError':
                        last_exc = e
                        self.metrics['failed'] += 1
                        self._log({'level':'ERROR','event':'calendar.circuit_open','request_id':request_id,'appointment_id':appt_id,'payload':{'err':str(e)}})
                        record['status'] = 'FAILED'
                        self.db[appt_id] = record
                        return {'appointment_id': appt_id, 'status': 'FAILED', 'request_id': request_id, 'error': str(e)}
                    # unknown exception: re-raise
                    raise
            # All retries exhausted
            self._record_failure()
            self.metrics['failed'] += 1
            record['status'] = 'FAILED'
            self.db[appt_id] = record
            self._log({'level':'ERROR','event':'calendar.call.exhausted','request_id':request_id,'appointment_id':appt_id,'payload':{'last_error':str(last_exc)}})
            # compensation/outbox
            outbox_id = str(uuid.uuid4())
            comp_event = {'outbox_id': outbox_id, 'appointment_id': appt_id, 'type': 'appointment.failed', 'payload': {'appointment_id': appt_id, 'reason': str(last_exc)}, 'status':'pending', 'created_at': datetime.utcnow().isoformat() + 'Z'}
            self.outbox[outbox_id] = comp_event
            self._publish_outbox_event(outbox_id)
            return {'appointment_id': appt_id, 'status': 'FAILED', 'request_id': request_id, 'error': str(last_exc)}
        except CircuitOpenError:
            self.metrics['failed'] += 1
            raise

    def _publish_outbox_event(self, outbox_id: str):
        event = self.outbox.get(outbox_id)
        if not event:
            return
        max_pub_retries = int(self.config.get('outbox_max_pub_retries',2))
        attempt = 0
        while attempt <= max_pub_retries:
            try:
                self.publisher.publish(event)
                event['status'] = 'sent'
                event['sent_at'] = datetime.utcnow().isoformat() + 'Z'
                self.outbox[outbox_id] = event
                self.metrics['outbox_published'] += 1
                self._log({'level':'INFO','event':'outbox.published','payload':{'outbox_id':outbox_id,'appointment_id':event['appointment_id']}})
                return
            except Exception as e:
                exc_name = e.__class__.__name__
                if isinstance(e, TransientError) or exc_name == 'TransientError':
                    attempt += 1
                    self.metrics['retries'] += 1
                    self._log({'level':'WARN','event':'outbox.publish.retry','payload':{'outbox_id':outbox_id,'attempt':attempt,'err':str(e)}})
                    self.sleep(0.01 * attempt)
                    continue
                # permanent failure publishing
                event['status'] = 'error'
                event['error'] = str(e)
                self.outbox[outbox_id] = event
                self._log({'level':'ERROR','event':'outbox.publish.failed','payload':{'outbox_id':outbox_id,'err':str(e)}})
                return

    # Utility inspection helpers for tests/diagnostics
    def inspect_appointment(self, appointment_id: str) -> Optional[Dict[str, Any]]:
        return self.db.get(appointment_id)

    def list_outbox(self):
        return list(self.outbox.values())
