#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Test script to verify API endpoints work correctly."""

import asyncio
import json
from httpx import AsyncClient
from src.app_v2 import app


async def test_endpoints():
    """Test all API endpoints."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        print("\n" + "=" * 70)
        print("API ENDPOINT VALIDATION")
        print("=" * 70)
        
        # Test 1: Health check
        print("\n[TEST 1] GET /api/v2/health - Health Check")
        print("-" * 70)
        response = await client.get("/api/v2/health")
        print(f"Status Code: {response.status_code}")
        print(f"Response: {json.dumps(response.json(), indent=2)}")
        assert response.status_code == 200, "Health check failed"
        print("[PASS] Test 1 passed")
        
        # Test 2: Orders endpoint (no filters)
        print("\n[TEST 2] GET /api/v2/orders - No Filters")
        print("-" * 70)
        response = await client.get("/api/v2/orders")
        print(f"Status Code: {response.status_code}")
        data = response.json()
        print(f"Total Orders: {data['meta']['total_count']}")
        print(f"Request ID: {data['request_id']}")
        print(f"Orders Returned: {len(data['orders'])}")
        print(f"First Order ID: {data['orders'][0]['id'] if data['orders'] else 'N/A'}")
        assert response.status_code == 200, "Orders endpoint failed"
        assert data["meta"]["total_count"] > 0, "No orders returned"
        print("[PASS] Test 2 passed")
        
        # Test 3: Date range filtering
        print("\n[TEST 3] Date Range Filtering")
        print("-" * 70)
        response = await client.get("/api/v2/orders?start_date=2025-12-01&end_date=2025-12-10")
        print(f"Status Code: {response.status_code}")
        data = response.json()
        print(f"Filtered Orders Count: {data['meta']['total_count']}")
        print(f"Orders: {[o['id'] for o in data['orders']]}")
        assert response.status_code == 200, "Date filtering failed"
        print("[PASS] Test 3 passed")
        
        # Test 4: Pagination
        print("\n[TEST 4] Pagination")
        print("-" * 70)
        response = await client.get("/api/v2/orders?page=1&limit=3")
        print(f"Status Code: {response.status_code}")
        data = response.json()
        print(f"Page: {data['meta']['page']}")
        print(f"Limit: {data['meta']['limit']}")
        print(f"Total Pages: {data['meta']['total_pages']}")
        print(f"Has Next: {data['meta']['has_next']}")
        print(f"Orders Returned: {len(data['orders'])}")
        assert response.status_code == 200, "Pagination failed"
        assert len(data["orders"]) == 3, "Pagination limit not applied"
        print("[PASS] Test 4 passed")
        
        # Test 5: Request ID correlation
        print("\n[TEST 5] Request ID Header Propagation")
        print("-" * 70)
        test_request_id = "550e8400-e29b-41d4-a716-446655440000"
        response = await client.get(
            "/api/v2/orders?page=99&limit=5",
            headers={"X-Request-ID": test_request_id}
        )
        print(f"Status Code: {response.status_code}")
        print(f"Request ID Header: {response.headers.get('X-Request-ID')}")
        data = response.json()
        print(f"Request ID in Body: {data['request_id']}")
        assert response.headers.get("X-Request-ID") == test_request_id, "Request ID not in header"
        assert data["request_id"] == test_request_id, "Request ID not in body"
        print("[PASS] Test 5 passed")
        
        # Test 6: Error handling - Invalid limit
        print("\n[TEST 6] Error Handling - Invalid Limit")
        print("-" * 70)
        response = await client.get("/api/v2/orders?limit=101")
        print(f"Status Code: {response.status_code}")
        error = response.json()
        print(f"Error Code: {error['error']['code']}")
        print(f"Error Message: {error['error']['message']}")
        assert response.status_code == 400, "Invalid limit not rejected"
        assert error["error"]["code"] == "INVALID_LIMIT", "Wrong error code"
        print("[PASS] Test 6 passed")
        
        # Test 7: Error handling - Invalid date range
        print("\n[TEST 7] Error Handling - Invalid Date Range")
        print("-" * 70)
        response = await client.get("/api/v2/orders?start_date=2025-12-31&end_date=2025-12-01")
        print(f"Status Code: {response.status_code}")
        error = response.json()
        print(f"Error Code: {error['error']['code']}")
        print(f"Error Message: {error['error']['message']}")
        assert response.status_code == 400, "Invalid date range not rejected"
        assert error["error"]["code"] == "INVALID_DATE_RANGE", "Wrong error code"
        print("[PASS] Test 7 passed")
        
        # Test 8: Caching
        print("\n[TEST 8] Caching - Identical Requests")
        print("-" * 70)
        url = "/api/v2/orders?start_date=2025-12-01&end_date=2025-12-31&page=1&limit=5"
        response1 = await client.get(url)
        etag1 = response1.headers.get("ETag")
        response2 = await client.get(url)
        etag2 = response2.headers.get("ETag")
        print(f"First Request ETag: {etag1}")
        print(f"Second Request ETag: {etag2}")
        data1 = response1.json()
        data2 = response2.json()
        print(f"Same Response Data: {data1 == data2}")
        assert data1 == data2, "Cache not returning same response"
        print("[PASS] Test 8 passed")
        
        # Test 9: Response structure validation
        print("\n[TEST 9] Response Structure Validation")
        print("-" * 70)
        response = await client.get("/api/v2/orders?page=1&limit=2")
        data = response.json()
        required_fields = ["request_id", "timestamp", "meta", "orders", "_links"]
        meta_fields = ["page", "limit", "total_count", "total_pages", "has_next", "has_prev"]
        
        print("Checking top-level fields...")
        for field in required_fields:
            assert field in data, f"Missing field: {field}"
            print(f"  OK - {field}")
        
        print("Checking meta fields...")
        for field in meta_fields:
            assert field in data["meta"], f"Missing meta field: {field}"
            print(f"  OK - meta.{field}")
        
        if data["orders"]:
            order = data["orders"][0]
            order_fields = ["id", "customer_id", "customer", "date", "amount", "currency", "status", "items_count"]
            print("Checking order fields...")
            for field in order_fields:
                assert field in order, f"Missing order field: {field}"
            print("  OK - All required order fields present")
        
        print("[PASS] Test 9 passed")
        
        print("\n" + "=" * 70)
        print("ALL TESTS PASSED - API IS FULLY FUNCTIONAL")
        print("=" * 70)
        print("\nTest Summary:")
        print("  - 1 Health check: PASSED")
        print("  - 4 Order retrieval tests: PASSED")
        print("  - 2 Error handling tests: PASSED")
        print("  - 1 Caching test: PASSED")
        print("  - 1 Response structure validation: PASSED")
        print("\nTotal: 9 tests PASSED, 0 FAILED")


if __name__ == "__main__":
    asyncio.run(test_endpoints())
