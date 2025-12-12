OSWE Mini — Greenfield Replacement (Appointment-focused)

1. Executive summary

This repository contains a greenfield replacement project (v2) designed as an example for replacing a small legacy web app (an e-commerce order filter demo) with an appointment-oriented, robust service runtime. The focus is on demonstrating architecture choices required for appointment workflows: idempotency, retry/backoff, circuit-breaker and timeouts, transactional outbox/Saga compensation, structured logging, observability, and repeatable integration tests.

This deliverable is organized to: (a) analyze the visible legacy assets and list missing data/assumptions, (b) reconstruct likely business flows and boundaries, (c) provide a root-cause scan (issues by category), (d) present a greenfield design targeting an appointment scheduling scenario, and (e) include code, mocks, test cases and one-click test scripts to validate critical behaviours.

2. Clarifications & missing data (assumptions)

2.1 Missing data we need to collect to finalize design
- Production traffic profile: requests/sec, peak concurrency, payload sizes.
- External dependencies: calendar / 3rd-party APIs used in production (API contracts, auth, rate-limits, timeouts).
- Persistence: production DB type, size, retention, and any existing schema for orders/appointments.
- SLOs: latency (p50/p95), availability targets, error budgets for appointment flows.
- Security requirements: PII requirements, encryption at rest/in transit, audit retention policy.
- Deployment constraints: on-prem/cloud, k8s, serverless, CI/CD pipelines.
- Operational tooling: tracing (Jaeger/X-Ray), metrics platform (Prometheus/Grafana), logging (ELK/Seq).

2.2 Key assumptions used in this design (call out explicitly)
- The legacy app is small and single-process; production scale is modest (tens to low hundreds RPS).
- Appointment scheduling will call an external Calendar API with eventual consistency semantics (some responses: immediate confirm, pending, or failure).
- We control both the replacement code and an acceptance testing harness; database migrations are possible.
- Strong consistency between appointments and external calendar is not guaranteed; compensation/outbox patterns are required.
- Rollouts will be staged and can use shadow/dual-write pairing.

3. Collection checklist (what to fetch from legacy)

Code & build
- repository snapshot (all source, tests, Dockerfiles)
- dependency manifest (requirements.txt, build scripts)

Traffic & runtime
- Traffic recordings or sampling traces (production traffic or legacy test load)
- Access logs and request examples (headers, payloads)
- Error logs containing stack traces and request IDs

Data & state
- DB snapshots (schema + representative rows for appointments/orders)
- Any background job queues and pending messages

External dependencies
- Schemas and contract docs for calendar, notification, payment, or identity APIs
- Authentication details and rate-limits

Monitoring & telemetry
- Metrics dashboards (p50/p95 latencies, error rates)
- Alert rules and runbooks

Tests & CI
- Unit/integration tests (failing tests that reproduce bugs)
- Test harnesses and fixtures

4. Background reconstruction (from visible assets)

4.1 Inferred legacy business context
- The visible project is a simple Flask app that exposes order listing and date-based filtering endpoints. It is a small demo that intentionally contains a CSS bug for Safari. The test suite includes API functional tests and CSS checks.
- Business intent: surface a list of user orders filtered by date. This is a read-dominant flow with minimal side effects.

4.2 Mapping to Appointment scenario (design focus)
- Replace the read-only order filter with an appointment scheduling capability: create appointments, request confirmation with an external calendar, and emit events to downstream systems (notifications, audit).
- Appointment flows require stronger control over side effects and long-running external interactions (confirmations, retries, compensation) vs the legacy read-only flow.

4.3 Core flows and boundaries
- Client -> Appointment API (v2) -> Local DB (appointments, idempotency index) -> External Calendar API (schedule) -> Outbox events -> Downstream consumers (notifications, audit)
- Boundaries: service owns appointment state, external calendar is best-effort authoritative for external calendar entries.

4.4 Highlighted uncertainties
- Whether the external calendar supports webhooks or only synchronous HTTP calls (this affects outbox vs direct webhook reconciliation).
- Authentication/authorization for APIs and whether multi-tenant separation is needed.

5. Current-state scan & root-cause analysis (based on legacy repo and common risks)

Table: Category | Symptom | Likely Root Cause | Evidence / Needed Evidence

- Functionality | Date-picker broken in Safari | Faulty CSS targeting ::-webkit-calendar-picker-indicator and Safari media queries | README + failing tests test_css_safari_bug.py (2 failing tests)

- Performance | Not applicable in demo | N/A | Need production load data

- Reliability | External API integration not present (demo only) | No outbound integration; side effects absent | No calendar or outbound code in repo; design must add retries/outbox

- Security | No PII handling policies | Demo contains customer names in sample data but no masking | Need security requirements

- Maintainability | Single-file Flask app with HTML + logic | Monolithic, mixed concerns, no service boundaries, limited tests for side effects | src/app.py; tests are focused on shallow API behaviors

