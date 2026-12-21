// KeystrokeRecorder - captures keyboard and text-change events ONLY on the given
// textarea. Nothing outside the designated writing box is ever recorded.
//
// Event timing uses performance.now() (monotonic, sub-millisecond), expressed as
// ms since the task started. Every event carries a sequence number so order is
// preserved and re-sent batches are de-duplicated by the server. Unsent events are
// mirrored to localStorage so a refresh or network drop does not lose data.
class KeystrokeRecorder {
  constructor(textarea, { uid, lastSeq = -1, lastT = 0, allowPaste = false, onSaveState = () => {} }) {
    this.el = textarea;
    this.uid = uid;
    this.seq = lastSeq + 1;
    this.offset = lastT > 0 ? lastT + 1 : 0;
    this.t0 = performance.now();
    this.allowPaste = allowPaste;
    this.onSaveState = onSaveState;
    this.buffer = [];
    this.prev = textarea.value;
    this.sending = false;
    this.lastDraftAt = 0;
    this.storeKey = "enablid_buf_" + uid;
    this.stopped = false;

    // restore events left over from an interrupted page
    try {
      // events the server already has (seq <= lastSeq) are dropped; the rest are re-applied to the text
      const saved = JSON.parse(localStorage.getItem(this.storeKey) || "[]").filter(e => e.seq > lastSeq);
      if (saved.length) {
        let v = textarea.value;
        saved.filter(e => e.type === "input").forEach(e => {
          const pos = Math.min(e.pos || 0, v.length);
          v = v.slice(0, pos) + (e.data || "") + v.slice(pos + (e.removed || "").length);
        });
        textarea.value = v;
        this.prev = v;
        this.buffer.push(...saved);
        this.seq = Math.max(this.seq, ...saved.map(e => e.seq + 1));
        this.offset = Math.max(this.offset, ...saved.map(e => e.t + 1));
      }
    } catch { /* ignore */ }

    this._bind();
    if (lastSeq >= 0) this.log({ type: "resume" });
    else this.log({ type: "start" });
    this.timer = setInterval(() => this.flush(), 3000);
  }

  now() { return Math.round((performance.now() - this.t0 + this.offset) * 10) / 10; }

  log(ev) {
    if (this.stopped) return;
    ev.seq = this.seq++;
    ev.t = ev.t ?? this.now();
    ev.wall = Date.now();
    this.buffer.push(ev);
    if (this.buffer.length % 25 === 0) this._persist();
    if (this.buffer.length >= 300) this.flush();
  }

  _persist() {
    try { localStorage.setItem(this.storeKey, JSON.stringify(this.buffer)); } catch { /* quota */ }
  }

  _bind() {
    const el = this.el;
    el.addEventListener("keydown", (e) => {
      this.log({ type: "keydown", key: (e.key || "").slice(0, 32), code: (e.code || "").slice(0, 32), repeat: e.repeat, t: this.now() });
    });
    el.addEventListener("keyup", (e) => {
      this.log({ type: "keyup", key: (e.key || "").slice(0, 32), code: (e.code || "").slice(0, 32), t: this.now() });
    });
    el.addEventListener("input", (e) => {
      const t = this.now();
      const cur = el.value, prev = this.prev;
      // minimal diff: common prefix / suffix
      let start = 0;
      const max = Math.min(prev.length, cur.length);
      while (start < max && prev[start] === cur[start]) start++;
      let endP = prev.length, endC = cur.length;
      while (endP > start && endC > start && prev[endP - 1] === cur[endC - 1]) { endP--; endC--; }
      const removed = prev.slice(start, endP);
      const data = cur.slice(start, endC);
      this.prev = cur;
      if (!removed && !data) return;
      this.log({ type: "input", inputType: (e.inputType || "").slice(0, 40), pos: start, removed, data, textLen: cur.length, t });
    });
    const block = (e) => {
      this.log({ type: "paste", data: null, inputType: e.type });
      if (!this.allowPaste) { e.preventDefault(); this.onSaveState("Pasting is disabled for this task", true); }
    };
    el.addEventListener("paste", block);
    el.addEventListener("drop", block);
    // inputType tells apart leaving the writing box ("box") from leaving the page: another tab ("page")
    // or another app / window ("window")
    el.addEventListener("focus", () => this.log({ type: "focus", inputType: "box" }));
    el.addEventListener("blur", () => this.log({ type: "blur", inputType: "box" }));
    window.addEventListener("blur", () => this.log({ type: "blur", inputType: "window" }));
    window.addEventListener("focus", () => this.log({ type: "focus", inputType: "window" }));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) { this.log({ type: "blur", inputType: "page" }); this.flush(true); }
      else this.log({ type: "focus", inputType: "page" });
    });
    window.addEventListener("pagehide", () => this.flush(true));
  }

  async flush(keepalive = false) {
    if (this.sending || this.stopped) return;
    const includeDraft = Date.now() - this.lastDraftAt > 15000;
    if (!this.buffer.length && !includeDraft) return;
    const batch = this.buffer.slice(0, 2000);
    const body = { events: batch };
    if (includeDraft) { body.draft = this.el.value; body.draft_t = this.now(); }
    this.sending = true;
    this._persist();
    try {
      const res = await fetch(`/api/sessions/${this.uid}/events`, {
        method: "POST", keepalive: keepalive && JSON.stringify(body).length < 60000,
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + Enablid.token() },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error("HTTP " + res.status);
      this.buffer.splice(0, batch.length);
      if (includeDraft) this.lastDraftAt = Date.now();
      this._persist();
      this.onSaveState("Saved " + new Date().toLocaleTimeString());
    } catch (err) {
      this.onSaveState("Offline - your work is kept and will be sent when the connection returns");
    } finally {
      this.sending = false;
    }
  }

  async submit() {
    // wait for an in-flight flush, then send the rest with the final text
    for (let i = 0; i < 50 && this.sending; i++) await new Promise(r => setTimeout(r, 100));
    this.lastDraftAt = Date.now();
    for (let i = 0; i < 20 && this.buffer.length > 2000; i++) await this.flush();
    this.log({ type: "submit" });
    const body = { events: this.buffer, text: this.el.value, draft_t: this.now() };
    const res = await Enablid.api(`/api/sessions/${this.uid}/submit`, { method: "POST", body });
    this.stopped = true;
    clearInterval(this.timer);
    localStorage.removeItem(this.storeKey);
    return res;
  }
}
