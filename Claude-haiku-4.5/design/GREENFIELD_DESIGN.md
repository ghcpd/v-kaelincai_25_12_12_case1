# Greenfield System Design: Order Filtering v2
## Order Management Platform - Production-Ready Architecture

**Design Date:** December 12, 2025  
**Target Audience:** Engineering team, architects, QA  
**Deployment Model:** Cloud-native, serverless-ready  

---

## 1. Target State & System Boundaries

### 1.1 Capability Boundaries (v2)

**In Scope:**
- ✅ Date-range order filtering (core feature)
- ✅ Cross-browser compatibility (Safari, Chrome, Firefox, Edge)
- ✅ Request traceability (correlation IDs)
- ✅ Idempotent filtering operations
- ✅ Retry + exponential backoff logic
- ✅ Structured logging (JSON with context)
- ✅ Circuit breaker for downstream services
- ✅ Performance at 10k+ orders (indexed lookups)
- ✅ Order state machine (draft → confirmed → shipped → completed)
- ✅ Audit trail (all state changes logged)
- ✅ Compensation logic (failed order refunds via Saga pattern)

**Out of Scope (v2.1):**
- ❌ Payment processing (handled by external service)
- ❌ Real-time inventory sync
- ❌ User authentication/RBAC (handled by API Gateway)
- ❌ Mobile native apps (web-only, responsive design)

### 1.2 System Architecture (High-Level)

```
┌────────────────────────────────────────────────────────────────┐
│                        Client Layer                             │
│  ┌──────────────────┐      ┌──────────────────┐               │
│  │  Chrome/Firefox  │      │  Safari (Fixed)  │               │
│  │  (HTML5/ES6)     │      │  (Native picker) │               │
│  └────────┬─────────┘      └────────┬─────────┘               │
│           │                         │                          │
│           └─────────────┬───────────┘                          │
│                         │ HTTPS                                 │
├─────────────────────────┼────────────────────────────────────┤
│                         ▼                                       │
│              API Gateway / Load Balancer                       │
│              (rate-limit, auth, routing)                       │
│                                                                │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │  Order Filtering Service (v2)                            │ │
│  ├──────────────────────────────────────────────────────────┤ │
│  │  • REST API: GET /api/v2/orders (idempotent)            │ │
│  │  • Request ID: Generate X-Request-ID                    │ │
│  │  • Retry Handler: 3x backoff (100ms, 200ms, 400ms)     │ │
│  │  • Circuit Breaker: trip on 5 consecutive failures      │ │
│  │  • Correlation Logger: structured JSON logs             │ │
│  │                                                           │ │
│  │  ┌────────────────────────────────────────────────────┐ │ │
│  │  │ Business Logic Layer                               │ │ │
│  │  │ • OrderFilter (query builder)                      │ │ │
│  │  │ • OrderStateManager (state machine)                │ │ │
│  │  │ • CompensationHandler (Saga pattern)               │ │ │
│  │  └──────────────┬─────────────────────────────────────┘ │ │
│  │                 │                                         │ │
│  │  ┌──────────────▼─────────────────────────────────────┐ │ │
│  │  │ Persistence Layer                                  │ │ │
│  │  │ • PostgreSQL (orders, audit log, saga state)       │ │ │
│  │  │ • Redis (request dedup, circuit breaker state)     │ │ │
│  │  │ • S3 (audit archive)                               │ │ │
│  │  └─────────────────────────────────────────────────────┘ │ │
│  └──────────────────────────────────────────────────────────┘ │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

---

## 2. Service Decomposition & API Contract

### 2.1 Microservice Boundary (v2)

**Service Name:** `order-filter-api`  
**Technology:** Python 3.11 + FastAPI (async)  
**Deployment:** Docker container + Kubernetes  
**Timeout:** 5s per request (includes DB + retries)  

### 2.2 API Specification

#### Endpoint: GET /api/v2/orders

**Request:**
```json
GET /api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=1&limit=50
Headers:
  X-Request-ID: 550e8400-e29b-41d4-a716-446655440000  [client-provided; optional]
  User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)
