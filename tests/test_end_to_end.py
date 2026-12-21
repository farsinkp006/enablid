"""End-to-end: register -> consent -> baseline -> paragraph -> analysis -> researcher views & exports."""
from __future__ import annotations

import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["ADMIN_EMAIL"] = "admin@example.test"
os.environ["ADMIN_PASSWORD"] = "admin-password-123"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.research.simulate import simulate_typing  # noqa: E402

PARAGRAPH = ("Technology has changed the way students learn in many ways. However, it can also be a distraction, "
             "because phones and social media are always nearby. In my experience, online tools helped me practise "
             "writing at home, and I could get feedback quickly. Therefore, I think technology makes learning easier "
             "when students use it with clear goals. In conclusion, the benefit depends on how it is used.")


def to_api(events):
    out = []
    for e in events:
        out.append({k: v for k, v in e.items() if v is not None})
    return out


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def auth(token):
    return {"Authorization": "Bearer " + token}


def register(client, email):
    r = client.post("/api/auth/register", json={"email": email, "password": "student-pass-1"})
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow(client):
    reg = register(client, "student1@example.test")
    tok = reg["token"]
    assert reg["participant_code"].startswith("ENB-")

    # data collection is blocked until consent
    tasks = client.get("/api/tasks", headers=auth(tok)).json()
    baseline = next(t for t in tasks if t["task_type"] == "baseline")
    assert client.post("/api/sessions", json={"task_id": baseline["id"]}, headers=auth(tok)).status_code == 403

    consent = client.get("/api/participant/consent").json()
    items = {k: True for k in consent["items"]}
    assert client.post("/api/participant/consent", json={"items": items}, headers=auth(tok)).status_code == 200
    assert client.put("/api/participant/profile", json={"l1": "Malayalam", "education_level": "Undergraduate",
                                                        "proficiency": "Advanced"}, headers=auth(tok)).status_code == 200

    # baseline copy task
    s = client.post("/api/sessions", json={"task_id": baseline["id"]}, headers=auth(tok)).json()
    ev = simulate_typing(baseline["prompt"], seed=1, late_revision=False)
    r = client.post(f"/api/sessions/{s['uid']}/submit", json={"events": to_api(ev), "text": baseline["prompt"]}, headers=auth(tok))
    assert r.status_code == 200, r.text
    rep = client.get(f"/api/sessions/{s['uid']}/report", headers=auth(tok)).json()
    assert rep["analysis"]["status"] == "done", rep
    assert rep["baseline"]["accuracy_pct"] == 100.0

    # paragraph task, sent in two batches + resume
    task = next(t for t in client.get("/api/tasks", headers=auth(tok)).json() if t["task_type"] == "paragraph")
    s = client.post("/api/sessions", json={"task_id": task["id"]}, headers=auth(tok)).json()
    ev = to_api(simulate_typing(PARAGRAPH, seed=2))
    half = len(ev) // 2
    r = client.post(f"/api/sessions/{s['uid']}/events", json={"events": ev[:half], "draft": "partial"}, headers=auth(tok))
    assert r.json()["stored"] == half
    # re-sending the same batch is idempotent
    assert client.post(f"/api/sessions/{s['uid']}/events", json={"events": ev[:half]}, headers=auth(tok)).json()["stored"] == 0
    resumed = client.post("/api/sessions", json={"task_id": task["id"]}, headers=auth(tok)).json()
    assert resumed["resumed"] and resumed["uid"] == s["uid"]
    assert resumed["draft"] and PARAGRAPH.startswith(resumed["draft"][:20])  # rebuilt from raw input events
    r = client.post(f"/api/sessions/{s['uid']}/submit", json={"events": ev[half:], "text": PARAGRAPH}, headers=auth(tok))
    assert r.status_code == 200

    rep = client.get(f"/api/sessions/{s['uid']}/report", headers=auth(tok)).json()
    assert rep["analysis"]["status"] == "done", rep["analysis"]
    t = rep["typing"]
    assert t["integrity"]["replayed_text_matches_submission"] is True
    assert t["basic"]["total_keystrokes"] > len(PARAGRAPH)
    assert t["pauses"]["total_pauses"] > 0
    assert t["revision"]["distant_deletions"] >= 1
    assert t["timing"]["dwell"]["mean"] > 0
    ling = rep["linguistic"]
    assert ling["basic"]["sentences"] == 5
    assert ling["cohesion"]["connectives_total"] > 0
    assert rep["profile"]["dimensions"]["Writing fluency"] is not None
    assert rep["profile"]["baseline"]["cpm"] is not None
    assert all(c["passed"] for c in rep["quality"] if c["check"] == "raw_events_reproduce_text")

    # students cannot reach researcher endpoints
    assert client.get("/api/admin/overview", headers=auth(tok)).status_code == 403


