from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..consent import (
    CONSENT_BODY, CONSENT_ITEMS, CONSENT_TITLE, CONSENT_VERSION, REQUIRED_ITEMS, consent_hash,
)
from ..db import get_db
from ..deps import current_participant, current_user
from ..models import ConsentRecord, Participant, User, WritingSession, utcnow

router = APIRouter(prefix="/api/participant", tags=["participant"])


class ProfileIn(BaseModel):
    age: int | None = Field(default=None, ge=10, le=100)
    education_level: str | None = Field(default=None, max_length=100)
    study_year: str | None = Field(default=None, max_length=50)
    discipline: str | None = Field(default=None, max_length=150)
    l1: str | None = Field(default=None, max_length=80)
    l2: str | None = Field(default=None, max_length=80)
    writing_language: str | None = Field(default=None, max_length=80)
    multilingual_background: str | None = Field(default=None, max_length=1000)
    proficiency: str | None = Field(default=None, max_length=50)
    years_using_language: float | None = Field(default=None, ge=0, le=90)
    typing_experience: str | None = Field(default=None, max_length=50)
    typing_practice: str | None = Field(default=None, max_length=1000)


PROFILE_FIELDS = list(ProfileIn.model_fields)


@router.get("/profile")
def get_profile(p: Participant = Depends(current_participant)):
    return {"code": p.code, **{f: getattr(p, f) for f in PROFILE_FIELDS}}


@router.put("/profile")
def put_profile(body: ProfileIn, p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    for f in PROFILE_FIELDS:
        setattr(p, f, getattr(body, f))
    p.profile_completed = True
    db.commit()
    return {"ok": True}


@router.get("/consent")
def consent_text():
    return {"version": CONSENT_VERSION, "title": CONSENT_TITLE, "body": CONSENT_BODY,
            "items": CONSENT_ITEMS, "required": REQUIRED_ITEMS}


class ConsentIn(BaseModel):
    items: dict[str, bool]


@router.post("/consent")
def give_consent(body: ConsentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.query(Participant).filter_by(user_id=user.id).first()
    if not p:
        raise HTTPException(403, "No participant record")
    missing = [k for k in REQUIRED_ITEMS if not body.items.get(k)]
    if missing:
        raise HTTPException(400, "All required statements must be agreed to take part")
    items = {k: bool(body.items.get(k)) for k in CONSENT_ITEMS}
    db.add(ConsentRecord(participant_id=p.id, consent_version=CONSENT_VERSION, consent_text_hash=consent_hash(),
                         items=items, consented=True))
    if p.status == "withdrawn":
        p.status, p.withdrawn_at = "active", None
    db.commit()
    return {"ok": True}


class WithdrawIn(BaseModel):
    delete_data: bool = False


@router.post("/withdraw")
def withdraw(body: WithdrawIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.query(Participant).filter_by(user_id=user.id).first()
    if not p:
        raise HTTPException(403, "No participant record")
    now = utcnow()
    for c in p.consents:
        if not c.withdrawn_at:
            c.withdrawn_at = now
    p.status, p.withdrawn_at = "withdrawn", now
    deleted = 0
    if body.delete_data:
        for s in list(p.sessions):
            db.delete(s)
            deleted += 1
    db.commit()
    return {"ok": True, "sessions_deleted": deleted}


@router.get("/progress")
def progress(p: Participant = Depends(current_participant), db: Session = Depends(get_db)):
    sessions = (db.query(WritingSession).filter_by(participant_id=p.id)
                .order_by(WritingSession.started_at.desc()).all())
    return [{
        "uid": s.uid, "task_id": s.task_id, "task_title": s.task.title, "kind": s.kind, "status": s.status,
        "started_at": s.started_at.isoformat(), "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
    } for s in sessions]
