"""Writing-product (final text) analysis.

Each function returns a JSON-serialisable dict. Measures are transparent
approximations of what TAALES / TAASSC / TAACO / GAMET compute; when the real
tools' output is imported (see ``external.py``) those values are stored next to
these ones and can be compared.
"""
from __future__ import annotations

import math
import re
import statistics as st
from collections import Counter

from . import optional
from .nlp_utils import (
    AUXILIARIES, COORDINATORS, FUNCTION_WORDS, PRONOUNS, STOPWORDS, SUBORDINATORS, content_words, find_connectives,
    is_academic, lemma, lower_words, split_paragraphs, split_sentences, syllables, words,
)


def _r(x, n=3):
    return None if x is None else round(float(x), n)


def _mean(xs):
    return st.fmean(xs) if xs else None


# ---------------------------------------------------------------------------
# Basic statistics
# ---------------------------------------------------------------------------
def basic_stats(text: str) -> dict:
    sents = split_sentences(text)
    toks = words(text)
    low = [t.lower() for t in toks]
    sent_lens = [len(words(s)) for s in sents]
    cw = content_words(low)
    syl = sum(syllables(w) for w in toks)
    flesch = None
    if toks and sents:
        flesch = 206.835 - 1.015 * (len(toks) / len(sents)) - 84.6 * (syl / len(toks))
    return {
        "words": len(toks),
        "characters": len(text),
        "characters_no_spaces": len(re.sub(r"\s", "", text)),
        "sentences": len(sents),
        "paragraphs": len(split_paragraphs(text)),
        "mean_sentence_length": _r(_mean(sent_lens), 2),
        "min_sentence_length": min(sent_lens) if sent_lens else 0,
        "max_sentence_length": max(sent_lens) if sent_lens else 0,
        "sd_sentence_length": _r(st.stdev(sent_lens), 2) if len(sent_lens) > 1 else 0,
        "mean_word_length": _r(_mean([len(t) for t in toks]), 2),
        "unique_words": len(set(low)),
        "content_words": len(cw),
        "function_words": len(low) - len(cw),
        "content_word_ratio": _r(len(cw) / len(low)) if low else None,
        "syllables_per_word": _r(syl / len(toks), 2) if toks else None,
        "flesch_reading_ease": _r(flesch, 1),
        "sentence_lengths": sent_lens,
    }


# ---------------------------------------------------------------------------
# Lexical diversity & sophistication (TAALES-like)
# ---------------------------------------------------------------------------
def _mtld_pass(tokens: list[str], threshold: float = 0.72) -> float:
    factors, types, count = 0.0, set(), 0
    for t in tokens:
        count += 1
        types.add(t)
        if len(types) / count <= threshold:
            factors += 1
            types, count = set(), 0
    if count:
        ttr = len(types) / count
        factors += (1 - ttr) / (1 - threshold) if ttr < 1 else 0
    return len(tokens) / factors if factors else float(len(tokens))


def mtld(tokens: list[str]) -> float | None:
    if len(tokens) < 10:
        return None
    return (_mtld_pass(tokens) + _mtld_pass(tokens[::-1])) / 2


def mattr(tokens: list[str], window: int = 50) -> float | None:
    if not tokens:
        return None
    if len(tokens) <= window:
        return len(set(tokens)) / len(tokens)
    vals = [len(set(tokens[i:i + window])) / window for i in range(len(tokens) - window + 1)]
    return st.fmean(vals)


