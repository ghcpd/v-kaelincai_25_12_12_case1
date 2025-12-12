Greenfield Replacement: Analysis & Design

1. Clarifications & Missing Data (assumptions)
- Missing telemetry: we do not have historical p50/p95 latencies or error rates for calendar integrations.
- DB snapshot: no production DB schema or size provided; assume small relational table for appointments.
- External SLA: calendar provider SLA unknown (assume 99.9% with 2s p95 latency).
- Traffic profile: RPS unknown; design targets 100-1000 RPS horizontally scalable.

Collection checklist (what to gather before migration)
- Code: full legacy service source, deployment manifests, config
- Logs: last 30 days of service logs (structured if possible)
- Traffic: request traces, p50/p95 latencies, tails, peak RPS
- DB: schema + snapshot (worst-case and last-successful backup)
- External: calendar provider contract, error modes
- Tests: existing test suite, failing test cases
- Monitoring: dashboards/alerts (error budget, outbox lag)

2. Background reconstruction (inferred from assets)
- Business context: appointment scheduling service coordinates user requests with an upstream calendar provider and persists appointment state.
- Core flows: create -> schedule in calendar -> mark scheduled; cancel -> cancel calendar -> mark canceled.
- Boundaries: external calendar provider, user-facing API, persistence layer for appointments and idempotency keys.
- Dependencies: calendar API (sync HTTP), possibly legacy DB for reads.

Uncertainties
- Where idempotency keys are persisted across nodes
- Whether legacy system had outbox or synchronous write behavior
- Expected data retention and compliance requirements

3. Current-state scan & root-cause (issues by category)

Category | Symptom | Likely Root Cause | Evidence / Needed Evidence
---|---:|---|---
Functionality | Duplicate appointments on retries | Missing idempotency or not persisted | Tests show multiple requests create distinct records
Reliability | Calendar write failures cause inconsistent DB | Synchronous call without compensation/outbox | Error cases show DB commit succeeded but calendar call failed
Performance | Long tail on calendar calls | No circuit breaker or timeouts | Observed timeouts or test simulated delays
Maintainability | Tight coupling of API + external calls | No separation of concerns or worker outbox | Single-process code calling external APIs synchronously
Security | Sensitive data in logs | Unmasked PII in logs | Lack of structured logging/PII masking
Cost | High retry costs on repeated failures | No circuit breaker / backoff | Tests trigger many retries and high request cost

High-priority issues and validation
- Idempotency: Hypothesis: missing or local-only idempotency. Validate by replaying requests with same key and checking for duplicate records.
- Lost writes: Hypothesis: synchronous calendar call after DB commit. Validate by forcing calendar failure and checking DB state.
- Long tail: Hypothesis: no timeouts on HTTP client. Validate by injecting delays in calendar and measuring request duration and impact.

Fix paths (short summary)
- Introduce idempotency keys persisted/checked on create.
- Use transactional outbox to make calendar calls asynchronous and idempotent.
- Add timeouts, retry with exponential backoff, and a circuit breaker.
- Implement saga/compensation: mark failed and expose retry or cancellation flows.

4. Greenfield system design (target state)

Capability boundaries
- API: public REST API for appointment lifecycle (create/get/cancel)
- Worker: outbox processors that call calendar provider and update DB
- Reconciliation: periodic job that reconciles DB with calendar events
- Monitoring: metrics + structured logging + alerting

Service decomposition
- Appointment service (stateless) behind API gateway
- Outbox worker(s) (can be hosted in separate process or serverless) reading committed outbox events
- Idempotency store (fast key-value store like Redis or DB table with unique constraint)
- Reconciliation worker

Fault handling
- Idempotency keys for create: unique constraint per key
- Retries with exponential backoff (max attempts = 3)
- Circuit breaker: open after N failures in T window, short-circuiting requests
- Compensation/Saga: when calendar write fails after DB commit, mark appointment failed, expose "retry-schedule" endpoint; compensation may cancel and refund if payment is involved

ASCII Architecture diagram

API Gateway
   |
   v
Appointment Service (REST) --> Persist appointment (DB)
   |                                     |
   v                                     v
