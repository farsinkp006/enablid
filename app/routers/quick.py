"""Quick Christmas activity: age check -> read a story -> write a summary -> simple result.

No email or password: a student account with a random participant ID is created on the spot.
"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import settings
from ..consent import QUICK_CONSENT_TEXT, QUICK_CONSENT_VERSION
from ..db import get_db
from ..deps import current_participant
from ..models import (
    AnalysisResult, ConsentRecord, Participant, SubmittedText, TypingMetrics, User, WritingSession, WritingTask,
)
from ..security import create_token, hash_password, new_participant_code
import hashlib

router = APIRouter(prefix="/api/quick", tags=["quick"])


def _task(db: Session) -> WritingTask:
    t = (db.query(WritingTask).filter_by(task_type="summary", is_active=True)
         .order_by(WritingTask.sort_order, WritingTask.id).first())
    if not t:
        raise HTTPException(404, "The activity is not available right now")
    return t


def _task_out(t: WritingTask) -> dict:
    return {"id": t.id, "title": t.title, "story": t.prompt, "instructions": t.instructions,
            "min_words": t.min_words, "max_words": t.max_words, "time_limit_sec": t.time_limit_sec}


@router.get("/config")
def config(db: Session = Depends(get_db)):
    return {"min_age": settings.MIN_AGE, "max_age": settings.MAX_AGE, "consent_text": QUICK_CONSENT_TEXT,
            "available": db.query(WritingTask).filter_by(task_type="summary", is_active=True).count() > 0}


class StartIn(BaseModel):
    age: int = Field(ge=1, le=120)
    school_class: str | None = Field(default=None, max_length=50)
    consent: bool


@router.post("/start")
def start(body: StartIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.check("quick:" + ratelimit.client_ip(request), 300, 3600)  # a whole class may share one IP
    if not body.consent:
        raise HTTPException(400, "Please tick the box to agree before starting")
    if not settings.MIN_AGE <= body.age <= settings.MAX_AGE:
        raise HTTPException(403, f"This activity is for students aged {settings.MIN_AGE} to {settings.MAX_AGE}")
    _task(db)
    code = new_participant_code()
    while db.query(Participant).filter_by(code=code).first():
        code = new_participant_code()
    user = User(email=f"{code.lower()}@quick.invalid", password_hash=hash_password(secrets.token_urlsafe(24)),
                role="student")
    db.add(user)
    db.flush()
    p = Participant(code=code, user_id=user.id, age=body.age, study_year=(body.school_class or "").strip() or None,
                    profile_completed=True)
    db.add(p)
    db.flush()
    db.add(ConsentRecord(participant_id=p.id, consent_version=QUICK_CONSENT_VERSION,
                         consent_text_hash=hashlib.sha256(QUICK_CONSENT_TEXT.encode()).hexdigest(),
                         items={"quick_consent": True}, consented=True))
    db.commit()
    return {"token": create_token(user.id, "student"), "role": "student", "participant_code": code}


@router.get("/state")
def state(p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    t = _task(db)
    ws = (db.query(WritingSession).filter(WritingSession.participant_id == p.id, WritingSession.task_id == t.id,
                                         WritingSession.status != "abandoned")
          .order_by(WritingSession.id.desc()).first())
    return {"participant_code": p.code, "task": _task_out(t),
            "session": {"uid": ws.uid, "status": ws.status} if ws else None}


def _fmt_s(ms):
    return round(ms / 1000) if ms is not None else None


@router.get("/result/{uid}")
def result(uid: str, p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    ws = db.query(WritingSession).filter_by(uid=uid, participant_id=p.id).first()
    if not ws:
        raise HTTPException(404, "Not found")
    ar = db.query(AnalysisResult).filter_by(session_id=ws.id).first()
    if not ar or ar.status != "done":
        return {"ready": False, "status": ar.status if ar else ws.status}
    tm = db.query(TypingMetrics).filter_by(session_id=ws.id).first()
    m = tm.metrics if tm else {}
    b, pz, rv = m.get("basic", {}), m.get("pauses", {}), m.get("revision", {})
    text = (db.query(SubmittedText).filter_by(session_id=ws.id, is_final=True)
            .order_by(SubmittedText.id.desc()).first())
    integ = (ar.combined or {}).get("integrity", {})
    words = b.get("final_word_count") or 0
    t = ws.task
    try:
        reading_s = float(ws.client_info.get("reading_seconds"))
    except (TypeError, ValueError, AttributeError):
        reading_s = None
    return {
        "ready": True,
        "participant_code": p.code,
        "text": text.text if text else "",
        "speed": {
            "wpm": b.get("active_words_per_minute") or b.get("words_per_minute"),
            "cpm": b.get("chars_per_minute"),
            "writing_time_s": _fmt_s(b.get("total_writing_time_ms")),
            "reading_time_s": round(reading_s) if reading_s is not None else None,
            "time_before_start_s": _fmt_s(b.get("time_before_start_ms")),
            "words": words,
            "word_target": [t.min_words, t.max_words],
            "words_ok": (t.min_words or 0) <= words <= (t.max_words or 10**6),
            "long_pauses": pz.get("total_pauses"),
            "corrections": rv.get("total_corrections"),
            "cpm_over_time": (tm.series or {}).get("cpm_over_time", []) if tm else [],
            "window_s": ((tm.series or {}).get("window_ms") or 0) / 1000 if tm else None,
        },
        "checks": integ,
    }