def test_researcher_views(client):
    # add two more participants so statistics have data
    for i, seed in enumerate((5, 9)):
        tok = register(client, f"student{i + 2}@example.test")["token"]
        items = {k: True for k in client.get("/api/participant/consent").json()["items"]}
        client.post("/api/participant/consent", json={"items": items}, headers=auth(tok))
        tasks = client.get("/api/tasks", headers=auth(tok)).json()
        b = next(t for t in tasks if t["task_type"] == "baseline")
        s = client.post("/api/sessions", json={"task_id": b["id"]}, headers=auth(tok)).json()
        client.post(f"/api/sessions/{s['uid']}/submit", json={"events": to_api(simulate_typing(b["prompt"], seed=seed)), "text": b["prompt"]}, headers=auth(tok))
        p = next(t for t in tasks if t["task_type"] == "paragraph")
        s = client.post("/api/sessions", json={"task_id": p["id"]}, headers=auth(tok)).json()
        text = PARAGRAPH.replace("Technology", "The internet") if i else PARAGRAPH[:300] + "."
        client.post(f"/api/sessions/{s['uid']}/submit", json={"events": to_api(simulate_typing(text, seed=seed, mean_iki=150 + 60 * i)), "text": text}, headers=auth(tok))

    tok = client.post("/api/auth/login", json={"email": "admin@example.test", "password": "admin-password-123"}).json()["token"]
    h = auth(tok)
    ov = client.get("/api/admin/overview", headers=h).json()
    assert ov["participants"] == 3
    parts = client.get("/api/admin/participants", headers=h).json()
    assert all("email" not in p for p in parts)
    feats = client.get("/api/admin/features", headers=h).json()
    assert len(feats["rows"]) == 3
    assert client.get("/api/admin/stats/correlations", headers=h).json()["n"] == 3
    rel = client.get("/api/admin/stats/relationships?method=spearman", headers=h).json()
    assert len(rel["relationships"]) == 8
    cl = client.get("/api/admin/stats/clusters?k=2", headers=h).json()
    assert cl["k"] == 2 and len(cl["points"]) == 3
    assert client.get("/api/admin/stats/groups?by=l1", headers=h).status_code == 200
    for ds in ("participants", "sessions", "features", "keystrokes", "texts", "typing", "linguistic", "external", "quality"):
        r = client.get(f"/api/admin/export/{ds}.csv", headers=h)
        assert r.status_code == 200, ds
        assert "@example.test" not in r.text, ds
    assert client.get("/api/admin/export/workbook.xlsx", headers=h).status_code == 200
    assert client.get("/api/admin/export/texts.zip", headers=h).status_code == 200

    # external tool CSV import, matched by file name
    sessions = client.get("/api/admin/sessions?status=analysed", headers=h).json()
    uid = next(s["uid"] for s in sessions if s["kind"] == "paragraph")
    csv_text = f"Filename,lexical_overlap_sent,connectives\n{uid}.txt,0.42,7\n"
    r = client.post("/api/admin/external/TAACO", files={"file": ("taaco.csv", csv_text, "text/csv")}, headers=h)
    assert r.json()["matched_sessions"] == 1
    rep = client.get(f"/api/admin/sessions/{uid}/report", headers=h).json()
    assert rep["external_tools"]["TAACO"]["source"] == "imported_csv"

    r = client.post("/api/admin/reports", json={"title": "Test report"}, headers=h)
    assert client.get(f"/api/admin/reports/{r.json()['id']}", headers=h).json()["content"]["n_sessions"] == 3
    assert client.post(f"/api/admin/sessions/{uid}/reanalyse", headers=h).status_code == 200


def test_withdraw_with_deletion(client):
    reg = register(client, "leaver@example.test")
    tok = reg["token"]
    items = {k: True for k in client.get("/api/participant/consent").json()["items"]}
    client.post("/api/participant/consent", json={"items": items}, headers=auth(tok))
    r = client.post("/api/participant/withdraw", json={"delete_data": True}, headers=auth(tok))
    assert r.status_code == 200
    assert client.get("/api/tasks", headers=auth(tok)).status_code == 403


def test_pages_served(client):
    for p in ("/", "/login", "/dashboard", "/write", "/report", "/admin", "/admin-analytics"):
        assert client.get(p).status_code == 200
    assert client.get("/nope").status_code == 404


