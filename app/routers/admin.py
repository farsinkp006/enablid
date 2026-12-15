"""Researcher / admin API. Exposes anonymised data only (participant codes, never emails)."""
from __future__ import annotations

import csv
import io
import zipfile
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..analysis.combined import RELATIONSHIPS, flat_features
from ..analysis.external import TOOLS, parse_tool_csv
from ..analysis.optional import available_backends
from ..analysis.pipeline import run_analysis
from ..analysis.registry import ANALYSIS_VERSION
from ..config import settings
from ..db import get_db
from ..deps import audit, require_admin, require_researcher
from ..models import (
    AnalysisResult, AuditLog, ConsentRecord, DataQualityRecord, ExternalToolResult, KeystrokeEvent, LinguisticMetrics,
    Participant, ProcessingLog, ResearchReport, SubmittedText, TypingMetrics, User, WritingSession, WritingTask,
)
from ..research import stats
from ..invites import create_invite
from ..models import StaffInvite
from ..security import hash_password
from .participant import PROFILE_FIELDS
from .sessions import build_report

router = APIRouter(prefix="/api/admin", tags=["researcher"])

BACKGROUND = ["participant_code", "group_label", "education_level", "study_year", "discipline", "l1", "l2",
              "writing_language", "proficiency", "years_using_language", "typing_experience", "age"]


