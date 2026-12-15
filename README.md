# Enablid

**Enablid** is a research platform that studies both **how** students write (the writing *process*, through keystroke
dynamics) and **what** they write (the writing *product*, through NLP and psycholinguistic analysis). It combines the two
into an individual writing profile and gives researchers anonymised, exportable datasets and aggregate statistics.

> Enablid describes patterns in writing behaviour and text. It does **not** measure intelligence, cognitive ability or
> mental state, and it must not be used to diagnose students.

---

## Quick start

Needs Python 3.11 or newer.

```powershell
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # then edit SECRET_KEY, ADMIN_EMAIL, ADMIN_PASSWORD
uvicorn app.main:app --reload
```

Open http://localhost:8000.

* **Students** create an account on the home page. They then give consent, fill in background information, do the
  typing baseline and the paragraph tasks.
* **Researchers/admins** log in with the `ADMIN_EMAIL` account. Admins can add more researcher accounts under
  *Data export → Staff accounts*.

Optional demo data (synthetic participants, development databases only):

```powershell
python -m scripts.demo_data --n 12      # add
python -m scripts.demo_data --purge     # remove
```

Run the tests: `pytest -q`

---

## Workflow

1. Student registers and gets an anonymised participant ID (e.g. `ENB-7K3Q9X`).
2. Student reads and agrees to the research consent. **No data is collected before consent.**
3. Student fills in optional background information (L1/L2, proficiency, discipline, typing experience…).
4. **Typing baseline**: the student copies a passage. This measures motor typing speed with little planning load.
5. **Paragraph task**: the student writes on a given topic while every keystroke is recorded.
6. On submission the backend replays the raw events, runs keystroke, linguistic and psycholinguistic analysis,
   combines them and builds the writing profile.
7. The student sees their report. Researchers see anonymised individual reports, aggregate statistics and exports.

## Architecture

```
app/
  main.py               FastAPI app, page routing, security headers
  config.py             settings from environment / .env
  models.py             database schema (SQLAlchemy)
  consent.py            consent text & version (replace with your ethics-approved text)
  routers/              auth, participant, sessions (data collection), admin (researcher API)
  analysis/
    keystroke.py        writing-process metrics from the raw event log
    text.py             writing-product metrics: basic, lexical, grammar, syntax, cohesion, semantic, psycholinguistic
    registry.py         plug-in registry for text analysers + ANALYSIS_VERSION
    external.py         TAACO / TAALES / TAASSC / GAMET import adapters
    combined.py         derived indicators, flat feature vector, writing profile
    validation.py       data-quality checks
    pipeline.py         orchestrates analysis of one session (re-runnable)
    optional.py         optional back-ends (wordfreq, pyspellchecker, spaCy, LanguageTool, norm files)
  research/
    stats.py            descriptives, Pearson/Spearman, group ANOVA, k-means + PCA, silhouette
    simulate.py         synthetic keystroke generator (tests and demo data)
static/
  js/recorder.js        in-browser keystroke recorder
  js/report.js, charts.js
  pages/*.html          all pages
tests/                  end-to-end tests
scripts/demo_data.py    synthetic demo data
```

**Raw data and derived data are kept apart.** `keystroke_events` and `submitted_texts` are never modified by
analysis. Every metrics table records the `analysis_version` that produced it. After changing a method, bump
`ANALYSIS_VERSION` in `app/analysis/registry.py` and click **Recompute all analyses** on the researcher dashboard.

### Database tables

`users` (login identity, the only PII) · `participants` · `consent_records` · `writing_tasks` · `writing_sessions` ·
`keystroke_events` · `submitted_texts` (final + draft snapshots) · `baseline_results` · `typing_metrics` ·
`linguistic_metrics` · `psycholinguistic_metrics` · `external_tool_results` · `analysis_results` · `processing_logs` ·
`data_quality_records` · `writing_profiles` · `research_reports` · `audit_logs`

Multiple tasks, prompts and repeated sessions per participant are supported (`allow_repeat` on a task).

## Keystroke recording

