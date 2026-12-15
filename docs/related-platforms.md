# Similar platforms and where Enablid fits

*Desk research, December 2026. Product claims come from the vendors' or authors' own pages; check the linked sources
before citing them.*

## Summary

Yes, similar tools exist, but they fall into separate groups and **none of the ones found combines all of Enablid's
pieces in a single web platform**:

1. **Research keystroke loggers** record *how* people write (Inputlog, ScriptLog, Translog, CyWrite,
   FlexKeyLogger, TypeFlow).
2. **Text-analysis tools** measure *what* people write (Coh-Metrix, the TAACO / TAALES / TAASSC / GAMET suite,
   Writing Pal).
3. **Classroom "writing replay" products** check authorship and AI use (Draftback, Grammarly Authorship,
   Turnitin Clarity, GPTZero Writing Report).
4. **Assessment research** links process data to writing quality (ETS / NAEP keystroke studies, the Kaggle
   "Linking Writing Processes to Writing Quality" competition, the KLiCKe corpus).

In current practice, researchers collect logs in one tool, run the text through a second tool, and merge the
results by hand. Enablid's distinguishing feature is doing all of that in one browser-based platform:

- consent, a copy-typing baseline, keystroke logging, NLP analysis, combined indicators, individual profiles, and
  group statistics and clustering;
- import of the established TAACO / TAALES / TAASSC / GAMET outputs.

## 1. Research keystroke loggers

| Tool | Type | Notes |
|---|---|---|
| **Inputlog** (Univ. of Antwerp) | Windows desktop | The most widely used keylogger in writing research. Logs any Windows application; rich process analyses (pauses, revisions, source use). Free for researchers. Lab-based, not web-based. |
| **ScriptLog** | Desktop | Designed for experiments, can be combined with eye-tracking. A 2026 paper could not find a downloadable release. |
| **Translog** | Desktop | Focused on translation research. |
| **CyWrite** | Web | Simple editor with keystroke logging, eye tracking and automated writing evaluation. Its public release is described as only a demo. |
| **FlexKeyLogger** (Tian, Crossley et al.) | Web, open source | A ReactJS keystroke logger for online data collection. Closest to Enablid's recorder. |
| **TypeFlow** (Garcés-Manzanera) | Web | Recent browser-based logging workflow that records keyboard, editing, selection, mouse and focus events. "Open Core" licensing. |
| ResearchLogger | Desktop (Python) | Built on PyKeylogger. |

**Gap Enablid fills:** these tools collect and visualise the process. Apart from CyWrite, they do not analyse the
final text, and none builds a combined process-and-product profile or a research dashboard.

## 2. Text-analysis tools

| Tool | Notes |
|---|---|
| **Coh-Metrix** | Over 200 indices of cohesion, language and readability. A classic in writing-quality research. |
| **TAACO / TAALES / TAASSC / GAMET** (Kyle, Crossley et al.) | Desktop tools for cohesion, lexical sophistication, syntactic complexity and grammar/mechanics. They batch-process folders of `.txt` files; Enablid exports in that format and imports their CSVs. |
| **Writing Pal** | Intelligent tutoring system for writing, built on these kinds of linguistic features. |

**Gap Enablid fills:** these tools see only the final text, with no information about how it was produced.

## 3. Classroom writing-replay products

| Product | Notes |
|---|---|
| **Draftback** (2014) | Replays Google Docs revision history. |
| **Grammarly Authorship** | Tracks Word, Google Docs and Grammarly editor sessions. Replay, with colour-coding for typed, pasted and AI-generated text. |
| **Turnitin Clarity** | Its own writing space; reports for instructors. |
| **GPTZero Writing Report** | Replay across several editors. |

These use similar raw data to Enablid, but for a different purpose: checking **academic integrity** (did the
student write it, or did AI?), not research. They don't produce psycholinguistic or statistical research outputs or
anonymised datasets. Enablid should keep its research framing and not drift into AI-detection claims.

## 4. Assessment and research evidence (useful for the methods section)

- **ETS (Deane and colleagues)** analysed keystroke logs from CBAL pilots and the 2011 NAEP writing assessment.
  Many process features correlated with human scores. However, features are **task-dependent** and only
  **moderately stable across occasions**, which supports Enablid's multiple-task design and its baseline task.
