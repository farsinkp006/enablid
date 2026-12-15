"""Synthetic keystroke-log generator.

Produces event streams in exactly the format the browser recorder sends, for
automated tests and for demo datasets. Synthetic data must never be mixed with
real research data - demo participants are flagged with group_label='SYNTHETIC'.
"""
from __future__ import annotations

import random


def simulate_typing(text: str, *, seed: int = 0, mean_iki: float = 180, sd_iki: float = 60, typo_rate: float = 0.03,
                    word_pause_p: float = 0.04, sentence_pause_p: float = 0.5, start_latency: float = 4000,
                    late_revision: bool = True) -> list[dict]:
    rng = random.Random(seed)
    events: list[dict] = []
    seq = 0
    t = 0.0
    value = ""

    def add(**ev):
        nonlocal seq
        ev["seq"] = seq
        seq += 1
        events.append(ev)

    def key(k: str, code: str | None = None):
        nonlocal t
        add(type="keydown", key=k, code=code or ("Key" + k.upper() if k.isalpha() else k), t=round(t, 1), repeat=False)
        dwell = max(30.0, rng.gauss(95, 20))
        return dwell

    def press(ch: str):
        nonlocal t, value
        dwell = key(ch if ch not in (" ", "\n") else ("Enter" if ch == "\n" else " "),
                    "Space" if ch == " " else "Enter" if ch == "\n" else None)
        t += 4
        pos = len(value)
        value += ch
        add(type="input", inputType="insertText" if ch != "\n" else "insertLineBreak", pos=pos, removed="", data=ch,
            textLen=len(value), t=round(t, 1))
        add(type="keyup", key=ch, code="Key" + ch.upper() if ch.isalpha() else ch, t=round(t + dwell - 4, 1))

    def backspace():
        nonlocal t, value
        dwell = key("Backspace", "Backspace")
        t += 4
        pos = len(value) - 1
        removed = value[-1]
        value = value[:-1]
        add(type="input", inputType="deleteContentBackward", pos=pos, removed=removed, data="", textLen=len(value), t=round(t, 1))
        add(type="keyup", key="Backspace", code="Backspace", t=round(t + dwell - 4, 1))

    add(type="start", t=0.0)
    add(type="focus", t=5.0)
    t = start_latency
    prev = ""
    for ch in text:
        gap = max(40.0, rng.gauss(mean_iki, sd_iki))
        if prev == " " and rng.random() < word_pause_p:
            gap += rng.uniform(2000, 4500)
        if prev in ".!?" and ch == " " and rng.random() < sentence_pause_p:
            gap += rng.uniform(2500, 9000)
        t += gap
        if ch.isalpha() and rng.random() < typo_rate:
            press(rng.choice("asdfghjkl"))
            t += max(60.0, rng.gauss(mean_iki * 1.6, sd_iki))
            backspace()
            t += max(40.0, rng.gauss(mean_iki, sd_iki))
        press(ch)
        prev = ch

    if late_revision and len(value) > 40:
        # move back into earlier text and replace a word (a "later revision")
        t += rng.uniform(3000, 6000)
        for _ in range(3):
            key("ArrowLeft", "ArrowLeft")
            t += 120
        idx = value.find(" ", len(value) // 3)
        if idx > 0:
            t += 300
            key("Backspace", "Backspace")
            t += 4
            removed = value[idx - 1]
            value = value[:idx - 1] + value[idx:]
            add(type="input", inputType="deleteContentBackward", pos=idx - 1, removed=removed, data="", textLen=len(value), t=round(t, 1))
            t += 250
            key(removed, None)
            t += 4
            value = value[:idx - 1] + removed + value[idx - 1:]
            add(type="input", inputType="insertText", pos=idx - 1, removed="", data=removed, textLen=len(value), t=round(t, 1))
    t += 1500
    add(type="submit", t=round(t, 1))
    return events
