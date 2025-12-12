from pydantic import BaseModel, Field, EmailStr
from typing import Optional, Dict, Any
from datetime import datetime

class Customer(BaseModel):
    name: str = Field(..., max_length=256)
    email: Optional[EmailStr]
    phone: Optional[str]

class AppointmentRequest(BaseModel):
    idempotency_key: Optional[str] = Field(None, max_length=64)
    customer: Customer
    start_time: datetime
    duration_minutes: int = Field(..., ge=5, le=480)
    metadata: Optional[Dict[str, Any]] = None
    mode: Optional[str] = Field(None, description="Testing hint: immediate|transient|timeout|permanent")

class Appointment(BaseModel):
    appointment_id: str
    status: str
    external_id: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    note: Optional[str] = None
