// Runs web/static/js/model_add.js in jsdom with a fake server: Check shows what a model is; a writer gets a Pull button;
// a picture model's workflow file is read and its roles shown; Save sends them; the added list has Download and Remove.
// Prints one JSON line for tests/test_model_add.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const JSDIR = path.join(__dirname, "..", "..", "web", "static", "js");
const html = fs.readFileSync(path.join(__dirname, "..", "..", "web", "index.html"), "utf8");
const card = html.slice(html.indexOf('<div class="card" id="addModelCard">'), html.indexOf('<div class="card" id="dlModelsCard">'));
const dom = new JSDOM(`<!doctype html><body>${card}</body>`, { runScripts: "outside-only" });
const w = dom.window;
const calls = [];
const WF = { "6": { class_type: "CLIPTextEncode", inputs: { text: "a cat" }, _meta: { title: "Positive" } },
             "9": { class_type: "SaveImage", inputs: { images: ["8", 0] }, _meta: { title: "Save Image" } } };
w.confirm = () => true;
w.api = async (url, body) => {
  calls.push([url, body || null]);
  if (url.startsWith("/api/model_add/check")) {
    return url.includes("GGUF") ? { kind_ref: "hf", repo: "org/W-GGUF", task: "text-generation", kind: "text", fits: true, weights_gb: 8.7,
                                    vram_gb: 24, steps: "writers", ollama: "hf.co/org/W-GGUF:Q8_0", note: "" }
      : { kind_ref: "hf", repo: "org/pic", task: "text-to-image", kind: "image", fits: true, weights_gb: 9, vram_gb: 24, steps: "Steps 10-13",
          license: "apache-2.0", files: [{ file: "m.safetensors", gb: 9 }], note: "add its ComfyUI workflow" };
  }
  if (url === "/api/model_add/ollama_pull" && body) return { started: true };
  if (url === "/api/model_add/ollama_pull") return { name: "hf.co/org/W-GGUF:Q8_0", done: true, error: "" };
  if (url === "/api/model_add/workflow") return { nodes: 2, problems: [], outputs: [{ node: "9", type: "image", label: "Save Image" }],
    roles: { prompt: [{ node: "6", field: "text", title: "Positive" }], negative: [], seed: [], width: [], height: [], image: [] },
    files: [{ name: "m.safetensors", path: "m.safetensors", dir: "diffusion_models", repo: "org/pic", file: "m.safetensors", gb: 9, state: "download" }] };
  if (url === "/api/model_add/save") return { pack: "image-user-pic", app: "user-pic" };
  if (url === "/api/model_add/list") return { packs: [{ pack: "image-user-pic", name: "pic", app: "user-pic", repo: "org/pic", added: "2026-12-20",
                                                        missing_gb: 9, ready: false }], ollama: ["qwen3.8:27b"] };
  if (url.startsWith("/api/packs/")) return { message: "Downloading image-user-pic" };
  if (url === "/api/model_add/remove") return { removed: body.id };
  return {};
};
w.eval(fs.readFileSync(path.join(JSDIR, "model_add.js"), "utf8"));
const $ = (id) => w.document.getElementById(id);
const tick = () => new Promise((r) => setTimeout(r, 30));
(async () => {
  const out = {};
  await tick();
  out.listed = $("amAdded").textContent.includes("pic") && !!w.document.querySelector("[data-get='image-user-pic']");
  $("amRef").value = "org/W-GGUF";
  $("amForm").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await tick();
  out.pullShown = !!$("amPull") && $("amWorkflow").hidden;
  $("amPull").click(); await tick(); await tick();
  out.pulled = $("amPullState").textContent.includes("is in Ollama");
  $("amRef").value = "org/pic";
  $("amForm").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await tick();
  out.workflowShown = !$("amWorkflow").hidden;
  const file = new w.File([JSON.stringify(WF)], "wf.json", { type: "application/json" });
  file.text = async () => JSON.stringify(WF);                        // jsdom's File has no text(); browsers do
  Object.defineProperty($("amWfFile"), "files", { value: [file] });
  $("amWfFile").dispatchEvent(new w.Event("change")); await tick(); await tick();
  out.promptRole = $("amRole_prompt") ? $("amRole_prompt").value : "";
  $("amName").value = "pic";
  $("amSave").click(); await tick();
  const save = calls.find((c) => c[0] === "/api/model_add/save");
  out.saved = save ? { roles: save[1].roles, files: save[1].files.map((f) => f.file), output: save[1].output } : null;
  out.savedNote = $("amSaved").textContent.includes("image-user-pic");
  w.document.querySelector("[data-get='image-user-pic']").click(); await tick();
  out.download = calls.some((c) => c[0] === "/api/packs/image-user-pic/download");
  w.document.querySelector("[data-remove='image-user-pic']").click(); await tick();
  const rm = calls.find((c) => c[0] === "/api/model_add/remove");
  out.remove = rm ? rm[1] : null;
  console.log(JSON.stringify(out));
})();