```

**Query Parameters:**

| Parameter | Type | Constraint | Example | Default |
|-----------|------|-----------|---------|---------|
| `start_date` | string (ISO 8601) | Optional, `YYYY-MM-DD` format | `2025-12-01` | `null` |
| `end_date` | string (ISO 8601) | Optional, `YYYY-MM-DD` format | `2025-12-31` | `null` |
| `page` | integer | Optional, ≥ 1 | `1` | `1` |
| `limit` | integer | Optional, 1-100 | `50` | `20` |
| `status` | string | Optional, enum: `draft\|confirmed\|shipped\|completed` | `completed` | `null` |

**Validation Rules:**
- If `start_date` and `end_date` both present: `start_date <= end_date` (reject if violated)
- `limit` must be between 1 and 100 (default 20)
- Date format strictly `YYYY-MM-DD`; reject invalid formats with 400 Bad Request

**Response (200 OK):**
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": "2025-12-12T14:30:00Z",
  "meta": {
    "page": 1,
    "limit": 20,
    "total_count": 47,
    "total_pages": 3,
    "has_next": true,
    "has_prev": false
  },
  "orders": [
    {
      "id": "ORD-001",
      "customer_id": "CUST-42",
      "customer": {
        "name": "John Doe",
        "email": "john@example.com"
      },
      "date": "2025-12-01",
      "amount": 150.00,
      "currency": "USD",
      "status": "completed",
      "status_updated_at": "2025-12-02T10:00:00Z",
      "items_count": 3,
      "idempotency_key": "filter:2025-12-01:2025-12-31:1:20"
    }
  ],
  "_links": {
    "self": "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=1&limit=20",
    "next": "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=2&limit=20",
    "prev": null
  }
}
```

**Error Response (400 Bad Request):**
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "error": {
    "code": "INVALID_DATE_RANGE",
    "message": "start_date must be <= end_date",
    "details": {
      "start_date": "2025-12-31",
      "end_date": "2025-12-01"
    },
    "timestamp": "2025-12-12T14:30:00Z"
  }
}
```

**Error Response (503 Service Unavailable - Circuit Breaker Tripped):**
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "error": {
    "code": "SERVICE_DEGRADED",
    "message": "Order service temporarily unavailable; retrying in 30s",
    "retry_after_seconds": 30,
    "timestamp": "2025-12-12T14:30:00Z"
  }
}
```

**Response Headers:**
```
X-Request-ID: 550e8400-e29b-41d4-a716-446655440000
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 999
X-RateLimit-Reset: 1702402200
Content-Type: application/json; charset=utf-8
Cache-Control: max-age=60, public
ETag: "W/\"5fa-3e3073913b7c9\""
```

---

## 3. Unified State Machine (Order Lifecycle)

```
┌─────────┐
│  DRAFT  │  Order created, awaiting customer confirmation
└────┬────┘
     │ confirm()
     ▼
┌─────────────┐
│ CONFIRMED   │  Payment captured, awaiting fulfillment
└────┬────────┘
     │ ship()
     ├──────────────────────┐
     ▼                      ▼ [REFUND PATH]
┌──────────┐          ┌─────────────┐
│ SHIPPED  │          │ REFUND_INIT │  Refund initiated (Saga)
└────┬─────┘          └──────┬──────┘
     │ deliver()             │ refund_complete()
     ▼                       ▼
┌───────────┐           ┌──────────────┐
│ COMPLETED │           │ REFUNDED     │  Money returned to customer
└───────────┘           └──────────────┘

[FAILURE PATHS]
DRAFT ──(reject)──> CANCELLED
ANY_STATE ──(timeout)──> STALLED (waiting for compensation)
```

**State Transition Rules:**

