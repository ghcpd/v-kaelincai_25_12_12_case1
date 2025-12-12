OSWE Mini: Greenfield replacement for appointment subsystem

Purpose
- Provide a reproducible greenfield design and test harness to replace a legacy appointment subsystem.
- Deliver an integration runtime, mocks, tests, and reporting to validate idempotency, retries, timeouts, compensation, and audit.

Getting started
1. Install dependencies: ./setup.sh
2. Run the unit/integration tests: ./run_tests.sh (or ./run_all.sh for full workflow)
3. See results in results/ and logs/ (results/results_post.json and logs/log_post.txt)

One-click test fixture
- ./run_all.sh will install dependencies, run tests, and produce results/aggregated_metrics.json and results/compare_report.json

Acceptance criteria (example)
- Functional: all tests pass
- SLO: p50 < 2.5s, p95 < 5s in test harness; pass rate >= 99%
- Observability: logs include appointment_id and sensitive fields are masked

Structure
- src/: core v2 runtime (Flask app) implementing appointment API + outbox
- mocks/: mock upstream services (calendar) with configurable delays/failures
- data/: test input cases and expected outputs
- tests/: integration tests derived from crash points and risk scenarios
- logs/: captured structured logs
- results/: pass/fail JSON and aggregated metrics
- Shared/: design artifacts and run artifacts

Design notes
See Shared/design.md for architecture, interfaces, migration plan, and test matrix.