- Cost | Not measurable from demo | Unknown; design should be cloud cost-aware (stateless services + managed DB) | Need infra details

For each high-priority issue (if present in production): hypothesis and validation methods
- Hypothesis: Missing idempotency led to duplicate external calendar bookings under retries. Validation: inspect logs for duplicate external request IDs, inspect DB for duplicate appointments for same user/time window, run synthetic test with induced transient errors and observe duplicates.
- Fix path: Add idempotency keys at API boundary; persist idempotency index and make scheduling operation idempotent using external reference; record outbox events only once.

6. New system design (Greenfield replacement)

6.1 Design goals and non-functional targets (example defaults — tune after data collection)
- Availability: 99.9% for appointment creation API (with graceful degraded behavior)
- Latency: interactive p50 < 200ms, p95 < 1s for API call (best-effort—external calendar calls may be async)
- Consistency: Orchestrated eventual consistency between local appointment state and external calendar; offer reconciliation tools
- Observability: structured logs (JSON), request/appointment IDs, metrics (success, retries, idempotency hits)
- Security: mask PII in logs; TLS for all external calls

6.2 Capability boundaries & service decomposition
- appointment-api (this service): HTTP API, command handling, local state, idempotency
- calendar-adapter: encapsulates calendar provider protocol, retries and error classification
- event-publisher/outbox: durable outbox table and worker (publish to message bus / event sink)
- reconciliation worker: periodic scan to repair mismatches between local state and calendar
- auth/gateway: handles identity, authn/authz (assumed external)

6.3 Unified state machine (appointment lifecycle)
- States: NEW -> SCHEDULING -> SCHEDULED -> CONFIRMED -> FAILED -> COMPENSATED -> CANCELLED
- Transitions driven by commands and external callbacks/events
- Terminal states: CONFIRMED, CANCELLED

6.4 Idempotency, retries, timeouts, circuit-breaker, compensation
- Idempotency: API accepts Idempotency-Key header; the service persists Idempotency record mapping to command outcome (status + created resource ID). Commands with same key are deduped.
- Retries: Calendar calls are retried on classified transient failures with exponential backoff and capped attempts (e.g., 3 attempts). Do not block API excessively — consider asynchronous processing for slow external calls.
- Timeouts: All external calls have configured timeouts; API enforces caller timeout and surface a 202 Accepted for long-running scheduling when needed.
- Circuit-breaker: For a calendar adapter we maintain a simple circuit-breaker keyed by provider and endpoint; after N failures, short-circuit for cooldown period.
- Compensation: On partial failure, publish a compensation command via outbox (Saga). E.g., if appointment created locally but calendar scheduling permanently fails, emit appointment.failed and a compensation (cancel local reservation) or human reconciliation ticket.
- Outbox pattern: publish domain events using a transactional outbox stored in the same DB transaction with appointment mutation; a worker reads outbox and reliably publishes to event sink.

6.5 Architecture and data flow (prose + ASCII)

Prose:
Client -> API Gateway -> appointment-api (HTTP) -> Persist appointment + idempotency record (TX) -> enqueue outbox event (TX) -> schedule attempt via calendar-adapter -> update appointment state -> publish outbox events -> downstream consumers

ASCII diagram:

Client
  |
  v
API Gateway / Auth
  |
  v
+------------------+      +-----------------+      +------------------+
| appointment-api  |----->| calendar-adapter|----->| External Calendar|
| (API + DB +      |      | (retries,CB)    |      | (3rd-party)      |
|  outbox)         |      +-----------------+      +------------------+
|  - idempotency    |
|  - outbox worker  |--\
+------------------+   \--> event-bus / publisher --> downstream services (notifications, audit)

6.6 Key interfaces / JSON schemas

API: Create appointment (POST /v2/appointments)
Request JSON (constraints):
{
  "idempotency_key": "string (<= 64 chars)",
  "customer": {
    "name": "string (<= 256)",
    "email": "string (email, optional masked in logs)",
    "phone": "string (optional)"
  },
  "start_time": "ISO-8601 UTC timestamp",
  "duration_minutes": "integer (>=5 <= 480)",
  "metadata": { "freeform": "object" },
  "mode": "string (development/testing hint: immediate|transient|timeout|permanent)"
}

Response (201 Created / 202 Accepted):
{
  "appointment_id": "uuid",
  "status": "NEW|SCHEDULING|SCHEDULED|CONFIRMED|FAILED",
  "request_id": "uuid (for tracing)",
  "message": "human readable status"
}

Field constraints (example):
- idempotency_key: optional but recommended; server will generate request_id regardless.
- start_time must be in future and in ISO 8601 format.
- duration_minutes between 5 and 480.

6.7 Migration and parallel run strategies

Options depending on data access and constraints:
- Shadow run (read-path): Start by shadow-writing to v2 while continuing to serve reads from legacy system; use dual-write for new appointments only.
- Read/write cutover with backfill: Run dual-write (legacy and v2) for a time window; reconcile differences via backfill job; at cutover switch gateway to v2.
- Backfill: Export legacy appointments and import into v2 with idempotency keys to avoid duplicates.
- Rollback: Ensure operations are idempotent and retain an audit log to revert new writes if rollback needed.

