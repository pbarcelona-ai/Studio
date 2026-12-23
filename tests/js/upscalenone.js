// The real Studio page (url = argv[2]): the upscaler tick in the Suggested Models card can be taken off again,
// and the Make Film upscaler then reads "None". Prints JSON.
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
    await wait(5000);                                 // the status and the suggestions have loaded
    const sel = d.getElementById("fupmodel");
    for (let i = 0; i < 60 && sel.options.length < 2; i++) await wait(100);      // filled from the status
    out.firstOption = sel.options.length ? sel.options[0].textContent : "";
    // a suggestion tick for the upscaler, as the Suggested Models card draws it: in its step's row of the table
    const body = d.getElementById("suggestBody");
    const table = d.createElement("table");
    table.className = "sugg-table";
    table.innerHTML = '<tbody><tr><th scope="row">Upscale</th><td><label class="sugg-choice"><input type="checkbox" class="sugg-pick" '
      + 'data-step="upscale" value="upscale_x2"><span>Real-ESRGAN x2</span></label></td><td></td></tr></tbody>';
    body.appendChild(table);
    const tick = table.querySelector("input");
    tick.checked = true;
    tick.dispatchEvent(new w.Event("change", { bubbles: true }));
    out.afterTick = { value: sel.value, checked: tick.checked };      // no wait: the card may be redrawn meanwhile
    tick.checked = false;
    tick.dispatchEvent(new w.Event("change", { bubbles: true }));
    out.afterUntick = { value: sel.value, checked: tick.checked };
    w.fillUpscalers();                                // a new GPU / service refills the list: "None" stays
    await wait(100);
    out.afterRefill = sel.value;
  } catch (e) {
    errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
});
