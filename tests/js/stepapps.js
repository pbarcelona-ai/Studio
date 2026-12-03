// Runs web/static/js/step_apps.js alone in jsdom with a fake api(): which buttons each bar shows, what a click
// sends, the ComfyUI tab, and error text. Prints one JSON line for tests/test_step_apps.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "step_apps.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <div id="b06" class="v2-app-bar" data-step="6" data-apps="trelby,koboldcpp,koboldcpp_chat" hidden></div>
  <div id="b09" class="v2-app-bar" data-step="9" data-apps="krita,koboldcpp_image" hidden></div>
  <div id="b17k" class="v2-app-bar" data-step="17" data-apps="koboldcpp_chat" hidden></div>
  <div id="b16" class="v2-app-bar" data-step="16" data-apps="audacity,koboldcpp_music" hidden></div>
  <div id="b12" class="v2-app-bar" data-step="12" data-apps="blender,krita" hidden></div>
  <div id="b17" class="v2-app-bar" data-step="17" data-apps="krita,blender,comfyui" hidden></div>
  <div id="b22" class="v2-app-bar" data-step="22" data-apps="kdenlive,subtitle_edit,handbrake" hidden></div>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const out = { errors: [], comfyCalls: 0 };
const tools = [
  { id: "blender", installed: true, gui: true },
  { id: "krita", installed: false, gui: false },
  { id: "handbrake", installed: true, gui: false },
  { id: "subtitle_edit", installed: false, gui: false },
  { id: "comfyui", installed: true, web: true },
  { id: "koboldcpp", installed: true, web: true, running: false, image_ready: true, music_ready: false },
  { id: "trelby", installed: false, gui: false },
];
let fail = false;
w.api = async (url, body) => {
  if (url === "/api/external_tools") return { tools };
  if (body && body.tool === "comfyui") { out.comfyCalls += 1; out.comfyBody = body; return { url: "http://127.0.0.1:8188" }; }
  if (url === "/api/external_tools/koboldcpp/close") { out.closeCalls = (out.closeCalls || 0) + 1; return { closed: true }; }
  if (body && body.tool === "koboldcpp_image") { out.imageBody = body; return { url: "http://127.0.0.1:5001/sdui", how: "image" }; }
  if (body && body.tool === "koboldcpp_chat" && body.step) { out.briefBody = body; return { url: "http://127.0.0.1:5001/lcpp/?q=Brief#/", title: "Demo Film", file: "prompt_brief_step17.md", how: "message", brief: 17 }; }
  if (body && body.tool === "koboldcpp_chat") { out.chatBody = body; return { url: "http://127.0.0.1:5001/lcpp/?q=Hi#/", title: "Demo Film", file: "screenplay.fountain", how: "message" }; }
  if (body && body.tool === "koboldcpp") { out.koboldBody = body; return { url: "http://127.0.0.1:5001/?s=XQAAAA", title: "Demo Film", file: "screenplay_kobold.json", how: "link" }; }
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
    out.bar06 = names("b06");
    const closeBtn = () => w.document.querySelector("#b06 .v2-app-btn--close");
    out.closeHiddenAtStart = closeBtn().hidden;
    w.document.querySelector("#b06 button").click();
    await tick();
    out.koboldUrl = fakeWin.location.href;
    out.status06 = status("b06");
    out.closeShownAfterOpen = !closeBtn().hidden;
    closeBtn().click();
    await tick();
    out.closeHiddenAfterClose = closeBtn().hidden;
    out.statusClosed = status("b06");
    [...w.document.querySelectorAll("#b06 button")].find(b => b.dataset.app === "koboldcpp_chat").click();
    await tick();
    out.chatUrl = fakeWin.location.href;
    out.statusChat = status("b06");
    out.closeShownAfterChat = !closeBtn().hidden;
    out.closeButtons = w.document.querySelectorAll("#b06 .v2-app-btn--close").length;
    out.bar16 = names("b16"); out.bar16Hidden = w.document.getElementById("b16").hidden;
    out.bar09 = names("b09");
    [...w.document.querySelectorAll("#b09 button")].find(b => b.dataset.app === "koboldcpp_image").click();
    await tick();
    out.imageUrl = fakeWin.location.href;
    out.statusImage = status("b09");
    out.closeShownAfterImage = !w.document.querySelector("#b09 .v2-app-btn--close").hidden;
    w.document.querySelector('#b17k button[data-app="koboldcpp_chat"]').click();
    await tick();
    out.statusBrief = status("b17k");
    fail = true;
    w.document.querySelector("#b12 button").click();
    await tick();
    out.errStatus = status("b12");
    w.close();
  } catch (e) { out.errors.push(String(e && e.stack || e)); }
  console.log(JSON.stringify(out));
})();
