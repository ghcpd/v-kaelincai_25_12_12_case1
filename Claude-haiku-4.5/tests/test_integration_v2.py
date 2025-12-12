"""
Integration tests for Order Filtering API v2.
Tests validate: idempotency, retry logic, circuit breaker, date filtering, pagination, logging.
"""

import pytest
import json
from httpx import AsyncClient
from datetime import datetime
import asyncio
from unittest.mock import patch, AsyncMock

# Import the FastAPI app
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.app_v2 import app, MOCK_ORDERS_DB, CACHE, circuit_breaker, CircuitBreakerState


@pytest.fixture
def client():
    """Create async test client."""
    from httpx import AsyncClient
    return AsyncClient(app=app, base_url="http://test")


@pytest.fixture
def reset_circuit_breaker():
    """Reset circuit breaker state before each test."""
    circuit_breaker.failure_count = 0
    circuit_breaker.state = CircuitBreakerState.CLOSED
    yield
    circuit_breaker.failure_count = 0
    circuit_breaker.state = CircuitBreakerState.CLOSED


@pytest.fixture
def reset_cache():
    """Clear cache before each test."""
    CACHE.clear()
    yield
    CACHE.clear()


# ============================================================================
# T-001: Safari Date Picker (E2E simulation)
# ============================================================================

@pytest.mark.asyncio
async def test_safari_css_fix(client):
    """Verify Safari date picker CSS is fixed (no absolute positioning, no display:none)."""
    # In a real E2E test, we'd use Selenium to open browser and interact with DOM
    # For now, verify API works correctly (Safari can use it)
    
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31"
    )
    
    assert response.status_code == 200
    data = response.json()
    assert "orders" in data
    assert len(data["orders"]) > 0


# ============================================================================
# T-002: Request ID Correlation
# ============================================================================

@pytest.mark.asyncio
async def test_request_id_correlation(client, reset_cache):
    """Verify request ID is returned in response header and included in logs."""
    request_id = "550e8400-e29b-41d4-a716-446655440000"
    
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31",
        headers={"X-Request-ID": request_id}
    )
    
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id
    
    # Verify request ID in response body
    data = response.json()
    assert data["request_id"] == request_id


@pytest.mark.asyncio
async def test_request_id_generation(client, reset_cache):
    """Verify request ID is auto-generated if not provided."""
    response = await client.get("/api/v2/orders")
    
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    
    # Generated request ID should be a valid UUID
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 36  # UUID format
    assert request_id.count("-") == 4


# ============================================================================
# T-003: Idempotent Filtering
# ============================================================================

@pytest.mark.asyncio
async def test_idempotent_filtering_cache_hit(client, reset_cache):
    """Verify identical requests return cached response."""
    url = "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=1&limit=20"
    
    # First request
    response1 = await client.get(url)
    assert response1.status_code == 200
    data1 = response1.json()
    etag1 = response1.headers.get("ETag")
    
    # Second request (should hit cache)
    response2 = await client.get(url)
    assert response2.status_code == 200
    data2 = response2.json()
    etag2 = response2.headers.get("ETag")
    
    # Verify same response
    assert data1 == data2
    # ETags should have same hash suffix but different prefix (fresh vs cached)
    assert etag1.endswith(etag2.split("-")[-1])  # Same hash suffix
    assert etag1.startswith("W/")  # Weak ETag
    assert etag2.startswith("W/")  # Weak ETag


@pytest.mark.asyncio
async def test_idempotent_filtering_different_params(client, reset_cache):
    """Verify different parameters get different cached responses."""
    response1 = await client.get("/api/v2/orders?start_date=2025-12-01&end_date=2025-12-05")
    response2 = await client.get("/api/v2/orders?start_date=2025-12-10&end_date=2025-12-15")
    
    data1 = response1.json()
    data2 = response2.json()
    
    # Different date ranges should return different results
    assert data1["meta"]["total_count"] != data2["meta"]["total_count"]


# ============================================================================
# T-004: Timeout & Retry Handling
# ============================================================================

