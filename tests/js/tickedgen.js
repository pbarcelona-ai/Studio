// The real Studio page (url = argv[2]): with an image model picked in the Generate card and no reference picture, Generate Image
// runs that model on this computer (/api/plan + /api/run), follows the job and shows its picture. /api/plan, /api/run and
// /api/log are answered here; everything else is the real server. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const sent = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 2).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") || u.includes("/thumb/") || u.includes("/file/") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const json = (o) => Promise.resolve(new Response(JSON.stringify(o), { status: 200, headers: { "Content-Type": "application/json" } }));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => {
    const path = new URL(u, url).pathname;
    if (path === "/api/plan" || path === "/api/run" || path === "/api/v2_single_prompt_render") {
      sent.push({ path, body: JSON.parse(o && o.body || "{}") });
      return path === "/api/plan" ? json({ steps: [{ label: "image sdxl_turbo: rows 4-4", cmd: "" }], warnings: [] }) : json({ ok: true });
    }
    if (path === "/api/log") return json({ lines: ["== finished in 0.2 min", "✅ 1 file(s) now in C:/x/images/sdxl_turbo"], next: 2, running: false });
    return fetch(new URL(u, url).href, o);
  }; },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async (dom) => {
  const w = dom.window, d = w.document;
  const out = { errors };
  try {
    await wait(5000);                                   // the status has loaded and drawn the model lists
    const sel = d.getElementById("pGenImgModel");
    for (let i = 0; i < 60 && sel.options.length < 2; i++) await wait(100);
    out.options = [...sel.options].map((o) => o.value);
    out.videoOptions = [...d.getElementById("pGenVidModel").options].map((o) => o.value);
    sel.value = "sdxl_turbo";
    sel.dispatchEvent(new w.Event("change", { bubbles: true }));
    d.getElementById("pset").value = "My Set!";
    d.getElementById("ptext").value = "a red fox in snow";
    d.getElementById("pRefAspect").value = "16:9";
    d.getElementById("bPRefGenImg").click();
    for (let i = 0; i < 50 && !d.querySelector("#pRefResult img"); i++) await wait(100);
    out.sent = sent.map((s) => ({ path: s.path, model: s.body.model, kind: s.body.kind, service: s.body.service, gpu: s.body.gpu, set: s.body.set, width: s.body.opts && s.body.opts.width, height: s.body.opts && s.body.opts.height }));
    const img = d.querySelector("#pRefResult img");
    out.resultSrc = img ? img.getAttribute("src").split("?")[0] : "";
    out.status = d.getElementById("pRefStatus").textContent;
  } catch (e) {
    errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
});
