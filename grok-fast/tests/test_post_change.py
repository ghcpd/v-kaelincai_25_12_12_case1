import pytest
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from src.app import app

class TestAppointmentBooking:

    def test_healthy_path_booking(self, client: TestClient):
        request_data = {
            'patient_id': 'pat-001',
            'doctor_id': 'doc-001',
            'appointment_time': (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            'reason': 'Checkup',
            'idempotency_key': 'test-healthy-001'
        }

        response = client.post('/api/v2/appointments', json=request_data)
        assert response.status_code == 200
        data = response.json()
        assert 'appointment_id' in data
        assert data['status'] == 'confirmed'
        assert 'confirmation_code' in data

    def test_conflict_detection(self, client: TestClient):
        time_slot = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=10, minute=0, second=0)

        request1 = {
            'patient_id': 'pat-003',
            'doctor_id': 'doc-003',
            'appointment_time': time_slot.isoformat(),
            'reason': 'Checkup',
            'idempotency_key': 'test-healthy-001'
        }

        request2 = {
            'patient_id': 'pat-004',
            'doctor_id': 'doc-003',
            'appointment_time': time_slot.isoformat(),
            'reason': 'Consultation',
            'idempotency_key': 'test-healthy-002'
        }

        # 第一个预约成功
        response1 = client.post('/api/v2/appointments', json=request1)
        assert response1.status_code == 200
        data1 = response1.json()
        assert data1['status'] == 'confirmed'

        # 第二个预约应该冲突
        response2 = client.post('/api/v2/appointments', json=request2)
        assert response2.status_code == 409
        data2 = response2.json()
        assert 'Time slot unavailable' in data2['detail']