| From | To | Trigger | Idempotency | Saga Compensation |
|------|----|---------|-----------|----|
| DRAFT | CONFIRMED | `confirm()` | If already CONFIRMED, return 200 (ignore) | None |
| CONFIRMED | SHIPPED | `ship()` | If already SHIPPED, return 200 (ignore) | Reverse shipment |
| SHIPPED | COMPLETED | `deliver()` | If already COMPLETED, return 200 (ignore) | Raise chargeback |
| ANY | REFUND_INIT | `initiate_refund()` | Store saga state in DB; on retry, resume from checkpoint | Queue payment reversal |
| REFUND_INIT | REFUNDED | `complete_refund()` | Saga completion; audit trail records refund receipt | None |

**Audit Log Entry (Example):**
```json
{
  "order_id": "ORD-001",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": "2025-12-12T14:30:00Z",
  "event_type": "ORDER_STATE_CHANGED",
  "old_state": "DRAFT",
  "new_state": "CONFIRMED",
  "actor": "CUST-42",
  "reason": "User clicked confirm",
  "compensation_saga_id": null,
  "version": 1
}
```

---

## 4. Idempotency, Retry & Timeout Strategies

### 4.1 Idempotent Request Design

**Problem:** User clicks "Apply Filter" twice rapidly → API processes twice

**Solution:** Idempotency Key stored in Redis (TTL: 24h)

**Implementation:**

```python
# Pseudocode
async def get_orders_v2(request: GetOrdersRequest) -> GetOrdersResponse:
    request_id = generate_uuid()  # or use client-provided X-Request-ID
    
    # Compute idempotency key from request parameters
    idempotency_key = hashlib.sha256(
        f"{request.start_date}:{request.end_date}:{request.page}:{request.limit}"
    ).hexdigest()
    
    # Check Redis: have we already processed this exact request?
    cached_response = await redis.get(f"idempotency:{idempotency_key}")
    if cached_response:
        return cached_response  # Replay cached result
    
    # Process request
    filtered_orders = await db.query_orders(
        start_date=request.start_date,
        end_date=request.end_date,
        limit=request.limit,
        offset=(request.page - 1) * request.limit
    )
    
    response = GetOrdersResponse(
        request_id=request_id,
        orders=filtered_orders,
        ...
    )
    
    # Cache response in Redis (TTL: 24 hours)
    await redis.setex(
        f"idempotency:{idempotency_key}",
        86400,
        response.json()
    )
    
    return response
```

### 4.2 Retry with Exponential Backoff (Client-Side)

**Problem:** Network glitch on 1st attempt → user sees "Failed to load orders"

**Solution:** 3 retries with exponential backoff

**Frontend Implementation (TypeScript):**

```typescript
async function fetchOrdersWithRetry(
    startDate: string | null,
    endDate: string | null,
    maxRetries: number = 3
): Promise<GetOrdersResponse> {
    const requestId = crypto.randomUUID();
    
    for (let attempt = 0; attempt < maxRetries; attempt++) {
        try {
            const response = await fetch('/api/v2/orders', {
                method: 'GET',
                headers: {
                    'X-Request-ID': requestId,
                    'Content-Type': 'application/json',
                },
                signal: AbortSignal.timeout(5000),  // 5s timeout
            });
            
            if (!response.ok) {
                if (response.status === 503) {
                    // Circuit breaker tripped; back off longer
                    const retryAfter = parseInt(response.headers.get('Retry-After') ?? '30');
                    showStatus(`Service recovering. Retry in ${retryAfter}s...`, 'info');
                    await sleep(retryAfter * 1000);
                    continue;
                } else if (response.status >= 500) {
                    // Server error; retry
                    const backoff = Math.pow(2, attempt) * 100;  // 100ms, 200ms, 400ms
                    console.warn(`Attempt ${attempt + 1} failed with ${response.status}; retrying in ${backoff}ms`);
                    await sleep(backoff);
                    continue;
                } else {
                    // Client error (400, 404); don't retry
                    const data = await response.json();
                    throw new ApiError(data.error.code, data.error.message);
                }
            }
            
            return await response.json();
        } catch (error) {
            if (error instanceof TypeError && error.message.includes('timeout')) {
                // Network timeout; retry
                const backoff = Math.pow(2, attempt) * 100;
                console.warn(`Timeout on attempt ${attempt + 1}; retrying in ${backoff}ms`);
                await sleep(backoff);
            } else if (attempt === maxRetries - 1) {
                // Last attempt failed
                throw error;
            }
        }
    }
    
    throw new Error('Max retries exceeded');
}

function sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms));
}
```

