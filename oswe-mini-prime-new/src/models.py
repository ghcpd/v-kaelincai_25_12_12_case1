from sqlalchemy import Table, Column, Integer, String, DateTime, JSON, MetaData, Text
from sqlalchemy.sql import func

metadata = MetaData()

appointments = Table(
    'appointments', metadata,
    Column('id', Integer, primary_key=True),
    Column('customer', String(256), nullable=False),
    Column('start', DateTime, nullable=False),
    Column('end', DateTime, nullable=False),
    Column('status', String(32), nullable=False),
    Column('notes', Text, nullable=True),
)

outbox = Table(
    'outbox', metadata,
    Column('id', Integer, primary_key=True),
    Column('aggregate_type', String(64), nullable=False),
    Column('aggregate_id', Integer, nullable=False),
    Column('event_type', String(64), nullable=False),
    Column('payload', JSON, nullable=False),
    Column('status', String(32), nullable=False, server_default='pending'),
)

idempotency = Table(
    'idempotency', metadata,
    Column('id', Integer, primary_key=True),
    Column('idempotency_key', String(128), nullable=False, unique=True),
    Column('response_code', Integer, nullable=False),
    Column('response_body', JSON, nullable=True),
)
