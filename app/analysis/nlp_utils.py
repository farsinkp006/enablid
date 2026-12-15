"""Lightweight, dependency-free text processing shared by all text analysers.

These are deliberately transparent heuristics so every number can be traced.
Optional heavier back-ends (spaCy, LanguageTool, wordfreq) are used when
installed - see ``optional.py``.
"""
from __future__ import annotations

import re
from collections import Counter

WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "vs", "etc", "e.g", "i.e", "st", "no", "fig"}

FUNCTION_WORDS = set("""
a an the and or but nor so yet for of in on at by to from with without within into onto upon about above below
over under between among through during before after since until while because although though if unless whether
than as that which who whom whose what whatever whichever whoever when where why how this these those there here
i me my mine myself we us our ours ourselves you your yours yourself yourselves he him his himself she her hers herself
it its itself they them their theirs themselves one ones someone something anyone anything everyone everything nobody
nothing none some any all each every both either neither few many much more most less least other another such
is am are was were be been being have has had having do does did doing will would shall should can could may might must
not no nor only also very too just even still already again ever never always often sometimes then now
up down out off away back around across along against toward towards via per like unlike
""".split())

STOPWORDS = FUNCTION_WORDS | {"would", "could", "get", "got", "make", "made", "thing", "things", "really", "lot"}

AUXILIARIES = {"is", "am", "are", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does", "did",
               "will", "would", "shall", "should", "can", "could", "may", "might", "must"}

PRONOUNS = {"i", "me", "my", "mine", "we", "us", "our", "ours", "you", "your", "yours", "he", "him", "his", "she",
            "her", "hers", "it", "its", "they", "them", "their", "theirs", "this", "that", "these", "those"}

SUBORDINATORS = {"because", "although", "though", "if", "unless", "whether", "while", "whereas", "since", "until",
                 "when", "whenever", "where", "wherever", "after", "before", "once", "as", "that", "which", "who",
                 "whom", "whose", "so that", "even though", "in order that", "provided that"}
COORDINATORS = {"and", "but", "or", "nor", "yet", "so", "for"}

CONNECTIVES = {
    "additive": ["also", "moreover", "furthermore", "in addition", "additionally", "besides", "as well as", "and"],
    "adversative": ["however", "but", "although", "though", "nevertheless", "nonetheless", "on the other hand",
                    "in contrast", "whereas", "yet", "despite", "instead", "conversely"],
    "causal": ["because", "therefore", "thus", "hence", "consequently", "as a result", "so", "since",
               "due to", "accordingly", "for this reason"],
    "temporal": ["first", "firstly", "second", "secondly", "then", "next", "finally", "lastly", "meanwhile",
                 "afterwards", "subsequently", "eventually", "before", "after"],
    "exemplification": ["for example", "for instance", "such as", "in particular", "namely", "specifically"],
    "conclusion": ["in conclusion", "to conclude", "in summary", "overall", "to sum up", "in short", "ultimately"],
}

# Subset of Coxhead's Academic Word List headwords (word families matched by prefix).
ACADEMIC_HEADWORDS = """
analyse analyze approach area assess assume authority available benefit concept consist constitute context contract
create data define derive distribute economy environment establish estimate evident export factor finance formula
function identify income indicate individual interpret involve issue labour labor legal legislate major method occur
percent period policy principle proceed process require research respond role section sector significant similar
source specific structure theory vary achieve acquire administrate affect appropriate aspect assist category chapter
commission community complex compute conclude conduct consequent construct consume credit culture design distinct
element equate evaluate feature final focus impact injure institute invest item journal maintain normal obtain
participate perceive positive potential previous primary purchase range region regulate relevant reside resource
restrict secure seek select site strategy survey text tradition transfer alternative circumstance comment compensate
component consent considerable constant constrain contribute convene coordinate core corporate correspond criteria
deduce demonstrate document dominate emphasis ensure exclude framework fund illustrate immigrate imply initial
instance interact justify layer link locate maximise maximize minor negate outcome partner philosophy physical proportion
publish react register rely remove scheme sequence sex shift specify sufficient task technical technique technology
valid volume access adequate annual apparent approximate attitude attribute civil code commit communicate concentrate
confer contrast cycle debate despite dimension domestic emerge error ethnic goal grant hence hypothesis implement
implicate impose integrate internal investigate job label mechanism obvious occupy option output overall parallel
parameter phase predict principal prior professional project promote regime resolve retain series statistic status
stress subsequent sum summary undertake academy adjust alter amend aware capacity challenge clause compound conflict
consult contact decline discrete draft enable energy enforce entity equivalent evolve expand expose external
facilitate fundamental generate generation image liberal licence license logic margin medical mental modify monitor
network notion objective orient perspective precise prime psychology pursue ratio reject revenue stable style
substitute sustain symbol target transit trend version welfare whereas cognitive concurrent infer insight
""".split()


def split_paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in text.splitlines() if p.strip()] or ([text.strip()] if text.strip() else [])
    return paras


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text.strip())
    if not text:
        return []
    parts, start = [], 0
    for m in re.finditer(r"[.!?]+[\"'”’)]*(?=\s+|$)", text):
        end = m.end()
        before = text[start:m.start()].split()
        last = before[-1].lower().rstrip(".") if before else ""
        if m.group().startswith(".") and (last in ABBREVIATIONS or (len(last) == 1 and last.isalpha())):
            continue
        parts.append(text[start:end].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return [p for p in parts if WORD_RE.search(p)]


def words(text: str) -> list[str]:
    return [w.replace("’", "'") for w in WORD_RE.findall(text)]


def lower_words(text: str) -> list[str]:
    return [w.lower() for w in words(text)]


def content_words(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t.lower() not in FUNCTION_WORDS]


def lemma(word: str) -> str:
    """Very small suffix-stripping lemmatiser (good enough for overlap measures)."""
    w = word.lower()
    if w.endswith(("sses", "xes", "ches", "shes", "zes")) and len(w) > 4:
        return w[:-2]
    for suf, rep in (("ies", "y"), ("ied", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith(("ss", "us", "is")):
            stem = w[: -len(suf)] + rep
            if suf in ("ing", "ed") and len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in "lsz":
                stem = stem[:-1]
            return stem
    return w


def syllables(word: str) -> int:
    w = word.lower()
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def is_academic(word: str) -> bool:
    w = word.lower()
    return any(w.startswith(h[: max(5, len(h) - 2)]) if len(h) > 5 else w == h or w.startswith(h)
               for h in ACADEMIC_HEADWORDS)


def find_connectives(text: str) -> dict[str, list[str]]:
    low = " " + re.sub(r"\s+", " ", text.lower()) + " "
    found: dict[str, list[str]] = {}
    for cat, items in CONNECTIVES.items():
        for c in items:
            n = len(re.findall(r"(?<![a-z])" + re.escape(c) + r"(?![a-z])", low))
            if n:
                found.setdefault(cat, []).extend([c] * n)
    return found


def ngram_counter(tokens: list[str], n: int) -> Counter:
    return Counter(tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1))