### 4.3 Timeout Propagation

**Problem:** Client sends request → API calls DB → DB hangs → no response for 30s

**Solution:** Cascading timeouts

```
Client Timeout: 5s
  └─> API Handler Timeout: 4s (5s - overhead)
       └─> DB Query Timeout: 3s (4s - overhead)
            └─> Connection Pool Timeout: 1s (fail fast)
```

**Server Implementation (FastAPI):**

```python
from fastapi import FastAPI, Request
import asyncio

app = FastAPI()

@app.get("/api/v2/orders", response_model=GetOrdersResponse)
async def get_orders_v2(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    page: int = 1,
    limit: int = 20,
    request: Request = None
) -> GetOrdersResponse:
    request_id = request.headers.get('X-Request-ID', str(uuid.uuid4()))
    
    try:
        # 4-second timeout (client timeout is 5s)
        result = await asyncio.wait_for(
            query_orders_db(start_date, end_date, page, limit),
            timeout=4.0
        )
        return result
    except asyncio.TimeoutError:
        logger.error(
            "Order query timeout",
            extra={
                "request_id": request_id,
                "start_date": start_date,
                "end_date": end_date,
            }
        )
        raise HTTPException(
            status_code=504,
            detail="Query timeout; please retry"
        )
```

### 4.4 Circuit Breaker Pattern

**Problem:** DB is down → API keeps sending requests → thundering herd

**Solution:** Circuit breaker (Open → Half-Open → Closed)

```python
from circuitbreaker import circuit

class CircuitBreakerError(Exception):
    pass

@circuit(
    failure_threshold=5,      # Trip after 5 consecutive failures
    recovery_timeout=30       # Attempt recovery after 30s
)
async def query_orders_db(start_date, end_date, page, limit):
    """Query orders from DB; wrapped in circuit breaker."""
    async with db_pool.acquire() as conn:
        return await conn.fetch(
            """
            SELECT * FROM orders
            WHERE date BETWEEN $1 AND $2
            ORDER BY date DESC
            LIMIT $3 OFFSET $4
            """,
            start_date,
            end_date,
            limit,
            (page - 1) * limit
        )

# Usage:
try:
    result = await query_orders_db(...)
except CircuitBreakerError:
    return JSONResponse(
        status_code=503,
        content={
            "error": {
                "code": "SERVICE_DEGRADED",
                "message": "Service temporarily unavailable",
                "retry_after_seconds": 30
            }
        },
        headers={"Retry-After": "30"}
    )
```

---

## 5. Saga Pattern for Order Compensation

### 5.1 Refund Saga (Example)

**Scenario:** Order was shipped but customer requests refund

```
Step 1: REFUND_INIT
  └─> Write saga state to DB
  └─> Queue compensation action: "reverse_shipment"
  
  ┌─── [FAILURE HERE] ───────────────────┐
  │ → Saga stored; retry can resume     │
  │ → Email sent: "Refund in progress"  │
  └─────────────────────────────────────┘
  
Step 2: reverse_shipment()
  └─> Call shipping provider API
  └─> Wait for acknowledgment
  
  ┌─── [FAILURE HERE] ───────────────────┐
  │ → Retry up to 3x with backoff      │
  │ → If all fail: manual intervention │
  └─────────────────────────────────────┘
  
Step 3: refund_payment()
  └─> Call payment processor API
  └─> Request refund to card
  
Step 4: REFUND_COMPLETE
  └─> Update order status
  └─> Audit log: "Refund completed"
  └─> Email sent: "Refund processed to your account"
```

