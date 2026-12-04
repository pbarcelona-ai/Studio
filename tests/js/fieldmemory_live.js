// The real Studio page (url = argv[2]) against the real server: pick "demo", type into Step 08's continuity rules box,
// let the page change the box itself, then put the typed text back with "⟲ Saved text". Prints JSON.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail && e.detail.stack || e.message).split("\n").slice(0, 2).join(" | ")));
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") || u.includes("/thumb/") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.Element.prototype.scrollIntoView = () => {}; w.confirm = () => true;
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async (dom) => {
  const w = dom.window, d = w.document;
  const out = { errors };
  try {
    w.HTMLMediaElement.prototype.play = () => Promise.resolve(); w.HTMLMediaElement.prototype.load = () => {};
    await wait(2500);
    const proj = d.getElementById("proj");
    for (let i = 0; i < 100 && ![...proj.options].some((o) => o.value === "demo"); i++) await wait(100);   // the page's own list
    await wait(500);
    proj.value = "demo";
    proj.dispatchEvent(new w.Event("change", { bubbles: true }));
    await wait(1500);
    out.project = proj.value;
    out.headerButtons = d.querySelectorAll("section.step-panel .field-memory-btn").length;
    w.studioFieldMemory.trustAll = true;
    if (proj.value !== "demo") { proj.value = "demo"; await wait(300); }   // the page may have refreshed its list meanwhile
    const box = d.getElementById("v2ContRules");
    box.focus();
    box.value = "Judah always wears the red collar.";
    box.dispatchEvent(new w.Event("input", { bubbles: true }));
    box.blur();                                       // leaving the box saves at once
    await wait(800);
    w.studioFieldMemory.trustAll = false;
    box.value = "Rewritten by AI";                    // the page or AI changes the box
    box.focus();
    await wait(800);
    const chip = d.querySelector(".field-memory-chip");
    out.chipShown = !!chip && !chip.hidden;
    if (chip) chip.click();
    await wait(800);
    const dlg = d.querySelector("dialog.field-memory-dialog");
    out.file = dlg && dlg.querySelector(".field-memory-file") ? dlg.querySelector(".field-memory-file").textContent : "";
    if (dlg) dlg.querySelector(".field-memory-entry button").click();
    await wait(300);
    out.afterPutBack = box.value;
  } catch (e) {
    errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
});
