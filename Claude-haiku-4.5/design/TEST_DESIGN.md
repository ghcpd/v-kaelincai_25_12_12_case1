# Integration Test Design (v2)
## Order Filtering Service - Test Strategy & Cases

**Purpose:** Validate greenfield v2 system against risks identified in v1  
**Test Environment:** Staging (pre-production)  
**Framework:** pytest + pytest-asyncio + Selenium (for browser tests)  

---

## 1. Test Coverage Map (Risk → Test Case)

| Risk | Root Cause | Test Case ID | Test Type | Acceptance Criteria |
|------|-----------|--------------|-----------|---|
| Safari CSS bug | absolute positioning | T-001 | E2E (Browser) | Safari calendar picker opens on click |
| Request lost on retry | No correlation ID | T-002 | Integration | Request ID returned in response header |
| Idempotent failure | Duplicate processing | T-003 | Integration | 2 identical requests → same cached response |
| Network timeout | No timeout handling | T-004 | Integration | Timeout after 5s; retry succeeds on 2nd attempt |
| DB timeout | Cascading timeout | T-005 | Load | Query completes within 4s at p95 |
| Circuit breaker | Service degradation | T-006 | Chaos | 5 failures → 503 response; recovery after 30s |
| Saga failure | Incomplete refund | T-007 | Integration | Refund state persisted; retry completes refund |
| Date filter logic | Wrong query semantics | T-008 | API | Filter orders in range [start, end] inclusive |
| Pagination | Offset calculation | T-009 | API | Page 2 skips first 20 rows; correct total_pages |
| Sensitive data leak | PII in logs | T-010 | Security | Customer email/SSN masked in logs |

---

## 2. Test Fixtures (Canonical Test Data)

### 2.1 Base Fixture: 10 Sample Orders

**File:** `data/test_data.json`

```json
{
  "test_orders": [
    {
      "id": "ORD-001",
      "customer_id": "CUST-001",
      "customer": {
        "name": "Alice Johnson",
        "email": "alice@example.com"
      },
      "date": "2025-12-01",
      "amount": 150.00,
      "currency": "USD",
      "status": "completed",
      "items_count": 2,
      "created_at": "2025-12-01T08:00:00Z"
    },
    {
      "id": "ORD-002",
      "customer_id": "CUST-001",
      "customer": {
        "name": "Alice Johnson",
        "email": "alice@example.com"
      },
      "date": "2025-12-05",
      "amount": 299.99,
      "currency": "USD",
      "status": "pending",
      "items_count": 3,
      "created_at": "2025-12-05T10:30:00Z"
    },
    {
      "id": "ORD-003",
      "customer_id": "CUST-002",
      "customer": {
        "name": "Bob Smith",
        "email": "bob@example.com"
      },
      "date": "2025-12-08",
      "amount": 75.50,
      "currency": "USD",
      "status": "completed",
      "items_count": 1,
      "created_at": "2025-12-08T14:15:00Z"
    },
    {
      "id": "ORD-004",
      "customer_id": "CUST-003",
      "customer": {
        "name": "Charlie Brown",
        "email": "charlie@example.com"
      },
      "date": "2025-12-10",
      "amount": 425.00,
      "currency": "USD",
      "status": "shipped",
      "items_count": 5,
      "created_at": "2025-12-10T11:45:00Z"
    },
    {
      "id": "ORD-005",
      "customer_id": "CUST-002",
      "customer": {
        "name": "Bob Smith",
        "email": "bob@example.com"
      },
      "date": "2025-12-11",
      "amount": 189.99,
      "currency": "USD",
      "status": "completed",
      "items_count": 2,
      "created_at": "2025-12-11T09:20:00Z"
    },
    {
      "id": "ORD-006",
      "customer_id": "CUST-004",
      "customer": {
        "name": "Diana Prince",
        "email": "diana@example.com"
      },
      "date": "2025-12-15",
      "amount": 550.00,
      "currency": "USD",
      "status": "completed",
      "items_count": 4,
      "created_at": "2025-12-15T13:00:00Z"
    },
    {
      "id": "ORD-007",
      "customer_id": "CUST-001",
      "customer": {
        "name": "Alice Johnson",
        "email": "alice@example.com"
      },
      "date": "2025-12-18",
      "amount": 210.50,
      "currency": "USD",
      "status": "completed",
      "items_count": 2,
      "created_at": "2025-12-18T10:10:00Z"
    },
    {
      "id": "ORD-008",
      "customer_id": "CUST-005",
      "customer": {
        "name": "Eve Wilson",
        "email": "eve@example.com"
      },
      "date": "2025-12-20",
      "amount": 899.99,
      "currency": "USD",
      "status": "pending",
      "items_count": 6,
      "created_at": "2025-12-20T15:30:00Z"
    },
    {
      "id": "ORD-009",
      "customer_id": "CUST-003",
      "customer": {
        "name": "Charlie Brown",
        "email": "charlie@example.com"
      },
      "date": "2025-12-22",
      "amount": 340.00,
      "currency": "USD",
      "status": "shipped",
      "items_count": 3,
      "created_at": "2025-12-22T12:00:00Z"
    },
    {
      "id": "ORD-010",
      "customer_id": "CUST-002",
      "customer": {
        "name": "Bob Smith",
        "email": "bob@example.com"
      },
      "date": "2025-12-25",
      "amount": 500.00,
      "currency": "USD",
      "status": "completed",
      "items_count": 4,
      "created_at": "2025-12-25T09:00:00Z"
    }
  ]
}
```

