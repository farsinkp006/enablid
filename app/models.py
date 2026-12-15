"""Database schema.

Design principles
-----------------
* Personally identifiable information (email, password) lives only in ``users``.
  All research data hangs off ``participants`` and is keyed by an anonymised
  ``participant.code`` - researchers never need the ``users`` table.
* Raw data (keystroke events, submitted text) is stored separately from
  calculated metrics, so metrics can be recalculated when methods change.
  Every metrics row carries the ``analysis_version`` that produced it.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always returns timezone-aware UTC datetimes (SQLite stores them naive)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class User(Base):
    """Login identity (PII). Kept apart from research data."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="student")  # student | researcher | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    participant: Mapped["Participant | None"] = relationship(back_populates="user", uselist=False)


class Participant(Base):
    __tablename__ = "participants"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # anonymised participant ID
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Research background (all optional, self-reported)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    study_year: Mapped[str | None] = mapped_column(String(50), nullable=True)
    discipline: Mapped[str | None] = mapped_column(String(150), nullable=True)
    l1: Mapped[str | None] = mapped_column(String(80), nullable=True)
    l2: Mapped[str | None] = mapped_column(String(80), nullable=True)
    writing_language: Mapped[str | None] = mapped_column(String(80), nullable=True)
    multilingual_background: Mapped[str | None] = mapped_column(Text, nullable=True)
    proficiency: Mapped[str | None] = mapped_column(String(50), nullable=True)
    years_using_language: Mapped[float | None] = mapped_column(Float, nullable=True)
    typing_experience: Mapped[str | None] = mapped_column(String(50), nullable=True)
    typing_practice: Mapped[str | None] = mapped_column(Text, nullable=True)
    group_label: Mapped[str | None] = mapped_column(String(80), nullable=True)  # researcher-assigned
    profile_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | withdrawn
    withdrawn_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    user: Mapped[User | None] = relationship(back_populates="participant")
    consents: Mapped[list["ConsentRecord"]] = relationship(back_populates="participant", cascade="all, delete-orphan")
    sessions: Mapped[list["WritingSession"]] = relationship(back_populates="participant", cascade="all, delete-orphan")


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    participant_id: Mapped[int] = mapped_column(ForeignKey("participants.id", ondelete="CASCADE"), index=True)
    consent_version: Mapped[str] = mapped_column(String(20))
    consent_text_hash: Mapped[str] = mapped_column(String(64))
    items: Mapped[dict] = mapped_column(JSON, default=dict)  # each consent statement -> bool
    consented: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    participant: Mapped[Participant] = relationship(back_populates="consents")


class WritingTask(Base):
    __tablename__ = "writing_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    task_type: Mapped[str] = mapped_column(String(20), default="paragraph")  # baseline | paragraph
    prompt: Mapped[str] = mapped_column(Text)  # topic, or text to copy for baseline tasks
    instructions: Mapped[str] = mapped_column(Text, default="")
    min_words: Mapped[int] = mapped_column(Integer, default=0)
    max_words: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_limit_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allow_paste: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_repeat: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class WritingSession(Base):
    __tablename__ = "writing_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    participant_id: Mapped[int] = mapped_column(ForeignKey("participants.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("writing_tasks.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # baseline | paragraph
    status: Mapped[str] = mapped_column(String(20), default="in_progress")
    # in_progress | submitted | processing | analysed | failed | abandoned
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    resume_count: Mapped[int] = mapped_column(Integer, default=0)  # page reloads / interruptions
    focus_losses: Mapped[int] = mapped_column(Integer, default=0)
    last_seq: Mapped[int] = mapped_column(Integer, default=-1)
    client_info: Mapped[dict] = mapped_column(JSON, default=dict)

    participant: Mapped[Participant] = relationship(back_populates="sessions")
    task: Mapped[WritingTask] = relationship()
    texts: Mapped[list["SubmittedText"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class KeystrokeEvent(Base):
    """Raw, append-only event log captured inside the writing interface only."""
    __tablename__ = "keystroke_events"
    __table_args__ = (UniqueConstraint("session_id", "seq", name="uq_session_seq"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)  # client sequence number - preserves order
    event_type: Mapped[str] = mapped_column(String(16))  # keydown | keyup | input | focus | blur | resume | paste
    key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    t: Mapped[float] = mapped_column(Float)  # ms since session start (monotonic, performance.now based)
    wall_ms: Mapped[float | None] = mapped_column(Float, nullable=True)  # epoch ms (UTC)
    repeat: Mapped[bool] = mapped_column(Boolean, default=False)
    input_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data: Mapped[str | None] = mapped_column(Text, nullable=True)  # inserted text (input events)
    removed: Mapped[str | None] = mapped_column(Text, nullable=True)  # removed text (input events)
    sel_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sel_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_len: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SubmittedText(Base):
    """Final submission and periodic draft snapshots (is_final=False)."""
    __tablename__ = "submitted_texts"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    is_final: Mapped[bool] = mapped_column(Boolean, default=False)
    t: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    session: Mapped[WritingSession] = relationship(back_populates="texts")


class BaselineResult(Base):
    __tablename__ = "baseline_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)
    participant_id: Mapped[int] = mapped_column(ForeignKey("participants.id", ondelete="CASCADE"), index=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_version: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class _MetricsMixin:
    id: Mapped[int] = mapped_column(primary_key=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_version: Mapped[str] = mapped_column(String(20))
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class TypingMetrics(_MetricsMixin, Base):
    __tablename__ = "typing_metrics"
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)
    series: Mapped[dict] = mapped_column(JSON, default=dict)  # time-series for graphs


class LinguisticMetrics(_MetricsMixin, Base):
    __tablename__ = "linguistic_metrics"
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)


class PsycholinguisticMetrics(_MetricsMixin, Base):
    __tablename__ = "psycholinguistic_metrics"
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)


class ExternalToolResult(Base):
    """Results imported from TAACO / TAALES / TAASSC / GAMET (or internal approximations)."""
    __tablename__ = "external_tool_results"
    __table_args__ = (UniqueConstraint("session_id", "tool", name="uq_session_tool"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(20))  # TAACO | TAALES | TAASSC | GAMET
    source: Mapped[str] = mapped_column(String(30))  # imported_csv | internal_approximation | languagetool
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | running | done | failed
    combined: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    analysis_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ProcessingLog(Base):
    __tablename__ = "processing_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), index=True, nullable=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DataQualityRecord(Base):
    __tablename__ = "data_quality_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), index=True)
    check: Mapped[str] = mapped_column(String(60))
    passed: Mapped[bool] = mapped_column(Boolean)
    severity: Mapped[str] = mapped_column(String(10), default="warning")  # info | warning | error
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class WritingProfile(Base):
    __tablename__ = "writing_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    participant_id: Mapped[int] = mapped_column(ForeignKey("participants.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("writing_sessions.id", ondelete="CASCADE"), unique=True)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_version: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ResearchReport(Base):
    __tablename__ = "research_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AuditLog(Base):
    """Who accessed or exported research data, and when."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class StaffInvite(Base):
    """One-time link that lets a team member create their own researcher/admin account.
    Only a hash of the token is stored; the person chooses their own password."""
    __tablename__ = "staff_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(20), default="researcher")
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
