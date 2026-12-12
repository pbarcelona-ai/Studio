// The real Studio page (url = argv[2]): open the Prompt Library from its workbench pill, press "Use this" on a prompt of each
// frame (Text to Image, Text to Video, Image to Video) and read where the prompt went: the Create Anything frame of the same
// name must have it, with Create Anything open. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
vc.on("error", (e) => errors.push("console.error: " + String(e && e.stack || e).split("\n").slice(0, 2).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") || u.includes("/thumb/") || u.includes("/file/") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async (dom) => {
  const w = dom.window, d = w.document;
  const out = { errors, uses: [] };
  const active = () => { const p = d.querySelector(".workspace-panel.active"); return p ? p.id : ""; };
  const openLibrary = async () => {
    d.querySelector('#workbenchPhasesBar .wb-pill[data-workspace="prompt-library"]').click();
    for (let i = 0; i < 60 && !d.querySelector("#libT2iBody [data-use]"); i++) await wait(100);
  };
  try {
    await wait(4000);                                   // the page has loaded its status and scripts
    await openLibrary();
    out.libraryPanel = active();
    out.tiles = ["libT2iBody", "libT2vBody", "libI2iBody", "libI2vBody"].map((id) => d.querySelectorAll(`#${id} [data-use]`).length);
    const cases = [
      ["libT2iBody", "t2i_futuristic_city", "caT2iPrompt"],
      ["libT2vBody", "t2v_skincare", "caT2vPrompt"],
      ["libI2vBody", "i2v_soft_smile", "caI2vPrompt"],
      ["libI2iBody", "i2i_car_coastal_road", "caI2iPrompt"],
      ["libT2vBody", "t2v_neon_city", "caT2vPrompt"],
      ["libGrid", "rain_noir", "caT2vPrompt"],
    ];
    for (const [body, id, box] of cases) {
      await openLibrary();
      const btn = d.querySelector(`#${body} [data-use="${id}"]`);
      if (!btn) { out.uses.push({ id, missing: true }); continue; }
      btn.click();
      await wait(300);
      out.uses.push({
        id, panel: active(), box: (d.getElementById(box) || {}).value || "",
        aspect: (d.getElementById("caT2iAspect") || {}).value, format: (d.getElementById("caT2vFormat") || {}).value,
        sfx: ["caT2vSfx", "caI2vSfx"].map((x) => (d.getElementById(x) || {}).value),
        dur: (d.getElementById("caT2vDur") || {}).value, batch: (d.getElementById("ptext") || {}).value || "",
      });
    }
  } catch (e) {
    errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
});
