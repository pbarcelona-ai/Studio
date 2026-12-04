// Runs web/static/js/reference_prompts.js alone in jsdom with a fake api(): a window stays hidden until the item has an
// imported reference, shows "writing…" and then the prompt, saves an edit, regenerates, copies into the item's prompt,
// and lists every reference video of Step 21. Prints one JSON line for tests/test_reference_prompts.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "reference_prompts.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <div id="kf"></div><div id="none"></div><textarea id="ta"></textarea><div id="vids"></div>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const d = w.document;
const out = { errors: [], calls: [] };
let gets = 0;
const store = {
  18: [{ step: 18, name: "S001-04", media: "image", status: "writing", prompt: "", engine: "", updated: "" }],
  21: [{ step: 21, name: "ref.mp4", media: "video", status: "ready", prompt: "a slow dolly through a forest", engine: "ollama:llava", updated: "t" }],
};
w.api = async (url, body) => {
  out.calls.push(body === undefined ? url : [url, body]);
  if (url.startsWith("/api/reference_prompts?")) {
    const step = Number(/step=(\d+)/.exec(url)[1]);
    if (step === 18 && ++gets >= 2) store[18] = [{ ...store[18][0], status: "ready", prompt: "empty living room, sofa", engine: "ollama:llava" }];
    return { step, items: store[step] || [] };
  }
  if (url === "/api/reference_prompt_save") return { item: { ...store[18][0], prompt: body.prompt, edited: true } };
  if (url === "/api/reference_prompt_regen") return { item: { ...store[18][0], status: "writing", prompt: "" } };
  throw new Error("unexpected " + url);
};
w.eval(src.replace("const POLL_MS = 3000;", "const POLL_MS = 20;"));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  try {
    const ta = d.getElementById("ta");
    const box = w.studioRefPrompt.mount(d.getElementById("kf"), { step: 18, name: "S001-04", onUse: (t) => { ta.value = t; } });
    const empty = w.studioRefPrompt.mount(d.getElementById("none"), { step: 18, name: "S002-01" });
    await wait(5);
    out.writingShown = !box.hidden && box.classList.contains("ref-prompt-window--writing") && box.querySelector("textarea").disabled;
    out.writingMeta = box.querySelector(".ref-prompt-window__meta").textContent;
    await wait(120);                                           // polled until the prompt is there
    out.title = box.querySelector(".ref-prompt-window__title").textContent;
    out.prompt = box.querySelector("textarea").value;
    out.meta = box.querySelector(".ref-prompt-window__meta").textContent;
    out.emptyHidden = empty.hidden;
    out.ariaLabel = box.getAttribute("aria-label");

    const btn = (label) => [...box.querySelectorAll("button")].find((b) => b.textContent.includes(label));
    btn("Use as prompt").click();
    out.copied = ta.value;
    box.querySelector("textarea").value = "my edit";
    btn("Save").click();
    await wait(10);
    out.saveCall = out.calls.find((c) => Array.isArray(c) && c[0] === "/api/reference_prompt_save");
    out.afterSave = box.querySelector(".ref-prompt-window__meta").textContent;
    btn("Regenerate").click();
    await wait(5);
    out.regenWriting = box.classList.contains("ref-prompt-window--writing");

    w.studioRefPrompt.mountAll(d.getElementById("vids"), { step: 21 });
    await wait(20);
    const v = d.querySelector("#vids .ref-prompt-window");
    out.videoTitle = v && v.querySelector(".ref-prompt-window__title").textContent;
    out.videoPrompt = v && v.querySelector("textarea").value;
    out.videoHasUse = !!(v && [...v.querySelectorAll("button")].some((b) => b.textContent.includes("Use as prompt")));
  } catch (e) {
    out.errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
})();
