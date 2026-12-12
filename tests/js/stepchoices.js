// The real Studio page (url = argv[2]): what is picked in Step 17 (header), Step 20 and Step 21 is what is sent. Nothing renders. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
vc.on("error", (e) => errors.push("console.error: " + String(e && e.stack || e).split("\n").slice(0, 2).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") || u.includes("/thumb/") || u.includes("/file/") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { w.Response = Response; const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o); },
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
      if (path === "/api/engines") { const doc = await (await pageFetch(u, o)).json(); doc.engines.forEach((e) => { e.ready = true; }); return reply(doc); }
      if (!o || o.method !== "POST") return pageFetch(u, o);
      calls.push({ path, ...JSON.parse(o.body || "{}") });
      return reply({ status: "ok", upscaled: ["S001-01"], failed: [], skipped: 0 });
    };
    await w.studioEngines.load(true);
    const project = () => {                              // the page's own refresh drops a project the server does not have
      if (![...$("proj").options].some((o) => o.value === "zz")) $("proj").append(new w.Option("zz", "zz"));
      $("proj").value = "zz";
    };
    project();
    const last = (path) => { const c = calls.filter((x) => x.path === path).pop() || {}; return c; };
    // ---- Step 17: the header's engine goes to the pull-down that has it
    d.querySelector('.step-pill[data-step="17"]').click();
    const picker = () => d.querySelector("#panel-step-17 .v2-step-hw-select");
    for (let i = 0; i < 300 && !(picker() && picker().options.length); i++) await wait(100);
    const head = picker();
    out.header = [...head.options].filter((o) => o.value === "ace_step").map((o) => o.textContent);
    head.value = "ace_step"; head.dispatchEvent(new w.Event("change", { bubbles: true }));
    for (let i = 0; i < 100 && $("v2ScoreEngine").value !== "ace_step"; i++) await wait(100);
    out.sound = [$("v2ScoreEngine").value, $("v2FoleyEngine").value];
    // ---- Step 20
    pick("v2PolishUpscale", "4k"); $("v2PolishDeflicker").checked = true; pick("v2UpscaleEngine", "realesrgan");
    project(); $("bV2RunUpscale").disabled = false; $("bV2RunUpscale").click();
    for (let i = 0; i < 100 && !last("/api/v2_upscale_run").path; i++) await wait(100);
    out.polish = last("/api/v2_upscale_run");
    // ---- Step 21
    out.runtimes = opts("v2TlRuntime");
    pick("v2TlRuntime", "blender"); pick("v2TlCrossfade", "1.0");
    project(); $("bV2TlAssemble").disabled = false; $("bV2TlAssemble").click();
    for (let i = 0; i < 100 && !last("/api/v2_export_make").path; i++) await wait(100);
    out.film = last("/api/v2_export_make");
  } catch (e) { errors.push("run: " + e.stack); }
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch((e) => { console.log(JSON.stringify({ errors: ["load: " + e.stack] })); process.exit(0); });
