// Loads the Studio page in jsdom (url = argv[2]), picks the "demo" book and reloads the Step 18 clip grid: every shot of the
// film must be in it (not only the first few), with a line that says how many have a keyframe and which are missing. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = ms => new Promise(r => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o).then(r => { if (!r.ok && !String(u).includes("/file/")) errors.push("HTTP " + r.status + " " + u); return r; }); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async dom => {
  const w = dom.window, d = w.document;
  w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.load = () => {};
  const proj = d.getElementById("proj"), grid = d.getElementById("v2VideoClipsGrid");
  // the first load of the page can be slow and reset the project list: pick "demo" until the grid is filled for it
  for (let t = 0; t < 60 && !(grid && grid.querySelector(".deliverable-card")); t++) {
    if (proj.value !== "demo") { proj.value = "demo"; proj.dispatchEvent(new w.Event("change")); }
    d.getElementById("bV2ReloadVideos").click();
    await wait(500);
  }
  const cards = [...grid.querySelectorAll(".deliverable-card")];
  const out = {
    errors,
    cards: cards.map(c => (c.querySelector("strong") || {}).textContent || ""),
    redo: grid.querySelectorAll(".v2-redo-clip-btn").length,
    placeholders: cards.filter(c => !c.querySelector("video")).map(c => c.querySelector("strong").textContent),
    summary: (grid.querySelector("[role=status]") || {}).textContent || "",
    options: [...d.querySelectorAll("#v2LocalVideoShotSelect option")].map(o => o.value),
  };
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.log(JSON.stringify({ errors: ["load failed " + e.message] })); process.exit(1); });
