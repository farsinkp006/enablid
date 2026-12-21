// Renders an individual session report (student view and researcher view).
const Report = (() => {
  const { esc, fmt, ms, $ } = Enablid;
  const LOC = { task_start: "Before starting", between_sentences: "Between sentences", between_words: "Between words",
    within_word: "Within a word", before_revision: "Before a revision", mid_text_insertion: "Before inserting into earlier text",
    before_navigation: "Before moving the cursor", unknown: "Other" };

  function stat(label, value, sub = "") {
    return `<div class="stat"><div class="label">${esc(label)}</div><div class="value">${value}</div>${sub ? `<div class="sub">${sub}</div>` : ""}</div>`;
  }

  function tabs(root, names) {
    const bar = document.createElement("div");
    bar.className = "tabs no-print";
    const panes = {};
    names.forEach(([key, label], i) => {
      const b = document.createElement("button");
      b.textContent = label;
      if (i === 0) b.classList.add("active");
      b.onclick = () => {
        bar.querySelectorAll("button").forEach(x => x.classList.toggle("active", x === b));
        Object.entries(panes).forEach(([k, p]) => p.classList.toggle("hidden", k !== key));
      };
      bar.appendChild(b);
      const pane = document.createElement("section");
      if (i > 0) pane.classList.add("hidden");
      panes[key] = pane;
    });
    root.appendChild(bar);
    Object.values(panes).forEach(p => root.appendChild(p));
    return panes;
  }

  function render(root, r, { researcher = false } = {}) {
    root.innerHTML = "";
    const head = document.createElement("div");
    head.innerHTML = `<div class="row"><div class="spacer"><h1>Writing report</h1>
      <div class="muted">Participant <b>${esc(r.participant_code)}</b> · ${esc(r.task.title)} ·
      submitted ${r.session.submitted_at ? new Date(r.session.submitted_at).toLocaleString() : "—"} ·
      analysis v${esc(r.analysis.version || "—")}</div></div>
      <button class="btn secondary small no-print" onclick="window.print()">Print / save PDF</button></div>`;
    root.appendChild(head);
    if (r.analysis.status !== "done") {
      root.insertAdjacentHTML("beforeend", `<div class="alert info">Analysis status: ${esc(r.analysis.status || "pending")}</div>`);
      if (!r.typing) return;
    }
    if (r.session.kind === "baseline") return renderBaseline(root, r);

    const names = [["profile", "Writing profile"], ["typing", "Typing behaviour"], ["language", "Linguistic analysis"],
      ["text", "Submitted text"]];
    if (researcher) names.push(["data", "Data quality & tools"]);
    const panes = tabs(root, names);
    renderProfile(panes.profile, r);
    renderTyping(panes.typing, r);
    renderLanguage(panes.language, r);
    panes.text.innerHTML = `<div class="card"><h3>Topic</h3><div class="prompt">${esc(r.task.prompt)}</div>
      <h3>Submitted text</h3><pre class="text">${esc(r.text || "")}</pre></div>`;
    if (researcher) renderData(panes.data, r);
  }

  function renderBaseline(root, r) {
    const b = r.baseline || {};
    root.insertAdjacentHTML("beforeend", `<div class="grid c4" style="margin:1rem 0">
      ${stat("Net speed", fmt(b.net_wpm, 1) + " wpm", "accuracy-adjusted")}
      ${stat("Accuracy", fmt(b.accuracy_pct, 1) + "%", "compared with the passage")}
      ${stat("Typing interval (median)", ms(b.iki_typing?.median), "between key presses")}
      ${stat("Key hold time (mean)", ms(b.dwell?.mean), "dwell time")}</div>
      <p class="muted small">This copy-typing baseline describes your typing speed when no planning is needed. Your paragraph
      reports compare composition speed with it.</p>`);
    const g = document.createElement("div"); g.className = "grid c2"; root.appendChild(g);
    const h = b.series?.iki_histogram;
    if (h) Charts.bars(g, { title: "Inter-keystroke interval distribution", labels: h.labels, values: h.counts, xTitle: "interval (ms)", yTitle: "key presses" });
    const s = b.series?.cpm_over_time || [];
    Charts.line(g, { title: "Typing speed over time", labels: s.map((_, i) => i * 10), values: s, xTitle: "time (s)", yTitle: "characters / min" });
  }

  function renderProfile(pane, r) {
    const p = r.profile;
    if (!p) { pane.innerHTML = `<p class="muted">Profile not available.</p>`; return; }
    const dims = Object.entries(p.dimensions).map(([k, v]) => `<div class="dim"><span>${esc(k)}</span>
      <div class="bar" role="img" aria-label="${esc(k)} ${v ?? "not available"} of 100"><span style="width:${v ?? 0}%"></span></div>
      <span class="small" style="text-align:right">${v === null ? "—" : Math.round(v)}${p.levels[k] ? ` <span class="muted">${p.levels[k]}</span>` : ""}</span></div>`).join("");
    const t = r.typing.basic, l = r.linguistic.basic;
    pane.innerHTML = `<div class="grid c4" style="margin-bottom:1rem">
      ${stat("Words written", fmt(l.words), `${fmt(l.sentences)} sentences`)}
      ${stat("Writing time", ms(t.total_writing_time_ms), `started after ${ms(t.time_before_start_ms)}`)}
      ${stat("Words per minute", fmt(t.words_per_minute, 1), `${fmt(t.chars_per_minute, 0)} characters / min`)}
      ${stat("Text revised", fmt(p.revision.percent_text_revised, 1) + "%", "of typed characters deleted")}</div>
      <div class="grid c2"><div class="card"><h3>Profile dimensions (0-100)</h3>${dims}
        <p class="small muted">Indices are bounded summaries for comparing sessions within this study; they are not normed test scores.</p></div>
      <div class="card"><h3>Observed writing patterns</h3><ul>${p.observations.map(o => `<li>${esc(o)}</li>`).join("")}</ul></div></div>
      <div class="grid c2"><div class="card"><h3>Writing fluency</h3>${Enablid.kvList(p.fluency)}</div>
      <div class="card"><h3>Revision behaviour</h3>${Enablid.kvList({ ...p.revision, immediate_corrections: p.revision.immediate_vs_distant?.immediate,
        later_revisions: p.revision.immediate_vs_distant?.distant })}</div></div>
      <p class="disclaimer">${esc(p.disclaimer)}</p>`;
  }

  function renderTyping(pane, r) {
    const T = r.typing, S = r.series || {};
    pane.innerHTML = `<div class="grid c4" style="margin-bottom:1rem">
      ${stat("Keystrokes", fmt(T.basic.total_keystrokes), `${fmt(T.basic.keystrokes_per_minute, 0)} per minute`)}
      ${stat("Median interval", ms(T.timing.iki_typing.median), `SD ${ms(T.timing.iki_typing.sd)} (excl. pauses)`)}
      ${stat("Key hold (dwell)", ms(T.timing.dwell.mean), `median ${ms(T.timing.dwell.median)}`)}
      ${stat("Pauses ≥ " + T.pauses.threshold_ms / 1000 + " s", fmt(T.pauses.total_pauses), `${fmt(T.pauses.pause_time_pct, 1)}% of time`)}
      ${stat("Typing bursts", fmt(T.bursts.count), `mean ${fmt(T.bursts.mean_chars, 0)} chars, longest ${fmt(T.bursts.longest_chars)}`)}
      ${stat("Backspace / Delete", fmt(T.revision.total_corrections), `${fmt(T.revision.deleted_chars)} characters deleted`)}
      ${stat("Later revisions", fmt(T.revision.distant_deletions + T.revision.mid_text_insertions), `${fmt(T.revision.sentences_revised)} sentences revised`)}
      ${stat("Time to first sentence", ms(T.behaviour.time_to_first_sentence_ms), `${fmt(T.behaviour.writing_sessions)} sitting(s)`)}</div>`;
    const g = document.createElement("div"); g.className = "grid c2"; pane.appendChild(g);
    const cpm = S.cpm_over_time || [];
    Charts.line(g, { title: "Writing speed over time", subtitle: "Characters produced in each 10-second window",
      labels: cpm.map((_, i) => i * 10), values: cpm, xTitle: "time (s)", yTitle: "characters / min" });
    const tl = S.text_length_over_time || [];
    Charts.line(g, { title: "Text production over time", subtitle: "Length of the text as it grew (drops are deletions)",
      labels: tl.map(p => p[0]), values: tl.map(p => p[1]), xTitle: "time (s)", yTitle: "characters in text", color: Charts.C.s3 });
    if (S.iki_histogram) Charts.bars(g, { title: "Inter-keystroke interval distribution", labels: S.iki_histogram.labels,
      values: S.iki_histogram.counts, xTitle: "interval (ms)", yTitle: "key presses" });
    if (S.dwell_histogram) Charts.bars(g, { title: "Key hold (dwell) time distribution", labels: S.dwell_histogram.labels,
      values: S.dwell_histogram.counts, xTitle: "dwell (ms)", yTitle: "key presses" });
    Charts.scatter(g, { title: "Pauses during writing", subtitle: `Each dot is a pause of ${T.pauses.threshold_ms / 1000} s or longer`,
      series: [{ label: "pause", points: (S.pauses || []).map(p => [p[0], Math.round(p[1] / 100) / 10, LOC[p[2]] || p[2]]) }],
      xTitle: "time (s)", yTitle: "pause (s)", extraLabel: "location" });
    const loc = T.pauses.by_location || {};
    Charts.bars(g, { title: "Where pauses happened", labels: Object.keys(loc).map(k => LOC[k] || k),
      values: Object.values(loc).map(v => v.count), xTitle: "pauses", yTitle: "", horizontal: true });
    const rv = S.revisions || [];
    Charts.scatter(g, { title: "Revisions over time", subtitle: "Deletions at the end of the text (immediate) vs edits in earlier text",
      series: [{ label: "Immediate correction", points: rv.filter(x => x[2]).map(x => [x[0], 1]) },
        { label: "Revision of earlier text", points: rv.filter(x => !x[2]).map(x => [x[0], 2]) }],
      xTitle: "time (s)", yTitle: "type (1 = immediate, 2 = earlier text)" });
    Charts.bars(g, { title: "Pauses across the task", subtitle: "Number of pauses in each tenth of the writing time",
      labels: ["0-10%", "10-20%", "20-30%", "30-40%", "40-50%", "50-60%", "60-70%", "70-80%", "80-90%", "90-100%"],
      values: T.pauses.distribution_by_decile, xTitle: "part of task", yTitle: "pauses" });
    Charts.scatter(g, { title: "Pause before a word vs word length", subtitle: "Interval before the first letter of each word",
      series: [{ label: "word", points: (S.word_onsets || []).map(p => [p[0], p[1]]) }], xTitle: "word length (letters)", yTitle: "interval (ms)" });
    const dg = T.timing.top_digraphs || [];
    Charts.bars(g, { title: "Common letter pairs (digraph latency)", labels: dg.map(d => d.digraph), values: dg.map(d => d.mean_ms),
      xTitle: "letter pair", yTitle: "mean interval (ms)" });
    pane.insertAdjacentHTML("beforeend", `<div class="grid c3">
      <div class="card"><h3>Timing</h3>${Enablid.kvList({ ...flat("iki_all", T.timing.iki_all), iki_before_word_mean: T.timing.iki_before_word_mean,
        iki_within_word_mean: T.timing.iki_within_word_mean, iki_before_long_words_mean: T.timing.iki_before_long_words_mean,
        iki_before_short_words_mean: T.timing.iki_before_short_words_mean })}</div>
      <div class="card"><h3>Pauses</h3>${Enablid.kvList(T.pauses)}</div>
      <div class="card"><h3>Revision</h3>${Enablid.kvList(T.revision)}</div></div>`);
  }

  const flat = (prefix, obj) => Object.fromEntries(Object.entries(obj || {}).map(([k, v]) => [`${prefix}_${k}`, v]));

  function renderLanguage(pane, r) {
    const L = r.linguistic, b = L.basic, lx = L.lexical, g = L.grammar, sx = L.syntax, ch = L.cohesion, se = L.semantic;
    pane.innerHTML = `<div class="grid c4" style="margin-bottom:1rem">
      ${stat("Lexical diversity (MTLD)", fmt(lx.mtld, 1), `TTR ${fmt(lx.type_token_ratio, 2)}`)}
      ${stat("Lexical density", fmt(lx.lexical_density, 2), "content words / all words")}
      ${stat("Mean sentence length", fmt(b.mean_sentence_length, 1) + " words", `range ${b.min_sentence_length}-${b.max_sentence_length}`)}
      ${stat("Clauses per sentence", fmt(sx.clauses_per_sentence, 2), `subordination ${fmt(sx.subordination_ratio, 2)}`)}
      ${stat("Flagged issues", fmt(g.error_count), `${fmt(g.errors_per_100_words, 1)} per 100 words`)}
      ${stat("Academic vocabulary", fmt(lx.academic_word_pct, 1) + "%", `${fmt(lx.academic_word_count)} words`)}
      ${stat("Sentence-to-sentence similarity", fmt(ch.adjacent_sentence_cosine, 2), "0 = none, 1 = identical")}
      ${stat("Topic relevance", fmt(se.prompt_similarity, 2), "similarity with the prompt")}</div>`;
    const grid = document.createElement("div"); grid.className = "grid c2"; pane.appendChild(grid);
    const sl = b.sentence_lengths || [];
    Charts.bars(grid, { title: "Sentence length", labels: sl.map((_, i) => "S" + (i + 1)), values: sl, xTitle: "sentence", yTitle: "words" });
    const types = sx.sentence_types || {};
    Charts.bars(grid, { title: "Sentence types", labels: Object.keys(types).map(k => k.replace("_", "-")), values: Object.values(types),
      xTitle: "type", yTitle: "sentences" });
    if (lx.frequency_distribution) {
      const order = ["very_common (>=5)", "common (4-5)", "mid (3-4)", "rare (<3)"];
      Charts.bars(grid, { title: "Vocabulary frequency", subtitle: "Content words by corpus frequency (Zipf scale)",
        labels: order, values: order.map(k => lx.frequency_distribution[k] || 0), xTitle: "frequency band", yTitle: "words" });
    }
    const conn = ch.connectives_by_type || {};
    Charts.bars(grid, { title: "Connectives and transition words", labels: Object.keys(conn), values: Object.values(conn),
      xTitle: "", yTitle: "", horizontal: true });
    const n = (ch.similarity_matrix || []).length;
    Charts.heatmap(grid, { title: "Sentence similarity", subtitle: "Lexical (TF-IDF) similarity between every pair of sentences",
      rowLabels: Array.from({ length: n }, (_, i) => "S" + (i + 1)), colLabels: Array.from({ length: n }, (_, i) => "S" + (i + 1)),
      matrix: ch.similarity_matrix });
    const issues = (g.errors || []).slice(0, 40);
    pane.insertAdjacentHTML("beforeend", `
      <div class="grid c3">
        <div class="card"><h3>Vocabulary</h3>${Enablid.kvList(lx)}
          <p class="small"><b>Keywords:</b> ${esc((se.keywords || []).join(", "))}</p>
          ${lx.academic_words?.length ? `<p class="small"><b>Academic words:</b> ${esc(lx.academic_words.join(", "))}</p>` : ""}
          ${lx.rare_words?.length ? `<p class="small"><b>Less frequent words:</b> ${esc(lx.rare_words.join(", "))}</p>` : ""}</div>
        <div class="card"><h3>Syntactic complexity</h3>${Enablid.kvList(sx)}<p class="small muted">${esc(sx.source)}</p></div>
        <div class="card"><h3>Cohesion</h3>${Enablid.kvList(ch)}</div>
      </div>
      <div class="grid c2">
        <div class="card"><h3>Grammar and mechanics</h3>${Enablid.kvList({ ...g, ...flat("tense", g.tense) })}
          <p class="small muted">Spelling source: ${esc(g.spelling_source)}</p></div>
        <div class="card"><h3>Flagged issues</h3>${issues.length ? `<div class="table-wrap" style="max-height:420px;overflow:auto"><table>
          <thead><tr><th>Type</th><th>Issue</th><th>Context</th></tr></thead><tbody>${issues.map(e =>
          `<tr><td class="small">${esc(e.category.replaceAll("_", " "))}</td><td class="small">${esc(e.message)}</td><td class="small muted">${esc(e.context)}</td></tr>`).join("")}
          </tbody></table></div>` : '<p class="muted">No issues flagged.</p>'}
          <p class="small muted">Automatic checks can miss errors and flag correct text - treat them as prompts, not verdicts.</p></div>
      </div>
      <div class="card"><h3>Psycholinguistic word properties</h3>${psyTable(r.psycholinguistic)}</div>`);
  }

  function psyTable(psy) {
    if (!psy) return "";
    const rows = Object.entries(psy).filter(([, v]) => v && typeof v === "object");
    return `<table><thead><tr><th>Property</th><th class="num">Mean</th><th>Details</th></tr></thead><tbody>${rows.map(([k, v]) =>
      `<tr><td>${esc(k.replaceAll("_", " "))}</td><td class="num">${v.available ? fmt(v.mean ?? v.mean_zipf ?? v.pct_high_frequency) : "—"}</td>
       <td class="small muted">${v.available ? (v.coverage_pct !== undefined ? `coverage ${fmt(v.coverage_pct)}%` : esc(v.note || v.source || "")) : esc(v.note)}</td></tr>`).join("")}
      </tbody></table><p class="small muted">${esc(psy.note || "")}</p>`;
  }

  function renderData(pane, r) {
    const q = r.quality || [];
    const ig = r.analysis?.combined?.integrity;
    const igLabel = { own_typing: ["good", "✓ looks like own typing"], check: ["warn", "! check"], likely_copied: ["bad", "✕ likely copied"] };
    const igCard = ig ? `<div class="card"><h3>Copy-paste checks <span class="badge ${igLabel[ig.verdict][0]}">${igLabel[ig.verdict][1]}</span></h3>
      ${ig.flags.length ? `<ul>${ig.flags.map(f => `<li>${f.level === "copied" ? "✕" : "!"} ${esc(f.message)}</li>`).join("")}</ul>` : "<p class=\"small\">No issues found.</p>"}
      ${Enablid.kvList(ig.numbers)}<p class="small muted">${esc(ig.note)}</p></div>` : "";
    pane.innerHTML = igCard + `<div class="card"><h3>Data quality checks</h3><table><thead><tr><th>Check</th><th>Result</th><th>Details</th></tr></thead><tbody>
      ${q.map(c => `<tr><td>${esc(c.check.replaceAll("_", " "))}</td><td><span class="badge ${c.passed ? "good" : c.severity === "error" ? "bad" : "warn"}">${c.passed ? "pass" : c.severity}</span></td>
        <td class="small muted">${esc(JSON.stringify(c.details))}</td></tr>`).join("")}</tbody></table>
      <p class="small">Integrity: raw events reproduce submitted text — <b>${esc(String(r.typing?.integrity?.replayed_text_matches_submission))}</b></p></div>
      <div class="card"><h3>NLP tool results</h3>${Object.entries(r.external_tools || {}).map(([tool, v]) =>
        `<h4 style="margin:.8rem 0 .3rem">${esc(tool)} <span class="badge ${v.source === "imported_csv" ? "good" : "info"}">${esc(v.source.replaceAll("_", " "))}</span></h4>
         ${Enablid.kvList(v.metrics)}`).join("")}</div>
      <div class="card"><h3>Processing log</h3><table><tbody>${(r.logs || []).map(l =>
        `<tr><td class="small muted">${new Date(l.at).toLocaleString()}</td><td>${Enablid.statusBadge(l.level === "error" ? "failed" : "done")}</td><td class="small"><pre style="white-space:pre-wrap;margin:0">${esc(l.message)}</pre></td></tr>`).join("")}</tbody></table></div>`;
  }

  return { render };
})();
