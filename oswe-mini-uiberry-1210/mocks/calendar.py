import uuid
from typing import Dict, Any
from datetime import datetime

class TransientError(Exception):
    pass

class PermanentError(Exception):
    pass

class MockCalendarClient:
    """
    Simulates an external calendar provider.

    mode behaviors (driven by AppointmentRequest.mode):
    - immediate: succeeds immediately
    - transient-N: fails N times with TransientError then succeeds
    - timeout: always raises TransientError (simulating timeout)
    - permanent: raises PermanentError immediately
    """
    def __init__(self):
        self.call_count = 0
        self._transient_failures_left = {}

    def configure_transient(self, key: str, fails: int):
        self._transient_failures_left[key] = fails

    def schedule(self, req) -> Dict[str, Any]:
        """req is an AppointmentRequest-like object with optional .mode"""
        self.call_count += 1
        mode = getattr(req, 'mode', None) or (req.dict().get('mode') if hasattr(req,'dict') else None)
        if isinstance(mode, str) and mode.startswith('transient-'):
            # extract count
            try:
                n = int(mode.split('-')[1])
            except Exception:
                n = 1
            key = getattr(req, 'idempotency_key', None) or 'default'
            remaining = self._transient_failures_left.get(key, n)
            if remaining > 0:
                self._transient_failures_left[key] = remaining - 1
                raise TransientError('simulated transient failure')
            else:
                return {'status':'SCHEDULED','external_id': str(uuid.uuid4()), 'scheduled_at': datetime.utcnow().isoformat() + 'Z'}
        if mode == 'immediate' or mode is None:
            return {'status':'SCHEDULED','external_id': str(uuid.uuid4()), 'scheduled_at': datetime.utcnow().isoformat() + 'Z'}
        if mode == 'timeout':
            raise TransientError('simulated timeout')
        if mode == 'permanent':
            raise PermanentError('simulated permanent failure')
        # default
        return {'status':'SCHEDULED','external_id': str(uuid.uuid4()), 'scheduled_at': datetime.utcnow().isoformat() + 'Z'}