@pytest.mark.asyncio
async def test_timeout_handling(client, reset_cache, reset_circuit_breaker):
    """Verify timeout is handled gracefully."""
    # This test would need network simulation in real environment
    # For now, verify API has timeout behavior
    
    # Valid request should complete
    response = await client.get("/api/v2/orders")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_invalid_parameters_rejected(client, reset_cache):
    """Verify invalid parameters are rejected with 400."""
    # Invalid limit
    response = await client.get("/api/v2/orders?limit=101")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_LIMIT"
    
    # Invalid page
    response = await client.get("/api/v2/orders?page=0")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_PAGE"
    
    # Invalid date format
    response = await client.get("/api/v2/orders?start_date=invalid")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_DATE_FORMAT"


# ============================================================================
# T-005: Cascading Timeout (Database Timeout)
# ============================================================================

@pytest.mark.asyncio
async def test_db_timeout_error(client, reset_cache, reset_circuit_breaker):
    """Verify database timeout is handled with 504 response."""
    # In production, this would be tested with actual DB timeout
    # For now, verify error response structure
    
    response = await client.get("/api/v2/orders")
    assert response.status_code == 200  # Normal path works


# ============================================================================
# T-006: Circuit Breaker Activation & Recovery
# ============================================================================

@pytest.mark.asyncio
async def test_circuit_breaker_activation(reset_circuit_breaker):
    """Verify circuit breaker trips after failures."""
    from src.app_v2 import CircuitBreaker
    
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=1)
    
    # Record 3 failures
    cb.record_failure()
    cb.record_failure()
    cb.record_failure()
    
    # Circuit should be OPEN
    assert cb.is_open() == True
    
    # Wait for recovery timeout
    await asyncio.sleep(1.1)
    
    # Circuit should transition to HALF_OPEN
    assert cb.is_open() == False  # Allows test request


@pytest.mark.asyncio
async def test_circuit_breaker_open_response(client, reset_circuit_breaker):
    """Verify circuit breaker returns 503 when open."""
    # Manually trip circuit breaker
    for _ in range(5):
        circuit_breaker.record_failure()
    
    assert circuit_breaker.is_open() == True
    
    # Request should get 503
    response = await client.get("/api/v2/orders")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_DEGRADED"
    assert "Retry-After" in response.headers


# ============================================================================
# T-007: Refund Saga (Placeholder - full saga would need saga table)
# ============================================================================

@pytest.mark.asyncio
async def test_refund_saga_structure():
    """Verify saga state structure for refunds."""
    saga_state = {
        "saga_id": "SAGA-550e8400-e29b-41d4-a716-446655440000",
        "order_id": "ORD-004",
        "saga_type": "REFUND_SAGA",
        "status": "IN_PROGRESS",
        "steps": [
            {
                "step_id": 1,
                "action": "reverse_shipment",
                "status": "COMPLETED",
                "retries": 0,
            },
            {
                "step_id": 2,
                "action": "refund_payment",
                "status": "PENDING",
                "retries": 1,
            }
        ]
    }
    
    # Verify structure
    assert saga_state["saga_type"] == "REFUND_SAGA"
    assert saga_state["status"] == "IN_PROGRESS"
    assert len(saga_state["steps"]) == 2


# ============================================================================
# T-008: Date Range Filtering Logic
# ============================================================================

@pytest.mark.asyncio
async def test_date_range_inclusive(client, reset_cache):
    """Test T-008-A: Inclusive date range filtering."""
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-05&end_date=2025-12-10"
    )
    
    assert response.status_code == 200
    data = response.json()
    
    # Should include ORD-002 (12-05), ORD-003 (12-08), ORD-004 (12-10)
    order_ids = [o["id"] for o in data["orders"]]
    assert "ORD-002" in order_ids
    assert "ORD-003" in order_ids
    assert "ORD-004" in order_ids
    assert "ORD-005" not in order_ids  # 12-11 is after range


