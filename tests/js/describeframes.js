// The real Studio page (url = argv[2]): the order of the six Create Anything frames, and Image to Text / Video to Text with a pretend model. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
let running = false;                         // Ollama is started after the page was opened
const models = () => new Response(JSON.stringify(running ? { running, models: [{ id: "qwen2.5vl:7b", label: "q" }, { id: "gemma4:12b", label: "g" }] } : { running, models: [] }), { status: 200 });
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
vc.on("error", (e) => errors.push("console.error: " + String(e && e.stack || e).split("\n").slice(0, 2).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") || u.includes("/thumb/") || u.includes("/file/") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { w.Response = Response; const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => (String(u) === "/api/describe_models" ? Promise.resolve(models()) : fetch(new URL(u, url).href, o)); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async (dom) => {
  const w = dom.window, d = w.document;
  const out = { errors };
  const $ = (id) => d.getElementById(id);
  const calls = [];
  const save = (e) => Boolean(e.parentElement && e.parentElement.querySelector(":scope > .studio-save-as-btn"));
  const opts = (id) => [...$(id).options].map((o) => o.value);
  const pick = (id, v) => { $(id).value = v; $(id).dispatchEvent(new w.Event("change", { bubbles: true })); };
  const installs = (id) => { const b = $(id).nextElementSibling; return b && b.classList.contains("engine-install") && !b.hidden; };
  const reply = (doc) => new Response(JSON.stringify(doc), { status: 200, headers: { "Content-Type": "application/json" } });
  try {
    await wait(4000);
    const pageFetch = w.fetch;
    w.fetch = async (u, o) => {
      const path = String(u).split("?")[0];
      if (path === "/api/describe_models") return models();
      if (path !== "/api/clip_describe") return pageFetch(u, o);
      calls.push(JSON.parse(o.body));
      return reply({ status: "ok", text: "A cat.", model: "g", speech: "", note: "" });
    };
    out.frames = [...d.querySelectorAll(".ca-frames > .ca-frame")].map((f) => f.id);
    out.note = $("caI2tModelNote").textContent; running = true;
    const press = async (id) => { $(id).click(); await wait(50); for (let i = 0; i < 60 && $(id).disabled; i++) await wait(50); };
    $("caI2t").dispatchEvent(new w.FocusEvent("focusin", { bubbles: true })); await wait(300);
    out.models = opts("caI2tModel");
    await press("bCaI2tGo"); out.empty = [$("caI2tStatus").textContent, calls.length];
    const file = new w.File([new Uint8Array([1, 2, 3])], "cat.png", { type: "image/png" });
    Object.defineProperty($("caI2tFile"), "files", { value: [file], configurable: true });
    $("caI2tFile").dispatchEvent(new w.Event("change")); await wait(300);
    pick("caI2tModel", "gemma4:12b"); $("caI2tPrompt").value = "hands";
    await press("bCaI2tGo");
    const texts = (key) => [...$(`ca${key}Result`).querySelectorAll(".ca-text")];
    const button = (key, word) => [...texts(key)[0].querySelectorAll("button")].find((b) => b.textContent.includes(word));
    const labels = (key) => [...texts(key)[0].querySelectorAll("button")].map((b) => b.textContent);
    out.buttons = labels("I2t");
    texts("I2t")[0].querySelector("textarea").value = "A cat. Edited";
    button("I2t", "Text to Image").click(); out.t2i = $("caT2iPrompt").value;
    button("I2t", "Image to Video").click(); out.i2v = [$("caI2vPrompt").value, $("caI2vPreview").hidden];
    d.dispatchEvent(new w.CustomEvent("studio:clip-made", { detail: { file: "s/videos/a.mp4" } }));
    $("bCaV2tUseLast").click(); await press("bCaV2tGo");
    button("V2t", "Text to Video").click(); out.t2v = $("caT2vPrompt").value;
    pick("caV2tTask", "speech"); out.off = ["Model", "Prompt", "Length"].map((x) => $(`caV2t${x}`).disabled);
    await press("bCaV2tGo"); out.speechButtons = labels("V2t");
    ["I2t", "V2t", "V2t"].forEach((k) => button(k, "Delete").click());
    out.left = texts("I2t").length + texts("V2t").length;
    out.calls = calls; out.done = true;
  } catch (e) { errors.push("run: " + e.stack); }
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch((e) => { console.log(JSON.stringify({ errors: ["load: " + e.stack] })); process.exit(0); });