- **Conijn et al. (2021):** 54 keystroke features from 126 ESL writers. The link between keystroke data and
  writing quality was fairly limited and changed during writing. This is a reason to combine process *and* product
  features, as Enablid does.
- **Kaggle "Linking Writing Processes to Writing Quality" (2023):** predicted essay scores from keystroke logs.
  The top solutions relied on heavy feature engineering and ensembles. It is a useful benchmark for Enablid's
  Phase 5 machine learning.
- **KLiCKe corpus (Tian, Crossley & Van Waes):** about 5,000 argumentative essays with keystroke logs, holistic
  scores, demographics, typing skill and vocabulary measures. It is open and could validate Enablid's features
  before its own data collection grows.
- Recent ACL work (2026) predicts CEFR level from revision episodes and groups keystroke features into theoretical
  families (fluency, pausing, revision), similar to Enablid's indicator groups.

## Implications for Enablid

1. **Validate against established tools.** Compare Enablid's built-in measures with Inputlog outputs (process) and
   TAALES / TAASSC / TAACO outputs (product) on the same texts. The import feature already supports the product side.
2. **Use public data.** Run Enablid's analysis pipeline on the KLiCKe corpus to check which combined features track
   writing quality before relying on Enablid's own sample.
3. **Respect task dependence.** Compare participants within the same task and prompt (the analytics task filter
   does this), and report test–retest stability when the same participant writes more than once.
4. **Position clearly.** Enablid is a research instrument, not an authorship or AI detector, and not a diagnostic tool.

## Sources

- Inputlog: https://en.wikipedia.org/wiki/Inputlog · https://www.inputlog.net/community/
- Keystroke logging in writing research (Van Waes et al.): https://researchgate.net/profile/Luuk-Van-Waes/publication/243971626_Keystroke_Logging_in_Writing_Research/links/5465d4290cf2f5eb17ff92f4/Keystroke-Logging-in-Writing-Research.pdf
- Hylog (2026, survey of loggers incl. ScriptLog, CyWrite): https://arxiv.org/html/2601.17753v1
- FlexKeyLogger demo: https://github.com/terryyutian/keylogging-demo-webpage
- TypeFlow: https://typeflowlogger.com/ · https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6737100
- ResearchLogger: https://github.com/roxana-lafuente/ResearchLogger
- Keystroke logging in L2 writing research: https://www.sciencedirect.com/science/article/abs/pii/S2772766124000855
- KLiCKe corpus: https://github.com/terryyutian/KLiCKe-Corpus · https://www.jowr.org/jowr/article/view/1556
- Coh-Metrix: https://pubmed.ncbi.nlm.nih.gov/15354684/
- Linguistic features of writing quality: https://glotta.ntua.gr/NLP/NLP-PostGrad/2018/State-Of-The-Art-Creative_Writing/Linguistic_Features_of_Writing_Quality.pdf
- Conijn et al. 2021, early prediction of writing quality: https://link.springer.com/article/10.1007/s40593-021-00268-w
- Conijn, Roeser & van Zaanen 2019: https://link.springer.com/content/pdf/10.1007/s11145-019-09953-8.pdf
- Process-based writing assessment (2026): https://aclanthology.org/2026.aimecon-wip.46.pdf
- CEFR from revision features (2026): https://aclanthology.org/2026.nlp4call-1.6.pdf
- Kaggle competition summary: https://kaggle-solutions-quartz.pages.dev/competitions/Linking-Writing-Processes-to-Writing-Quality
- ETS (Deane): https://ets.org/Media/Research/pdf/Research_Notes_Deane.pdf · https://www.ets.org/research/policy_research_reports/publications/report/2012/jgrd.html · https://www.ets.org/research/policy_research_reports/publications/report/2015/junq.html
- NAEP keystroke patterns: https://link.springer.com/10.1007/s10758-019-09412-x
- Writing replay tools: https://gptzero.me/news/best-writing-replay-tools/ · https://www.grammarly.com/blog/academic-writing/grammarly-authorship/ · https://jitp.commons.gc.cuny.edu/draftback-to-the-future-a-tool-for-writing-process-analysis
- Grounding LLM feedback in keystrokes (2025): https://arxiv.org/html/2508.13543v1
