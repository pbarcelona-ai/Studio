// Runs web/static/js/models_downloaded.js in jsdom with a fake Studio: a downloaded model the movie runner's lists do not
// have (Pika H3 Flex) and one they have (Kokoro) can each be picked for the open project's film steps ("Use for: Step 19
// Video"), which saves the pick as Step 03 does; with no project open the boxes are greyed and say why.
// One JSON line for tests/test_model_picks.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");
// "none": no project open and none chosen; "chosen": none open, "demo" chosen in "Film steps of project" on this page
const mode = process.argv[2] || "open";
const project = mode === "open" ? "demo" : "";
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="" ${project ? "" : "selected"}>Pick one…</option><option value="demo" ${project ? "selected" : ""}>demo</option></select>
  <select id="dlPickProject"><option value="">Pick a project…</option></select><small id="dlPickProjectHelp"></small>
  <div id="dlModelsHost"></div><p id="dlModelsFor"></p>
  <label class="opt svc-opt"><input type="radio" name="svc" value="computer" checked><span>This computer</span></label>
  <fieldset><div id="vmodels"><div class="model-group"><h3>Wan</h3><div class="model-list">
    <label class="opt"><input type="checkbox" name="vmodel" value="wan" checked><span>wan</span></label></div></div></div></fieldset>
  <fieldset><div id="imodels"></div></fieldset>
  <fieldset><div id="amodels"><div class="model-group"><h3>Voices</h3><div class="model-list">
    <label class="opt"><input type="checkbox" name="audio" value="kokoro"><span>kokoro</span></label></div></div></div></fieldset>
  <div id="suggestBody"></div></body>`, { runScripts: "outside-only" });
const w = dom.window;
const picks = {};                                       // the project's step picks, as the server keeps them
const calls = [];
const INV = { gpu: "RTX", vram_gb: 24, too_big: [], columns: [
  { id: "t2v", title: "Text to Video", models: [{ id: "pika_h3_flex", label: "Pika H3 Flex", where: "ComfyUI", state: "ready" }] },
  { id: "i2v", title: "Image to Video", models: [{ id: "pika_h3_flex", label: "Pika H3 Flex", where: "ComfyUI", state: "ready" },
                                                 { id: "wan2gp", label: "Wan2GP", where: "Wan2GP", state: "ready" }] },
  { id: "sound", title: "Sound", models: [{ id: "kokoro", label: "Kokoro", where: "HF", state: "ready", pick: "audio" }] }] };
let asked = "";                                         // the project the page asked the choices for
const choices = () => ({ project: asked, models: {
  pika_h3_flex: [{ step: 19, pick: "pika_h3_flex", title: "Step 19 Video", picked: picks["19"] === "pika_h3_flex" }],
  wan2gp: [{ step: 19, pick: "wan2gp", title: "Step 19 Video", picked: picks["19"] === "wan2gp" }],
  kokoro: [15, 16].map((n) => ({ step: n, pick: "kokoro", title: `Step ${n}`, picked: picks[String(n)] === "kokoro" })) } });
w.api = async (url, body) => {
  calls.push([url, body || null]);
  if (url === "/api/models/inventory") return INV;
  if (url.startsWith("/api/models/step_choices")) { asked = new URL(url, "http://x").searchParams.get("project") || ""; return choices(); }
  if (url === "/api/v2_step_models") { if (body.model_id === "auto") delete picks[body.step]; else picks[body.step] = body.model_id; return { status: "ok" }; }
  return {};
};
w.alert = (m) => calls.push(["alert", m]);
w.eval(fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "models_downloaded.js"), "utf8"));
const q = (sel) => w.document.querySelector(sel);
const tick = async (sel, on) => { const b = q(sel); b.checked = on; b.dispatchEvent(new w.Event("change", { bubbles: true })); await new Promise((r) => setTimeout(r, 60)); };
setTimeout(async () => {
  if (mode === "chosen") {                              // choose the project on this page, not by opening it
    const sel = q("#dlPickProject");
    sel.value = "demo";
    sel.dispatchEvent(new w.Event("change", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 80));
  }
  const out = {
    pikaBoxes: [...w.document.querySelectorAll('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]')].map((b) => b.dataset.step),
    kokoroBoxes: [...w.document.querySelectorAll('input.dl-use-pick[data-model="kokoro"]')].map((b) => b.dataset.step),
    kokoroBesideLabel: !!(q('#amodels label.opt + .dl-use')),
    disabled: [...w.document.querySelectorAll("input.dl-use-pick")].every((b) => b.disabled),
    why: /Pick a project/.test((q("#dlPickProjectHelp") || {}).textContent || ""),
  };
  out.options = [...q("#dlPickProject").options].map((o) => o.value);
  if (mode !== "none") {
    await tick('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]', true);
    out.afterPick = { ...picks };
    out.pikaTicked = q('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]').checked;   // re-read from the server
    // one model per step: Wan2GP ticked for Step 19 unticks Pika at once, before Studio answers
    const wan = q('.dl-also__item input.dl-use-pick[data-model="wan2gp"]');
    wan.checked = true;
    wan.dispatchEvent(new w.Event("change", { bubbles: true }));
    out.pikaClearedAtOnce = !q('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]').checked;
    await new Promise((r) => setTimeout(r, 60));
    out.afterSwitch = { ...picks };
    out.step19Ticked = [...w.document.querySelectorAll('input.dl-use-pick[data-step="19"]:checked')].map((b) => b.dataset.model);
    await tick('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]', true);       // back to Pika for the rest
    await tick('input.dl-use-pick[data-model="kokoro"][data-step="16"]', true);
    await tick('.dl-also__item input.dl-use-pick[data-model="pika_h3_flex"]', false);
    out.afterUnpick = { ...picks };
    out.saved = calls.filter((c) => c[0] === "/api/v2_step_models").map((c) => c[1]);
  }
  console.log(JSON.stringify(out));
  process.exit(0);
}, 300);
