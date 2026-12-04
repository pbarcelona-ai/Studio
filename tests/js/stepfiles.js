// Runs web/static/js/step_files.js alone in jsdom with a fake api(): the 📁 Step folder button in each step header,
// an Open / Import click inside a step offering that step's saved files (or the computer's picker when it has none),
// picking a saved prompt, and saving a picture into the step folder. Prints one JSON line for tests/test_step_files.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "step_files.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <section class="step-panel" id="panel-step-10" data-step="10"><div class="step-zone-header">
    <div class="step-title-wrap"><h2>Step 10: Cast &amp; Characters</h2></div><span class="status-badge">ok</span></div>
    <input type="file" id="castPrompt" accept=".txt,.md,.json,text/plain"><input type="file" id="castPic" accept="image/png,image/jpeg">
    <img id="castImg" src="/file/demo/assets/panther.png" alt="Panther front view"></section>
  <section class="step-panel" id="panel-step-12" data-step="12"><div class="step-zone-header">
    <div class="step-title-wrap"><h2>Step 12: Static Sets</h2></div></div>
    <input type="file" id="setPic" accept="image/png"></section>
  <input type="file" id="outside" accept="image/png">
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const d = w.document;
const out = { errors: [], calls: [] };
w.api = async (url, body) => {
  out.calls.push(body === undefined ? url : [url, body]);
  if (url.startsWith("/api/step_files?")) {
    const step = /step=(\d+)/.exec(url)[1], kind = /kind=(\w+)/.exec(url)[1];
    const files = step === "10" && kind === "prompts" ? [{ name: "The Panther.txt", rel: "steps/10_cast/prompts/The Panther.txt" }] : [];
    return { step: Number(step), kind, folder: `steps/${step}/${kind}`, files };
  }
  if (url.startsWith("/api/step_prompt?")) return { name: "The Panther.txt", text: "sleek black panther\n" };
  if (url === "/api/step_folder_open") return { opened: true, folder: "x" };
  if (url === "/api/step_media_save") return { status: "ok", saved: "steps/10_cast/pictures/" + body.name + ".png", kind: "pictures" };
  throw new Error("unexpected " + url);
};
// jsdom has no DataTransfer: a stand-in that keeps the File
w.DataTransfer = class { constructor() { const l = []; this.items = { add: (f) => l.push(f) }; this.files = l; } };
Object.defineProperty(w.HTMLInputElement.prototype, "files", { configurable: true, get() { return this._f || []; }, set(v) { this._f = v; } });
w.prompt = (q, def) => { out.promptQuestion = q; out.promptDefault = def; return "Panther front"; };
w.eval(src);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  try {
    await wait(50);                       // the page has finished loading: the header buttons are in
    out.folderButtons = [...d.querySelectorAll(".step-folder-btn")].map((b) => b.closest("section").dataset.step);
    out.buttonBeforeBadge = d.querySelector("#panel-step-10 .step-zone-header").children[1].classList.contains("step-folder-btn");
    d.querySelector("#panel-step-12 .step-folder-btn").click();
    await wait(20);

    // Step 10 prompt Import: the saved prompt is offered, and picking it fills the input
    let picked = null;
    d.getElementById("castPrompt").addEventListener("change", (e) => { picked = e.target.files[0]; });
    d.getElementById("castPrompt").click();
    await wait(30);
    const dlg = d.querySelector("dialog.step-files-dialog");
    out.dialogTitle = dlg && dlg.querySelector("h2").textContent;
    out.dialogFiles = dlg ? [...dlg.querySelectorAll(".step-files-item span")].map((s) => s.textContent) : [];
    dlg.querySelector(".step-files-item").click();
    await wait(30);
    out.pickedName = picked && picked.name;
    out.pickedText = picked && (await new Promise((res) => { const rd = new w.FileReader(); rd.onload = () => res(rd.result); rd.readAsText(picked); }));
    out.dialogClosed = !d.querySelector("dialog.step-files-dialog");

    // Step 12 picture Import with an empty folder: straight to the computer's picker (the click is let through)
    let passedThrough = false;
    d.addEventListener("click", (e) => { if (e.target.id === "setPic") passedThrough = !e.defaultPrevented; });
    d.getElementById("setPic").click();
    await wait(30);
    out.emptyFolderGoesToComputer = passedThrough && !d.querySelector("dialog.step-files-dialog");

    // outside any step: never intercepted
    let outsideOk = false;
    d.addEventListener("click", (e) => { if (e.target.id === "outside") outsideOk = !e.defaultPrevented; });
    d.getElementById("outside").click();
    out.outsideUntouched = outsideOk;

    // Save a picture into the step folder
    const saved = await w.studioStepFiles.saveMedia(d.getElementById("castImg"), "/file/demo/assets/panther.png?t=5", "Panther front view");
    out.saved = saved;
    out.toast = d.getElementById("stepFilesToast").textContent;
    out.kinds = [w.studioStepFiles.kindsFor("image/png,image/jpeg"), w.studioStepFiles.kindsFor(".txt,.md,.json,text/plain"),
      w.studioStepFiles.kindsFor("video/mp4"), w.studioStepFiles.kindsFor("audio/wav")];
  } catch (e) {
    out.errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
