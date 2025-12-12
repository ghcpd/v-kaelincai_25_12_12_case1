import time
import requests
from .logging import structured_log

class CircuitBreaker:
    def __init__(self, threshold=3, window_seconds=60):
        self.threshold = threshold
        self.window_seconds = window_seconds
        self.failures = []

    def record_failure(self):
        self.failures.append(time.time())
        self.failures = [t for t in self.failures if t > time.time() - self.window_seconds]

    def is_open(self):
        return len(self.failures) >= self.threshold


class OutboxProcessor:
    def __init__(self, db, calendar_base='http://localhost:5001'):
        self.db = db
        self.calendar_base = calendar_base
        self.cb = CircuitBreaker()

    def process_one(self):
        item = self.db.pop_outbox()
        if not item:
            return None
        appointment_id, action, payload = item
        # only action supported: schedule_calendar
        if action == 'schedule_calendar':
            if self.cb.is_open():
                structured_log('WARN', 'circuit_open', appointment_id=appointment_id)
                # mark failed and schedule compensation
                appt = self.db.get_appointment(appointment_id)
                appt.status = 'failed'
                self.db.insert_appointment(appt)
                return {'status': 'circuit_open'}
            try:
                headers = {}
                if payload.get('mock_mode'):
                    headers['X-Mock-Mode'] = payload.get('mock_mode')
                r = requests.post(f"{self.calendar_base}/events", json=payload, timeout=2, headers=headers)
                r.raise_for_status()
                data = r.json()
                appt = self.db.get_appointment(appointment_id)
                appt.calendar_event_id = data.get('event_id')
                appt.status = 'scheduled'
                self.db.insert_appointment(appt)
                structured_log('INFO', 'calendar_scheduled', appointment_id=appointment_id, event_id=appt.calendar_event_id)
                return {'status': 'scheduled', 'event_id': appt.calendar_event_id}
            except Exception as e:
                structured_log('ERROR', 'calendar_failed', appointment_id=appointment_id, error=str(e))
                self.cb.record_failure()
                appt = self.db.get_appointment(appointment_id)
                appt.status = 'failed'
                self.db.insert_appointment(appt)
                # compensation could be implemented here
                return {'status': 'failed', 'error': str(e)}
        return {'status': 'ignored'}
