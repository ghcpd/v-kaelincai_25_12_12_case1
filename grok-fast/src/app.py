
# -*- coding: utf-8 -*-
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from datetime import datetime, timezone
import redis

app = FastAPI(title='Appointment API v2')

redis_client = redis.Redis(host='localhost', port=6379, decode_responses=True)

appointments = {}
booked_slots = set()

class AppointmentRequest(BaseModel):
    patient_id: str
    doctor_id: str
    appointment_time: str
    reason: str
    idempotency_key: str

class AppointmentResponse(BaseModel):
    appointment_id: str
    status: str
    confirmation_code: str = None
    booked_at: str

@app.post('/api/v2/appointments')
async def book_appointment(request: AppointmentRequest):
    cache_key = f'appointment:{request.idempotency_key}'
    try:
        cached = redis_client.get(cache_key)
        if cached:
            import json
            return AppointmentResponse(**json.loads(cached))
    except:
        pass
    
    time_slot = request.appointment_time
    slot_key = f'{request.doctor_id}:{time_slot}'
    if slot_key in booked_slots:
        raise HTTPException(status_code=409, detail='Time slot unavailable')
    
    appointment_id = f'apt-{hash(request.idempotency_key) % 10000}'
    confirmation_code = f'CONF-{hash(request.idempotency_key) % 1000}'
    
    response = {
        'appointment_id': appointment_id,
        'status': 'confirmed',
        'confirmation_code': confirmation_code,
        'booked_at': datetime.now(timezone.utc).isoformat()
    }
    
    appointments[appointment_id] = response
    booked_slots.add(slot_key)
    try:
        import json
        redis_client.setex(cache_key, 86400, json.dumps(response))
    except:
        pass
    
    return AppointmentResponse(**response)

@app.get('/api/v2/health')
async def health():
    return {'status': 'healthy'}

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=8000)
