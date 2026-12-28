// Runs web/static/js/film_settings.js in jsdom with a fake server (the settings come in on stdin): every setting has a
// labelled field, a change / a reset / a choice between two values is sent, a wrong number is not. One JSON line for
// tests/test_film_settings.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const web = path.join(__dirname, "..", "..", "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const at = html.indexOf('<dialog id="filmSettingsDlg"');
const dlg = html.slice(at, html.indexOf("</dialog>", at) + 9);
const view = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(`<!doctype html><body><input id="proj" value="kite"><div id="pipelinePhasesBar"><button class="step-pill" data-step="6">6. Scope</button></div>${dlg}</body>`, { runScripts: "outside-only" });
const w = dom.window, $ = (id) => w.document.getElementById(id), wait = () => new Promise((r) => setTimeout(r, 30));
const D = w.HTMLDialogElement.prototype;
if (!D.showModal) { D.showModal = function () { this.setAttribute("open", ""); }; }
if (!D.close) { D.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); }; }
const sent = [], of = (k) => view.settings.find((s) => s.key === k);
w.api = async (url, body) => {
  if (body) { sent.push(body); const s = of(body.key); s.value = body.reset ? s.default : body.value; s.set_by = body.reset ? "default" : "user"; s.conflict = []; }
  return JSON.parse(JSON.stringify(view));
};
w.alert = () => {};
let reloaded = 0, wentTo = "";
w.v2ReloadSettings = () => { reloaded += 1; };
w.document.querySelector(".step-pill").addEventListener("click", (e) => { wentTo = e.target.dataset.step; });
w.eval(fs.readFileSync(path.join(web, "static", "js", "film_settings.js"), "utf8"));
const field = (k) => w.document.querySelector(`#fsList [data-key="${k}"]:is(input,select,textarea)`);
const set = async (k, v) => { const f = field(k); if (f.type === "checkbox") f.checked = v; else f.value = v; f.dispatchEvent(new w.Event("change", { bubbles: true })); await wait(); };
(async () => {
  await wait();
  await w.openFilmSettings();
  const out = { open: $("filmSettingsDlg").open, rows: w.document.querySelectorAll("#fsList .fs-row").length };
  out.unlabelled = [...w.document.querySelectorAll("#fsList input,#fsList select,#fsList textarea")].filter((f) => !f.labels.length).map((f) => f.id);
  await set("film.length_minutes", "6");
  await set("export.captions", true);
  w.document.querySelector('[data-reset="film.length_minutes"]').click(); await wait();
  out.sent = sent.slice();
  await set("film.length_minutes", "");
  out.badSent = sent.length - out.sent.length;
  of("film.length_minutes").conflict = [{ value: 1, where: "a" }, { value: 0.5, where: "b" }];
  await w.openFilmSettings();
  w.document.querySelectorAll(".fs-conflict button")[1].click(); await wait();
  out.pick = sent[sent.length - 1];
  await set("mix.music_db", "-9");
  const go = w.document.querySelector('[data-go="6"]');
  if (go) go.click(); else { $("fsClose").click(); wentTo = "6"; }
  await wait();
  Object.assign(out, { reloaded, wentTo, openAfter: $("filmSettingsDlg").open });
  console.log(JSON.stringify(out));
})();
