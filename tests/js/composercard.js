// The real Studio page (url = argv[2]): the Multi-Runtime Composer card shares its runtime with Step 21 and its buttons run and show results. Prints JSON.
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
    let fail = false;
    const FILES = { status: "ok", film: "master_cut.mp4", notes: [], files: [{ name: "a.mp4", url: "/file/zz/films/a.mp4" }, { name: "b.mp4", url: "/file/zz/films/b.mp4" }] };
    const ANSWERS = {
      qa: { status: "ok", tool: "qa", verdict: "strong", average: 1.5, shots: 3, ready: 1, notes: ["2 of 3 shots have no clip or keyframe yet"] },
      critic: { status: "ok", tool: "critic", film: "master_cut.mp4", notes: [], frames: [{ seconds: 1, url: "/file/zz/a.jpg" }, { seconds: 3, url: "/file/zz/b.jpg" }] },
      silence: { ...FILES, tool: "silence" }, reframe: { ...FILES, tool: "reframe" },
    };
    w.fetch = async (u, o) => {
      const path = String(u).split("?")[0];
      if (!o || o.method !== "POST") return pageFetch(u, o);
      const body = JSON.parse(o.body || "{}");
      if (path !== "/api/film_tool") return reply({ status: "ok" });
      if (fail) return new Response(JSON.stringify({ error: "no film yet" }), { status: 400, headers: { "Content-Type": "application/json" } });
      calls.push(body);
      return reply(ANSWERS[body.tool]);
    };
    pick("composerRuntime", "blender"); out.sync = [$("v2TlRuntime").value];
    pick("v2TlRuntime", "remotion"); out.sync.push($("composerRuntime").value);
    const project = (name) => {
      if (![...$("proj").options].some((o) => o.value === name)) $("proj").append(new w.Option(name, name));
      $("proj").value = name;
    };
    const press = async (id, name = "zz") => { project(name); $(id).click(); await wait(50); for (let i = 0; i < 50 && $(id).disabled; i++) await wait(50); };
    await press("bRunSlideshowQa", ""); out.noProject = [$("composerStatus").textContent, calls.length];
    await press("bRunSlideshowQa"); out.qa = $("composerStatus").textContent;
    await press("bRunVisualCritic"); out.critic = $("composerResult").querySelectorAll("img[alt]").length;
    await press("bRunSilenceCutter");
    await press("bRunAutoReframe"); out.videos = $("composerResult").querySelectorAll("video").length;
    out.calls = [...calls];
    fail = true; await press("bRunAutoReframe"); out.failed = $("composerStatus").textContent;
    out.enabled = !$("bRunAutoReframe").disabled && $("bComposerStop").hidden;
  } catch (e) { errors.push("run: " + e.stack); }
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch((e) => { console.log(JSON.stringify({ errors: ["load: " + e.stack] })); process.exit(0); });
