// Runs web/static/js/step_files.js and prompt_import.js in jsdom with a fake server: focusing a step's prompt box shows
// "📥 Import prompt", other boxes do not get it, the chooser lists the step's saved prompts by title and puts the chosen
// one into the box (with an input event). Prints one JSON line for tests/test_titled_prompts.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const JSDIR = path.join(__dirname, "..", "..", "web", "static", "js");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <section class="step-panel" data-step="18"><div class="step-zone-header"><div class="step-title-wrap"><h2>Step 18: Keyframes</h2></div></div>
    <textarea id="v2KfPrompt" aria-label="Keyframe prompt"></textarea>
    <textarea id="notes" aria-label="Director notes"></textarea>
  </section>
  <textarea id="outside" aria-label="Some prompt outside a step"></textarea>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const d = w.document;
const out = { errors: [] };
const calls = [];
const FILES = [{ name: "S001-04 - keyframe, MCU Tommy waves at the kitchen window.txt" }, { name: "S001-05 - keyframe, WS the rocket.txt" }];
w.api = async (url) => {
  calls.push(url);
  if (url.startsWith("/api/step_files?")) return { files: FILES };
  if (url.startsWith("/api/step_prompt?")) return { text: "Medium close-up of Tommy waving at the kitchen window\n" };
  throw new Error("unexpected " + url);
};
w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
w.HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
for (const f of ["step_files.js", "prompt_import.js"]) w.eval(fs.readFileSync(path.join(JSDIR, f), "utf8"));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  try {
    const box = d.getElementById("v2KfPrompt");
    let inputs = 0;
    box.addEventListener("input", () => { inputs += 1; });
    d.getElementById("notes").focus();
    out.chipOnNotes = !!d.querySelector(".prompt-import-chip:not([hidden])");
    d.getElementById("outside").focus();
    out.chipOutside = !!d.querySelector(".prompt-import-chip:not([hidden])");
    box.focus();
    const chip = d.querySelector(".prompt-import-chip");
    out.chipOnPrompt = !!chip && !chip.hidden && chip.previousSibling === box;
    chip.click();
    await wait(50);
    const dlg = d.querySelector("dialog.prompt-import-dialog");
    out.titles = dlg ? [...dlg.querySelectorAll(".prompt-import-entry")].map((b) => b.textContent) : [];
    out.listUrl = calls.find((u) => u.startsWith("/api/step_files?")) || "";
    dlg.querySelector(".prompt-import-entry").click();
    await wait(50);
    out.value = box.value;
    out.inputs = inputs;
    out.dialogGone = !d.querySelector("dialog.prompt-import-dialog");
    out.readUrl = calls.find((u) => u.startsWith("/api/step_prompt?")) || "";
  } catch (e) {
    out.errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