def test_staff_invite(client):
    tok = client.post("/api/auth/login", json={"email": "admin@example.test", "password": "admin-password-123"}).json()["token"]
    r = client.post("/api/admin/invites", json={"role": "researcher"}, headers=auth(tok)).json()
    token = r["path"].split("token=")[1]
    assert client.get(f"/api/auth/invite/{token}").json()["role"] == "researcher"
    r = client.post(f"/api/auth/invite/{token}", json={"email": "team1@example.test", "password": "team-member-pass"})
    assert r.status_code == 200 and r.json()["role"] == "researcher"
    assert client.get("/api/admin/overview", headers=auth(r.json()["token"])).status_code == 200
    # one-time use, and students cannot create invites
    assert client.post(f"/api/auth/invite/{token}", json={"email": "team2@example.test", "password": "team-member-pass"}).status_code == 404
    assert client.get("/api/auth/invite/not-a-token").status_code == 404
    st = register(client, "curious@example.test")["token"]
    assert client.post("/api/admin/invites", json={"role": "admin"}, headers=auth(st)).status_code == 403
    assert client.get("/invite").status_code == 200


def test_login_rate_limit(client):
    codes = [client.post("/api/auth/login", json={"email": "victim@example.test", "password": "wrong-password"}).status_code
             for _ in range(10)]
    assert codes[:8] == [401] * 8 and 429 in codes


def _typed(text, gap=180.0):
    """Key-by-key events for a text, with a small human-like jitter."""
    ev, t, seq, cur = [], 500.0, 0, ""
    for i, ch in enumerate(text):
        t += (90, 140, 230, 310, 160, 480, 120, 260, 190, 650)[i % 10] * gap / 180
        ev += [dict(seq=seq, type="keydown", key=ch, code="x", t=t),
               dict(seq=seq + 1, type="input", pos=len(cur), removed="", data=ch, t=t + 2, inputType="insertText"),
               dict(seq=seq + 2, type="keyup", key=ch, code="x", t=t + 70)]
        seq += 3
        cur += ch
    return ev, seq, t


def _quick_session(client, age=15):
    r = client.post("/api/quick/start", json={"age": age, "school_class": "9B", "consent": True})
    assert r.status_code == 200, r.text
    h = auth(r.json()["token"])
    st = client.get("/api/quick/state", headers=h).json()
    assert st["session"] is None and "Pinecrest" in st["task"]["story"]
    s = client.post("/api/sessions", json={"task_id": st["task"]["id"], "client_info": {"reading_seconds": "42.0"}},
                    headers=h).json()
    return h, s["uid"], st["task"]["story"]


def test_quick_christmas_own_typing(client):
    cfg = client.get("/api/quick/config").json()
    assert cfg["available"] and cfg["min_age"] == 10
    assert client.post("/api/quick/start", json={"age": 6, "consent": True}).status_code == 403
    assert client.post("/api/quick/start", json={"age": 15, "consent": False}).status_code == 400
    h, uid, _ = _quick_session(client)
    text = ("Pinecrest has a lantern walk every Christmas Eve. Children make jar lanterns, families walk to the "
            "square singing, leave lanterns for lonely neighbours, light the big tree and share biscuits. "
            "It shows that Christmas is about sharing.")
    ev, _, _ = _typed(text)
    r = client.post(f"/api/sessions/{uid}/submit", json={"events": ev, "text": text}, headers=h)
    assert r.status_code == 200, r.text
    res = client.get(f"/api/quick/result/{uid}", headers=h).json()
    assert res["ready"] and res["speed"]["words"] == len(text.split()) and res["speed"]["reading_time_s"] == 42
    assert res["checks"]["verdict"] == "own_typing", res["checks"]
    assert client.get("/api/quick/state", headers=h).json()["session"]["status"] == "analysed"


def test_quick_christmas_copied(client):
    h, uid, story = _quick_session(client)
    typed, seq, t = _typed("Summary: ")
    copied = " ".join(story.split()[:40])
    ev = typed + [dict(seq=seq, type="paste", t=t + 100),
                  dict(seq=seq + 1, type="blur", t=t + 200), dict(seq=seq + 2, type="focus", t=t + 45200),
                  dict(seq=seq + 3, type="input", pos=9, removed="", data=copied, t=t + 45300, inputType="insertText")]
    text = "Summary: " + copied
    r = client.post(f"/api/sessions/{uid}/submit", json={"events": ev, "text": text}, headers=h)
    assert r.status_code == 200, r.text
    ck = client.get(f"/api/quick/result/{uid}", headers=h).json()["checks"]
    codes = {f["code"] for f in ck["flags"]}
    assert ck["verdict"] == "likely_copied"
    assert {"text_inserted", "few_keys", "paste_attempt", "left_page", "copied_from_passage"} <= codes
