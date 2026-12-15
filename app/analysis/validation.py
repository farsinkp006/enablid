"""Data-quality checks run before (and alongside) analysis."""
from __future__ import annotations

from ..config import settings


def quality_checks(events: list[dict], text: str, task_min_words: int, typing_metrics: dict | None) -> list[dict]:
    checks: list[dict] = []

    def add(name, passed, severity="warning", **details):
        checks.append({"check": name, "passed": bool(passed), "severity": severity, "details": details})

    add("events_present", len(events) > 0, "error", n_events=len(events))
    seqs = sorted(e["seq"] for e in events)
    gaps = [b for a, b in zip(seqs, seqs[1:]) if b != a + 1]
    add("event_sequence_complete", not gaps, "warning", missing_after=gaps[:20], n_gaps=len(gaps))
    ts = [e["t"] for e in sorted(events, key=lambda e: e["seq"])]
    non_mono = sum(1 for a, b in zip(ts, ts[1:]) if b < a - 1)
    add("timestamps_monotonic", non_mono == 0, "warning", violations=non_mono)
    kd = sum(1 for e in events if e["type"] == "keydown")
    ku = sum(1 for e in events if e["type"] == "keyup")
    add("keydown_keyup_balance", abs(kd - ku) <= max(5, 0.05 * kd), "info", keydown=kd, keyup=ku)
    inserted = sum(len(e.get("data") or "") for e in events if e["type"] == "input")
    add("keystrokes_cover_text", kd >= 0.5 * inserted, "warning", keydowns=kd, inserted_chars=inserted,
        note="Text entered without key presses (dictation, IME, autofill or automation) has no timing data")
    long_gaps = [round((b - a) / 1000, 1) for a, b in zip(ts, ts[1:]) if b - a >= settings.INACTIVITY_FLAG_MS]
    add("no_long_inactivity", not long_gaps, "warning", inactive_periods_s=long_gaps[:20])
    n_words = len(text.split())
    add("text_not_empty", n_words > 0, "error", words=n_words)
    add("meets_min_words", n_words >= task_min_words, "warning", words=n_words, min_words=task_min_words)
    pasted = sum(len(e.get("data") or "") for e in events if e["type"] == "input" and "paste" in (e.get("input_type") or ""))
    add("little_pasted_text", pasted <= 0.1 * max(1, len(text)), "warning", pasted_chars=pasted)
    if typing_metrics and "integrity" in typing_metrics:
        match = typing_metrics["integrity"].get("replayed_text_matches_submission")
        add("raw_events_reproduce_text", match is not False, "warning", match=match)
    return checks
