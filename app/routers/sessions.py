from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..analysis.pipeline import run_analysis
from ..config import settings
from ..consent import VALID_CONSENT_VERSIONS
from ..db import get_db
from ..deps import current_participant, current_user
from ..models import (
    AnalysisResult, BaselineResult, ConsentRecord, DataQualityRecord, ExternalToolResult, KeystrokeEvent,
    LinguisticMetrics, Participant, ProcessingLog, PsycholinguisticMetrics, SubmittedText, TypingMetrics, User,
    WritingProfile, WritingSession, WritingTask, utcnow,
)

router = APIRouter(prefix="/api", tags=["writing"])

MAX_BATCH = 5000


def _has_consent(db: Session, p: Participant) -> bool:
    c = db.query(ConsentRecord).filter_by(participant_id=p.id).order_by(ConsentRecord.id.desc()).first()
    return bool(c and c.consented and not c.withdrawn_at and c.consent_version in VALID_CONSENT_VERSIONS)


def replay_text(db: Session, session_id: int) -> str:
    """Rebuild the current text from the raw input events (the authoritative record)."""
    text = ""
    rows = (db.query(KeystrokeEvent.sel_start, KeystrokeEvent.removed, KeystrokeEvent.data)
            .filter_by(session_id=session_id, event_type="input").order_by(KeystrokeEvent.seq).all())
    for pos, removed, data in rows:
        pos = min(int(pos or 0), len(text))
        text = text[:pos] + (data or "") + text[pos + len(removed or ""):]
    return text


def _task_dict(t: WritingTask) -> dict:
    return {"id": t.id, "title": t.title, "task_type": t.task_type, "prompt": t.prompt, "instructions": t.instructions,
            "min_words": t.min_words, "max_words": t.max_words, "time_limit_sec": t.time_limit_sec,
            "allow_paste": t.allow_paste, "allow_repeat": t.allow_repeat}


