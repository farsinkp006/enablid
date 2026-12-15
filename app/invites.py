"""Create and redeem one-time staff invite links."""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from .models import StaffInvite, utcnow

INVITE_DAYS = 7


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(db: Session, role: str = "researcher", label: str | None = None,
                  created_by: int | None = None, days: int = INVITE_DAYS) -> tuple[StaffInvite, str]:
    if role not in ("researcher", "admin"):
        raise ValueError("role must be researcher or admin")
    token = secrets.token_urlsafe(24)
    inv = StaffInvite(token_hash=hash_token(token), role=role, label=label, created_by=created_by,
                      expires_at=utcnow() + timedelta(days=days))
    db.add(inv)
    db.commit()
    return inv, token


def find_valid(db: Session, token: str) -> StaffInvite | None:
    inv = db.query(StaffInvite).filter_by(token_hash=hash_token(token)).first()
    if not inv or inv.used_at or inv.expires_at < utcnow():
        return None
    return inv
