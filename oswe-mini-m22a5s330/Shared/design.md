Greenfield replacement design (summary)

1. Capability boundaries
- Appointment Service: public API handling create/get/cancel
- Calendar Adapter: eventual consistent integration with calendar provider; writes are handled via transactional outbox
- Audit & Reconciliation: periodic job to reconcile appointments with calendar/provider

2. Service decomposition
- API gateway (optional) -> Appointment service (stateless, REST) -> Worker(s) processing outbox -> Calendar provider(s)
- Shared components: idempotency store, metrics/logging, tracing

3. Reliability
- Outbox pattern ensures write durability and async integration
- Circuit breaker around calendar calls with reasonable thresholds
- Sagas/compensation: if calendar fails after DB commit, mark appointment failed and expose endpoint to retry or compensate (cancel DB side)

4. Data & Schema (Appointment)
- appointment_id: uuid v4
- user_id: string (<=64 chars)
- start: ISO8601
- end: ISO8601
- status: enum(pending, scheduled, failed, canceled)
- calendar_event_id: optional string
- idempotency_key: optional string (unique per user request)

5. Migration
- Shadow traffic / dual write to new system and legacy system (read-from-legacy until cutover)
- Use reconciliation and a backfill worker to copy confirmed events from legacy to new DB
- Rollout in phases: internal sidecar -> limited percentage -> global cutover

6. Observability
- Structured logs with request_id and appointment_id
- Metrics: success_rate, retries, idempotent_replays, outbox_lag
- Health endpoints for liveness/readiness
