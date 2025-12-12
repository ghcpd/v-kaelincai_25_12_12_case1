import asyncio
from datetime import datetime
from typing import Optional, List
from .models import appointments, outbox, idempotency, metadata
from sqlalchemy import create_engine, select, insert, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine
import logging

logger = logging.getLogger(__name__)

DATABASE_URL = 'sqlite:///./test.db'

class AppointmentService:
    def __init__(self, engine: Engine):
        self.engine = engine
        metadata.create_all(engine)

    async def create_appointment(self, payload, idempotency_key: str):
        # Idempotency check
        import logging
        logger.info(f"create_appointment idempotency_key={idempotency_key} customer={payload.customer}")
        with self.engine.begin() as conn:
            row = conn.execute(select(idempotency).where(idempotency.c.idempotency_key == idempotency_key)).fetchone()
            if row:
                logger.info(f"Idempotent request: {idempotency_key} already processed")
                body = None
                try:
                    body = row._mapping['response_body']
                except Exception:
                    try:
                        body = row[3]
                    except Exception:
                        body = None
                if body and isinstance(body, dict):
                    return body
                return {}

            # Validate start/end
            if payload.start >= payload.end:
                logger.warning(f"Invalid time range for appointment {payload.start} >= {payload.end}")
                raise ValueError('start must be before end')

            # Insert appointment and outbox within transaction
            ins = conn.execute(insert(appointments).values(
                customer=payload.customer,
                start=payload.start,
                end=payload.end,
                status='pending',
                notes=payload.notes,
            ))
            appointment_id = ins.inserted_primary_key[0]

            # Create outbox event
            conn.execute(insert(outbox).values(
                aggregate_type='appointment',
                aggregate_id=appointment_id,
                event_type='created',
                payload={'appointment_id': appointment_id},
                status='pending'
            ))

            # Return appointment
            row = conn.execute(select(appointments).where(appointments.c.id == appointment_id)).fetchone()
            if row:
                response_body = {
                    'id': row[0],
                    'customer': row[1],
                    'start': row[2].isoformat(),
                    'end': row[3].isoformat(),
                    'status': row[4],
                }
                # Store idempotency with full response
                conn.execute(insert(idempotency).values(
                    idempotency_key=idempotency_key,
                    response_code=200,
                    response_body=response_body
                ))
                return response_body
        return None

    async def list_appointments(self, start: Optional[datetime] = None, end: Optional[datetime] = None) -> List:
        with self.engine.connect() as conn:
            query = select(appointments)
            if start:
                query = query.where(appointments.c.start >= start)
            if end:
                query = query.where(appointments.c.end <= end)
            rows = conn.execute(query).fetchall()
            result = []
            for r in rows:
                result.append({
                    'id': r[0],
                    'customer': r[1],
                    'start': r[2].isoformat(),
                    'end': r[3].isoformat(),
                    'status': r[4]
                })
            return result

    async def flush_outbox_once(self):
        import requests
        circuit = {'failures': 0, 'open_until': None}

        import os
        CALENDAR_URL = os.environ.get('CALENDAR_URL', 'http://127.0.0.1:9001')

        def call_calendar_sync(payload):
            logger.info(f"call_calendar_sync: CALENDAR_URL={CALENDAR_URL}")
            with requests.Session() as session:
                try:
                    r = session.post(f'{CALENDAR_URL}/book', json=payload, timeout=3.0)
                    return r
                except Exception as e:
                    logger.exception('call_calendar_sync failed')
                    raise

        def process_pending():
            with self.engine.begin() as conn:
                pending = conn.execute(select(outbox).where(outbox.c.status == 'pending')).fetchall()
                logger.info(f"Found {len(pending)} pending outbox events to process")
                for row in pending:
                    logger.info(f"Processing outbox id={row[0]} aggregate_id={row[2]} event={row[3]}")
                    # Circuit breaker check
                    if circuit['open_until'] and circuit['open_until'] > asyncio.get_event_loop().time():
                        # mark as failed due to circuit open
                        conn.execute(update(outbox).where(outbox.c.id == row[0]).values(status='failed'))
                        continue

                    payload = row[4]  # payload json column
                    attempt = 0
                    max_attempts = 3
                    success = False
                    backoff = 0.5
                    while attempt < max_attempts and not success:
                        attempt += 1
                        try:
                            r = call_calendar_sync(payload)
                            if r.status_code == 200:
                                json_r = r.json()
                                if json_r.get('booked'):
                                    conn.execute(update(outbox).where(outbox.c.id == row[0]).values(status='delivered'))
                                    success = True
                                    circuit['failures'] = 0
                                    break
                                else:
                                    # failed booking
                                    pass
                            else:
                                pass
                        except Exception:
                            circuit['failures'] += 1
                            if circuit['failures'] >= 5:
                                # open circuit for 10 seconds
                                import time as _t
                                circuit['open_until'] = _t.time() + 10
                                break
                        import time as _t
                        _t.sleep(backoff)
                        backoff *= 2

                    if not success:
                        conn.execute(update(outbox).where(outbox.c.id == row[0]).values(status='failed'))

        # Run the blocking I/O in a thread to keep the async function non-blocking
        await asyncio.to_thread(process_pending)


    async def admin_outbox(self):
        with self.engine.connect() as conn:
            rows = conn.execute(select(outbox)).fetchall()
            result = []
            for r in rows:
                result.append({'id': r[0], 'aggregate_type': r[1], 'aggregate_id': r[2], 'event_type': r[3], 'payload': r[4], 'status': r[5]})
            return result

    async def admin_idempotency(self):
        with self.engine.connect() as conn:
            rows = conn.execute(select(idempotency)).fetchall()
            result = []
            for r in rows:
                result.append({'id': r[0], 'idempotency_key': r[1], 'response_code': r[2], 'response_body': r[3]})
            return result


def get_service():
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    return AppointmentService(engine)
