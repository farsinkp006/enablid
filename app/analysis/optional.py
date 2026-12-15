"""Lazy loaders for optional NLP back-ends. Every analyser works without them."""
from __future__ import annotations

import csv
import functools
import logging
from pathlib import Path

from ..config import settings

log = logging.getLogger("enablid.optional")


@functools.lru_cache(maxsize=1)
def wordfreq_zipf():
    try:
        from wordfreq import zipf_frequency  # type: ignore
        return lambda w: zipf_frequency(w, "en")
    except Exception:  # pragma: no cover - optional
        return None


@functools.lru_cache(maxsize=1)
def spell_checker():
    try:
        from spellchecker import SpellChecker  # type: ignore
        return SpellChecker()
    except Exception:  # pragma: no cover - optional
        return None


@functools.lru_cache(maxsize=1)
def spacy_nlp():
    try:
        import spacy  # type: ignore
        return spacy.load("en_core_web_sm")
    except Exception:  # pragma: no cover - optional
        return None


@functools.lru_cache(maxsize=1)
def language_tool():
    if not settings.USE_LANGUAGETOOL:
        return None
    try:
        import language_tool_python  # type: ignore
        return language_tool_python.LanguageTool("en-US")
    except Exception as exc:  # pragma: no cover - optional
        log.warning("LanguageTool unavailable: %s", exc)
        return None


@functools.lru_cache(maxsize=None)
def norms(name: str) -> dict[str, float] | None:
    """Load a psycholinguistic norm file ``data/norms/<name>.csv`` with columns ``word,value``.

    Suggested sources (obtain under their own licences):
      concreteness   - Brysbaert, Warriner & Kuperman (2014)
      aoa            - Kuperman, Stadthagen-Gonzalez & Brysbaert (2012)
      valence        - Warriner, Kuperman & Brysbaert (2013)
      imageability, familiarity - MRC Psycholinguistic Database / Glasgow Norms
    """
    path: Path = settings.NORMS_DIR / f"{name}.csv"
    if not path.exists():
        return None
    out: dict[str, float] = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        for row in reader:
            if len(row) < 2:
                continue
            try:
                out[row[0].strip().lower()] = float(row[1])
            except ValueError:
                continue  # header row
    return out or None


def available_backends() -> dict[str, bool]:
    return {
        "wordfreq": wordfreq_zipf() is not None,
        "pyspellchecker": spell_checker() is not None,
        "spacy_en_core_web_sm": spacy_nlp() is not None,
        "languagetool": language_tool() is not None,
        **{f"norms:{n}": norms(n) is not None for n in ("concreteness", "aoa", "imageability", "familiarity", "valence")},
    }
