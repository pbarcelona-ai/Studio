// studio/create_anything.js - four of the six frames at the top of the Create Anything page: Text to Image, Text to Video,
// Image to Image and Image to Video (Image to Text and Video to Text are in describe_frames.js). Classic script, loaded after prompts.js: it uses that file's renderers (runPRefGenerate,
// runPTicked, pCancelRender) with each frame's own prompt, settings, status, progress bar and results: picture frames have
// Aspect ratio and Seed, video frames Short video format (the clip's shape), Length and Seed. The Visual Style picker is
// above the frames; the Negative prompt is in the batch section below.
// The frames do not use the Reference Picture(s) card: Text to Image / Video start from the prompt alone, and Image to
// Image / Image to Video use only their own picture (Image to Image: the picture guides a new one, FLUX.2 klein keeps its
// subject; Image to Video: the picture is the first frame).
(function () {
  "use strict";

  const el = (id) => document.getElementById(id);
  const MAX_PICTURE_BYTES = 20 * 1024 * 1024;
  const MAX_SENT_BYTES = 5 * 1024 * 1024;      // a picture goes inside a JSON request, which may be 8 MB (config.MAX_JSON_BODY)
  const PICTURE_TYPES = ["image/png", "image/jpeg", "image/webp"];
  const DEFAULT_MOTION = "natural motion, subtle camera movement";
  // Image to Video's model picker -> the engine of /api/v2_single_prompt_render's animating step: "" = "local" (Wan 2.2 in
  // diffusers, then Wan2GP, whichever is installed), "wan_diffusers" / "wan2gp" / "pika_h3_flex" /
  // "pika_h3_flex_turbo" (PIKA: on ComfyUI, with sound), "ltx25_uncensored" (adult only) = only that one, "still" = no AI model: the
  // server's FFmpeg push-in over the picture. (The Models tab's …_i2v models animate a book's keyframes, not a chosen picture.)
  const I2V_MODEL_KEY = "studio.ca.i2v";

  // The "Short video format" pull-downs of the two video frames: the shape of the clip ("" = widescreen 16:9). Each clip
  // is one render of the frame's Length (2-12 s).
  const SHORT_FORMATS = {
    "": "16:9", shorts: "9:16", tiktok: "9:16", reels: "9:16", story: "9:16",
    square: "1:1", portrait: "4:5", x: "16:9", youtube: "16:9",
  };

  // A frame's own settings: { aspect, seed } for a picture, { aspect, duration, seed } for a clip. null (and the frame
  // says why) when the Seed or Length box holds something the render cannot use.
  function frameSettings(key, mode, statusEl) {
    const out = {};
    if (mode === "video") {
      const fmt = el(`ca${key}Format`);
      out.aspect = SHORT_FORMATS[fmt ? fmt.value : ""] || "16:9";
      const durEl = el(`ca${key}Dur`);
      const dur = parseInt((durEl && durEl.value) || "4", 10);
      if (!Number.isFinite(dur) || dur < 2 || dur > 12) {
        say(statusEl, "Length must be 2 to 12 seconds.", "err");
        if (durEl) durEl.focus();
        return null;
      }
      out.duration = dur;
    } else {
      const asp = el(`ca${key}Aspect`);
      out.aspect = (asp && asp.value) || "1:1";
    }
    const seedEl = el(`ca${key}Seed`);
    const seed = ((seedEl && seedEl.value) || "").trim();
    if (seed && (!/^\d+$/.test(seed) || Number(seed) > 2147483647)) {
      say(statusEl, "Seed must be a whole number up to 2147483647, or blank for a new one each time.", "err");
      if (seedEl) seedEl.focus();
      return null;
    }
    out.seed = seed;
    return out;
  }
  function initFormats() {
    ["T2v", "I2v"].forEach((key) => {
      const sel = el(`ca${key}Format`);
      if (!sel) return;
      const store = `studio.ca.format.${key}`;
      try {
        const saved = localStorage.getItem(store) || "";
        if ([...sel.options].some((o) => o.value === saved)) sel.value = saved;
      } catch (e) { /* private window */ }
      sel.addEventListener("change", () => {
        try { localStorage.setItem(store, sel.value); } catch (e) { /* private window */ }
      });
    });
  }

  // ---------- model pickers: the same models as the Generate card (filled by prompts.js fillPGenModels) ----------
  const PICKERS = [
    { mine: "caT2iModel", from: "pGenImgModel", key: "studio.ca.t2i", local: true },
    { mine: "caT2vImgModel", from: "pGenImgModel", key: "studio.ca.t2vimg", local: true },
    // Text to Video's video model: its first group (ANIMATORS) is in the page, the models that work from the prompt alone
    // go in the second group. first: the model picked until the user picks another
    { mine: "caT2vModel", from: "pGenVidModel", key: "studio.ca.t2v", group: "caT2vDirect", first: "wan22_t2v_a14b_lightning" },
    // Step 19's text to video models: the same list, with its own pick
    { mine: "v2TextVideoModel", from: "pGenVidModel", key: "studio.step19.t2v", group: "v2TextVideoModels", first: "wan22_t2v_a14b_lightning" },
  ];

  function copyOptions(p) {
    const mine = el(p.mine), from = el(p.from);
    if (!mine || !from) return;
    let want = mine.value;
    let saved = null;
    try { saved = localStorage.getItem(p.key); } catch (e) { /* private window */ }
    want = want || (saved === null ? p.first || "" : saved);
    const opts = [...from.options].filter((o) => !p.group || o.value).map((o) => new Option(o.textContent, o.value));
    const into = p.group ? el(p.group) : mine;
    if (!into) return;
    into.replaceChildren(...opts);
    if (p.local) addLocalPictures(mine);
    mine.value = [...mine.options].some((o) => o.value === want) ? want : "";
    if (p.group) syncT2vModels();
  }

  // Text to Video: the video models that animate a picture (the engines of /api/v2_single_prompt_render). Any other pick
  // makes the clip from the prompt alone, so the image model is not used: its pull-down is off and the note says so.
  const PIKA = ["pika_h3_flex", "pika_h3_flex_turbo"];
  const PIKA_NOTE = "Makes its own sound: describe it in the prompt, with spoken words in quotes. At least 5 seconds. Needs the video-pika-h3 " +
    "model pack (46 GB).";
  // LTX-2.5 uncensored (adult): a ComfyUI app like Pika, listed only while adult models are switched on
  const LTX_UC = "ltx25_uncensored";
  const LTX_UC_NOTE = "Adult, fictional subjects only. Makes its own sound: describe it in the prompt. 2 to 10 seconds. Needs the " +
    "video-ltx25-uncensored model pack (40 GB).";
  const ANIMATORS = ["", "wan_diffusers", "wan2gp", ...PIKA, LTX_UC, "still"];
  const appNote = (v) => (PIKA.includes(v) ? PIKA_NOTE : v === LTX_UC ? LTX_UC_NOTE : "");

  // The picture models on this computer that the server runs by name ("run" in /api/models/inventory, read by
  // models_downloaded.js): FLUX.2 klein 9B, FLUX.1 Dev / Schnell / Kontext (models/sd_cli) and FLUX 3 Image Klein (its pack).
  // Their value is "local:<name>"; the other values are the movie runner's models.
  const LOCAL = "local:";
  let localPictures = [];
  function addLocalPictures(sel) {
    const want = sel.value;
    sel.querySelectorAll("optgroup[data-local]").forEach((g) => g.remove());
    if (!localPictures.length) return;
    const g = document.createElement("optgroup");
    g.label = "On this computer (sd-cli / ComfyUI)";
    g.dataset.local = "1";
    localPictures.forEach((m) => g.appendChild(new Option(m.label + (m.note ? ` — ${m.note}` : ""), LOCAL + m.run)));
    // right under the built-in pick (the first option), not under the long list of movie-runner models
    sel.insertBefore(g, sel.children[1] || null);
    let saved = null;
    try { saved = localStorage.getItem(sel.id === "caT2iModel" ? "studio.ca.t2i" : "studio.ca.t2vimg"); } catch (e) { /* private window */ }
    const pick = want || saved || "";
    if (pick.startsWith(LOCAL) && [...sel.options].some((o) => o.value === pick)) sel.value = pick;
  }
  function takeInventory(inv) {
    const col = ((inv && inv.columns) || []).find((c) => c.id === "t2i");
    localPictures = col ? col.models.filter((m) => m.run && m.state === "ready") : [];
    PICKERS.filter((p) => p.local).forEach((p) => { const s = el(p.mine); if (s) addLocalPictures(s); });
  }
  document.addEventListener("studio:models-inventory", (e) => takeInventory(e.detail));
  // Movie-runner picks this computer makes faster by name (same model): Z-Image-Turbo through its ComfyUI app, ~3x faster
  const FASTER_LOCAL = { z_image_turbo: "z-image-turbo" };
  function fasterLocal(model) {
    const run = FASTER_LOCAL[model];
    return run && localPictures.some((m) => m.run === run) ? LOCAL + run : model;
  }

  // Options marked data-adult (LTX-2.5 uncensored) show only while adult models are on, as fillPGenModels does for its lists
  function syncAdultOptions() {
    const tgl = el("adultToggle");
    const on = Boolean(typeof ST !== "undefined" && ST && ST.adult_models && ST.adult_models.enabled) && (!tgl || tgl.checked);
    document.querySelectorAll("option[data-adult]").forEach((o) => {
      o.hidden = !on;
      o.disabled = !on;
      const sel = o.closest("select");
      if (!on && sel && sel.value === o.value) { sel.value = sel.options[0] ? sel.options[0].value : ""; sel.dispatchEvent(new Event("change")); }
    });
  }
  window.studioSyncAdultOptions = syncAdultOptions;
  function syncT2vModels() {
    const img = el("caT2vImgModel"), vid = el("caT2vModel"), note = el("caT2vModelNote");
    if (!img || !vid) return;
    const direct = !ANIMATORS.includes(vid.value);
    img.disabled = direct;
    if (note) note.textContent = !direct ? appNote(vid.value) : "This video model works straight from the prompt, so no image model is used." +
      (vid.value.startsWith("cogvideox") ? " It always makes 6 seconds: a shorter Length cuts the clip, a longer one slows it down." : "");
  }

  function initPickers() {
    PICKERS.forEach((p) => {
      const mine = el(p.mine), from = el(p.from);
      if (!mine || !from) return;
      copyOptions(p);
      if ("MutationObserver" in window) new MutationObserver(() => copyOptions(p)).observe(from, { childList: true });
      mine.addEventListener("change", () => {
        try { localStorage.setItem(p.key, mine.value); } catch (e) { /* private window */ }
        if (p.group) syncT2vModels();
      });
    });
  }

  // ---------- shared helpers ----------
  function say(statusEl, text, cls = "warn") {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.className = `${cls} ca-frame__status`;
  }

  function progressUi(key) {
    return { row: el(`ca${key}ProgRow`), bar: el(`ca${key}Prog`), btn: el(`bCa${key}Cancel`) };
  }

  function renderersReady(statusEl) {
    if (typeof runPRefGenerate === "function" && typeof runPTicked === "function") return true;
    say(statusEl, "The Studio is still loading. Try again in a moment.", "err");
    return false;
  }

  // ---------- Text to Image / Text to Video ----------
  // The last picture Text to Image or Image to Image made ({ rel, url }), for the "Use Last Picture" buttons.
  let lastPicture = null;
  const USE_LAST_BUTTONS = ["bCaI2iUseLast", "bCaI2vUseLast"];

  function rememberPicture(res) {
    const url = res && (res.image_url || res.url);
    if (!res || !res.rel_path || !url) return;
    lastPicture = { rel: res.rel_path, url };
    USE_LAST_BUTTONS.forEach((id) => { const b = el(id); if (b) b.disabled = false; });
    document.dispatchEvent(new CustomEvent("studio:picture-made", { detail: lastPicture }));
  }

  document.addEventListener("studio:result-deleted", (e) => {
    if (!lastPicture || lastPicture.rel !== `projects/prompts/${e.detail.file}`) return;
    lastPicture = null;
    USE_LAST_BUTTONS.forEach((id) => { const b = el(id); if (b) b.disabled = true; });
  });

  function ctrlEnter(promptEl, btn) {         // Ctrl+Enter in the prompt presses the frame's button
    promptEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !btn.disabled) { e.preventDefault(); btn.click(); }
    });
  }

  // A Wan engine picked (or "best installed") but none ran: the server made its slow zoom instead. Say so in the frame, not
  // only in the batch log further down the page.
  function warnIfZoom(engine, statusEl) {
    return (res) => {
      if (engine !== "still" && res && res.model === "local_i2v_animatic") {
        say(statusEl, `${statusEl.textContent} ⚠ No Wan model ran (not installed, or it failed: see the log under the batch section), so this clip is a slow zoom over the picture.`, "warn");
      }
    };
  }

  // A finished clip goes to the frame's sound boxes (clip_audio.js) as the clip to mix into. file: "<set>/videos/..."
  function clipFile(res) { return String((res && (res.video_url || res.url)) || "").replace(/^\/file\//, ""); }
  function newClip(key, file) {
    if (!file) return;
    if (window.studioClipAudio) window.studioClipAudio.clipMade(key, file);
    document.dispatchEvent(new CustomEvent("studio:clip-made", { detail: { file } }));
  }

  // Text to Video with an image model and a video model: the image model makes the opening picture, the video model
  // animates it. The two built-in choices are one server render; any other pair is the picture first, then the clip from it.
  async function pictureThenVideo(prompt, imgModel, engine, ui) {
    const zoom = warnIfZoom(engine || "local", ui.statusEl);
    const onResult = (res) => { zoom(res); ui.onClip(clipFile(res)); };
    if (!imgModel && !engine) {
      await runPRefGenerate("video", prompt, "", { ...ui, refs: { b64: [], rel: [] }, onResult });
      return;
    }
    ui = { ...ui, formula: "t2v" };                           // the auditor holds the prompt to the Text to Video formula
    const { progress, ...picUi } = ui;                       // the progress bar is the clip's
    let picture = null;
    imgModel = fasterLocal(imgModel);
    if (imgModel && !imgModel.startsWith(LOCAL)) {
      await runPTicked("image", [{ kind: "image", model: imgModel }], { ...picUi, lines: [prompt], onFile: (f) => { picture = picture || f; } });
    } else {
      await runPRefGenerate("image", prompt, "", { ...picUi, refs: { b64: [], rel: [] }, model: imgModel ? imgModel.slice(LOCAL.length) : "",
        onResult: (res) => { if (res && res.rel_path) picture = { rel: res.rel_path, url: res.image_url || res.url }; } });
    }
    if (!picture) return;                                    // the picture run already said why in the frame
    rememberPicture({ rel_path: picture.rel, url: picture.url });
    await runPRefGenerate("video", prompt, "", { ...ui, refs: { b64: [], rel: [picture.rel] }, startFrame: true, engine: engine || "local", onResult });
  }

  function textFrame(mode, key) {
    const promptEl = el(`ca${key}Prompt`);
    const statusEl = el(`ca${key}Status`);
    const resultEl = el(`ca${key}Result`);
    const modelEl = el(`ca${key}Model`);
    const btn = el(`bCa${key}Go`);
    if (!promptEl || !btn) return;
    btn.addEventListener("click", () => {
      if (!renderersReady(statusEl)) return;
      const prompt = promptEl.value.trim();
      const settings = frameSettings(key, mode, statusEl);
      if (!settings) return;
      const ui = { statusEl, resultEl, promptEl, ...settings };
      if (mode === "video") { ui.progress = progressUi(key); ui.onClip = (file) => newClip(key, file); }
      const model = mode === "image" ? fasterLocal(modelEl ? modelEl.value.trim() : "") : (modelEl ? modelEl.value.trim() : "");
      if (mode === "video" && ANIMATORS.includes(model)) {
        if (!prompt) { say(statusEl, "Type a prompt first.", "err"); promptEl.focus(); return; }
        const imgEl = el(`ca${key}ImgModel`);
        pictureThenVideo(prompt, imgEl ? imgEl.value.trim() : "", model, ui);
      } else if (mode === "image" && model.startsWith(LOCAL)) {
        if (!prompt) { say(statusEl, "Type a prompt first.", "err"); promptEl.focus(); return; }
        runPRefGenerate("image", prompt, "", { ...ui, refs: { b64: [], rel: [] }, model: model.slice(LOCAL.length), onResult: rememberPicture });
      } else if (model) {
        runPTicked(mode, [{ kind: mode, model }], { ...ui, lines: prompt ? [prompt] : [],
          onFile: mode === "video" ? (f) => ui.onClip(f.url.replace(/^\/file\//, "")) : undefined });
      } else {
        runPRefGenerate(mode, prompt, "", {
          ...ui,
          refs: { b64: [], rel: [] },                       // from the prompt alone
          onResult: mode === "image" ? rememberPicture : undefined,
        });
      }
    });
    ctrlEnter(promptEl, btn);
  }

  // ---------- Image to Image / Image to Video: a frame that starts from a picture ----------
  // key "I2i" or "I2v". Each frame keeps its own picture: { b64 } (chosen or dropped file) or { rel, url } (Use Last Picture).
  // The picked file as a data URL. One too large to send is made smaller: 2560 px is more than any model here reads.
  async function readPicture(file) {
    let blob = file;
    if (file.size > MAX_SENT_BYTES) {
      const bmp = await createImageBitmap(file), k = Math.min(1, 2560 / Math.max(bmp.width, bmp.height));
      const cv = document.createElement("canvas");
      cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
      const g = cv.getContext("2d");
      g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height);      // JPEG has no see-through parts
      g.drawImage(bmp, 0, 0, cv.width, cv.height); bmp.close();
      blob = await new Promise((done, fail) => cv.toBlob((b) => (b ? done(b) : fail(new Error("no picture"))), "image/jpeg", 0.92));
    }
    return new Promise((done, fail) => {
      const reader = new FileReader();
      reader.onload = () => done(String(reader.result || ""));
      reader.onerror = () => fail(reader.error);
      reader.readAsDataURL(blob);
    });
  }

  const givePicture = {};                    // key -> put this picture ({ b64 } or { rel, url }) in that frame
  function pictureFrame(key, opts) {
    const drop = el(`ca${key}Drop`), fileIn = el(`ca${key}File`), statusEl = el(`ca${key}Status`);
    const promptEl = el(`ca${key}Prompt`), btn = el(`bCa${key}Go`), pickBtn = el(`bCa${key}Pick`);
    if (!drop || !fileIn || !btn || !promptEl || !pickBtn) return;
    let picture = null;

    function showPicture(src, label) {
      const img = el(`ca${key}Preview`), txt = el(`ca${key}DropText`), clr = el(`bCa${key}Clear`);
      if (img) {
        img.hidden = !src;
        if (src) { img.src = src; img.alt = label || opts.pictureLabel; } else { img.removeAttribute("src"); img.alt = ""; }
      }
      if (txt) txt.textContent = src ? (label || opts.pictureLabel) : "Drop a picture here";
      if (clr) clr.hidden = !src;
    }

    async function takeFile(file) {
      if (!file) return;
      if (!PICTURE_TYPES.includes(file.type)) { say(statusEl, "Pick a PNG, JPEG or WebP picture.", "err"); return; }
      if (file.size > MAX_PICTURE_BYTES) { say(statusEl, "That picture is over 20 MB. Pick a smaller one.", "err"); return; }
      try {
        picture = { b64: await readPicture(file) };
        showPicture(picture.b64, file.name);
        say(statusEl, "");
      } catch (e) { say(statusEl, "Could not read that picture.", "err"); }
    }

    givePicture[key] = (pic, label) => { picture = { ...pic }; showPicture(pic.b64 || pic.url, label); say(statusEl, ""); };
    pickBtn.addEventListener("click", () => fileIn.click());
    fileIn.addEventListener("change", () => { takeFile(fileIn.files && fileIn.files[0]); fileIn.value = ""; });
    const useLast = el(`bCa${key}UseLast`);
    if (useLast) useLast.addEventListener("click", () => {
      if (!lastPicture) return;
      picture = { ...lastPicture };
      showPicture(`${lastPicture.url}?t=${Date.now()}`, lastPicture.rel.split("/").pop());
      say(statusEl, "");
    });
    const clear = el(`bCa${key}Clear`);
    if (clear) clear.addEventListener("click", () => { picture = null; showPicture("", ""); });
    document.addEventListener("studio:result-deleted", (e) => {
      if (picture && picture.rel === `projects/prompts/${e.detail.file}`) { picture = null; showPicture("", ""); }
    });

    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("is-over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("is-over"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();                     // not the page-wide book drop zone (shell.js)
      drop.classList.remove("is-over");
      takeFile(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]);
    });

    btn.addEventListener("click", () => {
      if (!renderersReady(statusEl)) return;
      if (!picture) { say(statusEl, "Choose or drop a picture first.", "err"); pickBtn.focus(); return; }
      const typed = promptEl.value.trim();
      const prompt = typed || opts.defaultPrompt || "";
      if (!prompt) { say(statusEl, opts.needPrompt, "err"); promptEl.focus(); return; }
      const settings = frameSettings(key, opts.mode, statusEl);
      if (!settings) return;
      const ui = {
        ...settings,
        statusEl,
        resultEl: el(`ca${key}Result`),
        promptEl,
        refs: picture.b64 ? { b64: [picture.b64], rel: [] } : { b64: [], rel: [picture.rel] },
      };
      if (opts.mode === "video") {
        ui.progress = progressUi(key);
        ui.startFrame = true;                  // the picture itself is the first frame
        const modelEl = el(`ca${key}Model`);
        ui.engine = (modelEl && modelEl.value) || "local";
        const zoom = warnIfZoom(ui.engine, statusEl);
        ui.onResult = (res) => { zoom(res); newClip(key, clipFile(res)); };
      } else {
        ui.onResult = rememberPicture;         // the new picture can go on to Image to Video (or be changed again)
        ui.pictureEngine = (el(`ca${key}Model`) || {}).value || "";      // "pose" or "instantid": another engine makes it
      }
      runPRefGenerate(opts.mode, prompt, "", ui);
    });
    ctrlEnter(promptEl, btn);
  }

  // ---------- Cancel buttons of the frames ----------
  function initCancels() {
    ["T2v", "I2v"].forEach((k) => {
      const b = el(`bCa${k}Cancel`);
      if (b) b.addEventListener("click", () => { if (typeof pCancelRender === "function") pCancelRender(b); });
    });
  }

  function init() {
    if (!el("caT2i")) return;
    initPickers();
    syncAdultOptions();
    const adultTgl = el("adultToggle");
    if (adultTgl) adultTgl.addEventListener("change", () => setTimeout(syncAdultOptions, 0));
    // ST (with adult_models) arrives after this script: the lists are filled again then (fillPGenModels)
    const vidSrc = el("pGenVidModel");
    if (vidSrc && "MutationObserver" in window) new MutationObserver(syncAdultOptions).observe(vidSrc, { childList: true });
    if (window.studioDownloadedModels && window.studioDownloadedModels.get()) takeInventory(window.studioDownloadedModels.get());
    initFormats();
    const i2vModel = el("caI2vModel");
    if (i2vModel) {
      try {
        const saved = localStorage.getItem(I2V_MODEL_KEY) || "";
        if ([...i2vModel.options].some((o) => o.value === saved)) i2vModel.value = saved;
      } catch (e) { /* private window */ }
      const i2vNote = el("caI2vModelNote");
      const sayNote = () => { if (i2vNote) i2vNote.textContent = appNote(i2vModel.value); };
      sayNote();
      i2vModel.addEventListener("change", () => {
        sayNote();
        try { localStorage.setItem(I2V_MODEL_KEY, i2vModel.value); } catch (e) { /* private window */ }
      });
    }
    textFrame("image", "T2i");
    textFrame("video", "T2v");
    pictureFrame("I2i", { mode: "image", pictureLabel: "Picture to change",
                          needPrompt: "Say what to change: the new look, setting or style." });
    const i2iModel = el("caI2iModel");
    if (i2iModel && window.studioEngines) {    // FLUX.2 klein, or an engine that keeps the pose or the face
      const note = el("caI2iModelNote"), hints = { pose: "Copies how the people stand; your words say who and where.", instantid: "Keeps the face of the picture; your words say the rest. One person." };
      const fill = () => window.studioEngines.addOptions(i2iModel, "picture").catch(() => { /* klein stays */ });
      i2iModel.addEventListener("change", () => { if (note) note.textContent = hints[i2iModel.value] || ""; });
      fill(); document.addEventListener("studio:engine-installed", fill);
      window.studioEngines.installer(i2iModel, [el("bCaI2iGo")], el("caI2iStatus"));
    }
    pictureFrame("I2v", { mode: "video", pictureLabel: "Picture to animate", defaultPrompt: DEFAULT_MOTION });
    initCancels();
    window.studioCreateAnything = {
      // the Prompt Library's Text to Video frame: "Use this". aspect "9:16" picks the first short video format of that shape
      // ("" / 16:9 = Widescreen); duration (s) goes in Length when the frame can make it (2-12 s).
      // sound: { sfx, dialogue, prompt }: what goes in the frame's own Sound effects and Dialogue boxes.
      useTextToVideo(text, aspect, duration, sound) {
        const box = el("caT2vPrompt"), fmt = el("caT2vFormat"), dur = el("caT2vDur");
        if (!box) return false;
        box.value = String(text || "");
        if (fmt) {
          const want = aspect || "16:9";
          const opt = [...fmt.options].find((o) => (SHORT_FORMATS[o.value] || "") === want);
          if (opt) fmt.value = opt.value;
        }
        const d = parseInt(duration, 10);
        if (dur && d >= 2 && d <= 12) dur.value = String(d);
        if (window.studioClipAudio) window.studioClipAudio.use("T2v", sound || {});
        setTimeout(() => box.focus(), 0);       // after the workspace switch shows the frame
        return true;
      },
      // the Prompt Library's Image to Image / Image to Video frames: "Use this" (key "I2i" / "I2v"): the prompt goes in, and
      // the picture is next (Choose a Picture gets the focus while the frame has none)
      readPicture,
      // picture: { b64 } or { rel, url, label }, when the text was written about a picture (describe_frames.js)
      usePictureFrame(key, text, sound, picture) {
        const box = el(`ca${key}Prompt`);
        if (!box) return false;
        box.value = String(text || "");
        if (picture && givePicture[key]) givePicture[key](picture, picture.label);
        if (key === "I2v" && window.studioClipAudio) window.studioClipAudio.use("I2v", sound || {});
        setTimeout(() => {                     // after the workspace switch shows the frame
          const pick = el(`bCa${key}Pick`), preview = el(`ca${key}Preview`);
          if (pick && preview && preview.hidden) pick.focus(); else box.focus();
        }, 0);
        return true;
      },
      useTextToImage(text, aspect) {           // the Prompt Library's Text to Image frame: "Use this"
        const box = el("caT2iPrompt"), asp = el("caT2iAspect");
        if (!box) return false;
        box.value = String(text || "");
        if (asp && aspect && [...asp.options].some((o) => o.value === aspect)) asp.value = aspect;
        setTimeout(() => box.focus(), 0);       // after the workspace switch shows the frame
        return true;
      },
      setPrompt(text) {                        // Home's Create Anything prompt bar
        const box = el("caT2iPrompt");
        if (!box) return false;
        box.value = String(text || "");
        box.focus();
        return true;
      },
    };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