def lexical(text: str) -> dict:
    low = lower_words(text)
    n = len(low)
    cw = content_words(low)
    lemmas = [lemma(w) for w in low]
    counts = Counter(w for w in cw)
    zipf = optional.wordfreq_zipf()
    freq_vals, rare, freq_dist = [], [], Counter()
    if zipf:
        for w in cw:
            z = zipf(w)
            if z > 0:
                freq_vals.append(z)
            band = "very_common (>=5)" if z >= 5 else "common (4-5)" if z >= 4 else "mid (3-4)" if z >= 3 else "rare (<3)"
            freq_dist[band] += 1
            if z < 3:
                rare.append(w)
    academic = [w for w in cw if is_academic(w)]
    long_words = [w for w in low if len(w) >= 7]
    repeated = [{"word": w, "count": c} for w, c in counts.most_common(10) if c > 1]
    return {
        "type_token_ratio": _r(len(set(low)) / n) if n else None,
        "root_ttr": _r(len(set(low)) / math.sqrt(n)) if n else None,
        "lemma_ttr": _r(len(set(lemmas)) / n) if n else None,
        "content_word_ttr": _r(len(set(cw)) / len(cw)) if cw else None,
        "mattr_50": _r(mattr(low)),
        "mtld": _r(mtld(low), 2),
        "lexical_density": _r(len(cw) / n) if n else None,
        "mean_content_word_zipf": _r(_mean(freq_vals), 2) if zipf else None,
        "frequency_distribution": dict(freq_dist) if zipf else None,
        "rare_words": sorted(set(rare))[:30] if zipf else None,
        "rare_word_pct": _r(100 * len(rare) / len(cw), 2) if zipf and cw else None,
        "academic_word_count": len(academic),
        "academic_word_pct": _r(100 * len(academic) / n, 2) if n else None,
        "academic_words": sorted(set(academic))[:30],
        "long_word_pct": _r(100 * len(long_words) / n, 2) if n else None,
        "mean_content_word_length": _r(_mean([len(w) for w in cw]), 2),
        "repeated_content_words": repeated,
        "repetition_rate": _r(1 - len(set(cw)) / len(cw)) if cw else None,
        "frequency_source": "wordfreq (Zipf scale)" if zipf else "unavailable - install wordfreq",
    }


# ---------------------------------------------------------------------------
# Grammar & mechanics (GAMET-like heuristics, optionally LanguageTool)
# ---------------------------------------------------------------------------
AN_EXCEPTIONS_CONSONANT_SOUND = ("uni", "use", "usu", "eur", "one", "once", "ubi", "uti", "uto")
A_EXCEPTIONS_VOWEL_SOUND = ("hour", "honest", "honour", "honor", "heir")
THIRD_SING = {"he", "she", "it"}
PLURAL_SUBJ = {"they", "we", "you", "i"}
BASE_VERBS = {"go", "have", "do", "make", "take", "come", "want", "need", "think", "know", "say", "get", "like",
              "write", "play", "work", "live", "help", "try", "use", "feel", "seem", "become", "give", "find"}
IRREGULAR_PAST = {"was", "were", "had", "did", "went", "made", "took", "came", "said", "got", "thought", "knew",
                  "saw", "felt", "became", "gave", "found", "told", "left", "brought", "began", "kept", "wrote",
                  "ran", "spent", "taught", "understood", "met", "sat", "stood", "lost", "paid", "heard"}
PRESENT_MARKERS = {"is", "are", "am", "has", "have", "does", "do"}
PREPOSITIONS = {"in", "on", "at", "by", "to", "from", "with", "without", "about", "of", "for", "into", "onto",
                "over", "under", "between", "among", "through", "during", "before", "after", "since", "until",
                "against", "toward", "towards", "across", "along", "upon", "within"}
COMMON_MISSPELLINGS = {
    "teh": "the", "recieve": "receive", "beleive": "believe", "definately": "definitely", "seperate": "separate",
    "occured": "occurred", "untill": "until", "wich": "which", "becuase": "because", "alot": "a lot",
    "thier": "their", "goverment": "government", "enviroment": "environment", "tommorow": "tomorrow",
    "accomodate": "accommodate", "acheive": "achieve", "begining": "beginning", "existance": "existence",
    "freind": "friend", "occassion": "occasion", "publically": "publicly", "truely": "truly", "wierd": "weird",
    "untill": "until", "studing": "studying", "knowlege": "knowledge", "succesful": "successful",
}