# ---------------------------------------------------------------- overview
@router.get("/overview")
def overview(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    sessions = db.query(WritingSession).all()
    by_status: dict[str, int] = {}
    for s in sessions:
        by_status[s.status] = by_status.get(s.status, 0) + 1
    failed_q = db.query(DataQualityRecord).filter_by(passed=False).count()
    return {
        "participants": db.query(Participant).count(),
        "active_participants": db.query(Participant).filter_by(status="active").count(),
        "withdrawn": db.query(Participant).filter_by(status="withdrawn").count(),
        "consented": db.query(ConsentRecord.participant_id).filter(ConsentRecord.withdrawn_at.is_(None)).distinct().count(),
        "sessions": len(sessions),
        "sessions_by_status": by_status,
        "tasks": db.query(WritingTask).count(),
        "keystroke_events": db.query(KeystrokeEvent).count(),
        "failed_quality_checks": failed_q,
        "analysis_version": ANALYSIS_VERSION,
        "backends": available_backends(),
    }


# ---------------------------------------------------------------- participants
def _participant_row(db: Session, p: Participant) -> dict:
    sessions = p.sessions
    consent = (db.query(ConsentRecord).filter_by(participant_id=p.id).order_by(ConsentRecord.id.desc()).first())
    return {
        "code": p.code, "status": p.status, "group_label": p.group_label,
        **{f: getattr(p, f) for f in PROFILE_FIELDS},
        "profile_completed": p.profile_completed,
        "consent": {"version": consent.consent_version, "given": consent.created_at.isoformat(),
                    "withdrawn": consent.withdrawn_at.isoformat() if consent.withdrawn_at else None,
                    "anonymised_use": (consent.items or {}).get("anonymised_use")} if consent else None,
        "sessions_total": len(sessions),
        "baseline_done": any(s.kind == "baseline" and s.status == "analysed" for s in sessions),
        "paragraphs_done": sum(1 for s in sessions if s.kind == "paragraph" and s.status in ("analysed", "submitted", "processing")),
        "created_at": p.created_at.isoformat(),
    }


@router.get("/participants")
def participants(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    audit(db, user, "list_participants")
    return [_participant_row(db, p) for p in db.query(Participant).order_by(Participant.id).all()]


@router.get("/participants/{code}")
def participant_detail(code: str, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    p = db.query(Participant).filter_by(code=code).first()
    if not p:
        raise HTTPException(404, "Participant not found")
    audit(db, user, "view_participant", code=code)
    sessions = [{
        "uid": s.uid, "task": s.task.title, "kind": s.kind, "status": s.status,
        "started_at": s.started_at.isoformat(), "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "quality_issues": db.query(DataQualityRecord).filter_by(session_id=s.id, passed=False).count(),
    } for s in sorted(p.sessions, key=lambda s: s.started_at)]
    return {**_participant_row(db, p), "sessions": sessions}


class ParticipantPatch(BaseModel):
    group_label: str | None = Field(default=None, max_length=80)


@router.patch("/participants/{code}")
def patch_participant(code: str, body: ParticipantPatch, user: User = Depends(require_researcher),
                      db: Session = Depends(get_db)):
    p = db.query(Participant).filter_by(code=code).first()
    if not p:
        raise HTTPException(404, "Participant not found")
    p.group_label = body.group_label
    db.commit()
    audit(db, user, "update_participant", code=code)
    return {"ok": True}


@router.delete("/participants/{code}")
def delete_participant(code: str, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Erase a participant's research data (e.g. withdrawal with deletion request)."""
    p = db.query(Participant).filter_by(code=code).first()
    if not p:
        raise HTTPException(404, "Participant not found")
    db.delete(p)
    db.commit()
    audit(db, user, "delete_participant", code=code)
    return {"ok": True}


# ---------------------------------------------------------------- tasks
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    task_type: str = Field(pattern="^(baseline|paragraph)$")
    prompt: str = Field(min_length=1, max_length=20000)
    instructions: str = Field(default="", max_length=20000)
    min_words: int = Field(default=0, ge=0)
    max_words: int | None = Field(default=None, ge=1)
    time_limit_sec: int | None = Field(default=None, ge=10)
    allow_paste: bool = False
    allow_repeat: bool = False
    is_active: bool = True
    sort_order: int = 0


def _task_out(t: WritingTask, db: Session) -> dict:
    return {**{c: getattr(t, c) for c in TaskIn.model_fields}, "id": t.id,
            "sessions": db.query(WritingSession).filter_by(task_id=t.id).count()}


@router.get("/tasks")
def tasks(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    return [_task_out(t, db) for t in db.query(WritingTask).order_by(WritingTask.sort_order, WritingTask.id).all()]


@router.post("/tasks")
def create_task(body: TaskIn, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    t = WritingTask(**body.model_dump())
    db.add(t)
    db.commit()
    audit(db, user, "create_task", task_id=t.id)
    return _task_out(t, db)


@router.put("/tasks/{task_id}")
def update_task(task_id: int, body: TaskIn, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    t = db.get(WritingTask, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    db.commit()
    audit(db, user, "update_task", task_id=t.id)
    return _task_out(t, db)


# ---------------------------------------------------------------- sessions & reanalysis
@router.get("/sessions")
def sessions(user: User = Depends(require_researcher), db: Session = Depends(get_db),
             status: str | None = None, task_id: int | None = None):
    q = db.query(WritingSession)
    if status:
        q = q.filter_by(status=status)
    if task_id:
        q = q.filter_by(task_id=task_id)
    out = []
    for s in q.order_by(WritingSession.started_at.desc()).limit(1000).all():
        ar = db.query(AnalysisResult).filter_by(session_id=s.id).first()
        out.append({
            "uid": s.uid, "participant_code": s.participant.code, "task": s.task.title, "kind": s.kind,
            "status": s.status, "analysis_status": ar.status if ar else None,
            "analysis_version": ar.analysis_version if ar else None, "error": ar.error if ar else None,
            "started_at": s.started_at.isoformat(), "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            "events": db.query(KeystrokeEvent).filter_by(session_id=s.id).count(),
            "quality_issues": db.query(DataQualityRecord).filter_by(session_id=s.id, passed=False).count(),
        })
    return out


@router.get("/sessions/{uid}/report")
def session_report(uid: str, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    ws = db.query(WritingSession).filter_by(uid=uid).first()
    if not ws:
        raise HTTPException(404, "Session not found")
    audit(db, user, "view_report", session=uid)
    rep = build_report(db, ws)
    rep["logs"] = [{"level": lg.level, "message": lg.message, "at": lg.created_at.isoformat()}
                   for lg in db.query(ProcessingLog).filter_by(session_id=ws.id).order_by(ProcessingLog.id).all()]
    return rep


@router.post("/sessions/{uid}/reanalyse")
def reanalyse(uid: str, bg: BackgroundTasks, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    ws = db.query(WritingSession).filter_by(uid=uid).first()
    if not ws or ws.status in ("in_progress", "abandoned"):
        raise HTTPException(400, "Session cannot be analysed")
    if settings.SYNC_ANALYSIS:
        run_analysis(ws.id)
    else:
        bg.add_task(run_analysis, ws.id)
    audit(db, user, "reanalyse", session=uid)
    return {"queued": 1}


@router.post("/reanalyse-all")
def reanalyse_all(bg: BackgroundTasks, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    ids = [s.id for s in db.query(WritingSession).filter(
        WritingSession.status.in_(["submitted", "processing", "analysed", "failed"])).all()]

    def run_all():
        for i in ids:
            run_analysis(i)
    if settings.SYNC_ANALYSIS:
        run_all()
    else:
        bg.add_task(run_all)
    audit(db, user, "reanalyse_all", n=len(ids))
    return {"queued": len(ids)}


@router.post("/sessions/{uid}/abandon")
def abandon(uid: str, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    ws = db.query(WritingSession).filter_by(uid=uid).first()
    if not ws or ws.status != "in_progress":
        raise HTTPException(400, "Only in-progress sessions can be marked abandoned")
    ws.status = "abandoned"
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- features & statistics
def feature_rows(db: Session, task_id: int | None = None) -> list[dict]:
    q = db.query(WritingSession).filter_by(status="analysed", kind="paragraph")
    if task_id:
        q = q.filter_by(task_id=task_id)
    rows = []
    for s in q.all():
        p = s.participant
        if p.status == "withdrawn":
            continue
        ar = db.query(AnalysisResult).filter_by(session_id=s.id).first()
        feats = (ar.combined or {}).get("features") if ar else None
        if not feats:
            continue
        rows.append({"session_uid": s.uid, "task_id": s.task_id, "task": s.task.title,
                     **{b: (p.code if b == "participant_code" else getattr(p, b)) for b in BACKGROUND},
                     **feats})
    return rows


def feature_keys() -> list[str]:
    return list(flat_features({}, {}, {"fluency": {}, "linguistic_complexity": {}}).keys())


@router.get("/features")
def features(user: User = Depends(require_researcher), db: Session = Depends(get_db), task_id: int | None = None):
    audit(db, user, "view_features")
    return {"keys": feature_keys(), "background": BACKGROUND, "rows": feature_rows(db, task_id)}


@router.get("/stats/descriptives")
def stat_desc(user: User = Depends(require_researcher), db: Session = Depends(get_db), task_id: int | None = None):
    return stats.descriptives(feature_rows(db, task_id), feature_keys())


@router.get("/stats/correlations")
def stat_corr(user: User = Depends(require_researcher), db: Session = Depends(get_db),
              method: str = Query("pearson", pattern="^(pearson|spearman)$"), task_id: int | None = None,
              keys: str | None = None):
    k = [x for x in keys.split(",") if x] if keys else feature_keys()
    return stats.correlation_matrix(feature_rows(db, task_id), k, method)


@router.get("/stats/relationships")
def stat_rel(user: User = Depends(require_researcher), db: Session = Depends(get_db),
             method: str = Query("pearson", pattern="^(pearson|spearman)$"), task_id: int | None = None):
    rows = feature_rows(db, task_id)
    out = []
    for x, y, label in RELATIONSHIPS:
        c = stats.correlate([r.get(x) for r in rows], [r.get(y) for r in rows], method)
        out.append({"label": label, "x": x, "y": y, **c,
                    "points": [[r.get(x), r.get(y)] for r in rows if r.get(x) is not None and r.get(y) is not None]})
    return {"method": method, "relationships": out,
            "note": "Correlations are exploratory and do not imply causation; interpret with sample size in mind."}


@router.get("/stats/groups")
def stat_groups(user: User = Depends(require_researcher), db: Session = Depends(get_db),
                by: str = Query("group_label"), task_id: int | None = None):
    if by not in BACKGROUND:
        raise HTTPException(400, f"Group by one of {BACKGROUND}")
    return stats.group_comparison(feature_rows(db, task_id), by, feature_keys())


@router.get("/stats/clusters")
def stat_clusters(user: User = Depends(require_researcher), db: Session = Depends(get_db),
                  k: int = Query(3, ge=2, le=8), task_id: int | None = None, keys: str | None = None):
    feats = [x for x in keys.split(",") if x] if keys else feature_keys()
    return stats.cluster(feature_rows(db, task_id), feats, k)


# ---------------------------------------------------------------- exports
def _rows_for(db: Session, dataset: str) -> list[dict]:
    if dataset == "participants":
        return [{k: v for k, v in _participant_row(db, p).items() if k != "consent"}
                for p in db.query(Participant).all()]
    if dataset == "features":
        return feature_rows(db)
    if dataset == "sessions":
        return _session_rows(db)
    if dataset == "keystrokes":
        q = (db.query(KeystrokeEvent, WritingSession).join(WritingSession, KeystrokeEvent.session_id == WritingSession.id)
             .order_by(KeystrokeEvent.session_id, KeystrokeEvent.seq))
        return [{"session_uid": s.uid, "participant_code": s.participant.code, "seq": e.seq, "type": e.event_type,
                 "key": e.key, "code": e.code, "t_ms": e.t, "wall_ms": e.wall_ms, "repeat": e.repeat,
                 "input_type": e.input_type, "pos": e.sel_start, "inserted": e.data, "removed": e.removed,
                 "text_len": e.text_len} for e, s in q.yield_per(2000)]
    if dataset == "texts":
        q = db.query(SubmittedText, WritingSession).join(WritingSession).filter(SubmittedText.is_final.is_(True))
        return [{"session_uid": s.uid, "participant_code": s.participant.code, "task": s.task.title,
                 "text": t.text, "submitted_at": t.created_at.isoformat()} for t, s in q.all()]
    if dataset in ("typing", "linguistic"):
        model = TypingMetrics if dataset == "typing" else LinguisticMetrics
        out = []
        for m, s in db.query(model, WritingSession).join(WritingSession).all():
            flat = {"session_uid": s.uid, "participant_code": s.participant.code, "analysis_version": m.analysis_version}
            _flatten(m.metrics, "", flat)
            out.append(flat)
        return out
    if dataset == "external":
        return [{"session_uid": s.uid, "participant_code": s.participant.code, "tool": e.tool, "source": e.source,
                 **{k: v for k, v in (e.metrics or {}).items() if not isinstance(v, (dict, list))}}
                for e, s in db.query(ExternalToolResult, WritingSession).join(WritingSession).all()]
    if dataset == "quality":
        return [{"session_uid": s.uid, "participant_code": s.participant.code, "check": q.check, "passed": q.passed,
                 "severity": q.severity, "details": str(q.details)}
                for q, s in db.query(DataQualityRecord, WritingSession).join(WritingSession).all()]
    raise HTTPException(404, "Unknown dataset")


def _session_rows(db: Session) -> list[dict]:
    out = []
    for s in db.query(WritingSession).all():
        out.append({"session_uid": s.uid, "participant_code": s.participant.code, "task_id": s.task_id,
                    "task": s.task.title, "kind": s.kind, "status": s.status, "started_at": s.started_at.isoformat(),
                    "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
                    "resume_count": s.resume_count, "focus_losses": s.focus_losses})
    return out


def _flatten(obj, prefix: str, out: dict, depth: int = 0):
    if isinstance(obj, dict) and depth < 4:
        for k, v in obj.items():
            if k in ("errors", "per_sentence", "similarity_matrix", "series"):
                continue
            _flatten(v, f"{prefix}{k}.", out, depth + 1)
    elif isinstance(obj, list):
        if all(not isinstance(x, (dict, list)) for x in obj) and len(obj) <= 20:
            out[prefix.rstrip(".")] = "|".join(str(x) for x in obj)
    else:
        out[prefix.rstrip(".")] = obj


EXPORTABLE = ["participants", "sessions", "features", "keystrokes", "texts", "typing", "linguistic", "external", "quality"]


@router.get("/export/datasets")
def export_list(user: User = Depends(require_researcher)):
    return EXPORTABLE


@router.get("/export/{dataset}.csv")
def export_csv(dataset: str, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    rows = _rows_for(db, dataset)
    audit(db, user, "export", dataset=dataset, format="csv", rows=len(rows))
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols or ["empty"])
    w.writeheader()
    w.writerows(rows)
    stamp = datetime.now().strftime("%Y%m%d")
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="enablid_{dataset}_{stamp}.csv"'})


@router.get("/export/workbook.xlsx")
def export_xlsx(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    try:
        from openpyxl import Workbook
    except ImportError:
        raise HTTPException(501, "Install openpyxl for Excel export")
    wb = Workbook()
    wb.remove(wb.active)
    for ds in ["participants", "sessions", "features", "typing", "linguistic", "external", "quality"]:
        rows = _rows_for(db, ds)
        ws = wb.create_sheet(ds)
        cols: list[str] = []
        for r in rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
        ws.append(cols)
        for r in rows:
            ws.append([v if isinstance(v, (int, float, str, type(None))) else str(v) for v in (r.get(c) for c in cols)])
    buf = io.BytesIO()
    wb.save(buf)
    audit(db, user, "export", dataset="workbook", format="xlsx")
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="enablid_research_data.xlsx"'})


@router.get("/export/texts.zip")
def export_texts_zip(user: User = Depends(require_researcher), db: Session = Depends(get_db),
                     task_id: int | None = None):
    """Plain-text files named <session_uid>.txt - the input format for TAACO/TAALES/TAASSC/GAMET."""
    q = db.query(SubmittedText, WritingSession).join(WritingSession).filter(
        SubmittedText.is_final.is_(True), WritingSession.kind == "paragraph")
    if task_id:
        q = q.filter(WritingSession.task_id == task_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        n = 0
        for t, s in q.all():
            z.writestr(f"{s.uid}.txt", t.text)
            n += 1
    audit(db, user, "export", dataset="texts_zip", rows=n)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="enablid_texts.zip"'})


# ---------------------------------------------------------------- external tools
def _import_tool(db: Session, tool: str, content: str) -> dict:
    parsed = parse_tool_csv(content)
    matched = 0
    for uid, metrics in parsed.items():
        s = db.query(WritingSession).filter_by(uid=uid).first()
        if not s:
            continue
        row = db.query(ExternalToolResult).filter_by(session_id=s.id, tool=tool).first()
        if row is None:
            db.add(ExternalToolResult(session_id=s.id, tool=tool, source="imported_csv", metrics=metrics))
        else:
            row.source, row.metrics = "imported_csv", metrics
        db.add(ProcessingLog(session_id=s.id, message=f"{tool} results imported ({len(metrics)} indices)"))
        matched += 1
    db.commit()
    return {"tool": tool, "rows": len(parsed), "matched_sessions": matched}


@router.post("/external/{tool}")
async def import_external(tool: str, file: UploadFile = File(...), user: User = Depends(require_researcher),
                          db: Session = Depends(get_db)):
    tool = tool.upper()
    if tool not in TOOLS:
        raise HTTPException(400, f"Tool must be one of {TOOLS}")
    content = (await file.read()).decode("utf-8", errors="replace")
    res = _import_tool(db, tool, content)
    audit(db, user, "import_external", **res)
    return res


@router.post("/external-rescan")
def rescan_external(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    results = []
    for tool in TOOLS:
        folder = settings.EXTERNAL_TOOLS_DIR / tool
        if folder.exists():
            for f in folder.glob("*.csv"):
                results.append(_import_tool(db, tool, f.read_text(encoding="utf-8", errors="replace")))
    return results


# ---------------------------------------------------------------- research reports
class ReportIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    task_id: int | None = None
    method: str = Field(default="pearson", pattern="^(pearson|spearman)$")
    k: int = Field(default=3, ge=2, le=8)
    group_by: str = "group_label"


@router.post("/reports")
def create_report(body: ReportIn, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    rows = feature_rows(db, body.task_id)
    keys = feature_keys()
    content = {
        "n_sessions": len(rows),
        "n_participants": len({r["participant_code"] for r in rows}),
        "descriptives": stats.descriptives(rows, keys),
        "relationships": [{"label": label, "x": x, "y": y,
                           **stats.correlate([r.get(x) for r in rows], [r.get(y) for r in rows], body.method)}
                          for x, y, label in RELATIONSHIPS],
        "groups": stats.group_comparison(rows, body.group_by, keys) if body.group_by in BACKGROUND else None,
        "clusters": stats.cluster(rows, keys, body.k),
        "analysis_version": ANALYSIS_VERSION,
    }
    rep = ResearchReport(title=body.title, created_by=user.id, params=body.model_dump(), content=content)
    db.add(rep)
    db.commit()
    audit(db, user, "create_report", report_id=rep.id)
    return {"id": rep.id}


@router.get("/reports")
def list_reports(user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    return [{"id": r.id, "title": r.title, "params": r.params, "created_at": r.created_at.isoformat(),
             "n_sessions": (r.content or {}).get("n_sessions")}
            for r in db.query(ResearchReport).order_by(ResearchReport.id.desc()).all()]


@router.get("/reports/{rid}")
def get_report(rid: int, user: User = Depends(require_researcher), db: Session = Depends(get_db)):
    r = db.get(ResearchReport, rid)
    if not r:
        raise HTTPException(404, "Report not found")
    return {"id": r.id, "title": r.title, "params": r.params, "content": r.content, "created_at": r.created_at.isoformat()}


# ---------------------------------------------------------------- admin
class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=10, max_length=200)
    role: str = Field(pattern="^(researcher|admin)$")


@router.post("/users")
def create_staff(body: UserIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "User exists")
    u = User(email=email, password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.commit()
    audit(db, user, "create_staff", role=body.role)
    return {"id": u.id, "email": u.email, "role": u.role}


@router.get("/users")
def list_staff(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": u.id, "email": u.email, "role": u.role, "active": u.is_active}
            for u in db.query(User).filter(User.role.in_(["researcher", "admin"])).all()]


class InviteIn(BaseModel):
    role: str = Field(default="researcher", pattern="^(researcher|admin)$")
    label: str | None = Field(default=None, max_length=100)


@router.post("/invites")
def new_invite(body: InviteIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    inv, token = create_invite(db, body.role, body.label, user.id)
    audit(db, user, "create_invite", role=body.role, invite_id=inv.id)
    return {"id": inv.id, "path": f"/invite?token={token}", "expires_at": inv.expires_at.isoformat()}


@router.get("/invites")
def list_invites(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": i.id, "role": i.role, "label": i.label, "created_at": i.created_at.isoformat(),
             "expires_at": i.expires_at.isoformat(), "used": bool(i.used_at)}
            for i in db.query(StaffInvite).order_by(StaffInvite.id.desc()).limit(100).all()]


@router.get("/audit")
def audit_log(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"at": a.created_at.isoformat(), "user_id": a.user_id, "action": a.action, "details": a.details}
            for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(500).all()]


@router.get("/logs")
def processing_logs(user: User = Depends(require_researcher), db: Session = Depends(get_db),
                    level: str | None = None):
    q = db.query(ProcessingLog)
    if level:
        q = q.filter_by(level=level)
    return [{"at": lg.created_at.isoformat(), "level": lg.level, "message": lg.message[:2000],
             "session_id": lg.session_id} for lg in q.order_by(ProcessingLog.id.desc()).limit(300).all()]
