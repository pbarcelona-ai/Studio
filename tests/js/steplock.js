// Runs web/static/js/step_lock.js in jsdom with a fake Studio. One JSON line for tests/test_step_lock.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const panel = (n) => `<button class="step-pill" data-step="${n}"></button><section class="step-panel" data-step="${n}"><div class="step-zone-header"></div></section>`;
const w = new JSDOM(`<!doctype html><body><select id="proj"><option value="demo" selected>demo</option></select>${panel(8)}${panel(9)}</body>`, { runScripts: "outside-only" }).window;
const locks = { 8: { at: "2026-12-27T10:00:00" } };
let unlocks = 0, sent = 0, answer = false;
const reply = (status, j) => ({ status, ok: status < 300, json: async () => j, clone() { return reply(status, j); } });
w.confirm = () => answer;
w.alert = () => {};
w.fetch = async (url, opts) => {
  if (url.startsWith("/api/v2_step_locks")) return reply(200, { locks: { ...locks }, compare: [8] });
  if (url === "/api/v2_step_lock") { unlocks++; delete locks[JSON.parse(opts.body).step]; return reply(200, {}); }
  sent++;
  return locks[8] ? reply(423, { error: "Step 08 is approved and locked", locked_steps: [8] }) : reply(200, {});
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  w.eval(fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "step_lock.js"), "utf8"));
  await wait(50);
  const text = (n) => w.document.querySelector(`.step-panel[data-step="${n}"] .step-lock`).textContent;
  const out = { line8: text(8), line9: text(9), pill8: w.document.querySelector('.step-pill[data-step="8"]').classList.contains("step-locked") };
  const go = () => w.fetch("/api/v2_humanize_script", { method: "POST", body: JSON.stringify({ project: "demo" }) });
  out.refused = { status: (await go()).status, unlocks };
  answer = true; sent = 0;
  out.agreed = { status: (await go()).status, unlocks, sent };
  console.log(JSON.stringify(out));
})();