---

## 3. Individual Test Cases (Detailed)

### T-001: Safari Date Picker Functionality (E2E)

**Category:** Functionality / Browser Compatibility  
**Objective:** Verify Safari native date picker opens and works correctly  

**Preconditions:**
- v2 application deployed on staging
- Safari browser available (macOS 12+)
- Test data loaded (ORD-001 through ORD-010)

**Steps:**
1. Open http://staging.example.com/orders in Safari
2. Inspect `.date-picker` element in DevTools
   - ✅ Should NOT have `position: absolute`
   - ✅ Should NOT have `display: none` in Safari-specific rule
3. Click `.date-picker[id="start-date"]` input element
4. Verify calendar picker popup appears (native iOS/macOS style)
5. Select date 2025-12-01
6. Verify input value updated to "2025-12-01"
7. Click "Apply Filter"
8. Verify 10 orders displayed (no filtering errors)

**Expected Outcome:**
- Calendar picker opens without layout issues
- Selected date populates input field
- Filter executes successfully
- No console errors in Safari DevTools

**Observability Assertions:**
- Log level: INFO, no errors
- Request ID in response header
- p50 latency < 500ms

**Pass Criteria:**
- ✅ Calendar picker visible and clickable
- ✅ Date selection works
- ✅ Filter request succeeds with 200 OK

---

### T-002: Request ID Correlation

**Category:** Reliability / Observability  
**Objective:** Validate request traceability across layers

**Preconditions:**
- v2 API running
- Structured logging enabled
- Database accessible

**Steps:**
1. Generate UUID for test: `req_id = "550e8400-e29b-41d4-a716-446655440000"`
2. Send GET request:
   ```bash
   curl -H "X-Request-ID: 550e8400-e29b-41d4-a716-446655440000" \
     "http://localhost:8000/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31"
   ```
3. Verify response header contains same request ID
   ```
   X-Request-ID: 550e8400-e29b-41d4-a716-446655440000
   ```
4. Check application logs for request ID
   ```bash
   grep "550e8400-e29b-41d4-a716-446655440000" logs/app.log
   ```
5. Verify log line contains: `"request_id": "550e8400-e29b-41d4-a716-446655440000"`

**Expected Outcome:**
- Response header echoes request ID
- All log entries include request ID
- Can trace entire request lifecycle end-to-end

**Observability Assertions:**
- ✅ Request ID in response header
- ✅ Request ID in all log entries
- ✅ No PII leakage (emails masked as `alice@***.com`)

**Pass Criteria:**
- ✅ Request ID persisted through entire call stack
- ✅ Traceable in logs and response headers

---

### T-003: Idempotent Filtering

**Category:** Reliability / Idempotency  
**Objective:** Verify identical requests return cached response

**Preconditions:**
- Redis cache available
- v2 API running
- Cache TTL set to 24 hours

