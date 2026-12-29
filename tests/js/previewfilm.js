// Runs web/static/js/preview_film.js in jsdom with a fake server. One JSON line for tests/test_preview_film.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
const web = path.join(__dirname, "..", "..", "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const part = html.slice(html.indexOf('<dialog id="previewDlg"')).split("</dialog>")[0] + "</dialog>";
const buttons = (html.match(/<button[^>]*data-preview-film[^>]*>[^<]*<\/button>/g) || []);
const w = new JSDOM(`<!DOCTYPE html><body><input id="proj" value="demo">${buttons.join("")}${part}</body>`, { runScripts: "outside-only", url: "http://localhost/" }).window;
const $ = (id) => w.document.getElementById(id), wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const D = w.HTMLDialogElement.prototype;
D.showModal = D.showModal || function () { this.setAttribute("open", ""); };
D.close = D.close || function () { this.removeAttribute("open"); };
w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.pause = () => {}; w.HTMLMediaElement.prototype.load = () => {};
const shot = (id, start, o) => ({ shot: id, start, seconds: 2, asked: 2, line: 0, picture: true, action: "<b>runs</b>", silent: false, own_length: false, ...o });
const view = { shots: [shot("S001-01", 0, { seconds: 2.35, line: 2.35 }), shot("S001-02", 2.35, { picture: false }), shot("S002-01", 4.35, { own_length: true })], total: 6.4, url: "", current: false, locked: false, low: 1, high: 30 };
const sent = [];
w.api = async (url, body) => {
  if (url.startsWith("/api/v2_render_job")) return { job: { status: "done", result: { seconds: 6.4, no_picture: ["S001-02"] } } };
  if (body) { sent.push(JSON.parse(JSON.stringify(body))); if (body.action === "make") { view.url = "/film.mp4?v=1"; view.current = true; return { job_id: "j" }; } view.shots[1].asked = 3; }
  return JSON.parse(JSON.stringify(view));
};
w.eval(fs.readFileSync(path.join(web, "static", "js", "preview_film.js"), "utf8"));
const boxes = () => [...$("pvRows").querySelectorAll("input")];
(async () => {
  await wait();
  const out = { buttons: buttons.length };
  w.document.querySelector("[data-preview-film]").click(); await wait();
  out.open = $("previewDlg").hasAttribute("open"); out.film = $("pvFilm").hidden; out.make = $("pvMake").textContent;
  out.off = boxes().map((b) => b.disabled); out.notes = [...$("pvRows").rows].map((r) => r.cells[3].textContent); out.bold = $("pvRows").querySelectorAll("b").length;
  boxes()[1].value = "3"; boxes()[1].dispatchEvent(new w.Event("input")); out.keep = $("pvMake").textContent;
  $("pvMake").click(); await wait(1000);
  out.sent = sent; out.said = $("pvMsg").textContent; out.src = $("pvFilm").getAttribute("src"); out.after = $("pvMake").textContent; out.old = $("pvOld").hidden;
  $("pvRows").querySelectorAll("button")[1].click(); out.at = $("pvFilm").currentTime;
  console.log(JSON.stringify(out));
  process.exit(0);
})();
