"""Derived indicators combining process (keystroke) and product (text) features,
plus the individual writing profile.

Indices are bounded 0-100 heuristics meant for *within-study comparison*. They
are not normed scores and must not be read as measures of intelligence,
cognitive ability or mental state.
"""
from __future__ import annotations


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return round(100 * sum(vals) / len(vals), 1) if vals else None


def _g(d: dict, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return default if d is None else d


def derived_indicators(typing: dict, ling: dict, baseline: dict | None) -> dict:
    b, p, bu, rv = typing.get("basic", {}), typing.get("pauses", {}), typing.get("bursts", {}), typing.get("revision", {})
    lex, syn, coh, gram = ling.get("lexical", {}), ling.get("syntax", {}), ling.get("cohesion", {}), ling.get("grammar", {})
    cpm = b.get("chars_per_minute")
    pause_pct = p.get("pause_time_pct")
    burst_mean = bu.get("mean_chars")
    iki_sd = _g(typing, "timing", "iki_typing", "sd")
    iki_mean = _g(typing, "timing", "iki_typing", "mean")
    iki_cv = (iki_sd / iki_mean) if iki_sd is not None and iki_mean else None
    inserted = rv.get("inserted_chars") or 0
    deleted = rv.get("deleted_chars") or 0
    final_len = b.get("final_text_length") or 0
    minutes = (b.get("total_writing_time_ms") or 0) / 60_000

    # relative to the participant's own copy-typing baseline (if available)
    base_cpm = (baseline or {}).get("cpm")
    relative_speed = (cpm / base_cpm) if cpm and base_cpm else None

    fluency = {
        "typing_fluency_index": _avg([
            _clip(cpm / 250) if cpm else None,
            _clip(1 - (pause_pct or 0) / 100) if pause_pct is not None else None,
            _clip((burst_mean or 0) / 60) if burst_mean is not None else None,
            _clip(1 - iki_cv) if iki_cv is not None else None,
        ]),
        "pause_based_fluency": round(100 - pause_pct, 1) if pause_pct is not None else None,
        "typing_consistency": round(100 * _clip(1 - iki_cv), 1) if iki_cv is not None else None,
        "text_production_rate_cpm": cpm,
        "revision_adjusted_speed_cpm": round(final_len / minutes, 1) if minutes else None,
        "gross_production_rate_cpm": round(inserted / minutes, 1) if minutes else None,
        "burst_consistency": round(100 * _clip(1 - (bu.get("burst_length_cv") or 0)), 1) if bu.get("burst_length_cv") is not None else None,
        "speed_relative_to_baseline": round(relative_speed, 3) if relative_speed else None,
    }
    revision = {
        "revision_to_production_ratio": round(deleted / inserted, 3) if inserted else None,
        "deletion_to_insertion_ratio": round(deleted / inserted, 3) if inserted else None,
        "correction_frequency_per_100_chars": rv.get("corrections_per_100_chars"),
        "percent_text_revised": round(100 * deleted / inserted, 1) if inserted else None,
        "early_revisions": rv.get("early_revisions"),
        "late_revisions": rv.get("late_revisions"),
        "immediate_vs_distant": {"immediate": rv.get("leading_edge_deletions"), "distant": rv.get("distant_deletions")},
    }
    mtld = lex.get("mtld")
    complexity = {
        "lexical_complexity_index": _avg([
            _clip(((lex.get("mean_content_word_zipf") and (6 - lex["mean_content_word_zipf"])) or 0) / 3) if lex.get("mean_content_word_zipf") else None,
            _clip((lex.get("academic_word_pct") or 0) / 10),
            _clip((lex.get("long_word_pct") or 0) / 30),
        ]),
        "lexical_diversity_index": round(100 * _clip((mtld or 0) / 120), 1) if mtld else None,
        "syntactic_complexity_index": _avg([
            _clip(((syn.get("mean_length_t_unit") or 0) - 5) / 20),
            _clip((syn.get("clauses_per_sentence") or 0) / 3),
            _clip((syn.get("subordination_ratio") or 0) / 0.5),
        ]),
        "grammatical_accuracy_index": round(100 * _clip(1 - (gram.get("errors_per_100_words") or 0) / 15), 1),
        "cohesion_index": round(100 * coh["cohesion_score"], 1) if coh.get("cohesion_score") is not None else None,
        "sentence_structure_variation": round(100 * _clip((syn.get("sentence_type_entropy") or 0) / 2), 1),
    }
    return {"fluency": fluency, "revision": revision, "linguistic_complexity": complexity}


def flat_features(typing: dict, ling: dict, derived: dict) -> dict[str, float]:
    """One flat numeric vector per session - used for correlations, clustering and export."""
    f = {
        "cpm": _g(typing, "basic", "chars_per_minute"),
        "wpm": _g(typing, "basic", "words_per_minute"),
        "total_time_s": (_g(typing, "basic", "total_writing_time_ms") or 0) / 1000 or None,
        "start_latency_s": (_g(typing, "basic", "time_before_start_ms") or 0) / 1000 or None,
        "iki_mean": _g(typing, "timing", "iki_typing", "mean"),
        "iki_median": _g(typing, "timing", "iki_typing", "median"),
        "iki_sd": _g(typing, "timing", "iki_typing", "sd"),
        "dwell_mean": _g(typing, "timing", "dwell", "mean"),
        "iki_before_word": _g(typing, "timing", "iki_before_word_mean"),
        "iki_before_long_words": _g(typing, "timing", "iki_before_long_words_mean"),
        "pause_count": _g(typing, "pauses", "total_pauses"),
        "pause_mean_ms": _g(typing, "pauses", "mean_pause_ms"),
        "pause_time_pct": _g(typing, "pauses", "pause_time_pct"),
        "pauses_per_100_words": _g(typing, "pauses", "pauses_per_100_words"),
        "between_sentence_pause_ms": _g(typing, "pauses", "between_sentences_mean_ms"),
        "burst_mean_chars": _g(typing, "bursts", "mean_chars"),
        "burst_count": _g(typing, "bursts", "count"),
        "deleted_to_typed": _g(typing, "revision", "deleted_to_typed_ratio"),
        "corrections_per_100_chars": _g(typing, "revision", "corrections_per_100_chars"),
        "distant_revisions": _g(typing, "revision", "distant_deletions"),
        "words": _g(ling, "basic", "words"),
        "sentences": _g(ling, "basic", "sentences"),
        "mean_sentence_length": _g(ling, "basic", "mean_sentence_length"),
        "mean_word_length": _g(ling, "basic", "mean_word_length"),
        "ttr": _g(ling, "lexical", "type_token_ratio"),
        "mtld": _g(ling, "lexical", "mtld"),
        "lexical_density": _g(ling, "lexical", "lexical_density"),
        "content_word_zipf": _g(ling, "lexical", "mean_content_word_zipf"),
        "academic_word_pct": _g(ling, "lexical", "academic_word_pct"),
        "mlt": _g(ling, "syntax", "mean_length_t_unit"),
        "clauses_per_sentence": _g(ling, "syntax", "clauses_per_sentence"),
        "subordination_ratio": _g(ling, "syntax", "subordination_ratio"),
        "errors_per_100_words": _g(ling, "grammar", "errors_per_100_words"),
        "adjacent_cosine": _g(ling, "cohesion", "adjacent_sentence_cosine"),
        "connectives_per_100": _g(ling, "cohesion", "connectives_per_100_words"),
        "prompt_similarity": _g(ling, "semantic", "prompt_similarity"),
        "fluency_index": _g(derived, "fluency", "typing_fluency_index"),
        "cohesion_index": _g(derived, "linguistic_complexity", "cohesion_index"),
    }
    return {k: (round(float(v), 4) if isinstance(v, (int, float)) else None) for k, v in f.items()}


# Relationships the specification asks the system to explore (process x product).
RELATIONSHIPS = [
    ("cpm", "clauses_per_sentence", "Typing speed vs sentence complexity"),
    ("pause_mean_ms", "content_word_zipf", "Pausing vs vocabulary sophistication (frequency)"),
    ("corrections_per_100_chars", "errors_per_100_words", "Revision frequency vs grammatical accuracy"),
    ("iki_before_long_words", "mean_word_length", "Inter-keystroke intervals vs word length"),
    ("fluency_index", "mtld", "Writing fluency vs lexical diversity"),
    ("between_sentence_pause_ms", "mlt", "Pause duration vs sentence structure"),
    ("deleted_to_typed", "errors_per_100_words", "Editing behaviour vs final text accuracy"),
    ("cpm", "adjacent_cosine", "Writing speed vs paragraph cohesion"),
]


def _describe_level(value, low, high, words=("low", "moderate", "high")):
    if value is None:
        return None
    return words[0] if value < low else words[2] if value > high else words[1]


def build_profile(participant_code: str, task_title: str, typing: dict, ling: dict, derived: dict,
                  series: dict, baseline: dict | None) -> dict:
    fl, rv, cx = derived["fluency"], derived["revision"], derived["linguistic_complexity"]
    obs = []
    pause_pct = _g(typing, "pauses", "pause_time_pct")
    if pause_pct is not None:
        obs.append(f"About {pause_pct:.0f}% of the writing time was spent in pauses of "
                   f"{typing['pauses']['threshold_ms'] / 1000:.0f}s or longer "
                   f"({typing['pauses']['total_pauses']} pauses).")
    loc = _g(typing, "pauses", "by_location", default={})
    if loc:
        top = max(loc.items(), key=lambda kv: kv[1]["count"])
        obs.append(f"Most pauses occurred at the '{top[0].replace('_', ' ')}' position ({top[1]['count']}).")
    if rv.get("percent_text_revised") is not None:
        imm, dist = rv["immediate_vs_distant"]["immediate"] or 0, rv["immediate_vs_distant"]["distant"] or 0
        style = "mostly immediate corrections at the point of writing" if imm >= dist else "relatively more revisions of earlier text"
        obs.append(f"{rv['percent_text_revised']:.0f}% of typed characters were later deleted, with {style}.")
    if _g(typing, "bursts", "mean_chars") is not None:
        obs.append(f"Text was produced in {typing['bursts']['count']} bursts averaging "
                   f"{typing['bursts']['mean_chars']:.0f} characters.")
    if fl.get("speed_relative_to_baseline"):
        obs.append(f"Composition speed was {100 * fl['speed_relative_to_baseline']:.0f}% of the copy-typing baseline "
                   "(the difference reflects time used for planning and formulation).")
    if _g(ling, "lexical", "mtld") is not None:
        obs.append(f"Lexical diversity (MTLD) was {ling['lexical']['mtld']:.0f}; "
                   f"{_g(ling, 'lexical', 'academic_word_pct', default=0):.1f}% of words were academic vocabulary.")
    st_pct = _g(ling, "syntax", "sentence_type_pct", default={})
    if st_pct:
        dom = max(st_pct.items(), key=lambda kv: kv[1] or 0)
        obs.append(f"The most frequent sentence type was {dom[0].replace('_', '-')} ({dom[1]:.0f}% of sentences).")
    if _g(ling, "grammar", "errors_per_100_words") is not None:
        obs.append(f"{ling['grammar']['errors_per_100_words']:.1f} potential grammar/mechanics issues were flagged per 100 words.")

    dimensions = {
        "Writing fluency": fl.get("typing_fluency_index"),
        "Pause-based fluency": fl.get("pause_based_fluency"),
        "Typing consistency": fl.get("typing_consistency"),
        "Lexical diversity": cx.get("lexical_diversity_index"),
        "Vocabulary sophistication": cx.get("lexical_complexity_index"),
        "Syntactic complexity": cx.get("syntactic_complexity_index"),
        "Linguistic accuracy": cx.get("grammatical_accuracy_index"),
        "Cohesion": cx.get("cohesion_index"),
    }
    return {
        "participant_code": participant_code,
        "task": task_title,
        "dimensions": dimensions,
        "levels": {k: _describe_level(v, 40, 70) for k, v in dimensions.items()},
        "fluency": fl,
        "revision": rv,
        "linguistic_complexity": cx,
        "observations": obs,
        "baseline": {k: (baseline or {}).get(k) for k in ("cpm", "net_wpm", "accuracy_pct")} if baseline else None,
        "disclaimer": ("This profile describes observable patterns in one writing session. It is a research "
                       "description, not a diagnosis or a measure of intelligence, ability or mental state."),
    }