**Steps:**
1. Request A: GET `/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=1&limit=20`
   - Record: response time (T1), ETag header, order count
2. Immediately send Request B (identical to A)
   - Record: response time (T2), ETag header, order count
3. Verify Response A ETag == Response B ETag
4. Verify Response A orders == Response B orders
5. Measure: T2 should be << T1 (cached response, no DB query)
6. Check Redis for cache entry:
   ```bash
   redis-cli GET "idempotency:sha256(request_params)"
   ```

**Expected Outcome:**
- Both requests return same data
- Second request faster (cache hit)
- Cache entry stored in Redis

**Observability Assertions:**
- Log: `"cache_hit": true` for second request
- Log: `"db_query_ms": 0` for second request
- ETag unchanged

**Pass Criteria:**
- ✅ Identical requests return identical responses
- ✅ Second request uses cache (latency reduction > 50%)
- ✅ Cache entry retrievable from Redis

---

### T-004: Timeout & Retry Handling

**Category:** Reliability / Resilience  
**Objective:** Validate client-side retry with exponential backoff

**Preconditions:**
- v2 API running
- Network simulation tool available (tc/netem on Linux, clumsy on Windows)
- Test client (curl with custom retry logic)

**Setup:**
```bash
# Simulate 100% packet loss for first 3 seconds
tc qdisc add dev lo root netem loss 100%
sleep 3
tc qdisc del dev lo root
```

**Steps:**
1. Start request during network failure window
2. Client timeout triggers at 1s → retry
3. Network recovers at 3.5s → retry succeeds on attempt 2
4. Verify response received with 200 OK
5. Check logs for retry counts and backoff times

**Expected Outcome:**
- First attempt fails with timeout
- Automatic retry after exponential backoff (100ms)
- Second attempt succeeds
- Total time: ~3.5s (network recovery) + processing

**Observability Assertions:**
- Log: `"retry_count": 1`
- Log: `"backoff_ms": 100`
- No permanent error to user

**Pass Criteria:**
- ✅ Request succeeds after 1 retry
- ✅ Exponential backoff applied (100ms)
- ✅ User receives successful response despite network glitch

---

### T-005: Cascading Timeout Propagation

**Category:** Performance / Timeout Handling  
**Objective:** Verify timeout cascades correctly through layers

**Preconditions:**
- v2 API with configured timeouts (client: 5s, API: 4s, DB: 3s)
- Database available
- Monitoring enabled

**Setup:**
```sql
-- Create slow query to trigger timeout
SELECT * FROM orders WHERE date BETWEEN '2025-12-01' AND '2025-12-31'
  AND SLEEP(5);  -- Intentionally slow
```

**Steps:**
1. Send request that triggers slow query
2. Monitor timeout cascade:
   - t=0s: Client sends request
   - t=3.1s: DB times out (3s limit exceeded)
   - t=4.1s: API handler times out (4s limit exceeded, cleans up DB connection)
   - t=5.0s: Client timeout triggers; no hanging connections
3. Verify response is 504 Gateway Timeout (not hung)
4. Verify DB connection properly closed (no zombie connections)

**Expected Outcome:**
- DB query aborts at 3s
- API handler aborts at 4s
- Client receives 504 response by 5s
- No orphaned DB connections

**Observability Assertions:**
- Log level: WARN (timeout expected)
- Log: `"error_type": "QueryTimeout"`
- No log entries after timeout (handler properly cleaned up)

**Pass Criteria:**
- ✅ 504 response received within 5s
- ✅ DB connection closed (not left hanging)
- ✅ Clear error in logs with timing

---

### T-006: Circuit Breaker Activation & Recovery

**Category:** Resilience / Graceful Degradation  
**Objective:** Verify circuit breaker protects system from cascading failures

**Preconditions:**
- v2 API running
- Database accessible but will be stopped
- Circuit breaker configured: threshold=5 failures, timeout=30s

**Steps:**
1. Verify circuit breaker state: CLOSED (normal)
   - Send successful request → 200 OK
2. Stop database (simulate outage)
   - Send requests 1-5 (all fail)
