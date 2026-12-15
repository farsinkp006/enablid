"""Create one-time staff invite links from the command line.

    python -m scripts.create_invite --count 3 --role researcher --base-url https://enablid.vercel.app

Each link lets one person create their own account with a password they choose.
Links expire after 7 days (--days) and work once. Uses DATABASE_URL from the environment / .env.
"""
from __future__ import annotations

import argparse

from app.db import Base, SessionLocal, engine
from app.invites import create_invite


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--role", default="researcher", choices=["researcher", "admin"])
    ap.add_argument("--label", default=None)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--base-url", default="http://localhost:8000")
    a = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for i in range(a.count):
            label = f"{a.label} {i + 1}" if a.label else None
            inv, token = create_invite(db, a.role, label, days=a.days)
            print(f"{a.base_url.rstrip('/')}/invite?token={token}")


if __name__ == "__main__":
    main()