`static/js/recorder.js` attaches **only** to the writing box of a task. For each event it records:

| Event | Fields |
|---|---|
| `keydown` / `keyup` | key, code, auto-repeat flag, time (ms since task start, `performance.now()`), wall-clock time |
| `input` | position, removed text, inserted text, input type (computed by diffing the text box), text length |
| `focus` / `blur` / `paste` / `resume` / `start` / `submit` | time |

* Every event has a sequence number, so order is preserved and re-sent batches are de-duplicated.
* Events are sent every 3 seconds and mirrored to `localStorage`. After a refresh or network drop the session resumes:
  the text is rebuilt from the raw input events and any unsent events are replayed.
* Paste and drop are blocked unless the task allows them. Attempts are logged.
* Spell-check and autocorrect are switched off in the writing box.

## Measures

### Writing process (keystrokes)
* **Basic:** total/active writing time, start latency, keystrokes, CPM, WPM (gross and active), process speed per
  10-second window (mean/min/max, coefficient of variation).
* **Timing:** dwell time; inter-keystroke intervals (all, and excluding pauses): mean, median, SD, min, max;
  within-word IKI; IKI before words, before long (≥7) and short (≤4) words; digraph latencies.
* **Pauses** (threshold 2 s, long ≥ 5 s, configurable): count, short/long, mean/max, frequency per minute and per
  100 words, inactive time, % of time pausing. Each pause is located from the replayed text: task start, between
  sentences, between words, within a word, before a revision, before moving the cursor, before inserting into
  earlier text. Includes the distribution across task deciles.
* **Bursts:** count, mean characters and words, longest, CV, ended by pause vs. by revision.
* **Revision:** backspace/delete presses, inserted/deleted/replaced/pasted characters, deletion episodes,
  selection replacements, immediate (leading-edge) vs. later (distant) revisions, mid-text insertions, words edited,
  sentences revised, editing time, deleted/typed ratio, corrections per 100 characters, early vs. late revisions,
  write↔edit switches.
* **Behaviour:** time to first sentence, sittings (resumes), focus losses, paste attempts, product/process ratio.
* **Integrity:** whether replaying the raw events reproduces the submitted text exactly.

### Writing product (text)
* **Basic:** words, characters, sentences, paragraphs, sentence length (mean/min/max/SD), word length, unique words,
  content/function words, syllables per word, Flesch reading ease.
* **Lexical (TAALES-like):** TTR, root TTR, lemma TTR, MATTR-50, MTLD, lexical density, mean content-word frequency
  (Zipf, via `wordfreq`), frequency bands, rare words, academic vocabulary (AWL subset), long words, repetition.
* **Grammar & mechanics (GAMET-like):** capitalisation, punctuation, repeated words, a/an, subject–verb agreement
  patterns, fragments, run-ons/comma splices, spelling (`pyspellchecker`), tense consistency, article/preposition/
  pronoun rates, errors per 100 words, error-free sentence ratio. Optional LanguageTool.
* **Syntax (TAASSC-like):** T-units, mean length of T-unit, clauses per sentence/T-unit, dependent/independent
  clauses, subordination and coordination ratios, simple/compound/complex/compound-complex sentences, sentence-type
  entropy, opener variety, noun-phrase length (with spaCy). Uses spaCy's dependency parse when installed, heuristics otherwise.
* **Cohesion (TAACO-like):** adjacent-sentence overlap (binary, Jaccard), TF-IDF cosine, topic continuity, semantic
  consistency, given/new information, pronoun reference, connectives by type, opening–closing similarity,
  sentence-similarity matrix.
* **Semantic:** keywords, main topic terms, similarity to the prompt, topic relevance, off-topic sentences, repeated ideas.
* **Psycholinguistic:** concreteness, age of acquisition, imageability, familiarity and valence come from norm files
  you provide (see below). Also lexical frequency and lexical accessibility.

