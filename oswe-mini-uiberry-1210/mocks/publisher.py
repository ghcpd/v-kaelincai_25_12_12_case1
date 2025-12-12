from typing import Dict, Any

class TransientError(Exception):
    pass

class MockPublisher:
    def __init__(self, fail_first_times: int=0):
        self.published = []
        self._fail_first = fail_first_times

    def publish(self, event: Dict[str, Any]):
        if self._fail_first > 0:
            self._fail_first -= 1
            raise TransientError('simulated publish transient error')
        # record published event
        self.published.append(event)