3. Observe circuit breaker state change: CLOSED → OPEN
   - Request 6: Should return 503 (Circuit breaker OPEN) WITHOUT attempting DB
   - Verify: Response time < 100ms (no DB wait)
4. Restart database (recovery)
5. Circuit breaker: OPEN → HALF_OPEN (after 30s)
   - Allow 1 test request
   - Request succeeds → CLOSED (normal operation resumed)

**Expected Outcome:**
- Failures 1-5: 500 errors from DB
- Request 6-10: 503 (circuit breaker) → fail fast (no DB query)
- After 30s: HALF_OPEN → test request succeeds → CLOSED
- System recovers gracefully without thundering herd

**Observability Assertions:**
- Log: `"circuit_breaker_state": "OPEN"`
- Log: `"circuit_breaker_trip_count": 1`
- Response: `"Retry-After": "30"` header
- Latency for circuit breaker 503 < 100ms

**Pass Criteria:**
- ✅ Circuit breaker trips after 5 failures
- ✅ Subsequent requests fail fast (503)
- ✅ Circuit breaker recovers after 30s
- ✅ System returns to normal operation

---

### T-007: Refund Saga Compensation

**Category:** Reliability / Saga Pattern  
**Objective:** Validate order refund saga with compensation logic

**Preconditions:**
- Order ORD-004 exists in SHIPPED status
- Payment processor mock available
- Shipping provider mock available
- Saga state table populated

**Steps:**
1. Initiate refund:
   ```json
   POST /api/v2/orders/ORD-004/refund
   {
     "reason": "Customer requested refund",
     "request_id": "550e8400-e29b-41d4-a716-446655440000"
   }
   ```
2. Verify response: 202 Accepted (async operation)
   - Response includes: `"saga_id": "SAGA-550e8400-e29b-41d4-a716-446655440000"`
3. Check saga state in DB: status = "IN_PROGRESS"
4. Wait for step 1 completion: reverse_shipment()
   - Check saga step status: "COMPLETED"
5. Simulate step 2 failure: refund_payment() fails (mock returns error)
   - Check saga step status: "FAILED"
   - Check step: retry_count = 1
   - Verify: next_retry_at set to current_time + 60s
6. Manually trigger retry (or wait 60s)
   - Retry succeeds
   - Check saga step status: "COMPLETED"
7. Check order status: REFUNDED
8. Check audit log: entries for each state change

**Expected Outcome:**
- Saga state persisted across failures
- Failed step retried automatically
- Compensation completed successfully
- Audit trail records entire saga lifecycle

**Observability Assertions:**
- Log: `"saga_id": "SAGA-550e8400-e29b-41d4-a716-446655440000"` (all entries)
- Saga state table: REFUND_INIT → refund_payment (FAILED) → refund_payment (RETRY) → REFUNDED
- Audit log: 4+ entries (saga_start, step_complete, step_fail, step_retry, saga_complete)

**Pass Criteria:**
- ✅ Saga state persisted in DB
- ✅ Failed step retried and succeeds
- ✅ Order status transitioned to REFUNDED
- ✅ Audit trail complete and traceable

---

### T-008: Date Range Filtering Logic

**Category:** Functionality / API Contract  
**Objective:** Verify filter semantics (inclusive range [start, end])

**Preconditions:**
- Test data loaded (ORD-001 through ORD-010)
- API running

**Test Cases:**

| Test Case | Input | Expected Output | Reason |
|-----------|-------|----------|--------|
| T-008-A | start=2025-12-05, end=2025-12-10 | ORD-002, ORD-003, ORD-004, ORD-005 | Inclusive range [5, 10] |
| T-008-B | start=2025-12-01, end=2025-12-01 | ORD-001 | Single date (inclusive) |
| T-008-C | start=2025-12-25, end=2025-12-25 | ORD-010 | Single date (inclusive) |
| T-008-D | start=2025-12-26, end=2025-12-31 | (empty) | No orders in range |
| T-008-E | start=2025-01-01, end=2025-01-01 | (empty) | No orders before test data |
| T-008-F | start=2025-12-01, end=null | ORD-001...ORD-010 | Only start date specified |
| T-008-G | start=null, end=2025-12-15 | ORD-001...ORD-006 | Only end date specified |
| T-008-H | start=null, end=null | ORD-001...ORD-010 | No filters (all orders) |

