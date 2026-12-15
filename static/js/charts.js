// Chart helpers (Chart.js) with one consistent visual system:
// thin marks, recessive grid, fixed categorical order, hover tooltips on by default,
// and a "Show data" table under every chart so nothing relies on colour alone.
const Charts = (() => {
  const C = {
    s1: "#257de0", s2: "#f47230", s3: "#00b894",
    grid: "#e7e7e7", ink: "#191919", ink2: "#666666", surface: "#ffffff",
  };
  if (window.Chart) {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 12;
    Chart.defaults.color = C.ink2;
    Chart.defaults.borderColor = C.grid;
    Chart.defaults.plugins.legend.display = false;
    Chart.defaults.plugins.tooltip.backgroundColor = C.ink;
    Chart.defaults.plugins.tooltip.padding = 8;
    Chart.defaults.maintainAspectRatio = false;
    Chart.defaults.animation = false;
  }
  const axis = (title, extra = {}) => ({ title: { display: !!title, text: title, color: C.ink2 }, grid: { color: C.grid },
    border: { display: false }, ticks: { color: C.ink2, maxTicksLimit: 8 }, ...extra });

  function box(container, title, subtitle = "", tall = false) {
    const wrap = document.createElement("div");
    wrap.className = "card";
    wrap.innerHTML = `<h3>${Enablid.esc(title)}</h3>${subtitle ? `<p class="small muted" style="margin-top:0">${subtitle}</p>` : ""}
      <div class="chart-box ${tall ? "tall" : ""}"><canvas></canvas></div>`;
    container.appendChild(wrap);
    return wrap;
  }

  function dataTable(wrap, headers, rows) {
    const d = document.createElement("details");
    d.className = "small no-print";
    d.innerHTML = `<summary class="muted" style="cursor:pointer;margin-top:.5rem">Show data</summary>
      <div class="table-wrap" style="max-height:240px;overflow:auto"><table><thead><tr>${headers.map(h => `<th>${Enablid.esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(r => `<tr>${r.map(v => `<td class="num">${Enablid.fmt(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    wrap.appendChild(d);
  }

  function noData(container, title, msg = "Not enough data for this chart.") {
    const w = document.createElement("div");
    w.className = "card";
    w.innerHTML = `<h3>${Enablid.esc(title)}</h3><p class="muted small">${msg}</p>`;
    container.appendChild(w);
  }

  function line(container, { title, subtitle, labels, values, xTitle, yTitle, color = C.s1 }) {
    if (!values || !values.length) return noData(container, title);
    const w = box(container, title, subtitle);
    new Chart(w.querySelector("canvas"), {
      type: "line",
      data: { labels, datasets: [{ data: values, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 0,
        pointHoverRadius: 4, tension: 0.25 }] },
      options: { interaction: { mode: "index", intersect: false }, scales: { x: axis(xTitle), y: axis(yTitle, { beginAtZero: true }) } },
    });
    dataTable(w, [xTitle || "x", yTitle || "y"], labels.map((l, i) => [l, values[i]]));
  }

  function bars(container, { title, subtitle, labels, values, xTitle, yTitle, color = C.s1, horizontal = false }) {
    if (!values || !values.length || values.every(v => !v)) return noData(container, title);
    const w = box(container, title, subtitle);
    new Chart(w.querySelector("canvas"), {
      type: "bar",
      data: { labels, datasets: [{ data: values, backgroundColor: color, borderRadius: 4, borderSkipped: "start",
        maxBarThickness: 36, categoryPercentage: 0.85, barPercentage: 0.9 }] },
      options: { indexAxis: horizontal ? "y" : "x", scales: { x: axis(xTitle, horizontal ? { beginAtZero: true } : { grid: { display: false } }),
        y: axis(yTitle, horizontal ? { grid: { display: false } } : { beginAtZero: true }) } },
    });
    dataTable(w, [xTitle || "category", yTitle || "value"], labels.map((l, i) => [l, values[i]]));
  }

  // series: [{label, points:[[x,y],...]}] - at most 3 series (all-pairs colour cap)
  function scatter(container, { title, subtitle, series, xTitle, yTitle, extraLabel }) {
    const all = series.flatMap(s => s.points);
    if (!all.length) return noData(container, title);
    const colors = [C.s1, C.s2, C.s3];
    const w = box(container, title, subtitle);
    new Chart(w.querySelector("canvas"), {
      type: "scatter",
      data: { datasets: series.slice(0, 3).map((s, i) => ({ label: s.label, data: s.points.map(([x, y, extra]) => ({ x, y, extra })),
        backgroundColor: colors[i] + "cc", borderColor: C.surface, borderWidth: 1.5, pointRadius: 4.5, pointHoverRadius: 6 })) },
      options: {
        plugins: {
          legend: { display: series.length > 1, position: "top", align: "start", labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true } },
          tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label ? ctx.dataset.label + ": " : ""}${xTitle} ${Enablid.fmt(ctx.raw.x)}, ${yTitle} ${Enablid.fmt(ctx.raw.y)}${ctx.raw.extra ? " (" + ctx.raw.extra + ")" : ""}` } },
        },
        scales: { x: axis(xTitle), y: axis(yTitle, { beginAtZero: true }) },
      },
    });
    dataTable(w, [...(series.length > 1 ? ["series"] : []), xTitle, yTitle, ...(extraLabel ? [extraLabel] : [])],
      series.flatMap(s => s.points.map(p => [...(series.length > 1 ? [s.label] : []), p[0], p[1], ...(extraLabel ? [p[2]] : [])])));
  }

  // Sequential (0..1, blue) or diverging (-1..1, red <- gray -> blue) heatmap as an HTML table.
  function lerp(a, b, t) {
    const pa = [1, 3, 5].map(i => parseInt(a.slice(i, i + 2), 16)), pb = [1, 3, 5].map(i => parseInt(b.slice(i, i + 2), 16));
    return "#" + pa.map((v, i) => Math.round(v + (pb[i] - v) * t).toString(16).padStart(2, "0")).join("");
  }
  function cellColor(v, diverging) {
    if (v === null || v === undefined) return "#f6f6f6";
    if (!diverging) return lerp("#efefef", "#1757ac", Math.max(0, Math.min(1, v)));
    return v >= 0 ? lerp("#efefef", "#1757ac", Math.min(1, v)) : lerp("#efefef", "#c62f30", Math.min(1, -v));
  }
  function heatmap(container, { title, subtitle, rowLabels, colLabels, matrix, diverging = false }) {
    if (!matrix || !matrix.length) return noData(container, title);
    const w = document.createElement("div");
    w.className = "card";
    const legend = diverging
      ? `<div class="legend"><span><i style="background:#c62f30"></i>−1 negative</span><span><i style="background:#efefef;border:1px solid #ccc"></i>0 none</span><span><i style="background:#1757ac"></i>+1 positive</span></div>`
      : `<div class="legend"><span><i style="background:#efefef;border:1px solid #ccc"></i>0 (no overlap)</span><span><i style="background:#1757ac"></i>1 (identical)</span></div>`;
    w.innerHTML = `<h3>${Enablid.esc(title)}</h3>${subtitle ? `<p class="small muted" style="margin-top:0">${subtitle}</p>` : ""}
      <div class="table-wrap"><table class="heatmap"><thead><tr><th></th>${colLabels.map(c => `<th class="col">${Enablid.esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${matrix.map((row, i) => `<tr><th>${Enablid.esc(rowLabels[i])}</th>${row.map((v, j) => {
        const bg = cellColor(v, diverging);
        const dark = v !== null && Math.abs(v) > 0.55;
        return `<td style="background:${bg};color:${dark ? "#fff" : "#191919"}" data-tip="${Enablid.esc(rowLabels[i])} × ${Enablid.esc(colLabels[j])}: ${v === null ? "n/a" : v}">${v === null ? "" : (Math.abs(v) >= 0.995 ? "1" : v.toFixed(2).replace(/^(-?)0\./, "$1."))}</td>`;
      }).join("")}</tr>`).join("")}</tbody></table></div>${legend}`;
    container.appendChild(w);
    attachTips(w);
  }

  let tipEl;
  function attachTips(root) {
    if (!tipEl) { tipEl = document.createElement("div"); tipEl.className = "tooltip hidden"; document.body.appendChild(tipEl); }
    root.querySelectorAll("[data-tip]").forEach(el => {
      el.addEventListener("mouseenter", () => { tipEl.textContent = el.dataset.tip; tipEl.classList.remove("hidden"); });
      el.addEventListener("mousemove", (e) => { tipEl.style.left = e.clientX + 12 + "px"; tipEl.style.top = e.clientY + 12 + "px"; });
      el.addEventListener("mouseleave", () => tipEl.classList.add("hidden"));
    });
  }

  return { C, line, bars, scatter, heatmap, noData, attachTips };
})();
