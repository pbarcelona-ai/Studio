// Runs web/static/js/audit_log.js in jsdom with a fake /api/audit_log: while an audit runs, a log frame appears just above
// the audit's result box and fills with the audit's lines; it is marked done when the audit answers, failed when it
// fails, and a second audit reuses the same frame. Prints one JSON line for tests/test_audit_log.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const JSDIR = path.join(__dirname, "..", "..", "web", "static", "js");
const dom = new JSDOM(`<!doctype html><body>
  <section class="step-panel" data-step="6"><div id="v2EarlyAuditOut6" class="hidden"></div></section>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const d = w.document;
const out = { errors: [] };
const LOG = {};                     // run id -> lines the "server" has
w.fetch = async (url) => {
  const u = new w.URL(url, "http://127.0.0.1:8000/");
  if (u.pathname !== "/api/audit_log") throw new Error("unexpected " + url);
  const lines = LOG[u.searchParams.get("run")] || [];
  const since = Number(u.searchParams.get("since") || 0);
  return { ok: true, json: async () => ({ lines: lines.slice(since), next: lines.length }) };
};
w.eval(fs.readFileSync(path.join(JSDIR, "audit_log.js"), "utf8"));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  try {
    const box = d.getElementById("v2EarlyAuditOut6");
    let seenWhileRunning = "";
    const res = await w.studioAuditLog.run(box, "Step 06 audit", async (runId) => {
      out.runIdOk = /^[A-Za-z0-9_-]{6,64}$/.test(runId);
      LOG[runId] = ["[00:00] Step 06 audit — started", "[00:00] Scene S001: checking INT. KITCHEN - DAY"];
      await wait(1300);
      const frame = d.querySelector(".audit-log-frame");
      seenWhileRunning = frame ? frame.querySelector(".audit-log-lines").textContent : "";
      out.statusRunning = frame ? frame.querySelector(".audit-log-status").textContent : "";
      LOG[runId].push("[00:02] Step 06 done in 2s: 3 finding(s).", "[00:02] Finished.");
      return { ok: true, issues: [1, 2, 3] };
    });
    const frame = d.querySelector(".audit-log-frame");
    out.result = res.issues.length;
    out.frameAboveBox = !!frame && frame.nextElementSibling === box;
    out.linesWhileRunning = seenWhileRunning.includes("Scene S001");
    out.linesAtEnd = frame.querySelector(".audit-log-lines").textContent.split("\n").length;
    out.done = frame.classList.contains("audit-log-frame--done");
    out.statusDone = frame.querySelector(".audit-log-status").textContent;

    let failed = "";
    try {
      await w.studioAuditLog.run(box, "Step 06 audit", async () => { throw new Error("No screenplay yet"); });
    } catch (e) { failed = e.message; }
    out.failedMessage = failed;
    out.frames = d.querySelectorAll(".audit-log-frame").length;
    out.failed = frame.classList.contains("audit-log-frame--failed") && !frame.classList.contains("audit-log-frame--done");
    out.failedLine = frame.querySelector(".audit-log-lines").textContent.includes("No screenplay yet");
    frame.querySelector(".audit-log-hide").click();
    out.hidden = frame.classList.contains("hidden");
  } catch (e) {
    out.errors.push(String((e && e.stack) || e));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
