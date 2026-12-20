// Drives the LoRA Learning panel in jsdom against a live server: picks the project, clicks the LoRA pill under Turnaround,
// and reports what the panel shows (pictures, flags, the workflow guide's %s). Prints JSON of what it saw.
const { JSDOM, ResourceLoader, VirtualConsole, CookieJar } = require("jsdom");
const url = process.argv[2];
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", e => { const m = (e.detail && e.detail.stack || e.message); if (/lora/i.test(m)) errors.push("jsdomError: " + m.split("\n").slice(0, 3).join(" | ")); });
class Loader extends ResourceLoader { fetch(u, o) { return u.includes("fonts.g") ? Promise.resolve(Buffer.from("")) : super.fetch(u, o); } }
const wait = ms => new Promise(r => setTimeout(r, ms));
JSDOM.fromURL(url, { beforeParse(w) { const N = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = N; w.IntersectionObserver = N; w.scrollTo = () => {};
  w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  w.fetch = (u, o) => fetch(new URL(u, url).href, o).then(r => { if (!r.ok && /lora/.test(u)) errors.push("HTTP " + r.status + " " + u); return r; }); },
  runScripts: "dangerously", resources: new Loader(), pretendToBeVisual: true, virtualConsole: vc, cookieJar: new CookieJar() }).then(async dom => {
  const w = dom.window, d = w.document;
  const proj = d.getElementById("proj");
  for (let t = 0; t < 40 && ![...proj.options].some(o => o.value === "demo"); t++) await wait(250);
  proj.value = "demo"; proj.dispatchEvent(new w.Event("change"));
  await wait(1500);
  const out = { pills: d.querySelectorAll(".lora-branch").length };
  d.querySelector('.lora-branch[data-lora-source="turnarounds"]').click();
  for (let t = 0; t < 40 && !d.querySelector("#loraGrid .lora-card"); t++) await wait(250);
  await wait(300);
  out.open = d.body.classList.contains("lora-open");
  out.label = d.getElementById("loraSourceLabel").textContent;
  out.cards = d.querySelectorAll("#loraGrid .lora-card").length;
  out.flagged = d.querySelectorAll("#loraGrid .lora-card.is-flagged").length;
  out.selected = d.getElementById("loraSelCount").textContent;
  out.flow = [...d.querySelectorAll("#loraFlow .lora-flow__pct")].map(e => e.textContent);
  out.name = d.getElementById("loraName").value;
  const sel = d.getElementById("loraSubject"); sel.value = "bob"; sel.dispatchEvent(new w.Event("change"));
  await wait(200);
  out.bobCards = d.querySelectorAll("#loraGrid .lora-card").length;
  out.bobName = d.getElementById("loraName").value;
  d.querySelector('.step-pill[data-step="7"]').click();
  await wait(300);
  out.closed = !d.body.classList.contains("lora-open");
  out.errors = errors;
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.log(JSON.stringify({ errors: [String(e)] })); process.exit(0); });
