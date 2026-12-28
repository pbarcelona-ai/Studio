// Loads the Studio page in jsdom (url = argv[2]), opens the storyboard of "demo" and changes clip lengths: one shot by its box, one by
// "Match narration", then the whole movie by "Set movie length". Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = ms => new Promise(r => setTimeout(r, ms));
const until = async ok => { for (let i = 0; i < 150 && !ok(); i++) await wait(100); };      // up to 15 s: the machine may be busy
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o).then(r => { if (!r.ok && !String(u).startsWith("/thumb/")) errors.push("HTTP " + r.status + " " + u); return r; }); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async dom => {
  const w = dom.window, d = w.document;
  w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.load = () => {};
  await wait(2500);
  if (d.body.classList.contains("flow")) d.getElementById("flowToggle").click();
  const proj = d.getElementById("proj");
  for (let i = 0; i < 100 && ![...proj.options].some(o => o.value === "demo"); i++) await wait(100);   // the page fills its list first
  proj.value = "demo"; proj.dispatchEvent(new w.Event("change"));
  await wait(1500);
  const status = () => (d.getElementById("sbStatus") || { textContent: "loading" }).textContent;
  const answered = async act => { const was = status(); act(); await until(() => status() !== was && !/^loading/.test(status())); await wait(300); };
  const shown = () => d.querySelector("#sbShot-1 .clip-len small") && !/^loading/.test(status());
  for (let i = 0; i < 30 && !shown(); i++) {            // a late project change empties the storyboard: press Show again
    if (proj.value !== "demo") { proj.value = "demo"; proj.dispatchEvent(new w.Event("change")); await wait(500); }   // a slow start-up clears the choice
    d.getElementById("sbLoad").click();
    for (let k = 0; k < 20 && !shown(); k++) await wait(100);
  } await wait(300);
  const out = { errors, box: !!d.getElementById("sbLen-1"), hint1: d.querySelector("#sbShot-1 .clip-len small").textContent, movie0: d.getElementById("sbMovieSecs").value };
  const box = d.getElementById("sbLen-1"); box.value = "6"; await answered(() => box.dispatchEvent(new w.Event("change", { bubbles: true })));
  out.after1 = d.getElementById("sbStatus").textContent; out.value1 = d.getElementById("sbLen-1").value;
  await answered(() => d.querySelector('[data-lenmatch="2"]').click());
  out.after2 = d.getElementById("sbStatus").textContent;
  d.getElementById("sbMovieSecs").value = "40"; await answered(() => d.getElementById("sbMovieSet").click());
  out.after3 = d.getElementById("sbStatus").textContent; out.movie1 = d.getElementById("sbMovieSecs").value;
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.log(JSON.stringify({ errors: ["load failed " + e.message] })); process.exit(1); });
