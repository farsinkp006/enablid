// Shared helpers: auth token, API calls, navigation, formatting.
const Enablid = (() => {
  const TOKEN = "enablid_token";
  const ROLE = "enablid_role";

  const token = () => localStorage.getItem(TOKEN);
  const role = () => localStorage.getItem(ROLE);
  function setAuth(t, r) { localStorage.setItem(TOKEN, t); localStorage.setItem(ROLE, r); }
  function logout() { const staff = ["researcher", "admin"].includes(role()); localStorage.removeItem(TOKEN); localStorage.removeItem(ROLE); location.href = staff ? "/login" : "/"; }

  async function api(path, { method = "GET", body, raw = false, form } = {}) {
    const headers = {};
    if (token()) headers.Authorization = "Bearer " + token();
    let payload;
    if (form) payload = form;
    else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
    const res = await fetch(path, { method, headers, body: payload });
    if (res.status === 401 && !path.startsWith("/api/auth/")) { logout(); throw new Error("Session expired"); }
    if (raw) return res;
    const data = res.headers.get("content-type")?.includes("json") ? await res.json() : await res.text();
    if (!res.ok) {
      const d = data && data.detail;
      throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map(x => x.msg).join("; ") : "Request failed");
    }
    return data;
  }

  async function download(path, filename) {
    const res = await api(path, { raw: true });
    if (!res.ok) throw new Error("Download failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  const STUDENT_NAV = [["/dashboard", "Dashboard"], ["/profile", "My information"], ["/tasks", "Writing tasks"]];
  const STAFF_NAV = [["/admin", "Overview"], ["/admin-participants", "Participants"], ["/admin-sessions", "Sessions"],
    ["/admin-tasks", "Tasks"], ["/admin-analytics", "Analytics"], ["/admin-reports", "Reports"], ["/admin-export", "Data export"]];

  function renderNav(me) {
    const bar = document.createElement("header");
    bar.className = "topbar";
    const staff = ["researcher", "admin"].includes(role());
    const links = (staff ? STAFF_NAV : STUDENT_NAV)
      .map(([href, label]) => `<a href="${href}" class="${location.pathname === href ? "active" : ""}">${label}</a>`).join("");
    const who = me?.participant ? `Participant <b>${esc(me.participant.code)}</b>` : (staff ? esc(role()) : "");
    bar.innerHTML = `<div class="inner"><a class="brand" href="${staff ? "/admin" : "/dashboard"}">Enab<span>lid</span></a>
      <nav class="nav">${links}</nav><div class="who">${who}<button class="btn small secondary" id="logoutBtn">Log out</button></div></div>`;
    document.body.prepend(bar);
    bar.querySelector("#logoutBtn").onclick = logout;
  }

  async function guard(roles = ["student"]) {
    if (!token()) { location.href = roles.includes("student") ? "/" : "/login"; throw new Error("not logged in"); }
    const me = await api("/api/auth/me");
    if (!roles.includes(me.role)) {
      location.href = ["researcher", "admin"].includes(me.role) ? "/admin" : "/dashboard";
      throw new Error("wrong role");
    }
    localStorage.setItem(ROLE, me.role);
    renderNav(me);
    return me;
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function fmt(v, digits = 2, unit = "") {
    if (v === null || v === undefined || v === "" || Number.isNaN(v)) return "—";
    if (typeof v === "number") {
      const s = Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: digits });
      return s + unit;
    }
    return esc(v);
  }
  const ms = (v) => (v === null || v === undefined) ? "—" : (v >= 1000 ? (v / 1000).toFixed(1) + " s" : Math.round(v) + " ms");
  const param = (name) => new URLSearchParams(location.search).get(name);
  const $ = (sel, root = document) => root.querySelector(sel);
  function showError(where, err) {
    const el = typeof where === "string" ? $(where) : where;
    if (el) { el.innerHTML = `<div class="alert error">${esc(err.message || err)}</div>`; }
  }
  function statusBadge(status) {
    const map = { analysed: "good", done: "good", submitted: "info", processing: "info", running: "info", pending: "info",
      in_progress: "warn", failed: "bad", abandoned: "bad", withdrawn: "bad", active: "good" };
    return `<span class="badge ${map[status] || "info"}">${esc(String(status || "—").replace("_", " "))}</span>`;
  }
  function kvList(obj, labels = {}) {
    return `<dl class="kv">${Object.entries(obj).filter(([, v]) => typeof v !== "object" || v === null)
      .map(([k, v]) => `<dt>${esc(labels[k] || k.replaceAll("_", " "))}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  return { api, download, guard, setAuth, logout, token, role, esc, fmt, ms, param, $, showError, statusBadge, kvList };
})();
