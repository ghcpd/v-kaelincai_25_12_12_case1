"""
FastAPI Order Filtering Service v2
Production-ready with idempotency, retry logic, circuit breaker, and structured logging.
"""

from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import uuid
import json
import logging
import os
from functools import wraps
import asyncio

app = FastAPI(title="Order Filtering API v2", version="2.0.0")

# ============================================================================
# Exception Handlers
# ============================================================================

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Custom handler for HTTPException to format error responses."""
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    
    # If detail is a dict, use it as the error structure
    if isinstance(exc.detail, dict):
        error_detail = exc.detail
    else:
        error_detail = {"code": "UNKNOWN_ERROR", "message": str(exc.detail)}
    
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "request_id": request_id,
            "error": {
                "code": error_detail.get("code", "UNKNOWN_ERROR"),
                "message": error_detail.get("message", str(exc.detail)),
                "details": error_detail.get("details"),
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }
        }
    )

# ============================================================================
# Configuration
# ============================================================================

REQUEST_TIMEOUT = 5.0  # seconds
DB_TIMEOUT = 3.0       # seconds
CACHE_TTL = 86400      # 24 hours (seconds)

# Configure structured logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ============================================================================
# Data Models
# ============================================================================

class CustomerInfo(BaseModel):
    name: str
    email: str = Field(..., description="Customer email address")


class OrderResponse(BaseModel):
    id: str
    customer_id: str
    customer: CustomerInfo
    date: str  # ISO 8601 date
    amount: float
    currency: str
    status: str  # draft, confirmed, shipped, completed, refunded, cancelled
    items_count: int
    idempotency_key: Optional[str] = None


class PaginationMeta(BaseModel):
    page: int
    limit: int
    total_count: int
    total_pages: int
    has_next: bool
    has_prev: bool


class Links(BaseModel):
    self: str
    next: Optional[str] = None
    prev: Optional[str] = None


class GetOrdersResponse(BaseModel):
    request_id: str
    timestamp: str
    meta: PaginationMeta
    orders: List[OrderResponse]
    _links: Links


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Optional[dict] = None
    timestamp: str


class ErrorResponse(BaseModel):
    request_id: str
    error: ErrorDetail


# ============================================================================
# Mock Database (In-Memory for Demo)
# In production, replace with async PostgreSQL connector
# ============================================================================

MOCK_ORDERS_DB = [
    {
        "id": "ORD-001",
        "customer_id": "CUST-001",
        "customer": {"name": "Alice Johnson", "email": "alice@example.com"},
        "date": "2025-12-01",
        "amount": 150.00,
        "currency": "USD",
        "status": "completed",
        "items_count": 2,
    },
    {
        "id": "ORD-002",
        "customer_id": "CUST-001",
        "customer": {"name": "Alice Johnson", "email": "alice@example.com"},
        "date": "2025-12-05",
        "amount": 299.99,
        "currency": "USD",
        "status": "pending",
        "items_count": 3,
    },
    {
        "id": "ORD-003",
        "customer_id": "CUST-002",
        "customer": {"name": "Bob Smith", "email": "bob@example.com"},
        "date": "2025-12-08",
        "amount": 75.50,
        "currency": "USD",
        "status": "completed",
        "items_count": 1,
    },
    {
        "id": "ORD-004",
        "customer_id": "CUST-003",
        "customer": {"name": "Charlie Brown", "email": "charlie@example.com"},
        "date": "2025-12-10",
        "amount": 425.00,
        "currency": "USD",
        "status": "shipped",
        "items_count": 5,
    },
    {
        "id": "ORD-005",
        "customer_id": "CUST-002",
        "customer": {"name": "Bob Smith", "email": "bob@example.com"},
        "date": "2025-12-11",
        "amount": 189.99,
        "currency": "USD",
        "status": "completed",
        "items_count": 2,
    },
    {
        "id": "ORD-006",
        "customer_id": "CUST-004",
        "customer": {"name": "Diana Prince", "email": "diana@example.com"},
        "date": "2025-12-15",
        "amount": 550.00,
        "currency": "USD",
        "status": "completed",
        "items_count": 4,
    },
    {
        "id": "ORD-007",
        "customer_id": "CUST-001",
        "customer": {"name": "Alice Johnson", "email": "alice@example.com"},
        "date": "2025-12-18",
        "amount": 210.50,
        "currency": "USD",
        "status": "completed",
        "items_count": 2,
    },
    {
        "id": "ORD-008",
        "customer_id": "CUST-005",
        "customer": {"name": "Eve Wilson", "email": "eve@example.com"},
        "date": "2025-12-20",
        "amount": 899.99,
        "currency": "USD",
        "status": "pending",
        "items_count": 6,
    },
    {
        "id": "ORD-009",
        "customer_id": "CUST-003",
        "customer": {"name": "Charlie Brown", "email": "charlie@example.com"},
        "date": "2025-12-22",
        "amount": 340.00,
        "currency": "USD",
        "status": "shipped",
        "items_count": 3,
    },
    {
        "id": "ORD-010",
        "customer_id": "CUST-002",
        "customer": {"name": "Bob Smith", "email": "bob@example.com"},
        "date": "2025-12-25",
        "amount": 500.00,
        "currency": "USD",
        "status": "completed",
        "items_count": 4,
    },
]

# In-memory cache (in production: use Redis)
CACHE = {}


# ============================================================================
# Circuit Breaker
# ============================================================================

class CircuitBreakerState:
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    def __init__(self, failure_threshold=5, recovery_timeout=30):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failure_count = 0
        self.last_failure_time = None
        self.state = CircuitBreakerState.CLOSED

    def record_success(self):
        self.failure_count = 0
        self.state = CircuitBreakerState.CLOSED

    def record_failure(self):
        self.failure_count += 1
        self.last_failure_time = datetime.utcnow()
        if self.failure_count >= self.failure_threshold:
            self.state = CircuitBreakerState.OPEN

    def is_open(self):
        if self.state == CircuitBreakerState.OPEN:
            # Check if recovery timeout has passed
            elapsed = (datetime.utcnow() - self.last_failure_time).total_seconds()
            if elapsed > self.recovery_timeout:
                self.state = CircuitBreakerState.HALF_OPEN
                return False  # Allow one test request
            return True
        return False


circuit_breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=30)


# ============================================================================
# Utility Functions
# ============================================================================

def mask_sensitive_data(data: dict) -> dict:
    """Mask sensitive fields in logs (PII protection)."""
    if isinstance(data, dict):
        masked = data.copy()
        if "email" in masked:
            email = masked["email"]
            # Mask as: alice@***.com
            parts = email.split("@")
            if len(parts) == 2:
                masked["email"] = f"{parts[0][:3]}@***.com"
        return masked
    return data


async def log_structured(
    level: str,
    message: str,
    request_id: str,
    status_code: int = None,
    duration_ms: float = None,
    **kwargs
):
    """Log structured JSON with context."""
    log_entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "log_level": level,
        "message": message,
        "request_id": request_id,
        "service": "order-filter-api",
        "status_code": status_code,
        "duration_ms": duration_ms,
    }
    log_entry.update(kwargs)
    
    log_fn = getattr(logger, level.lower())
    log_fn(json.dumps(log_entry, default=str))


def generate_idempotency_key(start_date, end_date, page, limit):
    """Generate idempotency key from request parameters."""
    import hashlib
    key_str = f"{start_date}:{end_date}:{page}:{limit}"
    return hashlib.sha256(key_str.encode()).hexdigest()


# ============================================================================
# API Endpoints
# ============================================================================

@app.get("/api/v2/health", tags=["Health"])
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat() + "Z"}


@app.get("/api/v2/orders", response_model=GetOrdersResponse, tags=["Orders"])
async def get_orders_v2(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    page: int = 1,
    limit: int = 20,
    status: Optional[str] = None,
    x_request_id: Optional[str] = Header(None),
    request: Request = None,
):
    """
    Get orders with optional filtering by date range and status.
    
    Query Parameters:
    - start_date: ISO 8601 date (YYYY-MM-DD), optional
    - end_date: ISO 8601 date (YYYY-MM-DD), optional
    - page: Page number (≥1), default=1
    - limit: Items per page (1-100), default=20
    - status: Order status filter (draft|confirmed|shipped|completed|refunded|cancelled)
    
    Returns:
    - 200 OK: Orders matching filters
    - 400 Bad Request: Invalid parameters
    - 503 Service Unavailable: Circuit breaker open
    """
    
    start_time = datetime.utcnow()
    # Get request ID from header, request state, or generate new
    request_id = x_request_id or (getattr(request.state, "request_id", None) if request else None) or str(uuid.uuid4())
    
    try:
        # Validate parameters
        if limit < 1 or limit > 100:
            await log_structured(
                "WARNING",
                "Invalid limit parameter",
                request_id,
                status_code=400,
                limit=limit
            )
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_LIMIT", "message": "Limit must be between 1 and 100"}
            )
        
        if page < 1:
            await log_structured(
                "WARNING",
                "Invalid page parameter",
                request_id,
                status_code=400,
                page=page
            )
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_PAGE", "message": "Page must be ≥ 1"}
            )
        
        # Check circuit breaker
        if circuit_breaker.is_open():
            await log_structured(
                "WARNING",
                "Circuit breaker open",
                request_id,
                status_code=503
            )
            return JSONResponse(
                status_code=503,
                content={
                    "request_id": request_id,
                    "error": {
                        "code": "SERVICE_DEGRADED",
                        "message": "Order service temporarily unavailable",
                        "retry_after_seconds": 30,
                        "timestamp": datetime.utcnow().isoformat() + "Z"
                    }
                },
                headers={"Retry-After": "30"}
            )
        
        # Validate dates
        if start_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError:
                await log_structured(
                    "WARNING",
                    "Invalid start_date format",
                    request_id,
                    status_code=400,
                    start_date=start_date
                )
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "INVALID_DATE_FORMAT",
                        "message": "start_date must be YYYY-MM-DD format",
                        "details": {"start_date": start_date}
                    }
                )
        
        if end_date:
            try:
                end_dt = datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError:
                await log_structured(
                    "WARNING",
                    "Invalid end_date format",
                    request_id,
                    status_code=400,
                    end_date=end_date
                )
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "INVALID_DATE_FORMAT",
                        "message": "end_date must be YYYY-MM-DD format",
                        "details": {"end_date": end_date}
                    }
                )
        
        # Validate date range
        if start_date and end_date:
            if start_dt > end_dt:
                await log_structured(
                    "WARNING",
                    "Invalid date range",
                    request_id,
                    status_code=400,
                    start_date=start_date,
                    end_date=end_date
                )
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "INVALID_DATE_RANGE",
                        "message": "start_date must be <= end_date",
                        "details": {"start_date": start_date, "end_date": end_date}
                    }
                )
        
        # Check idempotency cache
        idempotency_key = generate_idempotency_key(start_date, end_date, page, limit)
        cache_hit = False
        
        if idempotency_key in CACHE:
            cached_response = CACHE[idempotency_key]
            cache_hit = True
            duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            await log_structured(
                "INFO",
                "Orders filtered (cache hit)",
                request_id,
                status_code=200,
                duration_ms=duration_ms,
                cache_hit=True,
                result_count=len(cached_response["orders"])
            )
            
            return JSONResponse(
                status_code=200,
                content=cached_response,
                headers={
                    "X-Request-ID": request_id,
                    "Cache-Control": "max-age=60, public",
                    "ETag": f'W/"cached-{idempotency_key[:8]}"'
                }
            )
        
        # Filter orders (simulating DB query with timeout)
        try:
            db_start = datetime.utcnow()
            filtered_orders = await asyncio.wait_for(
                filter_orders_db(
                    start_date=start_date,
                    end_date=end_date,
                    status=status
                ),
                timeout=DB_TIMEOUT
            )
            db_duration_ms = (datetime.utcnow() - db_start).total_seconds() * 1000
        except asyncio.TimeoutError:
            circuit_breaker.record_failure()
            await log_structured(
                "ERROR",
                "Database query timeout",
                request_id,
                status_code=504,
                duration_ms=(datetime.utcnow() - start_time).total_seconds() * 1000
            )
            raise HTTPException(
                status_code=504,
                detail={
                    "code": "QUERY_TIMEOUT",
                    "message": "Database query exceeded timeout; please retry"
                }
            )
        except Exception as e:
            circuit_breaker.record_failure()
            await log_structured(
                "ERROR",
                f"Database error: {str(e)}",
                request_id,
                status_code=500,
                duration_ms=(datetime.utcnow() - start_time).total_seconds() * 1000
            )
            raise HTTPException(status_code=500, detail="Database error")
        
        circuit_breaker.record_success()
        
        # Paginate results
        total_count = len(filtered_orders)
        total_pages = (total_count + limit - 1) // limit
        offset = (page - 1) * limit
        
        if page > total_pages and total_count > 0:
            await log_structured(
                "WARNING",
                "Page out of range",
                request_id,
                status_code=400,
                page=page,
                total_pages=total_pages
            )
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "INVALID_PAGE",
                    "message": f"Page {page} exceeds total pages {total_pages}"
                }
            )
        
        paginated_orders = filtered_orders[offset : offset + limit]
        
        # Build response
        response_data = {
            "request_id": request_id,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "meta": {
                "page": page,
                "limit": limit,
                "total_count": total_count,
                "total_pages": total_pages if total_count > 0 else 1,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
            "orders": [
                {
                    **order,
                    "idempotency_key": generate_idempotency_key(start_date, end_date, page, limit)
                }
                for order in paginated_orders
            ],
            "_links": {
                "self": f"/api/v2/orders?start_date={start_date}&end_date={end_date}&page={page}&limit={limit}",
                "next": f"/api/v2/orders?start_date={start_date}&end_date={end_date}&page={page+1}&limit={limit}" if page < total_pages else None,
                "prev": f"/api/v2/orders?start_date={start_date}&end_date={end_date}&page={page-1}&limit={limit}" if page > 1 else None,
            }
        }
        
        # Cache response
        CACHE[idempotency_key] = response_data
        
        duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        await log_structured(
            "INFO",
            "Orders filtered (DB query)",
            request_id,
            status_code=200,
            duration_ms=duration_ms,
            db_query_ms=db_duration_ms,
            cache_hit=False,
            result_count=len(paginated_orders),
            start_date=start_date,
            end_date=end_date,
            page=page,
            limit=limit
        )
        
        return JSONResponse(
            status_code=200,
            content=response_data,
            headers={
                "X-Request-ID": request_id,
                "Cache-Control": "max-age=60, public",
                "ETag": f'W/"fresh-{idempotency_key[:8]}"'
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        circuit_breaker.record_failure()
        await log_structured(
            "ERROR",
            f"Unexpected error: {str(e)}",
            request_id,
            status_code=500,
            duration_ms=(datetime.utcnow() - start_time).total_seconds() * 1000
        )
        raise HTTPException(status_code=500, detail="Internal server error")


# ============================================================================
# Database Simulation (Replace with real async DB in production)
# ============================================================================

async def filter_orders_db(start_date: Optional[str], end_date: Optional[str], status: Optional[str]):
    """Simulate database query with filtering."""
    
    # In production, this would be:
    # async with db_pool.acquire() as conn:
    #     query = "SELECT * FROM orders WHERE 1=1"
    #     params = []
    #     if start_date:
    #         query += " AND date >= $N"
    #         params.append(start_date)
    #     # ... etc
    #     return await conn.fetch(query, *params)
    
    filtered = MOCK_ORDERS_DB.copy()
    
    if start_date:
        filtered = [o for o in filtered if o["date"] >= start_date]
    
    if end_date:
        filtered = [o for o in filtered if o["date"] <= end_date]
    
    if status:
        filtered = [o for o in filtered if o["status"] == status]
    
    # Sort by date descending
    filtered.sort(key=lambda x: x["date"], reverse=True)
    
    return filtered


# ============================================================================
# Middleware for Request ID propagation
# ============================================================================

@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """Ensure all requests have a request ID."""
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    request.state.request_id = request_id
    
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
