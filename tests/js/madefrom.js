// Runs web/static/js/made_from.js in jsdom with a fake server. One JSON line for tests/test_made_from.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const web = path.join(__dirname, "..", "..", "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const at = html.indexOf('<dialog id="madeFromDlg"');
const dlg = html.slice(at, html.indexOf("</dialog>", at) + 9);
const btn = html.match(/<button[^>]*id="madeFromBtn"[^>]*>[^<]*<\/button>/)[0];
const dom = new JSDOM(`<!doctype html><body><select id="proj"><option value="demo">demo</option></select>${btn}${dlg}</body>`, { runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window, d = w.document, $ = (id) => d.getElementById(id), wait = (ms) => new Promise((r) => setTimeout(r, ms || 30));
const D = w.HTMLDialogElement.prototype;
if (!D.showModal) D.showModal = function () { this.setAttribute("open", ""); };
if (!D.close) D.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); };
const item = (id, step, no) => ({ id, shot: id.split(":")[1], step, why: ["Kite was made again"], no: no || "", picture: "" });
let items = [item("keyframe:S001-01", 18), item("clip:S001-01", 19), item("keyframe:S001-02", 18, "locked")];
const sent = [];
w.api = async (url, body) => {
  if (url.startsWith("/api/v2_render_job")) return { job: { status: "done", result: { made: ["keyframe:S001-01", "clip:S001-01"], failed: [], wrong: [{ id: "clip:S001-01", why: "Clip S001-01: the kite changes its shape" }] } } };
  if (body) { sent.push(JSON.parse(JSON.stringify(body))); if (body.action === "redraw") return { job_id: "j" }; items = []; }
  return { items: JSON.parse(JSON.stringify(items)), running: false };
};
w.eval(fs.readFileSync(path.join(web, "static", "js", "made_from.js"), "utf8"));
const boxes = () => [...$("mfRows").querySelectorAll("input")], tick = (b) => { b.checked = !b.checked; b.dispatchEvent(new w.Event("change", { bubbles: true })); };
(async () => {
  await w.MadeFrom.read();
  const out = { badge: $("madeFromBtn").textContent };
  $("madeFromBtn").click(); await wait();
  out.rows = boxes().length; out.locked = boxes()[2].disabled;
  tick(boxes()[0]);
  out.both = boxes().filter((b) => b.checked).map((b) => b.value);
  $("mfRedraw").click(); await wait(1200);
  out.said = $("mfMsg").textContent;
  boxes().forEach((b) => { if (b.checked) tick(b); });
  boxes()[0].checked = true; boxes()[0].dispatchEvent(new w.Event("change"));
  const clip = boxes()[1]; if (clip.checked) tick(clip);
  $("mfKeep").click(); await wait();
  out.sent = sent; out.gone = $("madeFromBtn").hidden;
  console.log(JSON.stringify(out));
  process.exit(0);
})();
