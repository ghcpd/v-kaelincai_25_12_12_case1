# Greenfield Replacement Design (Appointment Service)

## 3.1 Clarification & Data Collection

Missing Data / Assumptions:
- No DB indicated in legacy app; assume single SQLite or RDS in production.
- No authentication/authorization handled; assume internal network or future auth layer.
- No scale/traffic patterns; assume low throughput for initial deployment, but design for horizontal scaling.
- No monitoring or alerting hooks; assume integration with standard metrics (Prometheus/Grafana) later.
- No external calendar API details; assume an upstream booking API with idempotent booking endpoints.

Collection Checklist (what to gather before migration):
- Code: Full service repositories, build system, run commands.
- Logs: Recent logs showcasing error rates, stack traces.
- Traffic: API request rates, peak, average latencies (p50/p95).
- DB snapshots: Current appointments table(s), data cardinality.
- Test recordings: E2E test coverage and failure cases.
- Infrastructure: auth, load balancer, LB rules, health probes.
- Dependencies: 3rd party services (calendar API), limits & SLAs.

## 3.2 Background Reconstruction (Model Output)

Inferred legacy business context:
- Legacy app provided a UI to filter orders by date range; frontend included a Safari CSS bug.
- The functional domain is date-based interactions (orders/appointments), with filtering endpoints and UI date pickers.
- The primary problems relate to UI (Safari bug) and lack of robust patterns for external integrations and idempotency.

Core flows:
- Create appointment/order (UI call -> API -> store DB -> call calendar/external)
- List appointments by date range
- Health checks and admin operations

Boundaries & dependencies:
- Dependent on an external calendar service for booking confirmations.
- Persistence layer (DB) and admin reconciler (outbox) for guaranteed delivery.

Open uncertainties:
- Authentication and multi-tenant concerns.
- Upscale behavior under high concurrency.
- Backward compatibility needs for migration.

## 3.3 Current-State Scan & Root-Cause Analysis

Category | Symptom | Likely Root Cause | Evidence / Needed Evidence
---|---|---|---
Functionality | Safari date picker broken | CSS uses 'position: absolute' and 'display:none' on webkit picker | test_css_safari_bug.py catches this; styles.css needs fix (line ranges in tests)
Performance | Unknown p95 latency | No monitoring; slow external calls could cause high latencies | Need traffic telemetry, recent latency logs
Reliability | No idempotency / no outbox | Legacy app lacks idempotency; no integration retry/compensation | No idempotency table, no outbox implementation; tests show missing behaviors
Security | No auth | Exposed endpoints with no authentication checks | Source code has no auth checks; need infra assumptions
Maintainability | Monolith with UI & API in one repo | Frontend + API co-located; fragile CSS and coupling to browser quirks | repo shows Flask app with templates and simple static files
Cost | Unknown | Unknown infra decisions; single DB approach might be low cost but limited scale | Need cloud infra usage metrics

High-priority issues and validation:
- Missing idempotency keys: test replays create duplicate entities. Validation: re-run create with same key and compare DB counts (test added).
- No retriable outbox: external failures cause data inconsistency. Validation: simulate external calendar failure with mock and verify outbox remains 'failed' or 'pending'.
- Broken Safari CSS: failing visual tests; fix by removing 'position:absolute' and not using display:none. Validation: re-run CSS tests, or run visual QA on Safari.

## 3.4 New System Design (Greenfield Replacement)

Target State:
- A set of small services (typically one microservice) that manage appointments and booking events.
- Strict idempotency using idempotency-key on create operations.
- Outbox pattern for guaranteed delivery to downstream services (calendar).
- Retry/backoff + circuit-breaker for external calls.
- Audit/reconciliation tooling for any orphaned events.
- Observability: request tracing (request ID), structured logs, metrics and health probes.

