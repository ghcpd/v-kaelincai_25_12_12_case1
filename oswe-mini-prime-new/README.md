# oswe-mini-prime-new

Greenfield appointment service replacement with integration tests, mocks, and scripts.

Quick start:

1. Create virtualenv: `python -m venv .venv` and activate.
2. Install deps: `pip install -r requirements.txt`.
3. Run calendar mock: `uvicorn mocks.calendar_mock:app --port 9001`
4. Run API: `uvicorn src.main:app --port 8001 --reload`
5. Run tests: `pytest -q`

Purpose: Demonstrate idempotency, retry/backoff, timeout/circuit-breaker, outbox pattern, and reconciliation for appointments.
