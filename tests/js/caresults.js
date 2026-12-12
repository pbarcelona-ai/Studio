// The real Studio page (url = argv[2]): on Create Anything only results get "Save As", every result has "Delete", and the extra
// engines are in the pull-downs of Create Anything and the Pipeline with an Install button. Nothing renders. Prints JSON.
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
  try {
    await wait(4000);
    const pageFetch = w.fetch;
    const reply = (doc, status = 200) => new Response(JSON.stringify(doc), { status, headers: { "Content-Type": "application/json" } });
    let installed = false;
    w.fetch = async (u, o) => {
      const path = String(u).split("?")[0];
      if (path === "/api/library") return reply({ templates: [] });
      if (path === "/api/engines") { const doc = await (await pageFetch(u, o)).json(); doc.engines.forEach((e) => { e.ready = e.id === "musicgen" ? installed : true; }); return reply(doc); }
      if (!o || o.method !== "POST") return pageFetch(u, o);
      const body = JSON.parse(o.body || "{}");
      calls.push({ path, ...body });
      if (path === "/api/clip_delete" && out.refuse) return reply({ error: "it is in use" }, 400);
      if (path === "/api/engine_install") { installed = true; return reply({ status: "ok" }); }
      if (path === "/api/clip_mix") return reply({ file: "x/videos/m_mix.mp4", url: "/file/x/videos/m_mix.mp4", seconds: 2 });
      if (path === "/api/clip_picture" || path === "/api/v2_single_prompt_render") return reply({ rel_path: "projects/prompts/x/images/single 1.png", image_url: "/file/x/images/single%201.png", model: "m" });
      return reply({ file: "x/audio/a.wav", url: "/file/x/audio/a.wav", seconds: 2 });
    };
    await w.studioEngines.load(true);
    $("pset").value = "xy";
    // ---- Save As: not on a style tile, not on the selected style, not on the picture to change; on a result
    $("pStyleGrid").insertAdjacentHTML("beforeend", '<button class="p-style-card"><img id="zTile" src="/file/style.jpg"></button>');
    $("pStylePreviewImg").src = "/file/style.jpg"; $("caI2iPreview").src = "/file/in.jpg";
    $("caT2iPrompt").value = "a red kite"; $("bCaT2iGo").click();
    await wait(800);
    const card = $("caT2iResult").firstElementChild;
    out.saveAs = { tile: save($("zTile")), selected: save($("pStylePreviewImg")), input: save($("caI2iPreview")), result: save(card.querySelector("img")) };
    // ---- Delete: refused keeps the card; done removes it, and the picture is no longer "the last picture"
    const lastOff = () => $("bCaI2iUseLast").disabled;
    const del = card.querySelector(".p-del");
    out.file = del.dataset.file; out.before = lastOff();
    let alerts = 0; w.alert = () => { alerts += 1; };
    w.confirm = () => false; del.click(); await wait(100); out.askedNo = calls.filter((c) => c.path === "/api/clip_delete").length;
    w.confirm = () => true; out.refuse = true; del.click(); await wait(200); out.refused = [card.isConnected, alerts]; out.refuse = false;
    del.click(); await wait(200);
    out.deleted = [card.isConnected, lastOff(), calls.filter((c) => c.path === "/api/clip_delete").pop().file];
    // ---- sound: a deleted sound is not mixed in
    pick("caT2vDlgEngine", "none"); pick("caT2vSfxEngine", "synth");
    $("caT2vSfx").value = "rain"; $("bcaT2vSfx").click(); await wait(300);
    const sdel = $("caT2vSfxDel").querySelector(".p-del"); sdel.click(); await wait(300);
    out.soundGone = [$("caT2vSfxPlay").hidden, Boolean($("caT2vSfxDel").querySelector(".p-del"))];
    $("caT2vMixClip").append(new w.Option("c", "x/videos/c.mp4")); $("caT2vMixClip").value = "x/videos/c.mp4";
    $("bcaT2vMix").click(); await wait(200); out.mixAfterDelete = $("caT2vMixStatus").textContent;
    // ---- engines: in every pull-down, with Install for the one that is missing
    out.lists = Object.fromEntries(["caT2vDlgEngine", "caT2vSfxEngine", "caT2vMusEngine", "caT2vMixLips", "caT2vUpEngine", "caI2iModel", "v2FoleyEngine", "v2ScoreEngine", "v2KfPictureEngine", "v2UpscaleEngine", "v2PolishLipMode"].map((id) => [id, opts(id)]));
    out.cards = [...d.querySelectorAll("#v2DialogueEngineBar .v2-dlg-engine-card")].map((c) => c.dataset.engine);
    out.noneOff = $("bcaT2vMus").disabled;
    pick("caT2vMusEngine", "musicgen"); out.missing = [installs("caT2vMusEngine"), $("bcaT2vMus").disabled];
    $("caT2vMusEngine").nextElementSibling.click(); await wait(500);
    out.after = [Boolean(installs("caT2vMusEngine")), $("bcaT2vMus").disabled];
    pick("caT2vMusEngine", "none"); out.noneAgain = $("bcaT2vMus").disabled;
    // ---- Image to Image with the pose engine asks that engine
    pick("caI2iModel", "pose"); $("caI2iPrompt").value = "a knight"; out.note = $("caI2iModelNote").textContent;
    $("caT2iPrompt").value = "x"; $("bCaT2iGo").click(); await wait(600); $("bCaI2iUseLast").click(); $("bCaI2iGo").click(); await wait(600);
    out.pose = calls.filter((c) => c.path === "/api/clip_picture").pop();
  } catch (e) { errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | ")); }
  console.log(JSON.stringify(out));
  process.exit(0);
});
