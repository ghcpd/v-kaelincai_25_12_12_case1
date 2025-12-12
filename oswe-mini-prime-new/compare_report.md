# Compare Report: Legacy -> Greenfield Replacement

Overview:
- Legacy: Flask orders filtering app with Safari CSS bug tests.
- Replacement: Appointment service (FastAPI) with idempotency, outbox, retry/backoff, circuit breaker, and reconciliation tests.

Guidance:
- Run `run_all.sh` to validate functionality and tests.
- Acceptance criteria: all integration tests pass, idempotency holds, outbox events delivered or failed with compensation.

Metrics: (To be filled after executions)
- p50/p95 latency: -
- retries/errors: -
- successful bookings rate: -

Rollout:
- Shadow traffic: dual-write (legacy + new) for 1 day on a small percentage.
- Backfill: Migrate appointments created during shadow run using a reconciliation tool.
- Cutover: Gradual traffic shift after monitoring SLOs. Rollback: Revert traffic splitter and disable new service.
