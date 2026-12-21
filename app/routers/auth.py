from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..consent import VALID_CONSENT_VERSIONS
from ..db import get_db
from ..deps import current_user
from ..models import ConsentRecord, Participant, User
from .. import ratelimit
from ..invites import find_valid
from ..models import utcnow
from ..security import create_token, hash_password, new_participant_code, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=200)


def _unique_code(db: Session) -> str:
    while True:
        code = new_participant_code()
        if not db.query(Participant).filter_by(code=code).first():
            return code


@router.post("/register")
def register(body: Credentials, request: Request, db: Session = Depends(get_db)):
    ratelimit.check("reg:" + ratelimit.client_ip(request), 20, 3600)
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Enter a valid email address")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), role="student")
    db.add(user)
    db.flush()
    p = Participant(code=_unique_code(db), user_id=user.id)
    db.add(p)
    db.commit()
    return {"token": create_token(user.id, user.role), "role": user.role, "participant_code": p.code}


@router.post("/login")
def login(body: Credentials, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    ratelimit.check("login-ip:" + ratelimit.client_ip(request), 30, 300)
    user = db.query(User).filter_by(email=email).first()
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        ratelimit.check("login-fail:" + email, 8, 900)  # counts failed attempts per account
        raise HTTPException(401, "Incorrect email or password")
    return {"token": create_token(user.id, user.role), "role": user.role}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.query(Participant).filter_by(user_id=user.id).first()
    out = {"role": user.role, "email": user.email, "participant": None}
    if p:
        consent = (db.query(ConsentRecord).filter_by(participant_id=p.id)
                   .order_by(ConsentRecord.id.desc()).first())
        out["participant"] = {
            "code": p.code,
            "status": p.status,
            "profile_completed": p.profile_completed,
            "consented": bool(consent and consent.consented and not consent.withdrawn_at
                              and consent.consent_version in VALID_CONSENT_VERSIONS),
        }
    return out


@router.get("/invite/{token}")
def check_invite(token: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.check("invite-check:" + ratelimit.client_ip(request), 60, 3600)
    inv = find_valid(db, token)
    if not inv:
        raise HTTPException(404, "This invite link is invalid, already used or expired")
    return {"role": inv.role, "label": inv.label, "expires_at": inv.expires_at.isoformat()}


@router.post("/invite/{token}")
def redeem_invite(token: str, body: Credentials, request: Request, db: Session = Depends(get_db)):
    ratelimit.check("invite:" + ratelimit.client_ip(request), 20, 3600)
    inv = find_valid(db, token)
    if not inv:
        raise HTTPException(404, "This invite link is invalid, already used or expired")
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Enter a valid email address")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), role=inv.role)
    db.add(user)
    db.flush()
    inv.used_at, inv.used_by = utcnow(), user.id
    db.commit()
    return {"token": create_token(user.id, user.role), "role": user.role}
