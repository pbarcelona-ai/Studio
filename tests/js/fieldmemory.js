// Runs web/static/js/step_files.js and field_memory.js in jsdom with a fake server: typing in a step's box is saved once
// the typing stops, text the page puts in is not, the "⟲ Saved text" button lists the saved text and puts it back, and
// the "📝 Typed text" step list does the same. Prints one JSON line for tests/test_field_memory.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const JSDIR = path.join(__dirname, "..", "..", "web", "static", "js");
const RULES = "Wardrobe, props, and world continuity rules";
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <section class="step-panel" data-step="9"><div class="step-zone-header"><div class="step-title-wrap"><h2>Step 09: Continuity</h2></div></div>
    <textarea id="rules" aria-label="${RULES}"></textarea>
    <label for="pos">Lighting &amp; Palette Directives (Positive)</label><textarea id="pos"></textarea>
    <textarea id="noname"></textarea>
    <textarea id="ro" aria-label="Read only" readonly></textarea>
  </section>
  <section class="step-panel" data-step="10"><div class="step-zone-header"><div class="step-title-wrap"><h2>Step 10: Props</h2></div></div></section>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const d = w.document;
const out = { errors: [] };

// the fake server: one saved text per box, earlier versions when the user starts typing again
const store = {};
const saves = [];
const stem = (n) => n;
w.api = async (url, body) => {
  if (url === "/api/step_field_save") {
    saves.push(body);
    const k = `${body.step}|${stem(body.name)}`;
    const cur = store[k];
    if (cur && cur.text === body.text) return { saved: "x", kept_earlier: false };
    if (cur && body.new_version) cur.earlier.unshift({ id: "e", updated: "earlier", text: cur.text });
    store[k] = { text: body.text, earlier: cur ? cur.earlier : [] };
    return { saved: `steps/09_continuity/fields/${body.name}.txt`, kept_earlier: false };
  }
  const q = new URL(url, "http://x").searchParams;
  if (url.startsWith("/api/step_fields?")) {
    const step = q.get("step");
    const fields = Object.entries(store).filter(([k]) => k.startsWith(step + "|"))
      .map(([k, v]) => ({ name: k.split("|")[1], updated: "now", chars: v.text.length, preview: v.text, earlier: v.earlier.length }));
    return { step: Number(step), fields };
  }
  if (url.startsWith("/api/step_field?")) {
    const v = store[`${q.get("step")}|${q.get("name")}`];
    return { field: v ? { name: q.get("name"), text: v.text, updated: "now", file: "f.txt", earlier: v.earlier } : null };
  }
  throw new Error("unexpected " + url);
};
for (const f of ["step_files.js", "field_memory.js"]) {
  let src = fs.readFileSync(path.join(JSDIR, f), "utf8");
  if (f === "field_memory.js") src = src.replace("const SAVE_AFTER_MS = 1200;", "const SAVE_AFTER_MS = 30;").replace("const LIST_CACHE_MS = 5000;", "const LIST_CACHE_MS = 0;");
  w.eval(src);
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const type = (el, text) => {
  el.focus();
  for (let i = 1; i <= text.length; i += 6) { el.value = text.slice(0, i); el.dispatchEvent(new w.Event("input", { bubbles: true })); }
  el.value = text;
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
};

(async () => {
  try {
    const fmem = w.studioFieldMemory;
    fmem.trustAll = true;                                   // jsdom events are never "typed by the user"
    await wait(20);                                         // the page finishes loading
    out.headerButtons = d.querySelectorAll(".field-memory-btn").length;
    const rules = d.getElementById("rules");
    type(rules, "first rules");
    await wait(80);
    rules.blur();
    await wait(10);
    type(rules, "Judah wears the red collar");             // typing again later
    const before = saves.length;
    await wait(80);
    out.savesWhileTyping = saves.length - before;
    const last = saves[saves.length - 1];
    out.savedAfterTyping = { step: last.step, name: last.name, text: last.text, new_version: last.new_version };

    // AI rewrites the box: the page sets the value (and may fire an input event of its own)
    fmem.trustAll = false;
    rules.value = "AI's own rewrite";
    rules.dispatchEvent(new w.Event("input", { bubbles: true }));
    await wait(80);
    out.aiFillSaved = saves.some((s) => s.text === "AI's own rewrite");
    fmem.trustAll = true;

    // focus the box again: its "⟲ Saved text" button shows, right after it
    rules.blur();
    rules.focus();
    await wait(30);
    const chip = d.querySelector(".field-memory-chip");
    out.chipShown = !!chip && !chip.hidden;
    out.chipAfterBox = !!chip && chip.previousSibling === rules;
    let changed = false;
    rules.addEventListener("change", () => { changed = true; });
    chip.click();
    await wait(30);
    const dlg = d.querySelector("dialog.field-memory-dialog");
    out.menuEntries = [...dlg.querySelectorAll(".field-memory-entry strong")].map((s) => s.textContent);
    dlg.querySelector(".field-memory-entry button").click();          // put back "Last typed"
    await wait(10);
    out.afterPutBack = rules.value;
    out.changeFired = changed;

    // boxes without a name, and read-only ones, are not kept
    type(d.getElementById("noname"), "nameless");
    type(d.getElementById("ro"), "read only");
    await wait(80);
    out.unnamedSaved = saves.some((s) => s.text === "nameless");
    out.readOnlySaved = saves.some((s) => s.text === "read only");

    // the step's "📝 Typed text" list puts the chosen text back too
    rules.value = "AI again";
    d.querySelector('section[data-step="9"] .field-memory-btn').click();
    await wait(30);
    const list = d.querySelector("dialog.field-memory-dialog:last-of-type");
    out.stepList = [...list.querySelectorAll(".field-memory-entry strong")].map((s) => s.textContent);
    store[`9|${RULES}`].text = "first rules";
    list.querySelector(".field-memory-entry button").click();
    await wait(30);
    out.stepListPutBack = rules.value;
  } catch (e) {
    out.errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
