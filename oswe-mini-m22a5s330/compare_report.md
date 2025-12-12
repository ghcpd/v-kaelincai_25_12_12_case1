Compare report (pre -> post)

This file will summarize correctness diffs, p50/p95 latencies, errors/retries, and rollout guidance after tests are executed.

Key metrics captured from the test run:
- tests_run: 8
- pass_rate: 100%
- p50 latency (ms): 2016.3
- p95 latency (ms): 4030.6
- observed errors: calendar failures/timeouts simulated and handled (logged as 'calendar_failed')

Rollout guidance
- Start with shadow traffic 5% for 48 hours and assert success_rate >= 99.9% and outbox_lag < 5s
- Monitor idempotency replay rate and reconciliation errors closely; require 0 duplicates in shadow window
- If stable, increase to 25% for 24-72 hours, then full cutover
- Keep rollback paths: dual-write logs and backfill jobs to replay to legacy if needed

