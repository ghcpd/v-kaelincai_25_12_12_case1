from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List
from .service import AppointmentService, get_service

app = FastAPI()
service = get_service()

# Simple structured logging
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

class AppointmentCreate(BaseModel):
    idempotency_key: Optional[str] = Field(None, max_length=64)
    customer: str
    start: datetime
    end: datetime
    notes: Optional[str] = None

class AppointmentOut(BaseModel):
    id: int
    customer: str
    start: datetime
    end: datetime
    status: str

@app.post('/appointments', response_model=AppointmentOut)
async def create_appointment(payload: AppointmentCreate, x_idempotency_key: Optional[str] = Header(None), x_request_id: Optional[str] = Header(None)):
    req_id = x_request_id or x_idempotency_key or 'req-' + datetime.now().isoformat()
    logger.info(f"Handling create_appointment request_id={req_id}")
    key = payload.idempotency_key or x_idempotency_key
    if key is None:
        logger.warning(f"Missing idempotency key request_id={req_id}")
        raise HTTPException(status_code=400, detail="Missing idempotency key")
    try:
        appointment = await service.create_appointment(payload, idempotency_key=key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if appointment is None:
        logger.error(f"Failed to create appointment request_id={req_id}")
        raise HTTPException(status_code=500, detail="Failed to create appointment")
    logger.info(f"Created appointment {appointment.get('id')} request_id={req_id}")
    return appointment

@app.get('/appointments', response_model=List[AppointmentOut])
async def list_appointments(start: Optional[datetime] = None, end: Optional[datetime] = None):
    return await service.list_appointments(start, end)

@app.get('/health')
async def health_check():
    return {"status": "ok"}

# For debug mock endpoint to inspect outbox
@app.post('/admin/flush_outbox')
async def flush_outbox():
    await service.flush_outbox_once()
    return {"status": "flushed"}

@app.get('/admin/outbox')
async def admin_outbox():
    return await service.admin_outbox()

@app.get('/admin/idempotency')
async def admin_idempotency():
    return await service.admin_idempotency()
