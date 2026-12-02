// Runs web/static/js/step_apps.js alone in jsdom with a fake api(): which buttons each bar shows, what a click
// sends, the ComfyUI tab, and error text. Prints one JSON line for tests/test_step_apps.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "step_apps.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <div id="b12" class="v2-app-bar" data-apps="blender,krita" hidden></div>
  <div id="b17" class="v2-app-bar" data-apps="krita,blender,comfyui" hidden></div>
  <div id="b22" class="v2-app-bar" data-apps="kdenlive,subtitle_edit,handbrake" hidden></div>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const out = { errors: [], comfyCalls: 0 };
const tools = [
  { id: "blender", installed: true, gui: true },
  { id: "krita", installed: false, gui: false },
  { id: "handbrake", installed: true, gui: false },
  { id: "subtitle_edit", installed: false, gui: false },
  { id: "comfyui", installed: true, web: true },
];
let fail = false;
w.api = async (url, body) => {
  if (url === "/api/external_tools") return { tools };
  if (body && body.tool === "comfyui") { out.comfyCalls += 1; return { url: "http://127.0.0.1:8188" }; }
  if (fail) throw new Error("boom");
  out.launch = body;
  return { launched: true, file: "previs_s016.blend" };
};
const fakeWin = { document: { body: {}, title: "" }, location: { href: "" }, close() { this.closed = true; } };
w.open = () => fakeWin;
w.addEventListener("error", e => out.errors.push(String(e.message)));
const tick = () => new Promise(r => setTimeout(r, 20));
const names = id => [...w.document.querySelectorAll(`#${id} button`)].map(b => b.textContent);
const status = id => w.document.querySelector(`#${id} .v2-app-bar__status`).textContent;

(async () => {
  try {
    w.eval(src);
    await tick();
    out.bar12 = names("b12"); out.bar12Hidden = w.document.getElementById("b12").hidden;
    out.bar17 = names("b17");
    out.bar22 = names("b22"); out.bar22Hidden = w.document.getElementById("b22").hidden;
    w.document.querySelector("#b12 button").click();
    await tick();
    out.status12 = status("b12");
    [...w.document.querySelectorAll("#b17 button")].find(b => b.dataset.app === "comfyui").click();
    await tick();
    out.winUrl = fakeWin.location.href;
    out.status17 = status("b17");
    fail = true;
    w.document.querySelector("#b12 button").click();
    await tick();
    out.errStatus = status("b12");
    w.close();
  } catch (e) { out.errors.push(String(e && e.stack || e)); }
  console.log(JSON.stringify(out));
})();
