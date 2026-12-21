"""Orchestrates analysis of one writing session from stored raw data.

Raw data (KeystrokeEvent, SubmittedText) is never modified here; every output
table is upserted, so running the pipeline again recalculates everything with
the current ``ANALYSIS_VERSION``.
"""
from __future__ import annotations

import logging
import traceback

from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import (
    AnalysisResult, BaselineResult, DataQualityRecord, ExternalToolResult, KeystrokeEvent, LinguisticMetrics,
    ProcessingLog, PsycholinguisticMetrics, SubmittedText, TypingMetrics, WritingProfile, WritingSession, utcnow,
)
from . import text as T
from .combined import build_profile, derived_indicators, flat_features
from .external import internal_equivalents
from .integrity import integrity_checks
from .keystroke import analyse_baseline, analyse_keystrokes
from .registry import ANALYSIS_VERSION, text_analysers
from .validation import quality_checks

log = logging.getLogger("enablid.pipeline")


def event_dicts(db: Session, session_id: int) -> list[dict]:
    rows = db.query(KeystrokeEvent).filter_by(session_id=session_id).order_by(KeystrokeEvent.seq).all()
    return [{
        "seq": r.seq, "type": r.event_type, "key": r.key, "code": r.code, "t": r.t, "repeat": r.repeat,
        "input_type": r.input_type, "data": r.data, "removed": r.removed, "sel_start": r.sel_start,
        "text_len": r.text_len,
    } for r in rows]


def final_text(db: Session, session_id: int) -> str:
    row = (db.query(SubmittedText).filter_by(session_id=session_id, is_final=True)
           .order_by(SubmittedText.id.desc()).first())
    return row.text if row else ""


def _upsert(db: Session, model, session_id: int, **values):
    row = db.query(model).filter_by(session_id=session_id).first()
    if row is None:
        row = model(session_id=session_id, **values)
        db.add(row)
    else:
        for k, v in values.items():
            setattr(row, k, v)
    return row


def _log(db: Session, session_id: int, message: str, level: str = "info"):
    db.add(ProcessingLog(session_id=session_id, level=level, message=message))
    db.commit()


def analyse_text(text: str, prompt: str | None) -> dict:
    out = {}
    for name, fn in text_analysers().items():
        try:
            out[name] = fn(text, prompt)
        except Exception as exc:  # one failing analyser must not sink the others
            out[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def latest_baseline(db: Session, participant_id: int) -> dict | None:
    row = (db.query(BaselineResult).filter_by(participant_id=participant_id)
           .order_by(BaselineResult.id.desc()).first())
    return row.metrics if row else None


def run_analysis(session_id: int) -> None:
    db = SessionLocal()
    try:
        _run(db, session_id)
    finally:
        db.close()


def _run(db: Session, session_id: int) -> None:
    ws = db.get(WritingSession, session_id)
    if ws is None:
        return
    result = _upsert(db, AnalysisResult, session_id, status="running", started_at=utcnow(), error=None,
                     analysis_version=ANALYSIS_VERSION)
    result.attempts = (result.attempts or 0) + 1
    ws.status = "processing"
    db.commit()
    _log(db, session_id, f"Analysis v{ANALYSIS_VERSION} started (attempt {result.attempts})")
    try:
        events = event_dicts(db, session_id)
        text = final_text(db, session_id)
        task = ws.task

        if ws.kind == "baseline":
            metrics = analyse_baseline(events, task.prompt, text)
            _upsert(db, BaselineResult, session_id, participant_id=ws.participant_id, metrics=metrics,
                    analysis_version=ANALYSIS_VERSION)
            typing, series = analyse_keystrokes(events, text)
            _upsert(db, TypingMetrics, session_id, metrics=typing, series=series, analysis_version=ANALYSIS_VERSION)
            result.combined = {"baseline": metrics}
        else:
            typing, series = analyse_keystrokes(events, text)
            _upsert(db, TypingMetrics, session_id, metrics=typing, series=series, analysis_version=ANALYSIS_VERSION)
            _log(db, session_id, f"Keystroke analysis done ({len(events)} events)")

            ling = analyse_text(text, task.prompt)
            _upsert(db, LinguisticMetrics, session_id, metrics=ling, analysis_version=ANALYSIS_VERSION)
            psy = T.psycholinguistic(text)
            _upsert(db, PsycholinguisticMetrics, session_id, metrics=psy, analysis_version=ANALYSIS_VERSION)
            _log(db, session_id, "Linguistic and psycholinguistic analysis done")

            for tool, vals in internal_equivalents(ling).items():
                existing = db.query(ExternalToolResult).filter_by(session_id=session_id, tool=tool).first()
                if existing is None:
                    db.add(ExternalToolResult(session_id=session_id, tool=tool, source="internal_approximation", metrics=vals))
                elif existing.source == "internal_approximation":
                    existing.metrics = vals

            baseline = latest_baseline(db, ws.participant_id)
            derived = derived_indicators(typing, ling, baseline)
            features = flat_features(typing, ling, derived)
            profile = build_profile(ws.participant.code, task.title, typing, ling, derived, series, baseline)
            _upsert(db, WritingProfile, session_id, participant_id=ws.participant_id, profile=profile,
                    analysis_version=ANALYSIS_VERSION)
            integ = integrity_checks(events, text, task.prompt if ws.kind == "summary" else None, typing)
            n = integ["numbers"]
            features.update({"check_paste_attempts": n["paste_attempts"], "check_time_away_s": n["time_away_s"],
                             "check_big_insert_pct": n["big_insert_pct"], "check_keys_per_char": n["keys_per_char"],
                             "check_copied_run_words": n["longest_copied_run_words"]})
            result.combined = {"derived": derived, "features": features, "integrity": integ}

        # data quality
        db.query(DataQualityRecord).filter_by(session_id=session_id).delete()
        typing_for_q = db.query(TypingMetrics).filter_by(session_id=session_id).first()
        for c in quality_checks(events, text, task.min_words or 0, typing_for_q.metrics if typing_for_q else None):
            db.add(DataQualityRecord(session_id=session_id, **c))

        result.status = "done"
        result.finished_at = utcnow()
        ws.status = "analysed"
        db.commit()
        _log(db, session_id, "Analysis completed")
    except Exception as exc:
        db.rollback()
        result = db.query(AnalysisResult).filter_by(session_id=session_id).first()
        result.status = "failed"
        result.error = f"{type(exc).__name__}: {exc}"
        result.finished_at = utcnow()
        ws = db.get(WritingSession, session_id)
        ws.status = "failed"
        db.commit()
        _log(db, session_id, "Analysis failed: " + traceback.format_exc(limit=5), level="error")
        log.exception("analysis failed for session %s", session_id)
