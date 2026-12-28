// Runs web/static/js/film_run.js in jsdom with a fake server (the view and the log come in on stdin): the steps, the
// filters and every button. One JSON line for tests/test_film_run.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const web = path.join(__dirname, "..", "..", "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const at = html.indexOf('<dialog id="filmRunDlg"');
const dlg = html.slice(at, html.indexOf("</dialog>", at) + 9);
const { view, rows } = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(`<!doctype html><body><input id="proj" value="demo"><div id="pipelinePhasesBar"><button class="step-pill" data-step="12">12</button></div>${dlg}</body>`, { runScripts: "outside-only", url: "http://localhost/" });
const w = dom.window, d = w.document, $ = (id) => d.getElementById(id), wait = () => new Promise((r) => setTimeout(r, 30));
const D = w.HTMLDialogElement.prototype;
if (!D.showModal) { D.showModal = function () { this.setAttribute("open", ""); }; }
if (!D.close) { D.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); }; }
w.Element.prototype.scrollIntoView = () => {};
const sent = [];
w.api = async (url, body) => {
  if (url.includes("_log")) return { rows: url.endsWith("since=0") ? rows : [], next: 100 };
  if (body) sent.push(body);
  return JSON.parse(JSON.stringify(view));
};
w.alert = () => {};
let went = 0, launched = null, saved = "";
w.v2LaunchFullFilm = (o) => { launched = o; };
w.URL.createObjectURL = (b) => { saved = b; return "blob:x"; }; w.URL.revokeObjectURL = () => {};
d.querySelector(".step-pill").addEventListener("click", () => { went += 1; });
w.eval(fs.readFileSync(path.join(web, "static", "js", "film_run.js"), "utf8"));
const change = (id, v) => { $(id).value = v; $(id).dispatchEvent(new w.Event("change")); };
const press = async (name) => { d.querySelector(`[aria-label="${name}"]`).click(); await wait(); };
(async () => {
  await wait();
  await w.FilmRun.open();
  const out = { open: $("filmRunDlg").open, steps: d.querySelectorAll(".fr-step").length, stage: $("frStage").textContent, go: [$("frGo").hidden, $("frGo").textContent], pauseHidden: $("frPause").hidden };
  out.all = d.querySelectorAll("#frLog .fr-line").length;
  change("frWhat", "problems"); out.problems = d.querySelectorAll("#frLog .fr-line").length;
  change("frWhat", "all"); change("frStep", "12"); out.step12 = d.querySelectorAll("#frLog .fr-line").length;
  change("frStep", "");
  const box = d.querySelector('.fr-step[data-step="12"]'); box.open = true; box.dispatchEvent(new w.Event("toggle"));
  out.own = box.querySelectorAll(".fr-lines .fr-line").length;
  out.unlabelled = [...d.querySelectorAll("#filmRunDlg input,#filmRunDlg select")].filter((f) => !f.labels.length).map((f) => f.id);
  out.links = [...d.querySelectorAll(".fr-info li a")].map((x) => x.getAttribute("href"));
  $("frWhy12").value = "good enough";
  box.querySelector("form").dispatchEvent(new w.Event("submit", { cancelable: true })); await wait();
  await press("Redo Step 12"); await press("Check Step 12");
  $("frSave").click(); out.saved = saved.size > 0;
  $("frGo").click(); out.launched = launched;
  view.running = true; view.stage = { pct: 44, text: "Step 12" };
  await w.FilmRun.open();
  out.running = [$("frPause").hidden, $("frStop").hidden, $("frGo").hidden, !!d.querySelector('[aria-label="Redo Step 12"]')];
  $("frPause").click(); await wait(); $("frStop").click(); await wait();
  out.sent = sent;
  await press("Edit Step 12"); out.edit = [$("filmRunDlg").open, went > 0];
  console.log(JSON.stringify(out));
  process.exit(0);
})();