Recommended safe approach:
1) Deploy v2 in parallel behind feature flag.
2) Start with shadow traffic and monitoring; validate no duplication and measure performance.
3) Enable dual-write for a small subset of users (canary) and reconcile.
4) Gradually switch traffic, monitor metrics and errors, and run full backfill if needed.

7. Testing & Acceptance (dynamically generated tests)

Derived integration tests (repeatable) — at least 5 cases derived from crash points/risks. Each case includes observability assertions.

Test 1 — Healthy path / confirmation
- Target issue: scheduling success path
- Preconditions: mock calendar returns immediate success
- Steps: call POST /v2/appointments with valid payload and idempotency key; process outbox
- Expected outcome: appointment.status == SCHEDULED or CONFIRMED, outbox event published once
- Observability: log entries include request_id, appointment_id; metrics: success_count increments

Test 2 — Idempotency
- Target issue: duplicate side-effects on retry
- Preconditions: mock calendar returns success; same idempotency key used twice
- Steps: call create twice with same idempotency key
- Expected outcome: calendar.schedule invoked once; returned response identical for both calls; no duplicate outbox events
- Observability: idempotency_hit metric increments; logs show idempotency_key and request mapping

Test 3 — Retry with backoff (transient failure then success)
- Target issue: transient external failures
- Preconditions: mock calendar fails first N times then succeeds
- Steps: call create; ensure scheduling retries happen up to configured attempts
- Expected outcome: appointment scheduled; metrics show retry_count >= 1; outbox published
- Observability: logs include retry attempts with backoff timings, calendar attempt counts

Test 4 — Timeout propagation & circuit-breaker
- Target issue: external timeouts causing cascading failures
- Preconditions: calendar consistently times out
- Steps: invoke create until circuit opens; verify subsequent attempts are short-circuited
- Expected outcome: first calls may return failure; after threshold circuit returns fast failure; metrics show circuit_open_count
- Observability: logs show circuit state transitions and short-circuit events

Test 5 — Compensation / Saga / Outbox
- Target issue: permanent external failure after local state change
- Preconditions: calendar returns permanent failure
- Steps: create appointment; service records local appointment and appends compensation action to outbox
- Expected outcome: appointment.state == FAILED; compensation event emitted to outbox and published; reconciliation audit record created
- Observability: logs show compensation event, outbox processed with publish attempts and final outcome

Acceptance criteria (example SLOs)
- Functional correctness: 100% of healthy-path tests must pass
- Idempotency: Duplicate POST with same idempotency key results in 0 duplicate external calls (asserted in test)
- Retry behavior: On transient failures, at least one retry is attempted and p95 retry attempts <= configured limit
- Circuit-breaker: After N consecutive external failures, subsequent calls are short-circuited within next 5s window
- Outbox durability: Events from successful operations are published at-least-once; reconciliation reveals no missing events for the test dataset

Given-When-Then example (healthy path)
- Given a valid appointment request and calendar returns immediate success
- When the client POSTs /v2/appointments
- Then the service responds 201 and internal state becomes SCHEDULED and an appointment.scheduled event is published to the outbox and delivered

8. Structured logging schema (minimal)

All logs are newline-delimited JSON with keys:
- ts: ISO-8601 timestamp
- level: INFO/WARN/ERROR
- service: appointment-api
- request_id: uuid
- appointment_id: uuid (if available)
- event: string (e.g., "create.request", "calendar.call", "outbox.publish")
- payload: object (fields masked per sensitive_fields)

Sensitive fields masking rules:
- email: mask local part (e.g., a***@example.com)
- phone: mask all but last 2 digits
- Any field named "ssn" or "credit_card" is omitted

9. One-click test fixture

- run_tests.sh: creates a venv (optional), installs requirements, runs pytest, and writes results to results/results_post.json
- Output: results/results_post.json contains per-test outcomes and aggregated metrics (success rate, retry counts, idempotency assertions)

10. Repo layout (created)

oswe-mini-uiberry-1210/
├── README.md                # (this file)
├── requirements.txt
├── setup.sh
├── run_tests.sh
├── run_all.sh
├── compare_report.md
├── src/
│   ├── service.py
│   └── schemas.py
├── mocks/
│   ├── calendar.py
│   └── publisher.py
├── data/
│   └── test_data.json
├── tests/
│   ├── conftest.py
│   ├── _collector.py
│   └── test_post_change.py
├── logs/
│   └── log_post.txt
├── results/
│   └── results_pre.json

11. How to run (quick)

# optional: create venv
bash setup.sh
# run all tests
bash run_tests.sh
# run everything and generate compare report
bash run_all.sh


---

For full design details, schemas, and generated integration tests see the repo files and tests/ directory.
