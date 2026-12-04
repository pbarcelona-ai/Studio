/* A log frame for each audit: while an audit runs, the step shows what it is doing, line by line
 * (scripts/studio_app/audit_log.py).
 *
 * window.studioAuditLog.run(host, title, fn):
 *   - puts a log frame at the top of `host` (an element of the step: the audit's result box or the step's panel),
 *   - calls fn(runId); fn sends runId with the audit request as body.audit_run and returns its promise,
 *   - asks GET /api/audit_log?run=<id>&since=<n> every second and adds the new lines to the frame,
 *   - when the audit ends, reads the last lines, marks the frame done (or failed) and leaves it open to read.
 * The frame has a Hide button; a new audit in the same place reuses the frame.
 */
(function () {
  "use strict";

  const POLL_MS = 1000;

  function token() {
    const t = (document.querySelector('meta[name="studio-token"]') || {}).content || "";
    return t && t !== "__TOKEN__" ? t : "";
  }

  async function fetchLines(runId, since) {
    const headers = {};
    const t = token();
    if (t) headers["X-Studio-Token"] = t;
    const r = await fetch(`/api/audit_log?run=${encodeURIComponent(runId)}&since=${since}`, { headers });
    if (!r.ok) return null;
    return r.json();
  }

  function newRunId() {
    const rnd = (window.crypto && crypto.getRandomValues)
      ? Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("")
      : Math.random().toString(16).slice(2, 18);
    return `a${Date.now().toString(36)}${rnd}`.slice(0, 40);
  }

  function frameFor(host, title) {
    let frame = host.querySelector(":scope > .audit-log-frame") ||
      (host.previousElementSibling && host.previousElementSibling.classList.contains("audit-log-frame")
        ? host.previousElementSibling : null);
    if (!frame) {
      frame = document.createElement("div");
      frame.className = "audit-log-frame";
      frame.innerHTML = `
        <div class="audit-log-head">
          <span class="audit-log-title"></span>
          <span class="audit-log-status" role="status" aria-live="polite"></span>
          <button type="button" class="btn btn--ghost audit-log-hide" aria-label="Hide the audit log">Hide</button>
        </div>
        <pre class="audit-log-lines" tabindex="0" aria-label="Audit progress log"></pre>`;
      // The result box is often rewritten by the audit's renderer: keep the frame just above it, not inside it.
      if (host.parentNode && host.id) host.parentNode.insertBefore(frame, host);
      else host.prepend(frame);
      frame.querySelector(".audit-log-hide").addEventListener("click", () => frame.classList.add("hidden"));
    }
    frame.classList.remove("hidden", "audit-log-frame--done", "audit-log-frame--failed");
    frame.querySelector(".audit-log-title").textContent = `📋 ${title}`;
    frame.querySelector(".audit-log-status").textContent = "Running…";
    frame.querySelector(".audit-log-lines").textContent = "Starting the audit…";
    return frame;
  }

  async function run(host, title, fn) {
    if (!host) return fn("");
    const runId = newRunId();
    const frame = frameFor(host, title);
    const linesEl = frame.querySelector(".audit-log-lines");
    const statusEl = frame.querySelector(".audit-log-status");
    let since = 0;
    let first = true;
    let busy = false;
    const started = Date.now();

    const pull = async () => {
      if (busy) return;
      busy = true;
      try {
        const r = await fetchLines(runId, since);
        if (r && Array.isArray(r.lines) && r.lines.length) {
          const stick = linesEl.scrollTop + linesEl.clientHeight >= linesEl.scrollHeight - 24;
          linesEl.textContent = (first ? "" : linesEl.textContent + "\n") + r.lines.join("\n");
          first = false;
          since = Number(r.next) || since + r.lines.length;
          if (stick) linesEl.scrollTop = linesEl.scrollHeight;
        }
      } catch (e) { /* the next poll tries again */ }
      finally { busy = false; }
    };
    const tick = setInterval(() => {
      statusEl.textContent = `Running… ${Math.round((Date.now() - started) / 1000)}s`;
      pull();
    }, POLL_MS);

    try {
      const res = await fn(runId);
      clearInterval(tick);
      await pull();
      frame.classList.add("audit-log-frame--done");
      statusEl.textContent = `✓ Done in ${Math.round((Date.now() - started) / 1000)}s`;
      return res;
    } catch (err) {
      clearInterval(tick);
      await pull();
      frame.classList.add("audit-log-frame--failed");
      statusEl.textContent = "✗ Failed";
      linesEl.textContent += `\n${(err && err.message) || err}`;
      throw err;
    }
  }

  window.studioAuditLog = { run, newRunId };
})();