def grammar(text: str) -> dict:
    errors: list[dict] = []
    sents = split_sentences(text)
    toks = words(text)
    low = [t.lower() for t in toks]

    def add(cat: str, msg: str, snippet: str):
        errors.append({"category": cat, "message": msg, "context": snippet[:80]})

    # capitalisation
    for s in sents:
        first = re.search(r"[A-Za-z]", s)
        if first and first.group().islower():
            add("capitalisation", "Sentence does not start with a capital letter", s)
    for m in re.finditer(r"(?<![A-Za-z'])i(?![A-Za-z'])", text):
        add("capitalisation", "Pronoun 'I' should be capitalised", text[max(0, m.start() - 15):m.end() + 15])

    # punctuation
    stripped = text.strip()
    if stripped and stripped[-1] not in ".!?\"'”’)":
        add("punctuation", "Text does not end with terminal punctuation", stripped[-40:])
    for m in re.finditer(r"\s+[,.;:!?](?!\.)", text):
        add("punctuation", "Space before punctuation mark", text[max(0, m.start() - 15):m.end() + 15])
    for m in re.finditer(r"[,;:](?=[A-Za-z])|(?<=[a-z])[.!?](?=[A-Z][a-z])", text):
        add("punctuation", "Missing space after punctuation", text[max(0, m.start() - 15):m.end() + 15])
    for m in re.finditer(r"([!?,])\1+", text):
        add("punctuation", "Repeated punctuation", text[max(0, m.start() - 15):m.end() + 15])
    if text.count("(") != text.count(")"):
        add("punctuation", "Unbalanced parentheses", "")
    if text.count('"') % 2:
        add("punctuation", "Unbalanced quotation marks", "")

    # repeated words
    for a, b, i in zip(low, low[1:], range(len(low))):
        if a == b and a not in {"had", "that"}:
            add("grammar", f"Repeated word '{a} {b}'", " ".join(toks[max(0, i - 3):i + 4]))

    # articles
    articles = 0
    for i, w in enumerate(low[:-1]):
        nxt = low[i + 1]
        if w in ("a", "an", "the"):
            articles += 1
        if w == "a" and nxt[0] in "aeiou" and not nxt.startswith(AN_EXCEPTIONS_CONSONANT_SOUND):
            add("article", f"'a {nxt}' - did you mean 'an {nxt}'?", " ".join(toks[max(0, i - 2):i + 3]))
        elif w == "a" and nxt.startswith(A_EXCEPTIONS_VOWEL_SOUND):
            add("article", f"'a {nxt}' - did you mean 'an {nxt}'?", " ".join(toks[max(0, i - 2):i + 3]))
        elif w == "an" and nxt[0] not in "aeiou" and not nxt.startswith(A_EXCEPTIONS_VOWEL_SOUND):
            add("article", f"'an {nxt}' - did you mean 'a {nxt}'?", " ".join(toks[max(0, i - 2):i + 3]))

    # subject-verb agreement (simple patterns)
    sva = 0
    for i, w in enumerate(low[:-1]):
        nxt = low[i + 1]
        bad = (w in THIRD_SING and (nxt in BASE_VERBS or nxt in {"are", "were", "don't", "am"})) or \
              (w in {"they", "we", "you"} and nxt in {"is", "was", "has", "does", "doesn't", "am"}) or \
              (w == "i" and nxt in {"is", "are", "has", "does", "doesn't"})
        if bad:
            sva += 1
            add("subject_verb_agreement", f"Possible agreement error: '{w} {nxt}'", " ".join(toks[max(0, i - 2):i + 4]))

    # sentence fragments and run-ons
    fragments = run_ons = 0
    for s in sents:
        sw = lower_words(s)
        has_verb = any(t in AUXILIARIES or t.endswith(("ed", "es")) or t in IRREGULAR_PAST or t in BASE_VERBS
                       or (t.endswith("s") and len(t) > 3) for t in sw)
        if len(sw) < 3 or not has_verb or (sw and sw[0] in SUBORDINATORS - {"that", "as", "which", "who"} and "," not in s):
            fragments += 1
            add("sentence_fragment", "Possible sentence fragment", s)
        internal = len(re.findall(r"[,;:—–-]", s))
        if len(sw) > 35 and internal < 2:
            run_ons += 1
            add("run_on", "Very long sentence with little punctuation (possible run-on)", s)
        if re.search(r",\s+(i|he|she|it|we|they|this|there)\s+(is|are|was|were|am|have|has|will|can)\b", s.lower()) \
                and not re.search(r"\b(and|but|or|so|because|which|that|when|if|although|while)\b", s.lower()):
            run_ons += 1
            add("run_on", "Possible comma splice", s)

    # spelling
    spelling = []
    checker = optional.spell_checker()
    if checker:
        unknown = checker.unknown([w for w in low if len(w) > 2 and "'" not in w])
        for w in sorted(unknown):
            spelling.append(w)
            add("spelling", f"Possible misspelling: '{w}'", w)
    else:
        for w in low:
            if w in COMMON_MISSPELLINGS:
                spelling.append(w)
                add("spelling", f"'{w}' - did you mean '{COMMON_MISSPELLINGS[w]}'?", w)

    # LanguageTool (the engine used by GAMET) when enabled
    lt_matches = None
    tool = optional.language_tool()
    if tool:
        lt = tool.check(text)
        lt_matches = [{"rule": m.ruleId, "category": m.category, "message": m.message} for m in lt]

    # tense consistency
    past = sum(1 for t in low if t in IRREGULAR_PAST or (t.endswith("ed") and len(t) > 4 and t not in FUNCTION_WORDS))
    present = sum(1 for t in low if t in PRESENT_MARKERS)
    tense_total = past + present
    tense_consistency = max(past, present) / tense_total if tense_total else None
    dominant = None if not tense_total else ("past" if past > present else "present")
    if tense_total >= 4 and tense_consistency is not None and tense_consistency < 0.7:
        add("tense", "Mixed past and present tense - check tense consistency", "")

    n = len(toks) or 1
    by_cat = Counter(e["category"] for e in errors)
    return {
        "error_count": len(errors),
        "errors_per_100_words": _r(100 * len(errors) / n, 2),
        "grammatical_accuracy": _r(max(0.0, 1 - len(errors) / max(1, len(sents) * 2)), 3),
        "error_free_sentence_ratio": _r(_error_free_ratio(sents, errors), 3),
        "by_category": dict(by_cat),
        "spelling_errors": len(spelling),
        "punctuation_errors": by_cat.get("punctuation", 0),
        "capitalisation_errors": by_cat.get("capitalisation", 0),
        "subject_verb_agreement_errors": sva,
        "article_errors": by_cat.get("article", 0),
        "sentence_fragments": fragments,
        "run_on_sentences": run_ons,
        "tense": {"past_markers": past, "present_markers": present, "dominant": dominant,
                  "consistency": _r(tense_consistency)},
        "article_count": articles,
        "article_rate_per_100": _r(100 * articles / n, 2),
        "preposition_count": sum(1 for t in low if t in PREPOSITIONS),
        "preposition_rate_per_100": _r(100 * sum(1 for t in low if t in PREPOSITIONS) / n, 2),
        "pronoun_count": sum(1 for t in low if t in PRONOUNS),
        "pronoun_rate_per_100": _r(100 * sum(1 for t in low if t in PRONOUNS) / n, 2),
        "errors": errors[:100],
        "languagetool_matches": lt_matches,
        "spelling_source": "pyspellchecker" if checker else "built-in common-misspelling list",
    }


