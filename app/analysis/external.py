"""Adapters for the external NLP tools (TAACO, TAALES, TAASSC, GAMET).

These are desktop applications (NLP-tools suite by Kyle, Crossley et al.) that
process a folder of ``.txt`` files and write one CSV row per file. Enablid
integrates them in a batch workflow:

1. Researcher exports texts:   ``GET /api/admin/export/texts.zip`` (files named ``<session_uid>.txt``)
2. Runs each tool on that folder, producing CSVs.
3. Uploads each CSV:            ``POST /api/admin/external/{tool}`` (or drops it in
   ``data/external/<TOOL>/`` and calls ``POST /api/admin/external/rescan``).

The ``Filename`` column is matched back to the session UID. Until imported, the
internal approximations from ``text.py`` are stored under the same tool name
with ``source = internal_approximation`` so reports are never empty.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

TOOLS = ("TAACO", "TAALES", "TAASSC", "GAMET")


def parse_tool_csv(content: str) -> dict[str, dict]:
    """Return {session_uid: {column: value}} from a tool's output CSV."""
    reader = csv.DictReader(io.StringIO(content.lstrip("﻿")))
    out: dict[str, dict] = {}
    for row in reader:
        fname = row.get("Filename") or row.get("filename") or row.get("File") or row.get("Text") or ""
        uid = Path(fname.strip()).stem
        if not uid:
            continue
        metrics = {}
        for k, v in row.items():
            if k is None or k in ("Filename", "filename", "File", "Text"):
                continue
            try:
                metrics[k] = float(v)
            except (TypeError, ValueError):
                metrics[k] = v
        out[uid] = metrics
    return out


def internal_equivalents(ling: dict) -> dict[str, dict]:
    """Map internal measures onto each tool's conceptual scope."""
    lex, syn, coh, gram = ling.get("lexical", {}), ling.get("syntax", {}), ling.get("cohesion", {}), ling.get("grammar", {})
    return {
        "TAALES": {k: lex.get(k) for k in ("type_token_ratio", "mtld", "mattr_50", "lexical_density",
                                           "mean_content_word_zipf", "academic_word_pct", "rare_word_pct")},
        "TAASSC": {k: syn.get(k) for k in ("mean_length_t_unit", "clauses_per_sentence", "clauses_per_t_unit",
                                           "dependent_clauses_per_sentence", "subordination_ratio",
                                           "coordination_ratio", "mean_noun_phrase_length")},
        "TAACO": {k: coh.get(k) for k in ("adjacent_sentence_overlap_binary", "adjacent_sentence_cosine",
                                          "topic_continuity", "given_information_ratio", "connectives_per_100_words",
                                          "pronoun_density_per_100")},
        "GAMET": {k: gram.get(k) for k in ("error_count", "errors_per_100_words", "spelling_errors",
                                           "punctuation_errors", "subject_verb_agreement_errors", "by_category")},
    }
