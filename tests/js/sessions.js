// Loads the Studio page in jsdom (url = argv[2]) when the last session left a job unfinished: the warning at the top must say so in plain
// words with Carry on / Forget it, and "Forget it" must clear it. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = ms => new Promise(r => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.localStorage.setItem("studio_debug_mode", "true");     // the banner about last time's job is shown in debug mode only
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o).then(r => { if (!r.ok) errors.push("HTTP " + r.status + " " + u); return r; }); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async dom => {
  const w = dom.window, d = w.document;
  w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.load = () => {};
  const b = d.getElementById("sessionBanner");
  for (let t = 0; t < 100 && !(b && b.querySelector("button")); t++) await wait(200);     // the first load of the page can be slow
  const out = { errors, hidden0: b.classList.contains("hidden"), text: b.textContent, buttons: [...b.querySelectorAll("button")].map(x => x.textContent) };
  [...b.querySelectorAll("button")].find(x => x.textContent === "Forget it").click();
  for (let t = 0; t < 50 && !b.classList.contains("hidden"); t++) await wait(200);
  out.hidden1 = b.classList.contains("hidden");
  if (!out.hidden1) out.text1 = b.textContent;
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.log(JSON.stringify({ errors: ["load failed " + e.message] })); process.exit(1); });