### Combined indicators and profile
Fluency index, pause-based fluency, typing consistency, revision-adjusted speed, burst consistency, speed relative to
the participant's own baseline, revision ratios, and lexical/syntactic/accuracy/cohesion indices (0–100, for
within-study comparison only). The flat feature vector (`/api/admin/features`) drives correlations, the eight
process × product relationships from the specification, group comparisons (ANOVA F, η²) and k-means clustering with a
PCA projection.

## External NLP tools (TAACO, TAALES, TAASSC, GAMET)

These are desktop programs that read a folder of `.txt` files and write a CSV. To use them:

1. *Data export → Download all submitted texts* gives a zip of `<session-id>.txt` files.
2. Run the tool on the unzipped folder.
3. Upload the CSV under *Data export → External NLP tools*. Alternatively, put it in `data/external/<TOOL>/` and click
   *Re-scan*. Rows are matched to sessions by file name.

Until a tool's results are imported, reports show Enablid's built-in approximation of that tool's measures, labelled
*internal approximation*.

## Psycholinguistic norms

Put CSV files with columns `word,value` in `data/norms/`:

| File | Suggested source |
|---|---|
| `concreteness.csv` | Brysbaert, Warriner & Kuperman (2014) |
| `aoa.csv` | Kuperman, Stadthagen-Gonzalez & Brysbaert (2012) |
| `valence.csv` | Warriner, Kuperman & Brysbaert (2013) |
| `imageability.csv`, `familiarity.csv` | MRC Psycholinguistic Database / Glasgow Norms |

Check each source's licence before use.

## Optional back-ends

```powershell
pip install -r requirements-optional.txt
python -m spacy download en_core_web_sm     # parser-based syntax measures
# LanguageTool needs Java; then set USE_LANGUAGETOOL=1 in .env
```

The researcher dashboard lists which back-ends are active.

## Adding a new analysis method

```python
# e.g. in app/analysis/my_method.py, imported from app/analysis/registry.py
from app.analysis.registry import register_text_analyser

def embeddings_similarity(text: str, prompt: str | None) -> dict:
    ...
    return {"prompt_similarity": 0.71}

register_text_analyser("embeddings", embeddings_similarity)
```

The output appears in reports and exports. To recalculate stored sessions, bump `ANALYSIS_VERSION` and click
*Recompute*.

## Privacy, security and ethics

* Consent is required before any data collection. It is versioned and stored with a hash of the exact text shown.
  Changing `CONSENT_VERSION` in `app/consent.py` makes participants consent again.
* PII (email and password hash) lives only in `users`. Research data, reports and exports use participant IDs only.
* Passwords are hashed with PBKDF2-SHA256. API tokens are HMAC-signed and expire.
* Roles: `student`, `researcher`, `admin`. Students can see only their own sessions.
* Every researcher view and export of participant data is written to `audit_logs`.
* Participants can withdraw at any time, optionally deleting their data. Admins can also erase a participant's data.
  Withdrawn participants are excluded from statistics.
* Keystrokes are captured only inside the task's writing box. Password fields are never recorded.
* **For a real study:**
  * Serve over **HTTPS** (e.g. behind nginx or Caddy) to encrypt data in transit.
  * Use PostgreSQL with encrypted storage (disk or managed encryption at rest).
  * Set a strong `SECRET_KEY`.
  * Replace the consent text with your ethics-approved version.
  * Define the retention period (`DATA_RETENTION_DAYS`) and deletion procedure under your approved protocol.

## Development phases

| Phase | Status |
|---|---|
| 1 Basic platform: registration, IDs, consent, tasks, baseline, writing interface, recording, submission, dashboard | ✅ |
| 2 Advanced keystroke analysis: IKI, dwell, pauses, bursts, revisions, fluency, graphs | ✅ |
| 3 NLP: lexical, grammar, syntax, cohesion, semantic; TAACO/TAALES/TAASSC/GAMET import | ✅ built-in + import |
| 4 Combined analysis: features, correlations, profiles, visualisations, research reports | ✅ |
| 5 Advanced: clustering + PCA, group comparison, exports | ✅ first version. Next: supervised models once validated data exists |

## API

Interactive API docs: http://localhost:8000/docs