@router.get("/tasks")
def list_tasks(p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    tasks = db.query(WritingTask).filter_by(is_active=True).order_by(WritingTask.sort_order, WritingTask.id).all()
    out = []
    baseline_done = db.query(WritingSession).filter(
        WritingSession.participant_id == p.id, WritingSession.kind == "baseline",
        WritingSession.status.in_(["submitted", "processing", "analysed"])).count() > 0
    for t in tasks:
        sessions = db.query(WritingSession).filter_by(participant_id=p.id, task_id=t.id).all()
        done = [s for s in sessions if s.status in ("submitted", "processing", "analysed", "failed")]
        in_prog = next((s for s in sessions if s.status == "in_progress"), None)
        out.append({**_task_dict(t), "completed": len(done), "in_progress": in_prog.uid if in_prog else None,
                    "locked": t.task_type == "paragraph" and not baseline_done and any(x.task_type == "baseline" for x in tasks),
                    "available": (not done or t.allow_repeat)})
    return out


class StartIn(BaseModel):
    task_id: int
    client_info: dict = Field(default_factory=dict)


@router.post("/sessions")
def start_session(body: StartIn, p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    if not _has_consent(db, p):
        raise HTTPException(403, "Consent is required before data collection")
    task = db.get(WritingTask, body.task_id)
    if not task or not task.is_active:
        raise HTTPException(404, "Task not found")
    existing = db.query(WritingSession).filter_by(participant_id=p.id, task_id=task.id, status="in_progress").first()
    if existing:
        existing.resume_count += 1
        db.commit()
        last_t = db.query(func.max(KeystrokeEvent.t)).filter_by(session_id=existing.id).scalar() or 0
        return {"uid": existing.uid, "task": _task_dict(task), "resumed": True, "last_seq": existing.last_seq,
                "last_t": last_t, "draft": replay_text(db, existing.id)}
    done = db.query(WritingSession).filter(WritingSession.participant_id == p.id, WritingSession.task_id == task.id,
                                           WritingSession.status != "abandoned").count()
    if done and not task.allow_repeat:
        raise HTTPException(409, "You have already completed this task")
    ws = WritingSession(uid=str(uuid.uuid4()), participant_id=p.id, task_id=task.id, kind=task.task_type,
                        client_info={k: str(v)[:300] for k, v in body.client_info.items()})
    db.add(ws)
    db.commit()
    return {"uid": ws.uid, "task": _task_dict(task), "resumed": False, "last_seq": -1, "last_t": 0, "draft": ""}


class EventIn(BaseModel):
    seq: int = Field(ge=0)
    type: Literal["keydown", "keyup", "input", "focus", "blur", "resume", "paste", "start", "submit", "peek"]
    t: float = Field(ge=0)
    wall: float | None = None
    key: str | None = Field(default=None, max_length=32)
    code: str | None = Field(default=None, max_length=32)
    repeat: bool = False
    inputType: str | None = Field(default=None, max_length=40)
    data: str | None = Field(default=None, max_length=20000)
    removed: str | None = Field(default=None, max_length=20000)
    pos: int | None = None
    textLen: int | None = None


class EventBatch(BaseModel):
    events: list[EventIn] = Field(default_factory=list, max_length=MAX_BATCH)
    draft: str | None = Field(default=None, max_length=100_000)
    draft_t: float | None = None


def _own_session(db: Session, uid: str, p: Participant) -> WritingSession:
    ws = db.query(WritingSession).filter_by(uid=uid).first()
    if not ws or ws.participant_id != p.id:
        raise HTTPException(404, "Session not found")
    return ws


def _store_events(db: Session, ws: WritingSession, events: list[EventIn]) -> int:
    if not events:
        return 0
    seqs = [e.seq for e in events]
    have = {s for (s,) in db.query(KeystrokeEvent.seq).filter(KeystrokeEvent.session_id == ws.id,
                                                             KeystrokeEvent.seq.in_(seqs)).all()}
    new = 0
    seen = set()
    for e in events:
        if e.seq in have or e.seq in seen:
            continue  # idempotent re-sends after network errors
        seen.add(e.seq)
        db.add(KeystrokeEvent(
            session_id=ws.id, seq=e.seq, event_type=e.type, key=e.key, code=e.code, t=e.t, wall_ms=e.wall,
            repeat=e.repeat, input_type=e.inputType, data=e.data, removed=e.removed, sel_start=e.pos,
            text_len=e.textLen,
        ))
        new += 1
    ws.last_seq = max(ws.last_seq, max(seqs))
    ws.focus_losses += sum(1 for e in events if e.type == "blur" and e.inputType != "box" and e.seq not in have)
    return new


@router.post("/sessions/{uid}/events")
def post_events(uid: str, body: EventBatch, p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    ws = _own_session(db, uid, p)
    if ws.status != "in_progress":
        raise HTTPException(409, "Session is no longer accepting events")
    n = _store_events(db, ws, body.events)
    if body.draft is not None:
        db.add(SubmittedText(session_id=ws.id, text=body.draft, is_final=False, t=body.draft_t))
    db.commit()
    return {"stored": n, "last_seq": ws.last_seq}


class SubmitIn(EventBatch):
    text: str = Field(max_length=100_000)


@router.post("/sessions/{uid}/submit")
def submit(uid: str, body: SubmitIn, bg: BackgroundTasks, p: Participant = Depends(current_participant),
           db: Session = Depends(get_db)):
    ws = _own_session(db, uid, p)
    if ws.status != "in_progress":
        raise HTTPException(409, "Session already submitted")
    if not body.text.strip():
        raise HTTPException(400, "The text is empty")
    _store_events(db, ws, body.events)
    db.add(SubmittedText(session_id=ws.id, text=body.text, is_final=True, t=body.draft_t))
    ws.status = "submitted"
    ws.submitted_at = utcnow()
    db.add(AnalysisResult(session_id=ws.id, status="pending"))
    db.add(ProcessingLog(session_id=ws.id, message="Submitted; analysis queued"))
    db.commit()
    if settings.SYNC_ANALYSIS:
        run_analysis(ws.id)
    else:
        bg.add_task(run_analysis, ws.id)
    return {"ok": True, "uid": ws.uid}


@router.get("/sessions/{uid}/status")
def status(uid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ws = _session_for_viewer(db, uid, user)
    ar = db.query(AnalysisResult).filter_by(session_id=ws.id).first()
    return {"session_status": ws.status, "analysis_status": ar.status if ar else None,
            "error": ar.error if ar and user.role != "student" else None}


def _session_for_viewer(db: Session, uid: str, user: User) -> WritingSession:
    ws = db.query(WritingSession).filter_by(uid=uid).first()
    if not ws:
        raise HTTPException(404, "Session not found")
    if user.role in ("researcher", "admin"):
        return ws
    p = db.query(Participant).filter_by(user_id=user.id).first()
    if not p or ws.participant_id != p.id:
        raise HTTPException(404, "Session not found")
    return ws


def build_report(db: Session, ws: WritingSession) -> dict:
    def m(model):
        row = db.query(model).filter_by(session_id=ws.id).first()
        return row

    typing, ling, psy = m(TypingMetrics), m(LinguisticMetrics), m(PsycholinguisticMetrics)
    prof, ar, base = m(WritingProfile), m(AnalysisResult), m(BaselineResult)
    text = (db.query(SubmittedText).filter_by(session_id=ws.id, is_final=True)
            .order_by(SubmittedText.id.desc()).first())
    quality = db.query(DataQualityRecord).filter_by(session_id=ws.id).all()
    ext = db.query(ExternalToolResult).filter_by(session_id=ws.id).all()
    return {
        "session": {"uid": ws.uid, "kind": ws.kind, "status": ws.status, "started_at": ws.started_at.isoformat(),
                    "submitted_at": ws.submitted_at.isoformat() if ws.submitted_at else None,
                    "resume_count": ws.resume_count},
        "participant_code": ws.participant.code,
        "task": _task_dict(ws.task),
        "text": text.text if text else None,
        "analysis": {"status": ar.status if ar else None, "version": ar.analysis_version if ar else None,
                     "combined": ar.combined if ar else None},
        "typing": typing.metrics if typing else None,
        "series": typing.series if typing else None,
        "linguistic": ling.metrics if ling else None,
        "psycholinguistic": psy.metrics if psy else None,
        "profile": prof.profile if prof else None,
        "baseline": base.metrics if base else None,
        "external_tools": {e.tool: {"source": e.source, "metrics": e.metrics} for e in ext},
        "quality": [{"check": q.check, "passed": q.passed, "severity": q.severity, "details": q.details} for q in quality],
    }


@router.get("/sessions/{uid}/report")
def report(uid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ws = _session_for_viewer(db, uid, user)
    return build_report(db, ws)
