// Runs web/static/js/film_items.js with film_run.js in jsdom with a fake server: it opens by itself after an error, stays
// closed when closed, warns about unsaved text and sends what was changed. One JSON line for tests/test_film_items.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const web = path.join(__dirname, "..", "..", "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const part = (id) => { const at = html.indexOf(`<dialog id="${id}"`); return html.slice(at, html.indexOf("</dialog>", at) + 9); };
const { run, item } = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(`<!doctype html><body><input id="proj" value="demo"><div id="pipelinePhasesBar"></div>${part("filmRunDlg")}${part("filmItemDlg")}</body>`, { runScripts: "outside-only", url: "http://localhost/" });
const w = dom.window, d = w.document, $ = (id) => d.getElementById(id), wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const D = w.HTMLDialogElement.prototype;
D.showModal = function () { this.setAttribute("open", ""); };
D.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); };
w.HTMLMediaElement.prototype.pause = () => {};
w.Element.prototype.scrollIntoView = () => {};
const sent = [];
w.api = async (url, body) => {
  if (url.includes("_log")) return { rows: [], next: 0 };
  if (body) sent.push(body);
  return JSON.parse(JSON.stringify(url.includes("film_item") ? { ...item, reached: ["Step 19: Video"] } : run));
};
let launched = null;
w.v2LaunchFullFilm = async (o) => { launched = o; };
w.alert = (t) => { throw new Error(t); };
for (const f of ["film_run.js", "film_items.js"]) w.eval(fs.readFileSync(path.join(web, "static", "js", f), "utf8"));
const type = (id, v) => { $(id).value = v; $(id).dispatchEvent(new w.Event("input")); };
(async () => {
  await wait();
  await w.FilmRun.open(); await wait();
  const out = { opened: $("filmItemDlg").open, item: $("fiItem").value, what: $("fiWhat").textContent, saveOff: $("fiSave").disabled };
  out.unlabelled = [...$("filmItemDlg").querySelectorAll("input,select,textarea")].filter((f) => !f.labels.length).map((f) => f.id);
  [...d.querySelectorAll(".fi-more button")].find((b) => b.textContent.startsWith("Use QA")).click(); out.suggested = $("fi_prompt").value;
  d.querySelector('.fi-more [aria-label]').click(); out.before = $("fi_prompt").value;
  type("fi_prompt", "mine"); type("fiNote", "why");
  $("fiClose").click(); out.warned = [$("filmItemDlg").open, $("fiMsg").textContent];
  $("fiSave").click(); await wait(); out.saved = sent.pop();
  $("fiLeave").click(); await wait(); out.leaveAsks = sent.length === 0; $("fiLeave").click(); await wait(); out.left = sent.pop().action;
  type("fi_prompt", "typed"); $("fiAccept").click(); await wait(); out.accepted = sent.pop().action; out.typed = $("fi_prompt").value; type("fi_prompt", $("fi_prompt").dataset.was); type("fiNote", $("fiNote").dataset.was);
  $("fiClose").click(); out.closed = !$("filmItemDlg").open;
  await w.FilmRun.open(); await wait(); out.staysClosed = !$("filmItemDlg").open;
  item.items[0].id = item.item.id = "keyframe:S009-01";                       // something else is wrong now
  await w.FilmRun.open(); await wait(); out.opensForAnother = $("filmItemDlg").open;
  $("fiGo").click(); await wait(60); out.go = [sent.pop().action, launched, $("filmItemDlg").open, $("frMsg").textContent];
  console.log(JSON.stringify(out));
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