**Steps for T-008-A:**
1. Send request: `GET /api/v2/orders?start_date=2025-12-05&end_date=2025-12-10`
2. Verify response: 200 OK
3. Verify order count: 4
4. Verify order IDs: [ORD-002, ORD-003, ORD-004, ORD-005]
5. Verify all dates: >= 2025-12-05 AND <= 2025-12-10

**Expected Outcome:**
- Filter returns correct order subset
- Boundary dates included (inclusive range)
- No missing or extra orders

**Pass Criteria:**
- ✅ All orders returned fall within [start_date, end_date]
- ✅ Boundary dates included
- ✅ No false positives or negatives

---

### T-009: Pagination

**Category:** Functionality / API Contract  
**Objective:** Verify pagination calculates offsets correctly

**Preconditions:**
- 10 test orders loaded
- API running
- Page size: 3 orders/page

**Steps:**
1. Request: `GET /api/v2/orders?page=1&limit=3`
   - Verify: orders returned [ORD-001, ORD-002, ORD-003]
   - Verify: meta.total_pages = 4 (ceil(10/3))
   - Verify: meta.has_next = true
   - Verify: meta.has_prev = false

2. Request: `GET /api/v2/orders?page=2&limit=3`
   - Verify: orders returned [ORD-004, ORD-005, ORD-006]
   - Verify: meta.has_next = true
   - Verify: meta.has_prev = true

3. Request: `GET /api/v2/orders?page=4&limit=3`
   - Verify: orders returned [ORD-010]
   - Verify: meta.total_pages = 4
   - Verify: meta.has_next = false
   - Verify: meta.has_prev = true

4. Request: `GET /api/v2/orders?page=5&limit=3`
   - Verify: orders returned [] (empty)
   - Verify: error = "Invalid page number"

**Expected Outcome:**
- Pagination offset calculated correctly
- Metadata reflects pagination state
- No overlaps between pages
- No missing orders

**Pass Criteria:**
- ✅ Page offsets correct: (page-1) * limit
- ✅ Metadata accurate (total_pages, has_next, has_prev)
- ✅ Out-of-range pages handled gracefully

---

### T-010: Data Privacy (Masked Logs)

**Category:** Security / Compliance  
**Objective:** Verify PII masked in logs and not leaked in API responses

**Preconditions:**
- Logging configuration with masking rules
- API running
- Logs written to file

**Steps:**
1. Send request with potentially sensitive data:
   ```
   GET /api/v2/orders
   ```
2. Check response: customer email visible (intentional)
   - Response contains: `"email": "alice@example.com"`
3. Check logs: email MASKED
   ```bash
   grep "550e8400-e29b-41d4-a716-446655440000" logs/app.log | head -1
   ```
   - Should contain: `"email": "alice@***.com"` (masked)
   - Should NOT contain: `"email": "alice@example.com"` (unmasked)
4. Verify: Customer ID, name, amount visible (not sensitive)
5. Verify: Password, SSN, credit card fields masked (if they exist)

**Expected Outcome:**
- API responses contain full customer data (needed for business logic)
- Logs mask email, SSN, credit card numbers
- No PII leakage to log aggregation system

**Observability Assertions:**
- Log entry: `"email": "alice@***.com"`
- No plaintext credit card numbers in logs
- No plaintext SSN in logs

**Pass Criteria:**
- ✅ Sensitive fields masked in logs
- ✅ Non-sensitive data visible for debugging
- ✅ No PII leakage to external systems

---

## 4. Automated Test Execution Plan

### 4.1 Test Execution Script

**File:** `run_tests.sh`

