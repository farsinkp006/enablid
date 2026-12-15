from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuditLog, Participant, User
from .security import decode_token


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_token(token) if token else None
    if not payload:
        raise HTTPException(401, "Not authenticated")
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(401, "Account not active")
    return user


def current_participant(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Participant:
    p = db.query(Participant).filter_by(user_id=user.id).first()
    if not p:
        raise HTTPException(403, "No participant record for this account")
    if p.status == "withdrawn":
        raise HTTPException(403, "You have withdrawn from the study")
    return p


def require_researcher(user: User = Depends(current_user)) -> User:
    if user.role not in ("researcher", "admin"):
        raise HTTPException(403, "Researcher access required")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user


def audit(db: Session, user: User | None, action: str, **details) -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, details=details))
    db.commit()
