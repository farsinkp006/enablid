"""Populate a DEVELOPMENT database with synthetic participants for trying the
researcher dashboard. Never run this against a real study database.

    python -m scripts.demo_data --n 12
    python -m scripts.demo_data --purge   # remove all synthetic participants

Synthetic participants get group_label 'SYNTHETIC-A' / 'SYNTHETIC-B' and have no
login account, so they are easy to identify and remove.
"""
from __future__ import annotations

import argparse
import random
import uuid

from app.analysis.pipeline import run_analysis
from app.db import Base, SessionLocal, engine
from app.models import KeystrokeEvent, Participant, SubmittedText, WritingSession, WritingTask, utcnow
from app.research.simulate import simulate_typing
from app.security import new_participant_code
from app.seed import seed

SENTENCES = [
    "Technology has changed the way students learn in many ways.",
    "Online lectures allow students to review difficult topics at their own pace.",
    "However, phones and social media can easily distract learners during study time.",
    "In my experience, digital tools helped me practise writing and receive feedback quickly.",
    "Because information is always available, students may not develop deep reading habits.",
    "Teachers therefore need to guide students in using technology responsibly.",
    "For example, a structured online quiz can motivate students to revise regularly.",
    "Although some students prefer printed books, most of them now use laptops in class.",
    "Furthermore, collaborative platforms make group projects easier to organise.",
    "In conclusion, technology makes learning easier when it is used with clear goals.",
]


def make_text(rng: random.Random) -> str:
    n = rng.randint(5, 9)
    picked = [SENTENCES[0]] + rng.sample(SENTENCES[1:-1], n - 2) + [SENTENCES[-1]]
    return " ".join(picked)


def main(n: int, purge: bool) -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed(db)
    if purge:
        q = db.query(Participant).filter(Participant.group_label.like("SYNTHETIC%"))
        count = q.count()
        for p in q.all():
            db.delete(p)
        db.commit()
        print(f"Removed {count} synthetic participants")
        return
    baseline = db.query(WritingTask).filter_by(task_type="baseline").first()
    para = db.query(WritingTask).filter_by(task_type="paragraph").order_by(WritingTask.sort_order).first()
    rng = random.Random(42)
    ids = []
    for i in range(n):
        group = "SYNTHETIC-A" if i % 2 == 0 else "SYNTHETIC-B"
        p = Participant(code=new_participant_code(), group_label=group, profile_completed=True,
                        l1=rng.choice(["English", "Malayalam", "Arabic", "Hindi"]),
                        education_level=rng.choice(["Undergraduate", "Postgraduate (Master's)"]),
                        proficiency=rng.choice(["Intermediate", "Upper intermediate", "Advanced"]))
        db.add(p)
        db.flush()
        speed = rng.uniform(130, 320) + (40 if group == "SYNTHETIC-B" else 0)
        for task, text in ((baseline, baseline.prompt), (para, make_text(rng))):
            ws = WritingSession(uid=str(uuid.uuid4()), participant_id=p.id, task_id=task.id, kind=task.task_type,
                                status="submitted", submitted_at=utcnow())
            db.add(ws)
            db.flush()
            events = simulate_typing(text, seed=rng.randint(0, 10**6), mean_iki=speed if task is para else speed * 0.8,
                                     sd_iki=speed * rng.uniform(0.25, 0.5), typo_rate=rng.uniform(0.01, 0.07),
                                     word_pause_p=rng.uniform(0.02, 0.12), sentence_pause_p=rng.uniform(0.3, 0.9),
                                     start_latency=rng.uniform(2000, 15000), late_revision=task is para)
            for e in events:
                db.add(KeystrokeEvent(session_id=ws.id, seq=e["seq"], event_type=e["type"], key=e.get("key"),
                                      code=e.get("code"), t=e["t"], repeat=e.get("repeat", False),
                                      input_type=e.get("inputType"), data=e.get("data"), removed=e.get("removed"),
                                      sel_start=e.get("pos"), text_len=e.get("textLen")))
            ws.last_seq = events[-1]["seq"]
            db.add(SubmittedText(session_id=ws.id, text=text, is_final=True))
            db.commit()
            ids.append(ws.id)
    db.close()
    for sid in ids:  # baselines first per participant, so profiles can use them
        run_analysis(sid)
    print(f"Created {n} synthetic participants ({len(ids)} sessions analysed)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--purge", action="store_true")
    a = ap.parse_args()
    main(a.n, a.purge)
