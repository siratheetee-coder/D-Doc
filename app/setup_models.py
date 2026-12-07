"""Shared, tenant-scoped onboarding requests and durable notification outbox."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, ForeignKey, UniqueConstraint, Index, text
from app.accounts import AccBase


class SetupRequest(AccBase):
    __tablename__ = 'setup_request'
    __table_args__ = (UniqueConstraint('tenant_id', 'nonce'),
        Index('uq_setup_active_school', 'tenant_id', unique=True,
              sqlite_where=text("status <> 'completed'")),)
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey('tenant.id'), nullable=False, index=True)
    creator_id = Column(Integer, nullable=False)
    contact_id = Column(Integer, nullable=False)
    contact_name = Column(String, nullable=False)
    contact_phone = Column(String, default='')
    contact_email = Column(String, default='')
    scopes = Column(Text, default='[]')
    item_states = Column(Text, default='{}')
    note = Column(Text, default='')
    status = Column(String, default='draft', index=True)
    assignee_id = Column(Integer, nullable=True)
    nonce = Column(String(80), nullable=False)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class SetupEvent(AccBase):
    __tablename__ = 'setup_event'
    __table_args__ = (UniqueConstraint('request_id', 'nonce'),)
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey('setup_request.id'), nullable=False, index=True)
    actor_id = Column(Integer, nullable=False)
    actor_name = Column(String, nullable=False)
    staff = Column(Boolean, default=False)
    action = Column(String, nullable=False)
    body = Column(Text, default='')
    nonce = Column(String(80), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SetupFile(AccBase):
    __tablename__ = 'setup_file'
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey('setup_request.id'), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey('setup_event.id'), nullable=False)
    category = Column(String, nullable=False)
    prepared = Column(Boolean, default=False)
    name = Column(String, nullable=False)
    stored_name = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SetupNotification(AccBase):
    __tablename__ = 'setup_notification'
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey('setup_request.id'), nullable=False, index=True)
    account_id = Column(Integer, ForeignKey('account.id'), nullable=False, index=True)
    title = Column(String, nullable=False)
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class SetupMail(AccBase):
    __tablename__ = 'setup_mail'
    __table_args__ = (UniqueConstraint('event_id', 'recipient'),)
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey('setup_request.id'), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey('setup_event.id'), nullable=False)
    recipient = Column(String, nullable=False)
    title = Column(String, nullable=False)
    href = Column(String, nullable=False)
    status = Column(String, default='queued', nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    sent_at = Column(DateTime, nullable=True)