def _error_free_ratio(sents: list[str], errors: list[dict]) -> float | None:
    if not sents:
        return None
    bad = 0
    for s in sents:
        if any(e["context"] and e["context"][:30] in s for e in errors):
            bad += 1
    return 1 - bad / len(sents)


# ---------------------------------------------------------------------------
# Syntactic complexity (TAASSC-like)
# ---------------------------------------------------------------------------
SUB_WORDS = {"because", "although", "though", "if", "unless", "whether", "while", "whereas", "since", "until",
             "when", "whenever", "where", "wherever", "after", "before", "once", "which", "who", "whom", "whose"}
SUBJECT_START = re.compile(r"^(i|you|he|she|it|we|they|this|that|these|those|there|the|a|an|my|our|their|his|her|its|"
                           r"people|students|many|most|some)\b")


def _clauses_heuristic(sentence: str) -> tuple[int, int]:
    """Return (independent, dependent) clause estimates for one sentence."""
    low = sentence.lower()
    toks = lower_words(sentence)
    dependent = sum(1 for t in toks if t in SUB_WORDS)
    # 'that' introducing a clause: 'that' followed by a subject-like word
    dependent += len(re.findall(r"\bthat\s+(i|you|he|she|it|we|they|the|a|an|this|there|people|students)\b", low))
    independent = 1
    for m in re.finditer(r"(,|;)\s*(and|but|or|so|yet|nor)?\s*", low):
        rest = low[m.end():]
        if (m.group(1) == ";" or m.group(2)) and SUBJECT_START.match(rest):
            independent += 1
    return independent, dependent


