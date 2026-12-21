"""Simple copy-paste / "did they really type it?" checks for one writing session.

These are indicators for researchers, not proof: each check says what was seen
(e.g. text appeared without key presses, long time away from the page) so a
person can look at the session before drawing conclusions.
"""
from __future__ import annotations

import re

NON_CHAR_KEYS = {
    "Shift", "Control", "Alt", "Meta", "CapsLock", "Tab", "Escape", "ArrowLeft", "ArrowRight", "ArrowUp",
    "ArrowDown", "Home", "End", "PageUp", "PageDown", "Insert", "ContextMenu", "NumLock", "ScrollLock", "OS",
}
BIG_INSERT_CHARS = 10   # one input event adding this many characters = text appeared without typing
AWAY_FLAG_S = 30        # total time with the page in the background before it is worth checking
SOURCE_RUN_CHECK = 10   # consecutive words identical to the passage
SOURCE_RUN_COPIED = 20


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def source_overlap(summary: str, source: str | None) -> dict:
    """How much of the summary is lifted word-for-word from the passage."""
    sw, pw = _words(summary), _words(source)
    if not sw or not pw:
        return {"longest_copied_run_words": 0, "copied_5gram_pct": 0.0}
    src_set = {tuple(pw[i:i + 5]) for i in range(len(pw) - 4)}
    grams = [tuple(sw[i:i + 5]) for i in range(len(sw) - 4)]
    pct = 100 * sum(g in src_set for g in grams) / len(grams) if grams else 0.0
    # longest common run of words (dynamic programming, texts are short)
    best, prev = 0, [0] * (len(pw) + 1)
    for a in sw:
        cur = [0] * (len(pw) + 1)
        for j, b in enumerate(pw, 1):
            if a == b:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return {"longest_copied_run_words": best, "copied_5gram_pct": round(pct, 1)}


def integrity_checks(events: list[dict], text: str, source: str | None, typing: dict | None) -> dict:
    events = sorted(events, key=lambda e: e["seq"])
    paste_attempts = sum(1 for e in events if e["type"] == "paste")
    peeks = sum(1 for e in events if e["type"] == "peek")

    # time with the page hidden / box unfocused (e.g. switched to another tab or app)
    away_ms, switches, away_since = 0.0, 0, None
    for e in events:
        # leaving only the writing box (e.g. clicking a button) is not leaving the page
        if e["type"] == "blur" and e.get("input_type") != "box":
            if away_since is None:
                away_since, switches = e["t"], switches + 1
        elif away_since is not None and (e["type"] in ("keydown", "input", "resume", "submit")
                                         or (e["type"] == "focus" and e.get("input_type") != "box")):
            away_ms += max(0.0, e["t"] - away_since)
            away_since = None

    # text that appeared in large chunks instead of key by key
    big = [e for e in events if e["type"] == "input" and len(e.get("data") or "") >= BIG_INSERT_CHARS]
    big_chars = sum(len(e.get("data") or "") for e in big)
    text_len = len(text or "")
    big_pct = round(100 * big_chars / text_len, 1) if text_len else 0.0

    # key presses compared with the length of the text
    keys = sum(1 for e in events if e["type"] == "keydown" and not e.get("repeat")
               and (e.get("key") or "") not in NON_CHAR_KEYS)
    coverage = round(keys / text_len, 2) if text_len else None

    basic = (typing or {}).get("basic", {})
    timing = (typing or {}).get("timing", {}).get("iki_typing", {})
    rev = (typing or {}).get("revision", {})
    iki_n, iki_median, iki_mean, iki_sd = timing.get("n") or 0, timing.get("median"), timing.get("mean"), timing.get("sd")
    robotic = bool(iki_n >= 50 and iki_median is not None and (
        iki_median < 35 or (iki_mean and iki_sd is not None and iki_sd / iki_mean < 0.15)))

    overlap = source_overlap(text, source)

    flags: list[dict] = []

    def flag(code, level, message):
        flags.append({"code": code, "level": level, "message": message})

    if big_chars and big_pct >= 20:
        flag("text_inserted", "copied", f"{big_pct:.0f}% of the text appeared in big chunks, not typed key by key")
    elif big_chars:
        flag("text_inserted", "check", f"{big_chars} characters appeared in big chunks, not typed key by key")
    if coverage is not None and coverage < 0.6:
        flag("few_keys", "copied", f"Only {keys} key presses for {text_len} characters of text")
    elif coverage is not None and coverage < 0.85:
        flag("few_keys", "check", f"Fewer key presses ({keys}) than characters of text ({text_len})")
    if robotic:
        flag("robotic_typing", "copied", "Typing rhythm is too fast or too even for a person (looks automated)")
    if paste_attempts:
        flag("paste_attempt", "check", f"Tried to paste {paste_attempts} time(s) (blocked)")
    if away_ms / 1000 >= AWAY_FLAG_S or switches >= 3:
        flag("left_page", "check", f"Left the page {switches} time(s), {round(away_ms / 1000)} s in total")
    run = overlap["longest_copied_run_words"]
    if run >= SOURCE_RUN_COPIED:
        flag("copied_from_passage", "copied", f"{run} words in a row are copied from the story")
    elif run >= SOURCE_RUN_CHECK or overlap["copied_5gram_pct"] >= 40:
        flag("copied_from_passage", "check", f"Parts are copied word-for-word from the story ({run} words in a row)")

    verdict = "likely_copied" if any(f["level"] == "copied" for f in flags) else "check" if flags else "own_typing"
    return {
        "verdict": verdict,
        "flags": flags,
        "numbers": {
            "paste_attempts": paste_attempts,
            "left_page_count": switches,
            "time_away_s": round(away_ms / 1000, 1),
            "big_insert_chars": big_chars,
            "big_insert_pct": big_pct,
            "key_presses": keys,
            "keys_per_char": coverage,
            "looked_back_at_story": peeks,
            "words": basic.get("final_word_count"),
            "corrections": rev.get("total_corrections"),
            **overlap,
        },
        "note": "These checks are indicators, not proof. Look at the session before drawing conclusions.",
    }