Service Decomposition & Capabilities:
- Appointment API service: handles create/list/health; persists to DB; writes events to outbox.
- Outbox processor (in-process worker or dedicated microservice): flushes events to external calendar API, applies retry/backoff, and opens circuit on repeated failures.
- Mock Calendar API: for testing (immediate/delayed/fail modes).
- Admin endpoints: outbox/listing/idempotency for troubleshooting.

Idempotency, Retry, and Compensation:
- On create, store an idempotency key and response; subsequent identical keys return existing resource.
- On create, appointment is stored and an outbox event is created. Outbox delivery is retried using exponential backoff; after N failures a circuit is opened and events marked failed or retried later.
- Compensation: If booking partially succeeds (e.g., external partial success), an admin reconciler will attempt a compensating action (cancel or revert). For demo, mark status and provide admin manual reconcile.

Architecture & Data Flow (ASCII diagram):

User/UI -> API Gateway -> Appointment Service -> DB (appointments, outbox, idempotency)
                                           -> Outbox Processor -> Calendar API (external)

Key Interfaces/Schemas/Validation:
- POST /appointments { idempotency_key?, customer, start:ISO, end:ISO, notes? }
  - idempotency_key: string(<=64)
  - start,end: ISO datetimes; start < end
  - customer: string <=256

- GET /appointments?start=..&end=..
  - returns list of appointments

Field constraints and validation in Pydantic models in implementation

Migration & Parallel Run:
- Strategy: Shadow traffic (read + dual-write) to the new service while keeping the legacy system as source-of-truth.
- Backfill: Using admin reconciliation to scan legacy DB and insert into new system, creating outbox events as needed.
- Cutover: Verify SLOs across metrics; then route production traffic to new service gradually.
- Rollback: Re-enable legacy service if SLOs breach thresholds.

## 3.5 Testing & Acceptance

We derived integration tests and built a one-click test harness (run_all.sh). A minimal set follows.

Test Cases:
- Idempotent Create
  - Preconditions: No appointments for idempotent key; Calendar mock in immediate mode
  - Steps: Post appointment twice with same idempotency key
  - Expected: Only one appointment created; idempotency records present
  - Observability: logs show single book event; metrics show no duplicate

- Retry + Backoff on Calendar Failure
  - Preconditions: Calendar mock set to fail
  - Steps: Post appointment; flush outbox; retry attempts should occur
  - Expected: Outbox marked 'failed' after N retries; appointment remains in pending/failed
  - Observability: metrics/retries counters, logs show attempts and backoff durations

- Timeout Propagation & Circuit Breaker
  - Preconditions: Calendar mock delayed, client timeout small
  - Steps: Post appointment; flush outbox
  - Expected: calls time out, outbox retry attempted, circuit eventually opens
  - Observability: circuit metrics, error logs

- Compensation / Reconciliation
  - Preconditions: Calendar mock fails while appointment exists
  - Steps: Verify admin triggers reconcile -> create compensation event or mark as failed
  - Expected: Final state consistent between appointment and calendar; outbox statuses consistent
  - Observability: reconcile logs; audit table shows mismatches

- Healthy Path
  - Preconditions: Calendar mock immediate
  - Steps: Post appointment; flush outbox
  - Expected: Appointment status flows to confirmed/completed; outbox delivered
  - Observability: logs show delivery; metrics for success rate

Acceptance Criteria (Given/When/Then)
- Given a client with idempotency key X, when a POST is performed twice, then the service returns the same appointment ID and only one DB record exists.
- Given the calendar is failing, when outbox is flushed, then after max retries the event is marked as 'failed' and circuit opened; SLO: 99% of non-failing requests be completed within 1s.

Logging Schema:
- Request logs: {timestamp, request_id, idempotency_key, endpoint, latency_ms, status, appointment_id?, error?}
- Mask: no PII beyond customer name truncation; never log sensitive tokens.

One-click tests:
- run_all.sh: boots mock + API + runs pytest; writes results to results/ directory