**Compensating Transactions (Undo Operations):**

| Forward Action | Compensating Action | Timeout |
|---|---|---|
| reverse_shipment() | reship_order() | 24h |
| refund_payment() | charge_card() (manual review) | 48h |

**Saga State Storage (DB):**

```json
{
  "saga_id": "SAGA-550e8400-e29b-41d4-a716-446655440000",
  "order_id": "ORD-001",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "saga_type": "REFUND_SAGA",
  "status": "IN_PROGRESS",
  "steps": [
    {
      "step_id": 1,
      "action": "reverse_shipment",
      "status": "COMPLETED",
      "started_at": "2025-12-12T14:30:00Z",
      "completed_at": "2025-12-12T14:31:00Z",
      "result": {
        "shipment_reversed_id": "REV-123",
        "carrier_confirmation": "ack-456"
      }
    },
    {
      "step_id": 2,
      "action": "refund_payment",
      "status": "PENDING",
      "started_at": "2025-12-12T14:31:05Z",
      "completed_at": null,
      "retries": 1,
      "next_retry_at": "2025-12-12T14:32:05Z"
    }
  ],
  "created_at": "2025-12-12T14:30:00Z",
  "updated_at": "2025-12-12T14:31:05Z"
}
```

---

## 6. Data Flow Diagrams

### 6.1 Happy Path: Filter Orders

```
┌─────────────────┐
│  Browser (v2)   │
│  (Fixed CSS)    │
└────────┬────────┘
         │ 1. User clicks date picker (native Safari picker works!)
         │ 2. Selects: start_date=2025-12-01, end_date=2025-12-31
         │ 3. Clicks "Apply Filter"
         │
         ▼
┌────────────────────────────────────┐
│ JavaScript: fetchOrdersWithRetry() │
│ • Generate request ID              │
│ • Set timeout: 5s                  │
│ • POST /api/v2/orders?...          │
└────────┬───────────────────────────┘
         │ X-Request-ID: 550e8400...
         │ Attempt 1 (first try)
         ▼
┌────────────────────────────────────┐
│ FastAPI: GET /api/v2/orders        │
│ • Validate query params            │
│ • Check idempotency key in Redis   │
│ • Acquire DB connection (timeout 3s) │
└────────┬───────────────────────────┘
         │
         ▼
┌────────────────────────────────────┐
│ PostgreSQL Query (indexed lookup)  │
│ SELECT * FROM orders               │
│ WHERE date BETWEEN ? AND ?         │
│ ORDER BY date DESC LIMIT 20        │
│ [Uses index: orders(date)]         │
└────────┬───────────────────────────┘
         │ ✅ Returns 5 orders
         ▼
┌────────────────────────────────────┐
│ FastAPI: Cache response in Redis   │
│ Key: idempotency:sha256(...) TTL:24h
└────────┬───────────────────────────┘
         │ 200 OK + orders + metadata
         │ X-Request-ID: 550e8400...
         │ ETag: "W/..."
         ▼
┌────────────────────────────────────┐
│ Browser: displayOrders()           │
│ • Render 5 order cards             │
│ • Update order count: "5 orders"   │
│ • Show: "Found 5 orders..."        │
└────────────────────────────────────┘
```

### 6.2 Failure Path: Retry with Backoff

```
┌──────────────┐
│ Browser      │
└────┬─────────┘
     │ Attempt 1: GET /api/v2/orders
     │ ❌ ECONNREFUSED (DB connection refused)
     │
     ├─ Wait: 100ms (2^0 * 100)
     │ Attempt 2: GET /api/v2/orders
     │ ❌ ECONNREFUSED
     │
     ├─ Wait: 200ms (2^1 * 100)
     │ Attempt 3: GET /api/v2/orders
     │ ❌ ECONNREFUSED
     │
     ├─ Max retries exceeded
     │
     ▼
┌────────────────────────────────────┐
│ Show error banner:                 │
│ "Failed to load orders.            │
│  Please check your connection"     │
└────────────────────────────────────┘
```