def _clauses_spacy(doc_sent) -> tuple[int, int, list[int]]:
    dep_labels = {"advcl", "ccomp", "csubj", "csubjpass", "relcl", "acl"}
    independent, dependent = 1, 0
    for tok in doc_sent:
        if tok.dep_ in dep_labels and tok.pos_ in ("VERB", "AUX"):
            dependent += 1
        if tok.dep_ == "conj" and tok.pos_ in ("VERB", "AUX") and tok.head.dep_ == "ROOT":
            if any(c.dep_ in ("nsubj", "nsubjpass", "expl") for c in tok.children):
                independent += 1
    np_lens = []
    return independent, dependent, np_lens


def syntax(text: str) -> dict:
    sents = split_sentences(text)
    nlp = optional.spacy_nlp()
    per_sentence = []
    np_lengths: list[int] = []
    if nlp:
        doc = nlp(text)
        for s in doc.sents:
            if not any(t.is_alpha for t in s):
                continue
            ind, dep, _ = _clauses_spacy(s)
            per_sentence.append((s.text, ind, dep, sum(1 for t in s if t.is_alpha)))
        np_lengths = [sum(1 for t in nc if t.is_alpha) for nc in doc.noun_chunks]
        source = "spaCy dependency parse"
    else:
        for s in sents:
            ind, dep = _clauses_heuristic(s)
            per_sentence.append((s, ind, dep, len(words(s))))
        source = "heuristic (install spaCy + en_core_web_sm for parser-based measures)"

    types = Counter()
    for _s, ind, dep, _n in per_sentence:
        if ind > 1 and dep > 0:
            types["compound_complex"] += 1
        elif ind > 1:
            types["compound"] += 1
        elif dep > 0:
            types["complex"] += 1
        else:
            types["simple"] += 1
    n_s = len(per_sentence) or 1
    total_ind = sum(p[1] for p in per_sentence)
    total_dep = sum(p[2] for p in per_sentence)
    total_words = sum(p[3] for p in per_sentence)
    clauses = total_ind + total_dep
    probs = [c / n_s for c in types.values()]
    entropy = -sum(p * math.log2(p) for p in probs if p > 0)
    openers = [lower_words(p[0])[0] for p in per_sentence if lower_words(p[0])]

    # content-word run length as a proxy for phrase complexity when no parser
    runs, cur = [], 0
    for t in lower_words(text):
        if t in FUNCTION_WORDS:
            if cur:
                runs.append(cur)
            cur = 0
        else:
            cur += 1
    if cur:
        runs.append(cur)
    coord_count = sum(1 for t in lower_words(text) if t in COORDINATORS)
    return {
        "source": source,
        "mean_sentence_length": _r(total_words / n_s, 2) if per_sentence else None,
        "t_units": total_ind,
        "mean_length_t_unit": _r(total_words / total_ind, 2) if total_ind else None,
        "clauses": clauses,
        "clauses_per_sentence": _r(clauses / n_s, 2) if per_sentence else None,
        "clauses_per_t_unit": _r(clauses / total_ind, 2) if total_ind else None,
        "mean_length_clause": _r(total_words / clauses, 2) if clauses else None,
        "dependent_clauses_per_sentence": _r(total_dep / n_s, 2) if per_sentence else None,
        "independent_clauses_per_sentence": _r(total_ind / n_s, 2) if per_sentence else None,
        "subordination_ratio": _r(total_dep / clauses, 3) if clauses else None,
        "coordination_ratio": _r((total_ind - len(per_sentence)) / total_ind, 3) if total_ind else None,
        "coordinators_per_sentence": _r(coord_count / n_s, 2),
        "sentence_types": {k: types.get(k, 0) for k in ("simple", "compound", "complex", "compound_complex")},
        "sentence_type_pct": {k: _r(100 * types.get(k, 0) / n_s, 1) for k in ("simple", "compound", "complex", "compound_complex")},
        "sentence_type_entropy": _r(entropy, 3),
        "sentence_opener_variety": _r(len(set(openers)) / len(openers), 3) if openers else None,
        "mean_noun_phrase_length": _r(_mean(np_lengths), 2) if np_lengths else None,
        "mean_content_run_length": _r(_mean(runs), 2),
        "per_sentence": [{"sentence": s[:200], "independent": i, "dependent": d, "words": n}
                         for s, i, d, n in per_sentence][:60],
    }


