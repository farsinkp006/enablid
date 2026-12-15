"""Default tasks and the first admin account."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from .config import settings
from .models import User, WritingTask
from .security import hash_password

log = logging.getLogger("enablid.seed")

BASELINE_TEXT = (
    "The library opens early on weekdays, and many students arrive before the first lecture. "
    "Some read quietly near the windows, while others meet in small groups to review their notes. "
    "By noon the tables are full, and the sound of typing fills the room."
)

DEFAULT_TASKS = [
    dict(title="Typing baseline", task_type="baseline", sort_order=0, prompt=BASELINE_TEXT,
         instructions="Copy the passage below exactly as shown, at your normal typing speed. "
                      "This measures your typing on a task that needs no planning, so it can be compared with your "
                      "writing later. Correct mistakes as you normally would."),
    dict(title="Technology and learning", task_type="paragraph", sort_order=10, min_words=120, max_words=400,
         prompt="Has technology made it easier or harder for students to learn? Give reasons and examples.",
         instructions="Write one well-organised paragraph (about 150-250 words) on the topic. Write in your own "
                      "words, at your own pace. Copying and pasting are disabled."),
    dict(title="A challenge you overcame", task_type="paragraph", sort_order=20, min_words=120, max_words=400,
         prompt="Describe a challenge you faced in your studies and explain how you dealt with it.",
         instructions="Write one paragraph (about 150-250 words). There are no right or wrong answers."),
    dict(title="Learning in your first language", task_type="paragraph", sort_order=30, min_words=120,
         max_words=400, allow_repeat=False,
         prompt="Should university courses be taught in students' first language? Explain your view.",
         instructions="Write one paragraph (about 150-250 words) giving your opinion with supporting reasons."),
]


def seed(db: Session) -> None:
    if db.query(WritingTask).count() == 0:
        for t in DEFAULT_TASKS:
            db.add(WritingTask(**t))
        db.commit()
        log.info("Seeded %d default writing tasks", len(DEFAULT_TASKS))
    if settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
        email = settings.ADMIN_EMAIL.strip().lower()
        if not db.query(User).filter_by(email=email).first():
            db.add(User(email=email, password_hash=hash_password(settings.ADMIN_PASSWORD), role="admin"))
            db.commit()
            log.info("Created admin account from ADMIN_EMAIL")