### 6.3 Circuit Breaker: Service Degradation

```
[Success Rate Monitoring]

99% success: CLOSED (normal operation)
  ↓
5 consecutive errors: OPEN (reject new requests)
  │ └─> Return 503 immediately (fail fast)
  │
  ├─ Wait 30s
  │
  ▼
HALF_OPEN: Allow 1 test request
  │
  ├─ If succeeds: CLOSED ✅
  └─ If fails: OPEN ❌ (wait another 30s)
```

---

## 7. Safari CSS Fix (v2 Frontend)

### 7.1 Root Cause & Solution

**Problem (v1):**
```css
.date-picker::-webkit-calendar-picker-indicator {
    position: absolute;  /* ❌ Safari breaks */
    display: none;       /* ❌ Safari hides picker */
}
```

**Solution (v2):**
```css
.date-picker::-webkit-calendar-picker-indicator {
    /* REMOVED: position: absolute; */
    /* REMOVED: display: none; */
    opacity: 0.7;
    cursor: pointer;
    /* Let Safari render native picker */
}

/* Alternative: Use ::after pseudo-element for custom styling (not the picker) */
.date-picker::after {
    content: '';
    position: absolute;
    right: 10px;
    top: 50%;
    width: 24px;
    height: 24px;
    background: url(...) center/contain no-repeat;
    pointer-events: none;
}
```

### 7.2 Cross-Browser Testing Matrix

| Browser | OS | Date Picker | Calendar UI | Status |
|---------|----|----|---|---|
| Chrome | Windows 11 | ✅ Works | ✅ Native | ✅ PASS |
| Chrome | macOS | ✅ Works | ✅ Native | ✅ PASS |
| Firefox | Windows 11 | ✅ Works | ✅ Native | ✅ PASS |
| Safari | macOS | ✅ Works | ✅ Native | ✅ PASS (v2) |
| Safari | iOS 16+ | ✅ Works | ✅ Native | ✅ PASS (v2) |
| Edge | Windows 11 | ✅ Works | ✅ Native | ✅ PASS |

---

## 8. Migration Strategy

### 8.1 Parallel Run (v1 ↔ v2)