# ---------------------------------------------------------------------------
# Cohesion & coherence (TAACO-like) + semantic similarity
# ---------------------------------------------------------------------------
def _bag(sentence: str) -> Counter:
    return Counter(lemma(w) for w in lower_words(sentence) if w not in STOPWORDS and len(w) > 2)


def _tfidf_vectors(docs: list[str]) -> list[dict[str, float]]:
    bags = [_bag(d) for d in docs]
    df = Counter(t for b in bags for t in b)
    n = len(docs)
    return [{t: c * (math.log((1 + n) / (1 + df[t])) + 1) for t, c in b.items()} for b in bags]


def cosine(a: dict, b: dict) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def cohesion(text: str) -> dict:
    sents = split_sentences(text)
    low = lower_words(text)
    n = len(low) or 1
    lem_sets = [set(_bag(s)) for s in sents]
    adj_overlap, adj_jacc, pron_link = [], [], []
    for a, b, s_b in zip(lem_sets, lem_sets[1:], sents[1:]):
        adj_overlap.append(1.0 if a & b else 0.0)
        adj_jacc.append(len(a & b) / len(a | b) if (a | b) else 0.0)
        pron_link.append(1.0 if lower_words(s_b)[:3] and set(lower_words(s_b)[:3]) & PRONOUNS else 0.0)
    vecs = _tfidf_vectors(sents) if sents else []
    adj_cos = [cosine(a, b) for a, b in zip(vecs, vecs[1:])]
    # topic continuity: similarity of each sentence to the whole-text centroid
    centroid: Counter = Counter()
    for v in vecs:
        centroid.update(v)
    to_centroid = [cosine(v, centroid) for v in vecs]
    conns = find_connectives(text)
    conn_total = sum(len(v) for v in conns.values())
    all_bag = Counter(lemma(w) for w in low if w not in STOPWORDS and len(w) > 2)
    given = sum(1 for i, s in enumerate(lem_sets[1:], 1) for t in s if any(t in prev for prev in lem_sets[:i]))
    total_terms = sum(len(s) for s in lem_sets[1:])
    matrix = [[_r(cosine(a, b), 2) for b in vecs[:25]] for a in vecs[:25]]
    first_last = cosine(vecs[0], vecs[-1]) if len(vecs) > 1 else None
    return {
        "adjacent_sentence_overlap_binary": _r(_mean(adj_overlap)),
        "adjacent_sentence_overlap_jaccard": _r(_mean(adj_jacc)),
        "adjacent_sentence_cosine": _r(_mean(adj_cos)),
        "sentence_similarity_sd": _r(st.stdev(adj_cos)) if len(adj_cos) > 1 else None,
        "topic_continuity": _r(_mean(to_centroid)),
        "semantic_consistency": _r(1 - st.stdev(to_centroid)) if len(to_centroid) > 1 else None,
        "given_information_ratio": _r(given / total_terms) if total_terms else None,
        "pronoun_reference_rate": _r(_mean(pron_link)),
        "pronoun_density_per_100": _r(100 * sum(1 for t in low if t in PRONOUNS) / n, 2),
        "connectives_total": conn_total,
        "connectives_per_100_words": _r(100 * conn_total / n, 2),
        "connectives_by_type": {k: len(v) for k, v in conns.items()},
        "connectives_used": {k: sorted(set(v)) for k, v in conns.items()},
        "connective_type_variety": len(conns),
        "lexical_repetition_top": [{"lemma": t, "count": c} for t, c in all_bag.most_common(8) if c > 1],
        "opening_closing_similarity": _r(first_last),
        "has_concluding_marker": "conclusion" in conns,
        "similarity_matrix": matrix,
        "cohesion_score": _r(_mean([x for x in [_mean(adj_cos), _mean(to_centroid), min(1.0, conn_total / max(1, len(sents)))] if x is not None])),
    }