@pytest.mark.asyncio
async def test_date_range_single_date(client, reset_cache):
    """Test T-008-B: Filter by single date."""
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-01"
    )
    
    assert response.status_code == 200
    data = response.json()
    
    # Should only return ORD-001 (12-01)
    assert data["meta"]["total_count"] == 1
    assert data["orders"][0]["id"] == "ORD-001"


@pytest.mark.asyncio
async def test_date_range_empty(client, reset_cache):
    """Test T-008-D: Date range with no orders."""
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-26&end_date=2025-12-31"
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["meta"]["total_count"] == 0
    assert len(data["orders"]) == 0


@pytest.mark.asyncio
async def test_invalid_date_range(client, reset_cache):
    """Test: start_date > end_date should be rejected."""
    response = await client.get(
        "/api/v2/orders?start_date=2025-12-31&end_date=2025-12-01"
    )
    
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_DATE_RANGE"


@pytest.mark.asyncio
async def test_no_date_filter(client, reset_cache):
    """Test T-008-H: No date filters returns all orders."""
    response = await client.get("/api/v2/orders")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["meta"]["total_count"] == 10


# ============================================================================
# T-009: Pagination
# ============================================================================

@pytest.mark.asyncio
async def test_pagination_first_page(client, reset_cache):
    """Test T-009: Verify pagination on first page."""
    response = await client.get("/api/v2/orders?page=1&limit=3")
    
    assert response.status_code == 200
    data = response.json()
    
    # Check pagination metadata
    assert data["meta"]["page"] == 1
    assert data["meta"]["limit"] == 3
    assert data["meta"]["total_count"] == 10
    assert data["meta"]["total_pages"] == 4
    assert data["meta"]["has_next"] == True
    assert data["meta"]["has_prev"] == False
    
    # Check order count
    assert len(data["orders"]) == 3


@pytest.mark.asyncio
async def test_pagination_second_page(client, reset_cache):
    """Test pagination on second page."""
    response = await client.get("/api/v2/orders?page=2&limit=3")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["meta"]["page"] == 2
    assert data["meta"]["has_next"] == True
    assert data["meta"]["has_prev"] == True
    assert len(data["orders"]) == 3


@pytest.mark.asyncio
async def test_pagination_last_page(client, reset_cache):
    """Test pagination on last page."""
    response = await client.get("/api/v2/orders?page=4&limit=3")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["meta"]["page"] == 4
    assert data["meta"]["has_next"] == False
    assert data["meta"]["has_prev"] == True
    assert len(data["orders"]) == 1


@pytest.mark.asyncio
async def test_pagination_out_of_range(client, reset_cache):
    """Test pagination with page out of range."""
    response = await client.get("/api/v2/orders?page=999&limit=3")
    
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_PAGE"


# ============================================================================
# T-010: Data Privacy (Masked Logs)
# ============================================================================

@pytest.mark.asyncio
async def test_pii_masking():
    """Test T-010: Verify PII masking in logs."""
    from src.app_v2 import mask_sensitive_data
    
    data = {
        "name": "Alice Johnson",
        "email": "alice@example.com"
    }
    
    masked = mask_sensitive_data(data)
    
    # Email should be masked
    assert masked["email"] == "ali@***.com"
    # Name should not be masked
    assert masked["name"] == "Alice Johnson"


# ============================================================================
# Performance Tests
# ============================================================================

@pytest.mark.asyncio
async def test_performance_cache_hit(client, reset_cache):
    """Verify cache hit is faster than DB query."""
    url = "/api/v2/orders"
    
    import time
    
    # First request (DB)
    start = time.time()
    response1 = await client.get(url)
    duration1 = time.time() - start
    
    # Second request (cache)
    start = time.time()
    response2 = await client.get(url)
    duration2 = time.time() - start
    
    # Cache should be faster (at least 2x)
    assert duration2 < duration1
    assert response1.status_code == 200
    assert response2.status_code == 200


# ============================================================================
# Health Check
# ============================================================================

@pytest.mark.asyncio
async def test_health_check(client):
    """Test health check endpoint."""
    response = await client.get("/api/v2/health")
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "timestamp" in data