**Phase 1: Shadow Traffic (Week 1)**
- Deploy v2 alongside v1
- Route 5% of real traffic to v2 (shadow; don't return v2 response)
- Compare v2 response with v1
- Detect discrepancies in order filtering logic

**Phase 2: Canary Deployment (Week 2)**
- Route 10% of traffic to v2 (return v2 response)
- Monitor error rates, latency, user feedback
- SLO: Error rate < 0.1%, p95 latency < 500ms
- If OK → proceed; else → rollback to v1

**Phase 3: Blue-Green Switchover (Week 3)**
- Route 50% of traffic to v2
- Monitor for 24h
- Route 100% of traffic to v2
- Keep v1 running for instant rollback

**Phase 4: Deprecation (Week 4+)**
- Monitor v2 in production for 2 weeks
- Decommission v1 (keep DB backup)

### 8.2 Data Migration (In-Memory → PostgreSQL)

**Current (v1):**
```python
SAMPLE_ORDERS = [
    {"id": "ORD-001", "date": "2025-12-01", ...}
]
```

**Target (v2):**
```sql
CREATE TABLE orders (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    date DATE NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    currency TEXT DEFAULT 'USD',
    status TEXT DEFAULT 'draft',
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now(),
    CONSTRAINT status_enum CHECK (status IN ('draft','confirmed','shipped','completed','refunded','cancelled'))
);

CREATE INDEX idx_orders_date ON orders(date);
CREATE INDEX idx_orders_customer_id ON orders(customer_id);
CREATE INDEX idx_orders_status ON orders(status);
```

**Migration Script:**
```python
# migrate_v1_to_v2.py
import json
from datetime import datetime

# Read v1 in-memory data
v1_orders = [
    {"id": "ORD-001", "date": "2025-12-01", "customer": "John Doe", "amount": 150.00, "status": "completed"},
    # ... 4 more orders
]

# Transform to v2 schema
v2_orders = []
for order in v1_orders:
    v2_orders.append({
        "id": order["id"],
        "customer_id": f"CUST-{hash(order['customer']) % 1000}",  # Generate from name
        "customer": order["customer"],
        "date": order["date"],
        "amount": float(order["amount"]),
        "status": order["status"],
        "created_at": datetime.fromisoformat(order["date"] + "T00:00:00"),
    })

# Insert into PostgreSQL
async with db.pool.acquire() as conn:
    for order in v2_orders:
        await conn.execute(
            "INSERT INTO orders (id, customer_id, date, amount, status, created_at) VALUES ($1, $2, $3, $4, $5, $6)",
            order["id"], order["customer_id"], order["date"], order["amount"], order["status"], order["created_at"]
        )
```

### 8.3 Rollback Plan

**If v2 has critical bug:**
1. Flip routing back to v1 (instant)
2. Investigate v2 logs (request ID + correlation ID)
3. Deploy v2.0.1 with fix
4. Re-test in staging
5. Re-deploy v2

---

## 9. Observability & Monitoring

### 9.1 Structured Logging Schema

**Every request logs:**
```json
{
  "timestamp": "2025-12-12T14:30:00.123456Z",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "log_level": "INFO",
  "service": "order-filter-api",
  "method": "GET",
  "path": "/api/v2/orders",
  "status_code": 200,
  "duration_ms": 42,
  "query_params": {
    "start_date": "2025-12-01",
    "end_date": "2025-12-31",
    "page": 1,
    "limit": 20
  },
  "db_query_ms": 38,
  "cache_hit": false,
  "result_count": 5,
  "user_agent": "Mozilla/5.0...",
  "client_ip": "192.168.1.1",
  "errors": [],
  "retry_count": 0
}
```

### 9.2 Key Metrics

| Metric | Type | SLO | Alert Threshold |
|--------|------|-----|---|
| Filter success rate | Gauge | 99.9% | < 99% |
| p50 latency | Histogram | < 100ms | > 200ms |
| p95 latency | Histogram | < 500ms | > 1000ms |
| p99 latency | Histogram | < 2s | > 5s |
| DB query time | Histogram | < 100ms | > 500ms |
| Error rate | Counter | < 0.1% | > 0.5% |
| Circuit breaker trips | Counter | 0 (ideal) | > 5/day |
| Idempotency cache hit rate | Gauge | 10-20% (expected) | < 5% (investigate) |

---

## 10. Summary & Migration Checklist

| Phase | Component | Owner | Timeline | Status |
|-------|-----------|-------|----------|--------|
| **Design** | Architecture doc | Architect | Done | ✅ Complete |
| **Design** | API contract | API team | Done | ✅ Complete |
| **Develop** | Backend (FastAPI) | Backend eng | Week 1 | 🔄 In progress |
| **Develop** | Frontend (v2 HTML/CSS/JS) | Frontend eng | Week 1 | 🔄 In progress |
| **Develop** | DB schema + migrations | DBA | Week 1 | 🔄 In progress |
| **Test** | Integration tests | QA | Week 2 | ⏳ Pending |
| **Test** | E2E tests (Cypress) | QA | Week 2 | ⏳ Pending |
| **Deploy** | Shadow traffic (5%) | DevOps | Week 2 | ⏳ Pending |
| **Deploy** | Canary (10%) | DevOps | Week 2 | ⏳ Pending |
| **Deploy** | Blue-Green (50% → 100%) | DevOps | Week 3 | ⏳ Pending |
| **Monitor** | Production metrics | DevOps | Week 3+ | ⏳ Pending |
| **Cleanup** | v1 decommission | DevOps | Week 4 | ⏳ Pending |

---

→ **[Next: Integration Test Design](../tests/TEST_DESIGN.md)**
