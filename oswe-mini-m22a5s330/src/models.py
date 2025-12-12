import uuid
from dataclasses import dataclass, asdict
from typing import Optional

@dataclass
class Appointment:
    appointment_id: str
    user_id: str
    start: str
    end: str
    status: str  # pending, scheduled, failed, canceled
    calendar_event_id: Optional[str] = None
    idempotency_key: Optional[str] = None

    def to_dict(self):
        return asdict(self)


class InMemoryDB:
    def __init__(self):
        self.appointments = {}
        self.outbox = []  # list of (appointment_id, action, payload)

    def insert_appointment(self, appt: Appointment):
        self.appointments[appt.appointment_id] = appt

    def get_appointment(self, appointment_id: str) -> Optional[Appointment]:
        return self.appointments.get(appointment_id)

    def enqueue_outbox(self, appointment_id: str, action: str, payload: dict):
        self.outbox.append((appointment_id, action, payload))

    def pop_outbox(self):
        if not self.outbox:
            return None
        return self.outbox.pop(0)