enqueue outbox -----------------------> Outbox table (DB)  <-- Reconciliation Worker
   |
   v
Outbox Worker -> Calendar Provider
   |                ^
   |-- on success---|
   |-- on failure -> mark failed, increment retry count, schedule backoff

Key Interfaces / JSON schemas
- Create Appointment (POST /v2/appointments)
  {
    "user_id": "string<=64",
    "start": "ISO8601",
    "end": "ISO8601"
  }
  Headers: Idempotency-Key (optional, <=128 chars)
  Response: 201 {appointment_id, status}

Field constraints
- user_id: non-empty string, <=64 chars
- start/end: ISO8601, end > start
- idempotency_key: unique index (user_id + key) to avoid cross-user duplication

Migration & Parallel Run
- Phase 1: Shadow writes - write to both legacy and new system (dual write) with log of mapping
- Phase 2: Read traffic routed to legacy, write responses validated using reconciliation
- Backfill: batch process that reads legacy confirmed events and inserts missing ones in new DB
- Cutover: switch reads to new system when success metrics are met
- Rollback: use dual write logs to replay into legacy if rollback needed

5. Testing & Acceptance (dynamically generated)

Integration tests (at least 5)
- Test 1: Idempotency replay
  Target: duplicate create -> same appointment id
  Preconditions: clean DB
  Steps: POST with Idempotency-Key; repeat POST with same key
  Expected: first 201, second 200 with identical appointment_id
  Observability: logs contain idempotent_replay event; metric idempotent_replay++

- Test 2: Retry with backoff
  Target: transient calendar timeout triggers retry then success
  Preconditions: mock calendar configured for first attempt to timeout then succeed
  Steps: POST create; worker retries with exponential backoff
  Expected: eventual status scheduled
  Observability: logs show retry attempts with backoff timings; metric retries++

- Test 3: Timeout propagation & circuit breaker
  Target: repeated calendar timeouts open circuit and produce quick failures
  Preconditions: calendar returns errors for N requests
  Steps: issue N+1 create requests
  Expected: last requests return quickly with circuit_open status; DB marked failed
  Observability: metrics circuit_open_count, outbox failure counts, logs

- Test 4: Compensation / Saga
  Target: calendar failure after DB commit leads to failed state and compensation path
  Preconditions: calendar always fails
  Steps: create -> verify DB status failed -> call retry endpoint or cancel
  Expected: retry triggers worker attempt; cancel marks appointment canceled
  Observability: saga events logged, reconciliation shows conflict

- Test 5: Audit / Reconciliation
  Target: reconciliation can detect inconsistencies and repair/notify
  Preconditions: create appointments where calendar failed
  Steps: run reconciliation job
  Expected: reconciliation report lists mismatches; optionally triggers corrective actions
  Observability: reconciliation metrics, audit logs

Acceptance criteria (SLO style)
- Functional correctness: 100% of valid create requests with healthy calendar provider succeed within 3s
- Reliability: circuit breaker reduces retries during an outage so that system-level error rate < 2% during sustained upstream failure
- Idempotency: Duplicate client retries within 1 hour must not create duplicate appointments (0 duplicates)
- Observability: All flows log appointment_id and request_id; sensitive data masked

6. One-click test fixture
- run_all.sh: runs setup -> tests -> collects results in results/*.json
- Tests produce pass/fail and metrics for success rate, retry counts, idempotency assertions

Structured logging schema (JSON)
{
  "ts": 1670000000.123,
  "level": "INFO",
  "msg": "appointment_created",
  "payload": {"appointment_id": "uuid", "request_id": "uuid", "user_id": "user-1", "start": "...", "idempotency_key": "idem-..."}
}

Sensitive fields (e.g., ssn, token) MUST be masked in payload.

7. Deliverables in repository
- src/, mocks/, data/, tests/, logs/, results/, requirements.txt, setup.sh, run_tests.sh, run_all.sh, Shared/design.md, Shared/analysis.md

Notes & next steps
- Gather missing telemetry and DB snapshot
- Run experiments with realistic traffic and latency profiles
- Iterate design for scale (add event streaming and durable message queue for outbox)

