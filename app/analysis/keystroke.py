"""Writing-process (keystroke dynamics) analysis.

Input is the raw, ordered event log recorded by ``static/js/recorder.js``:

* ``keydown`` / ``keyup`` - key, code, t (ms since task start, monotonic), repeat
* ``input``  - a text change, as computed by diffing the textarea value:
               pos (``sel_start``), ``removed`` text, inserted ``data``, input_type
* ``resume`` - page reloaded / session resumed (breaks timing chains)
* ``focus`` / ``blur`` / ``paste``

From the ``input`` events the full text history is replayed, which lets us
locate each pause (start, between sentences, between words, within word, before
a revision), detect revisions away from the leading edge, and verify that the
reconstructed text equals the submitted text.
"""
from __future__ import annotations

import re
import statistics as st
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..config import settings

MODIFIERS = {"Shift", "Control", "Alt", "Meta", "CapsLock", "AltGraph", "Fn", "OS", "Dead", "Unidentified", "Process"}
NAV_KEYS = {"ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"}
DELETE_KEYS = {"Backspace", "Delete"}
SENT_END = re.compile(r"[.!?][\"'”’)]*\s*$")
WINDOW_MS = 10_000


def _r(x, n=2):
    return None if x is None else round(float(x), n)


def describe(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": None, "median": None, "sd": None, "min": None, "max": None}
    return {
        "n": len(values),
        "mean": _r(st.fmean(values)),
        "median": _r(st.median(values)),
        "sd": _r(st.stdev(values)) if len(values) > 1 else 0.0,
        "min": _r(min(values)),
        "max": _r(max(values)),
    }


def histogram(values: list[float], edges: list[float]) -> dict:
    counts = [0] * (len(edges))
    for v in values:
        for i in range(len(edges) - 1, -1, -1):
            if v >= edges[i]:
                counts[i] += 1
                break
    labels = [f"{int(edges[i])}-{int(edges[i + 1])}" for i in range(len(edges) - 1)] + [f"{int(edges[-1])}+"]
    return {"labels": labels, "counts": counts}


@dataclass
class Burst:
    start_t: float
    end_t: float = 0.0
    chars: int = 0
    words: int = 0
    end_reason: str = "pause"  # pause | revision | end


@dataclass
class _State:
    text: str = ""
    history: list = field(default_factory=list)


def _is_letter(e: dict) -> bool:
    k = e.get("key") or ""
    return len(k) == 1 and k.isalpha()


def _classify_location(text: str, pos: int, is_deletion: bool, inserted: str = "") -> str:
    if is_deletion:
        return "before_revision"
    before = text[:pos]
    first = inserted[:1]
    if first and before and before[-1].isalnum() and not first.isalnum() and pos >= len(text.rstrip()):
        # pause right before finishing a word (typing the space / punctuation that ends it)
        return "between_sentences" if first in ".!?" else "between_words"
    if not before.strip():
        return "task_start"
    if pos < len(text.rstrip()):
        return "mid_text_insertion"
    if SENT_END.search(before) or before.endswith("\n"):
        return "between_sentences"
    if before[-1].isspace() or not before[-1].isalnum():
        return "between_words"
    return "within_word"


def analyse_keystrokes(events: list[dict], final_text: str | None = None) -> tuple[dict, dict]:
    """Return ``(metrics, series)`` for one writing session."""
    events = sorted(events, key=lambda e: e["seq"])
    if not events:
        return {"error": "no events recorded"}, {}

    T = settings
    keydowns = [e for e in events if e["type"] == "keydown" and not e.get("repeat")]
    keyups = [e for e in events if e["type"] == "keyup"]
    inputs = [e for e in events if e["type"] == "input"]
    resumes = [e for e in events if e["type"] == "resume"]
    pastes = [e for e in events if e["type"] == "paste"]
    blurs = [e for e in events if e["type"] == "blur"]

    resume_ts = sorted(e["t"] for e in resumes)
    total_time = max(e["t"] for e in events)
    char_keydowns = [e for e in keydowns if e.get("key") not in MODIFIERS]

    # ---------------- dwell time (keydown -> matching keyup) ----------------
    pending: dict[str, list[float]] = defaultdict(list)
    dwell: list[float] = []
    for e in events:
        code = e.get("code") or e.get("key")
        if e["type"] == "keydown" and not e.get("repeat"):
            pending[code].append(e["t"])
        elif e["type"] == "keyup" and pending.get(code):
            d = e["t"] - pending[code].pop(0)
            if 0 <= d < 2000:
                dwell.append(d)

    # ---------------- inter-keystroke intervals ----------------
    def crosses_resume(a: float, b: float) -> bool:
        return any(a < r <= b for r in resume_ts)

    ikis: list[tuple[float, dict, dict]] = []
    for prev, cur in zip(char_keydowns, char_keydowns[1:]):
        if crosses_resume(prev["t"], cur["t"]):
            continue
        ikis.append((cur["t"] - prev["t"], prev, cur))
    iki_vals = [i[0] for i in ikis]
    iki_typing = [v for v in iki_vals if v < T.PAUSE_THRESHOLD_MS]

    # digraph latencies (letter -> letter)
    digraphs: dict[str, list[float]] = defaultdict(list)
    for v, a, b in ikis:
        ka, kb = a.get("key") or "", b.get("key") or ""
        if len(ka) == 1 and len(kb) == 1 and ka.isalpha() and kb.isalpha() and v < T.PAUSE_THRESHOLD_MS:
            digraphs[(ka + kb).lower()].append(v)
    top_digraphs = sorted(digraphs.items(), key=lambda kv: -len(kv[1]))[:12]

    # ---------------- replay text history ----------------
    text = ""
    inserted_chars = deleted_chars = replaced_chars = 0
    paste_chars = 0
    first_sentence_t = None
    revisions: list[dict] = []           # deletion / mid-text insertion operations
    product_series: list[tuple[float, int]] = [(0.0, 0)]
    input_before: list[tuple[float, str, int, bool, str]] = []  # (t, text_before, pos, is_deletion, inserted)
    sentences_touched: set[int] = set()
    words_edited = 0
    leading_edge_deletions = distant_deletions = mid_insertions = 0
    replay_mismatch = 0

    for e in inputs:
        pos = int(e.get("sel_start") or 0)
        removed = e.get("removed") or ""
        data = e.get("data") or ""
        if pos > len(text):
            replay_mismatch += 1
            pos = len(text)
        is_del = bool(removed) and not data
        input_before.append((e["t"], text, pos, is_del, data))
        at_edge = pos + len(removed) >= len(text.rstrip())
        it = e.get("input_type") or ""
        if removed and data:
            replaced_chars += len(removed)
        if removed:
            deleted_chars += len(removed)
            words_edited += max(1, len(re.findall(r"\w+", removed))) if not at_edge or len(removed) > 1 else 0
            if at_edge:
                leading_edge_deletions += 1
            else:
                distant_deletions += 1
                sentences_touched.add(len(re.findall(r"[.!?](\s|$)", text[:pos])))
            revisions.append({"t": e["t"], "kind": "deletion", "at_edge": at_edge, "n": len(removed)})
        if data:
            inserted_chars += len(data)
            if "paste" in it or "Drop" in it:
                paste_chars += len(data)
            if not at_edge and not removed:
                mid_insertions += 1
                sentences_touched.add(len(re.findall(r"[.!?](\s|$)", text[:pos])))
                revisions.append({"t": e["t"], "kind": "insertion", "at_edge": False, "n": len(data)})
        text = text[:pos] + data + text[pos + len(removed):]
        product_series.append((e["t"], len(text)))
        if first_sentence_t is None and re.search(r"\w+\W+\w+\W+\w+.*[.!?](\s|$)", text):
            first_sentence_t = e["t"]

    # ---------------- pauses ----------------
    def next_input_after(t: float):
        lo, hi = 0, len(input_before)
        while lo < hi:
            mid = (lo + hi) // 2
            if input_before[mid][0] < t:
                lo = mid + 1
            else:
                hi = mid
        return input_before[lo] if lo < len(input_before) else None

    pauses = []
    for v, prev, cur in ikis:
        if v >= T.PAUSE_THRESHOLD_MS:
            nxt = next_input_after(cur["t"])
            loc = "unknown"
            if cur.get("key") in DELETE_KEYS:
                loc = "before_revision"
            elif cur.get("key") in NAV_KEYS:
                loc = "before_navigation"
            elif nxt:
                loc = _classify_location(nxt[1], nxt[2], nxt[3], nxt[4])
            pauses.append({"t": cur["t"], "dur": v, "loc": loc})

    first_key_t = char_keydowns[0]["t"] if char_keydowns else None
    start_latency = first_key_t
    if start_latency is not None and start_latency >= T.PAUSE_THRESHOLD_MS:
        pauses.insert(0, {"t": first_key_t, "dur": start_latency, "loc": "task_start"})

    pause_durs = [p["dur"] for p in pauses]
    short_p = [d for d in pause_durs if d < T.LONG_PAUSE_MS]
    long_p = [d for d in pause_durs if d >= T.LONG_PAUSE_MS]
    by_loc: dict[str, list[float]] = defaultdict(list)
    for p in pauses:
        by_loc[p["loc"]].append(p["dur"])
    inactive = sum(pause_durs)

    # Word-level timing: IKI before the first letter of each word vs. that word's length
    word_onsets: list[dict] = []
    if final_text is not None or inputs:
        for idx, (t0, before, pos, is_del, _ins) in enumerate(input_before):
            if is_del or pos < len(before):
                continue
            ev = inputs[idx]
            d = ev.get("data") or ""
            if len(d) != 1 or not d.isalpha() or (before and before[-1].isalnum()):
                continue
            # collect the word typed from here on
            w = d
            for j in range(idx + 1, min(idx + 40, len(inputs))):
                dj = inputs[j].get("data") or ""
                if inputs[j].get("removed") or len(dj) != 1 or not (dj.isalpha() or dj in "'’-"):
                    break
                w += dj
            # the IKI that ended at this keystroke
            iki = next((v for v, _a, b in ikis if abs(b["t"] - t0) < 50), None)
            if iki is not None:
                word_onsets.append({"word_len": len(w), "iki": iki})

    long_word_pauses = [o["iki"] for o in word_onsets if o["word_len"] >= 7]
    short_word_pauses = [o["iki"] for o in word_onsets if o["word_len"] <= 4]

    # ---------------- bursts ----------------
    bursts: list[Burst] = []
    cur_b: Burst | None = None
    last_t = None
    for e in inputs:
        gap = (e["t"] - last_t) if last_t is not None else 0
        removed, data = e.get("removed") or "", e.get("data") or ""
        if cur_b is None or gap >= T.PAUSE_THRESHOLD_MS or crosses_resume(last_t or 0, e["t"]):
            if cur_b and cur_b.chars:
                cur_b.end_reason = "pause"
                bursts.append(cur_b)
            cur_b = Burst(start_t=e["t"])
        if removed and not data:
            if cur_b.chars:
                cur_b.end_reason = "revision"
                cur_b.end_t = e["t"]
                bursts.append(cur_b)
            cur_b = Burst(start_t=e["t"])
        elif data:
            cur_b.chars += len(data)
            cur_b.words += len(re.findall(r"\s+", data))
            cur_b.end_t = e["t"]
        last_t = e["t"]
    if cur_b and cur_b.chars:
        cur_b.end_reason = "end"
        bursts.append(cur_b)
    burst_chars = [b.chars for b in bursts]
    burst_words = [max(b.words, 0) for b in bursts]

    # ---------------- editing time & mode switching ----------------
    edit_time = 0.0
    mode_switches = 0
    mode = None
    prev_kd = None
    for e in char_keydowns:
        k = e.get("key")
        m = "edit" if (k in DELETE_KEYS or k in NAV_KEYS) else "write"
        if prev_kd is not None and m == "edit":
            gap = e["t"] - prev_kd["t"]
            if gap < T.LONG_PAUSE_MS * 6:
                edit_time += gap
        if mode and m != mode:
            mode_switches += 1
        mode, prev_kd = m, e

    # early vs late revisions (halves of session time)
    half = total_time / 2 if total_time else 0
    early_rev = sum(1 for r in revisions if r["t"] <= half)
    late_rev = len(revisions) - early_rev
    # count deletion "episodes" (runs of consecutive deletion events)
    episodes = replacements = 0
    in_ep = False
    for e in inputs:
        is_del = bool(e.get("removed")) and not e.get("data")
        if is_del and not in_ep:
            episodes += 1
        if e.get("removed") and e.get("data"):
            replacements += 1  # typing over a selection
        in_ep = is_del
    editing_ops = episodes + mid_insertions + replacements

    # ---------------- speed over time ----------------
    n_windows = max(1, int(total_time // WINDOW_MS) + 1)
    win_chars = [0] * n_windows
    win_keys = [0] * n_windows
    for e in inputs:
        win_chars[min(n_windows - 1, int(e["t"] // WINDOW_MS))] += len(e.get("data") or "")
    for e in char_keydowns:
        win_keys[min(n_windows - 1, int(e["t"] // WINDOW_MS))] += 1
    win_cpm = [c * (60_000 / WINDOW_MS) for c in win_chars]
    active_cpm = [c for c in win_cpm if c > 0]

    # pause distribution across deciles of the task
    deciles = [0] * 10
    for p in pauses:
        idx = min(9, int(10 * p["t"] / total_time)) if total_time else 0
        deciles[idx] += 1

    final_len = len(final_text) if final_text is not None else len(text)
    final_words = len(re.findall(r"\b\w+\b", final_text if final_text is not None else text))
    minutes = total_time / 60_000 if total_time else 0
    active_ms = (char_keydowns[-1]["t"] - char_keydowns[0]["t"]) if len(char_keydowns) > 1 else 0
    active_min = active_ms / 60_000 if active_ms else 0

    total_keystrokes = len(char_keydowns)
    backspaces = sum(1 for e in char_keydowns if e.get("key") == "Backspace")
    deletes = sum(1 for e in char_keydowns if e.get("key") == "Delete")
    within_word = [v for v, _a, _b in ikis if v < T.PAUSE_THRESHOLD_MS and _is_letter(_a) and _is_letter(_b)]
    cv = lambda xs:(st.stdev(xs) / st.fmean(xs)) if len(xs) > 1 and st.fmean(xs) else None  # noqa: E731

    metrics = {
        "basic": {
            "total_writing_time_ms": _r(total_time, 0),
            "active_writing_time_ms": _r(active_ms, 0),
            "time_before_start_ms": _r(start_latency, 0),
            "total_keystrokes": total_keystrokes,
            "total_events": len(events),
            "chars_per_minute": _r(final_len / minutes) if minutes else None,
            "keystrokes_per_minute": _r(total_keystrokes / minutes) if minutes else None,
            "words_per_minute": _r(final_words / minutes) if minutes else None,
            "active_words_per_minute": _r(final_words / active_min) if active_min else None,
            "process_cpm_mean": _r(st.fmean(active_cpm)) if active_cpm else None,
            "process_cpm_max": _r(max(active_cpm)) if active_cpm else None,
            "process_cpm_min": _r(min(active_cpm)) if active_cpm else None,
            "speed_variation_cv": _r(cv(active_cpm), 3),
            "final_text_length": final_len,
            "final_word_count": final_words,
        },
        "timing": {
            "iki_all": describe(iki_vals),
            "iki_typing": describe(iki_typing),  # excluding pauses >= threshold
            "dwell": describe(dwell),
            "iki_within_word_mean": _r(st.fmean(within_word)) if within_word else None,
            "iki_before_word_mean": _r(st.fmean([o["iki"] for o in word_onsets])) if word_onsets else None,
            "iki_before_long_words_mean": _r(st.fmean(long_word_pauses)) if long_word_pauses else None,
            "iki_before_short_words_mean": _r(st.fmean(short_word_pauses)) if short_word_pauses else None,
            "top_digraphs": [{"digraph": k, "n": len(v), "mean_ms": _r(st.fmean(v))} for k, v in top_digraphs],
        },
        "pauses": {
            "threshold_ms": T.PAUSE_THRESHOLD_MS,
            "long_threshold_ms": T.LONG_PAUSE_MS,
            "total_pauses": len(pauses),
            "short_pauses": len(short_p),
            "long_pauses": len(long_p),
            "mean_pause_ms": _r(st.fmean(pause_durs)) if pause_durs else None,
            "max_pause_ms": _r(max(pause_durs)) if pause_durs else None,
            "pause_frequency_per_min": _r(len(pauses) / minutes) if minutes else None,
            "pauses_per_100_words": _r(100 * len(pauses) / final_words) if final_words else None,
            "total_inactive_time_ms": _r(inactive, 0),
            "pause_time_pct": _r(100 * inactive / total_time) if total_time else None,
            "by_location": {k: {"count": len(v), "mean_ms": _r(st.fmean(v))} for k, v in by_loc.items()},
            "between_words_mean_ms": _r(st.fmean(by_loc["between_words"])) if by_loc.get("between_words") else None,
            "between_sentences_mean_ms": _r(st.fmean(by_loc["between_sentences"])) if by_loc.get("between_sentences") else None,
            "distribution_by_decile": deciles,
        },
        "bursts": {
            "count": len(bursts),
            "mean_chars": _r(st.fmean(burst_chars)) if burst_chars else None,
            "mean_words": _r(st.fmean(burst_words)) if burst_words else None,
            "longest_chars": max(burst_chars) if burst_chars else 0,
            "burst_length_cv": _r(cv(burst_chars), 3),
            "ending_in_pause": sum(1 for b in bursts if b.end_reason == "pause"),
            "ending_in_revision": sum(1 for b in bursts if b.end_reason == "revision"),
        },
        "revision": {
            "backspaces": backspaces,
            "delete_key_presses": deletes,
            "total_corrections": backspaces + deletes,
            "inserted_chars": inserted_chars,
            "deleted_chars": deleted_chars,
            "replaced_chars": replaced_chars,
            "pasted_chars": paste_chars,
            "editing_operations": editing_ops,
            "deletion_episodes": episodes,
            "selection_replacements": replacements,
            "leading_edge_deletions": leading_edge_deletions,  # immediate corrections
            "distant_deletions": distant_deletions,  # later revisions inside earlier text
            "mid_text_insertions": mid_insertions,
            "words_edited": words_edited,
            "sentences_revised": len(sentences_touched),
            "editing_time_ms": _r(edit_time, 0),
            "deleted_to_typed_ratio": _r(deleted_chars / inserted_chars, 3) if inserted_chars else None,
            "revision_frequency_per_min": _r(editing_ops / minutes) if minutes else None,
            "corrections_per_100_chars": _r(100 * (backspaces + deletes) / inserted_chars) if inserted_chars else None,
            "early_revisions": early_rev,
            "late_revisions": late_rev,
            "write_edit_switches": mode_switches,
        },
        "behaviour": {
            "time_to_first_sentence_ms": _r(first_sentence_t, 0),
            "time_to_complete_ms": _r(total_time, 0),
            "writing_sessions": 1 + len(resumes),
            "focus_losses": len(blurs),
            "paste_attempts": len(pastes),
            "product_process_ratio": _r(final_len / inserted_chars, 3) if inserted_chars else None,
        },
        "integrity": {
            "replayed_text_matches_submission": (text == final_text) if final_text is not None else None,
            "replay_position_errors": replay_mismatch,
            "keydowns_without_keyup": sum(len(v) for v in pending.values()),
        },
    }

    step = max(1, len(product_series) // 400)
    series = {
        "window_ms": WINDOW_MS,
        "cpm_over_time": [_r(v, 1) for v in win_cpm],
        "keys_per_window": win_keys,
        "text_length_over_time": [[_r(t / 1000, 1), n] for t, n in product_series[::step]] + [[_r(product_series[-1][0] / 1000, 1), product_series[-1][1]]],
        "iki_histogram": histogram(iki_vals, [0, 100, 200, 300, 400, 500, 750, 1000, 2000, 5000]),
        "dwell_histogram": histogram(dwell, [0, 50, 75, 100, 125, 150, 200, 300]),
        "pauses": [[_r(p["t"] / 1000, 1), _r(p["dur"], 0), p["loc"]] for p in pauses],
        "revisions": [[_r(r["t"] / 1000, 1), r["kind"], r["at_edge"]] for r in revisions],
        "bursts": [[_r(b.start_t / 1000, 1), b.chars] for b in bursts],
        "word_onsets": [[o["word_len"], _r(o["iki"], 0)] for o in word_onsets][:500],
    }
    return metrics, series


def analyse_baseline(events: list[dict], target: str, typed: str) -> dict:
    """Copy-typing baseline: motor speed with minimal linguistic planning load."""
    import difflib

    metrics, series = analyse_keystrokes(events, typed)
    sm = difflib.SequenceMatcher(None, target.strip(), typed.strip())
    accuracy = sm.ratio()
    minutes = (metrics["basic"]["active_writing_time_ms"] or 0) / 60_000
    typed_words = len(typed.split())
    return {
        "accuracy_pct": _r(100 * accuracy),
        "gross_wpm": _r((len(typed) / 5) / minutes) if minutes else None,
        "net_wpm": _r((len(typed) / 5) * accuracy / minutes) if minutes else None,
        "typed_words": typed_words,
        "cpm": metrics["basic"]["chars_per_minute"],
        "iki_typing": metrics["timing"]["iki_typing"],
        "dwell": metrics["timing"]["dwell"],
        "backspaces": metrics["revision"]["backspaces"],
        "top_digraphs": metrics["timing"]["top_digraphs"],
        "series": {"iki_histogram": series.get("iki_histogram"), "cpm_over_time": series.get("cpm_over_time")},
    }
