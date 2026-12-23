// The real Studio page (url = argv[2]) with the render calls stubbed: Create Anything's Text to Video frame has its own image
// model and video model pull-downs. Presses Generate Video for each kind of pair and prints what the page asked for as JSON.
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
  const out = { errors, runs: {} };
  const $ = (id) => d.getElementById(id);
  let calls = [];
  try {
    await wait(4000);                                   // the page has loaded its status and scripts
    const pageFetch = w.fetch;
    let adultSaved = null;
    const reply = (doc) => new Response(JSON.stringify(doc), { status: 200, headers: { "Content-Type": "application/json" } });
    const rendered = (b) => ({ mode: b.mode, refs: b.ref_paths || [], start: !!b.use_ref_as_start_frame, engine: b.engine || "", seconds: b.duration, seed: b.seed,
      ...(b.model ? { model: b.model } : {}) });
    w.fetch = async (u, o) => {                         // no POST reaches the server: nothing renders, the asks are recorded
      const path = String(u).split("?")[0];
      if (path === "/api/library") { out.librarySaves = (out.librarySaves || 0) + 1; return reply({ templates: [] }); }
      if (path === "/api/clip_audio") { const doc = await (await pageFetch(u, o)).json();      // the real options, with the clip just "made"
        doc.clips = [{ file: "x/videos/single_1.mp4", prompt: "a fox slides", model: "m", mtime: 1 }, { file: "x/videos/older.mp4", prompt: "other", model: "m", mtime: 0 }]; return reply(doc); }
      if (path === "/api/log") return reply({ lines: [out.fail ? "failed" : "✅ 1 file(s) now in x"], next: 1, running: false });
      if (path === "/api/status" && adultSaved !== null) {   // the switch's save is caught: the status says what it saved,
        const doc = await (await pageFetch(u, o)).json();      // as the server would (else this computer's own setting wins)
        doc.adult_models = { ...(doc.adult_models || {}), enabled: adultSaved }; return reply(doc);
      }
      if (!o || o.method !== "POST") return pageFetch(u, o);
      const body = JSON.parse(o.body || "{}");
      if (path === "/api/adult_models") { adultSaved = Boolean(body.enabled); return reply({ enabled: adultSaved }); }
      if (path.startsWith("/api/clip_")) { calls.push({ path, ...body }); return reply({ file: path === "/api/clip_mix" ? "x/videos/m_mix.mp4" : `x/audio/${path.slice(10)}.wav`, url: "/file/x/a", seconds: 2 }); }
      if (path === "/api/plan") return reply({ warnings: [], steps: [{ label: "rows 3-3" }] });
      if (path === "/api/run") calls.push({ run: true, prompts: body.prompts, seconds: body.opts.seconds, seed: body.opts.seed });
      if (path === "/api/v2_single_prompt_render") {
        calls.push(rendered(body));
        return reply(body.mode === "video" ? { video_url: "/file/x/videos/single_1.mp4", model: "wan2gp" }
          : { rel_path: "projects/prompts/x/images/single_1.png", image_url: "/file/x/images/single_1.png", model: "klein" });
      }
      return reply({});
    };
    for (let i = 0; i < 100 && !$("caT2vDirect").children.length; i++) await wait(100);     // the model lists arrive
    $("pset").value = "xy";
    const img = $("caT2vImgModel"), vid = $("caT2vModel");
    out.firstVideoModel = vid.value; out.imageOffAtStart = img.disabled;       // nothing picked yet
    out.imageModels = [...img.options].map((o) => o.value);
    out.directModels = [...$("caT2vDirect").children].map((o) => o.value);
    out.slots = [...d.querySelectorAll(".ca-frame")].map((f) => [...f.children].map((c) => c.className.split("--")[1]).join());
    const pick = (sel, v) => { sel.value = v; sel.dispatchEvent(new w.Event("change", { bubbles: true })); };
    const go = async (name, i, v, fail) => {
      calls = []; out.fail = !!fail;
      pick(img, i); pick(vid, v);
      $("caT2vPrompt").value = "a red kite"; $("caT2vDur").value = "7"; $("caT2vSeed").value = "123";
      $("bCaT2vGo").click();
      await wait(500);
      out.runs[name] = { calls, imageOff: img.disabled, note: $("caT2vModelNote").textContent, status: $("caT2vStatus").textContent };
    };
    const other = out.imageModels.find((v) => v && !v.startsWith("local:")), direct = out.directModels[0];
    await go("builtin", "", "");
    await go("kleinThenWan2gp", "", "wan2gp");
    await go("otherThenBest", other, "");
    await go("otherFails", other, "wan2gp", true);
    await go("direct", other, direct);
    // the picture models on this computer (the inventory's "run"): their own group in both picture pull-downs, run by name
    d.dispatchEvent(new w.CustomEvent("studio:models-inventory", { detail: { columns: [{ id: "t2i", models: [
      { id: "sd_cli:flux2-klein-9b", label: "FLUX.2 Klein 9B", run: "flux2-klein-9b", state: "ready", note: "" },
      { id: "pack:image-flux3", label: "FLUX 3 Image Klein", run: "flux3-image-klein", state: "ready", note: "" },
      { id: "pack:image", label: "Z-Image-Turbo", run: "z-image-turbo", state: "ready", note: "" },
      { id: "sdxl", label: "SDXL", run: "", state: "ready" }] }] } }));
    await wait(100);
    const t2i = $("caT2iModel");
    out.localT2i = [...t2i.options].filter((o) => o.value.startsWith("local:")).map((o) => o.value);
    out.localT2vImg = [...img.options].filter((o) => o.value.startsWith("local:")).map((o) => o.value);
    calls = [];
    pick(t2i, "local:flux2-klein-9b"); $("caT2iPrompt").value = "a red kite"; $("bCaT2iGo").click();
    await wait(500);
    out.localPicture = { calls };
    // the movie runner's Z-Image-Turbo pick: made by the same model's ComfyUI app by name (about 3x faster)
    calls = [];
    out.zHasRunnerOption = [...t2i.options].some((o) => o.value === "z_image_turbo");
    if (out.zHasRunnerOption) { pick(t2i, "z_image_turbo"); $("bCaT2iGo").click(); await wait(500); }
    out.zPicture = { calls };
    await go("localThenWan2gp", "local:flux3-image-klein", "wan2gp");
    const ltx = (id) => $(id).querySelector('option[value="ltx25_uncensored"]');
    const shown = () => ["caT2vModel", "caI2vModel", "v2LocalVideoEngine"].map((id) => !!ltx(id) && !ltx(id).hidden && !ltx(id).disabled);
    const tgl = $("adultToggle");
    out.adultOn = Boolean(w.eval("typeof ST !== 'undefined' && ST && ST.adult_models && ST.adult_models.enabled")) && (!tgl || tgl.checked);
    out.adultShown = shown();
    if (tgl) { tgl.checked = false; tgl.dispatchEvent(new w.Event("change")); await wait(200); }   // its POST is caught above
    out.adultShownWhenOff = shown();
    // sound: "Use this" splits the prompt, the new clip is the one to mix into, and each step asks only for its own part
    w.studioCreateAnything.useTextToVideo("a fox slides", "16:9", 6, { sfx: "wind chimes", dialogue: "Wheee!", prompt: "a fox slides" });
    await wait(300);
    const audio = out.audio = { prompt: $("caT2vPrompt").value, sfx: $("caT2vSfx").value, dialogue: $("caT2vDlg").value,
      picks: ["DlgEngine", "DlgVoice", "DlgVoice2", "SfxEngine", "MixBalance", "MixStart", "MixOver"].map((n) => $("caT2v" + n).options.length) };
    $("bcaT2vMix").click(); await wait(100); audio.tooEarly = $("caT2vMixStatus").textContent;
    calls = []; pick(img, ""); pick(vid, "");
    $("bCaT2vGo").click(); await wait(500);
    calls = [];
    $("bcaT2vDlg").click(); await wait(300);
    $("bcaT2vSfx").click(); await wait(300);
    $("bcaT2vMix").click(); await wait(300);
    audio.calls = calls; audio.status = $("caT2vMixStatus").textContent;
    audio.none = {};                                     // None for one of the two, then for both; what was made is kept
    const dlgWas = $("caT2vDlgEngine").value, sfxWas = $("caT2vSfxEngine").value;
    for (const [name, a, b] of [["noDialogue", "none", sfxWas], ["noEffects", dlgWas, "none"], ["neither", "none", "none"], ["bothAgain", dlgWas, sfxWas]]) {
      calls = []; pick($("caT2vDlgEngine"), a); pick($("caT2vSfxEngine"), b);
      $("bcaT2vMix").click(); await wait(300);
      audio.none[name] = { mix: calls.map((c) => [c.dialogue, c.sfx]), off: [$("caT2vDlg").disabled, $("bcaT2vDlg").disabled, $("caT2vDlgVoice").disabled, $("caT2vSfx").disabled, $("bcaT2vSfx").disabled], status: $("caT2vMixStatus").textContent };
    }
    $("caT2vDlg").value = "Other words"; $("caT2vDlg").dispatchEvent(new w.Event("input", { bubbles: true }));
    calls = []; $("bcaT2vMix").click(); await wait(300); audio.afterEdit = calls; audio.afterEditStatus = $("caT2vMixStatus").textContent;
    await go("ownPick", "", "");
    const list = $("pGenVidModel"), was = [...list.options].map((o) => new w.Option(o.text, o.value));
    list.replaceChildren(...was);                       // the model list arrives again: the user's own pick stays
    await wait(100);
    out.pickAfterReload = vid.value;
  } catch (e) {
    errors.push(String(e && e.stack || e).split("\n").slice(0, 3).join(" | "));
  }
  console.log(JSON.stringify(out));
  process.exit(0);
});