def semantic(text: str, prompt: str | None) -> dict:
    sents = split_sentences(text)
    bag = _bag(text)
    surface: dict[str, Counter] = {}
    for w in lower_words(text):
        surface.setdefault(lemma(w), Counter())[w] += 1
    zipf = optional.wordfreq_zipf()
    scored = []
    for t, c in bag.items():
        rarity = (7 - zipf(t)) if zipf and zipf(t) > 0 else 3.0
        scored.append((c * rarity, t))
    keywords = [surface[t].most_common(1)[0][0] if t in surface else t for _s, t in sorted(scored, reverse=True)[:12]]
    prompt_sim = None
    sent_prompt = []
    if prompt:
        vecs = _tfidf_vectors([text, prompt] + sents)
        prompt_sim = cosine(vecs[0], vecs[1])
        sent_prompt = [_r(cosine(v, vecs[1]), 2) for v in vecs[2:]]
    vecs_s = _tfidf_vectors(sents) if sents else []
    repeated = []
    for i in range(len(vecs_s)):
        for j in range(i + 1, len(vecs_s)):
            sim = cosine(vecs_s[i], vecs_s[j])
            if sim >= 0.55:
                repeated.append({"a": i + 1, "b": j + 1, "similarity": _r(sim, 2)})
    return {
        "keywords": keywords,
        "main_topic_terms": keywords[:3],
        "prompt_similarity": _r(prompt_sim),
        "topic_relevance": _r(min(1.0, (prompt_sim or 0) * 2.5)) if prompt_sim is not None else None,
        "sentence_prompt_similarity": sent_prompt,
        "off_topic_sentences": [i + 1 for i, s in enumerate(sent_prompt) if s == 0] if sent_prompt else [],
        "repeated_ideas": repeated[:20],
        "method": "TF-IDF bag-of-lemmas cosine (swap in sentence embeddings via the analyser registry)",
    }


# ---------------------------------------------------------------------------
# Psycholinguistic word properties
# ---------------------------------------------------------------------------
def psycholinguistic(text: str) -> dict:
    cw = [w for w in content_words(lower_words(text)) if len(w) > 2]
    out: dict = {"content_words_scored": len(cw)}
    for name in ("concreteness", "aoa", "imageability", "familiarity", "valence"):
        table = optional.norms(name)
        if not table:
            out[name] = {"available": False, "note": f"add data/norms/{name}.csv (word,value) to enable"}
            continue
        vals = [table[w] if w in table else table.get(lemma(w)) for w in cw]
        vals = [v for v in vals if v is not None]
        out[name] = {
            "available": True,
            "mean": _r(_mean(vals)),
            "sd": _r(st.stdev(vals)) if len(vals) > 1 else None,
            "coverage_pct": _r(100 * len(vals) / len(cw), 1) if cw else None,
        }
    zipf = optional.wordfreq_zipf()
    if zipf:
        zs = [zipf(w) for w in cw if zipf(w) > 0]
        out["lexical_frequency"] = {"available": True, "mean_zipf": _r(_mean(zs)), "source": "wordfreq"}
        out["lexical_accessibility"] = {
            "available": True,
            "pct_high_frequency": _r(100 * sum(1 for z in zs if z >= 4.5) / len(zs), 1) if zs else None,
            "note": "share of content words with Zipf >= 4.5 (easily accessible words)",
        }
    else:
        out["lexical_frequency"] = {"available": False, "note": "install wordfreq to enable"}
    # Abstractness proxy from derivational suffixes when no concreteness norms are present
    abstract_suffixes = ("tion", "sion", "ness", "ment", "ity", "ism", "ance", "ence", "ship", "hood")
    abstract = [w for w in cw if w.endswith(abstract_suffixes)]
    out["abstract_suffix_pct"] = _r(100 * len(abstract) / len(cw), 1) if cw else None
    out["note"] = ("Norm-based measures describe word properties only; they are research features, "
                   "not measures of the writer's cognition.")
    return out