```bash
#!/bin/bash
set -e

echo "🔬 Running Integration Tests for Order Filtering v2"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Check preconditions
echo "✅ Checking preconditions..."
[ -z "$DATABASE_URL" ] && echo "❌ DATABASE_URL not set" && exit 1
[ -z "$REDIS_URL" ] && echo "❌ REDIS_URL not set" && exit 1

# Load test data
echo "📊 Loading test data..."
python scripts/load_test_data.py data/test_data.json

# Run pytest with markers
echo "🧪 Running unit tests..."
pytest tests/test_unit.py -v --tb=short

echo "🔗 Running integration tests..."
pytest tests/test_integration.py -v --tb=short -m "integration"

echo "🌐 Running E2E tests (Safari)..."
pytest tests/test_e2e.py -v --tb=short -m "safari" \
  --browser=safari \
  --headless=false

echo "⏱️  Running load tests..."
pytest tests/test_load.py -v --tb=short -m "load" \
  --num-threads=10 \
  --duration=60

# Collect results
echo "📈 Collecting results..."
python scripts/aggregate_results.py tests/results/ results/aggregated_metrics.json

# Generate report
echo "📋 Generating comparison report..."
python scripts/compare_pre_post.py \
  --pre-results=results/results_pre.json \
  --post-results=results/results_post.json \
  --output=results/compare_report.md

echo "✅ All tests completed!"
echo "📂 Results: results/"
```

### 4.2 Test Fixture Loader

**File:** `scripts/load_test_data.py`

```python
#!/usr/bin/env python3
"""Load test data into v2 database for integration tests."""

import json
import asyncio
import sys
from pathlib import Path

async def load_orders(db_pool, orders):
    """Load test orders into database."""
    async with db_pool.acquire() as conn:
        for order in orders:
            await conn.execute(
                """
                INSERT INTO orders (
                    id, customer_id, date, amount, currency, status, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                order['id'],
                order['customer_id'],
                order['date'],
                order['amount'],
                order['currency'],
                order['status'],
                order['created_at']
            )

async def main():
    test_data_file = sys.argv[1] if len(sys.argv) > 1 else "data/test_data.json"
    
    # Load test data
    with open(test_data_file) as f:
        data = json.load(f)
    
    # Connect to database
    import asyncpg
    pool = await asyncpg.create_pool(
        dsn=os.environ['DATABASE_URL'],
        min_size=1,
        max_size=1
    )
    
    # Clear existing data
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE TABLE orders CASCADE")
    
    # Load new data
    await load_orders(pool, data['test_orders'])
    
    await pool.close()
    print(f"✅ Loaded {len(data['test_orders'])} test orders")

if __name__ == '__main__':
    asyncio.run(main())
```

---

## 5. Test Execution Acceptance Criteria

### 5.1 Passing Criteria

| Metric | Threshold | Status |
|--------|-----------|--------|
| All unit tests pass | 100% | 🔄 Target |
| All integration tests pass | 100% | 🔄 Target |
| E2E Safari browser test passes | Yes | 🔄 Target |
| Code coverage | ≥ 80% | 🔄 Target |
| No memory leaks detected | 0 | 🔄 Target |

### 5.2 Performance Acceptance Criteria

| Metric | p50 | p95 | p99 | Status |
|--------|-----|-----|-----|--------|
| Filter API response time | < 100ms | < 500ms | < 2s | 🔄 Target |
| Cache hit latency | < 10ms | < 50ms | < 100ms | 🔄 Target |
| DB query time (10k orders) | < 50ms | < 200ms | < 1s | 🔄 Target |

### 5.3 Reliability Acceptance Criteria

| Criterion | Requirement | Status |
|-----------|-------------|--------|
| Request traceability | All requests have ID | 🔄 Target |
| Retry success rate | ≥ 99% | 🔄 Target |
| Circuit breaker activation | < 1 trip/week | 🔄 Target |
| Saga completion rate | 100% (eventually) | 🔄 Target |

---

## 6. Pre-Deployment Checklist

- [ ] All unit tests passing (100%)
- [ ] All integration tests passing (100%)
- [ ] E2E tests passing on Safari, Chrome, Firefox
- [ ] Load test p95 latency < 500ms
- [ ] Memory leak test passing
- [ ] Code coverage ≥ 80%
- [ ] Security scanning passed (no vulns)
- [ ] Database migration tested (v1 → v2 data)
- [ ] Rollback plan documented and tested
- [ ] Monitoring dashboards created
- [ ] Alerting thresholds configured
- [ ] Runbook for on-call prepared

---

**Next Step:** Review [results/compare_report.md](../results/compare_report.md) after test execution.
