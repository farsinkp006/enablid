"""Plug-in registry for text analysers.

To add a new analysis method (e.g. sentence-embedding similarity, a classifier),
write a function ``fn(text: str, prompt: str | None) -> dict`` and register it::

    from app.analysis.registry import register_text_analyser
    register_text_analyser("embeddings", my_fn)

Its output is stored under ``LinguisticMetrics.metrics[<name>]`` and appears in
reports and exports automatically. Bump ``ANALYSIS_VERSION`` when methods change
and use *Recompute* in the researcher dashboard to re-run on stored raw data.
"""
from __future__ import annotations

from typing import Callable

from . import text as T

ANALYSIS_VERSION = "1.0.0"

TextAnalyser = Callable[[str, "str | None"], dict]
_TEXT_ANALYSERS: dict[str, TextAnalyser] = {}


def register_text_analyser(name: str, fn: TextAnalyser) -> None:
    _TEXT_ANALYSERS[name] = fn


def text_analysers() -> dict[str, TextAnalyser]:
    return dict(_TEXT_ANALYSERS)


register_text_analyser("basic", lambda t, p: T.basic_stats(t))
register_text_analyser("lexical", lambda t, p: T.lexical(t))
register_text_analyser("grammar", lambda t, p: T.grammar(t))
register_text_analyser("syntax", lambda t, p: T.syntax(t))
register_text_analyser("cohesion", lambda t, p: T.cohesion(t))
register_text_analyser("semantic", lambda t, p: T.semantic(t, p))
