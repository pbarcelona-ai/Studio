// studio/create_anything.js - the four frames at the top of the Create Anything page: Text to Image, Text to Video,
// Image to Image and Image to Video, side by side. Classic script, loaded after prompts.js: it uses that file's renderers (runPRefGenerate,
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
  const PICTURE_TYPES = ["image/png", "image/jpeg", "image/webp"];
  const DEFAULT_MOTION = "natural motion, subtle camera movement";
  // Image to Video's model picker -> the engine of /api/v2_single_prompt_render's animating step: "" = "local" (Wan 2.2 in
  // diffusers, then Wan2GP, whichever is installed), "wan_diffusers" / "wan2gp" = only that one, "still" = no AI model: the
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
    if (seed && !/^\d+$/.test(seed)) {
      say(statusEl, "Seed must be a whole number, or blank for a new one each time.", "err");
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
    { mine: "caT2iModel", from: "pGenImgModel", key: "studio.ca.t2i" },
    { mine: "caT2vModel", from: "pGenVidModel", key: "studio.ca.t2v" },
  ];

  function copyOptions(p) {
    const mine = el(p.mine), from = el(p.from);
    if (!mine || !from) return;
    let want = mine.value;
    try { want = want || localStorage.getItem(p.key) || ""; } catch (e) { /* private window */ }
    mine.replaceChildren(...[...from.options].map((o) => new Option(o.textContent, o.value)));
    mine.value = [...mine.options].some((o) => o.value === want) ? want : "";
  }

  function initPickers() {
    PICKERS.forEach((p) => {
      const mine = el(p.mine), from = el(p.from);
      if (!mine || !from) return;
      copyOptions(p);
      if ("MutationObserver" in window) new MutationObserver(() => copyOptions(p)).observe(from, { childList: true });
      mine.addEventListener("change", () => {
        try { localStorage.setItem(p.key, mine.value); } catch (e) { /* private window */ }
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
  }

  function ctrlEnter(promptEl, btn) {         // Ctrl+Enter in the prompt presses the frame's button
    promptEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !btn.disabled) { e.preventDefault(); btn.click(); }
    });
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
      if (mode === "video") ui.progress = progressUi(key);
      const model = modelEl ? modelEl.value.trim() : "";
      if (model) {
        runPTicked(mode, [{ kind: mode, model }], { ...ui, lines: prompt ? [prompt] : [] });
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

    function takeFile(file) {
      if (!file) return;
      if (!PICTURE_TYPES.includes(file.type)) { say(statusEl, "Pick a PNG, JPEG or WebP picture.", "err"); return; }
      if (file.size > MAX_PICTURE_BYTES) { say(statusEl, "That picture is over 20 MB. Pick a smaller one.", "err"); return; }
      const reader = new FileReader();
      reader.onload = () => {
        picture = { b64: String(reader.result || "") };
        showPicture(picture.b64, file.name);
        say(statusEl, "");
      };
      reader.onerror = () => say(statusEl, "Could not read that picture.", "err");
      reader.readAsDataURL(file);
    }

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
        // A Wan engine picked (or "best installed") but none ran: the server made its slow zoom instead. Say so here,
        // not only in the batch log further down the page.
        ui.onResult = (res) => {
          if (ui.engine !== "still" && res && res.model === "local_i2v_animatic") {
            say(statusEl, `${statusEl.textContent} ⚠ No Wan model ran (not installed, or it failed: see the log under the batch section), so this clip is a slow zoom over the picture.`, "warn");
          }
        };
      } else {
        ui.onResult = rememberPicture;         // the new picture can go on to Image to Video (or be changed again)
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
    initFormats();
    const i2vModel = el("caI2vModel");
    if (i2vModel) {
      try {
        const saved = localStorage.getItem(I2V_MODEL_KEY) || "";
        if ([...i2vModel.options].some((o) => o.value === saved)) i2vModel.value = saved;
      } catch (e) { /* private window */ }
      i2vModel.addEventListener("change", () => {
        try { localStorage.setItem(I2V_MODEL_KEY, i2vModel.value); } catch (e) { /* private window */ }
      });
    }
    textFrame("image", "T2i");
    textFrame("video", "T2v");
    pictureFrame("I2i", { mode: "image", pictureLabel: "Picture to change",
                          needPrompt: "Say what to change: the new look, setting or style." });
    pictureFrame("I2v", { mode: "video", pictureLabel: "Picture to animate", defaultPrompt: DEFAULT_MOTION });
    initCancels();
    window.studioCreateAnything = {
      // the Prompt Library's Text to Video frame: "Use this". aspect "9:16" picks the first short video format of that shape
      // ("" / 16:9 = Widescreen); duration (s) goes in Length when the frame can make it (2-12 s).
      useTextToVideo(text, aspect, duration) {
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
        setTimeout(() => box.focus(), 0);       // after the workspace switch shows the frame
        return true;
      },
      // the Prompt Library's Image to Image / Image to Video frames: "Use this" (key "I2i" / "I2v"): the prompt goes in, and
      // the picture is next (Choose a Picture gets the focus while the frame has none)
      usePictureFrame(key, text) {
        const box = el(`ca${key}Prompt`);
        if (!box) return false;
        box.value = String(text || "");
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
