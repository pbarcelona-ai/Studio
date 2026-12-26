// Runs web/static/js/audit_models.js in jsdom with a fake Studio. One JSON line for tests/test_audit_models.py.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { JSDOM } = require("jsdom");
const picker = `<div class="v2-step-hw-picker"><select class="v2-step-hw-select"></select></div>`;
const panel = (n) => `<section class="step-panel" data-step="${n}"><div class="step-zone-header">${n === 14 ? "" : picker}</div></section>`;
const dom = new JSDOM(`<!doctype html><body><select id="proj"><option value="demo" selected>demo</option><option value="two">two</option>
  <option value="">none</option></select>${panel(2)}${panel(14)}${panel(18)}</body>`, { runScripts: "outside-only" });
const w = dom.window;
const picks = { demo: { 18: "qwen3.8:27b" }, two: { 14: "gone:1b" } };
const saved = [], alerts = [];
let failSave = false, old = false;
w.alert = (m) => alerts.push(m);
w.fakeApi = async (url, body) => {
  if (url === "/api/v2_step_models") {
    if (failSave) throw new Error("disk full");
    saved.push(body);
    return { status: "ok" };
  }
  const p = picks[new URL(url, "http://x").searchParams.get("project")] || {};
  const steps = {};
  [2, 14, 18].forEach((n) => { steps[n] = { ai: n !== 2, pick: p[n] || "" }; });
  return { auto: "qwen4:latest", review: !old, reason: "", steps, models: [{ id: "qwen4:latest", label: "qwen4:latest" }, { id: "qwen3.8:27b", label: "qwen3.8:27b" }] };
};
// as core.js has it: a script constant every script sees, but not window.api
new vm.Script("const api = (url, body) => fakeApi(url, body);").runInContext(dom.getInternalVMContext());
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const look = () => [2, 14, 18].map((n) => {
  const s = w.document.getElementById(`v2AuditModel${n}`);
  return { value: s.value, disabled: s.disabled, options: [...s.options].map((o) => o.textContent) };
});
const change = async (id, v) => {
  const s = w.document.getElementById(id);
  s.value = v;
  s.dispatchEvent(new w.Event("change", { bubbles: true }));
  await wait(40);
};
(async () => {
  w.eval(fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "audit_models.js"), "utf8"));
  await wait(150);
  // Step 14 is opened later: studio_v2.js makes its model pull-down then and calls place()
  const before = !!w.document.getElementById("v2AuditModel14");
  w.document.querySelector('[data-step="14"] .step-zone-header').innerHTML = picker;
  w.studioAuditModels.place();
  w.studioAuditModels.place();                             // twice makes no second list
  await wait(40);
  const out = { before, first: look(), under: [...w.document.querySelectorAll(".step-panel")].map((p) =>
    p.querySelectorAll(".v2-audit-model").length === 1 && p.querySelector(".v2-step-hw-picker").nextElementSibling === p.querySelector(".v2-audit-model")) };
  await change("v2AuditModel2", "qwen3.8:27b");
  await change("v2AuditModel14", "qwen3.8:27b");
  await change("v2AuditModel14", "auto");
  failSave = true;
  await change("v2AuditModel18", "qwen4:latest");
  out.afterFail = look()[2].value;
  failSave = false;
  await change("v2AuditModel18", "qwen4:latest");
  w.studioAuditModels.place();                             // another step opened: the new pick is still shown
  out.kept = look()[2].value;
  await change("proj", "two");
  out.two = look();
  w.document.getElementById("proj").value = "demo";        // opened from a menu: no change event
  w.document.body.click();
  await wait(400);
  out.back = look();
  old = true;                                             // a Studio not restarted since the update
  await change("proj", "two");
  out.old = look()[0];
  await change("proj", "");
  out.none = look();
  console.log(JSON.stringify({ ...out, saved, alerts }));
  process.exit(0);
})();
