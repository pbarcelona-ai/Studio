// Loads the Studio page in jsdom (url = argv[2]), opens the storyboard of "demo", presses "Old pictures" on shot 2 and uses the best one. Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 3).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = ms => new Promise(r => setTimeout(r, ms));
// the "Use this" button of the first old picture (each picture also gets a "Save As..." button from studio_save_as)
const useBtn = d => [...d.querySelectorAll("#oldPicGrid button")].find(b => b.textContent === "Use this");
// wait until test() is true (polls every 100 ms); a slow first load on a busy machine is not a failure
async function until(test, what, ms = 20000) { for (let t = 0; t < ms; t += 100) { if (test()) return; await wait(100); } throw new Error("timed out waiting for " + what); }
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o).then(r => { if (!r.ok && !String(u).startsWith("/thumb/")) errors.push("HTTP " + r.status + " " + u); return r; }); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async dom => {
  const w = dom.window, d = w.document;
  w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.load = () => {};
  await wait(2500);
  if (d.body.classList.contains("flow")) d.getElementById("flowToggle").click();       // the classic tabs: no steps to finish first
  // the page's first status load can still be running and put the old (empty) choice back: pick "demo" until it sticks
  const proj = d.getElementById("proj");
  await until(() => {
    if (proj.value !== "demo" && [...proj.options].some(o => o.value === "demo")) { proj.value = "demo"; proj.dispatchEvent(new w.Event("change")); }
    return proj.value === "demo" && d.getElementById("sbMovie").value;
  }, "the movie list");
  d.getElementById("sbLoad").click();
  await until(() => d.querySelector('[data-oldpics="2"]'), "the storyboard cards");
  d.querySelector('[data-oldpics="2"]').click();
  await until(() => useBtn(d), "the old pictures");
  const dlg = d.getElementById("oldPicDialog");
  const out = { errors, open: dlg.open || dlg.hasAttribute("open"), title: d.getElementById("oldPicTitle").textContent,
                first: d.querySelector("#oldPicGrid figcaption") ? d.querySelector("#oldPicGrid figcaption").textContent : "", count: d.getElementById("oldPicCount").textContent };
  useBtn(d).click();
  await until(() => d.getElementById("sbStatus").textContent.startsWith("Shot "), "the status message").catch(() => {});
  await wait(500);                                                     // nothing may overwrite it afterwards
  out.status = d.getElementById("sbStatus").textContent; out.after = d.getElementById("oldPicCount").textContent;
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.log(JSON.stringify({ errors: ["load failed " + e.message] })); process.exit(1); });
