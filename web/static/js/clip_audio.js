// studio/clip_audio.js - sound for the clips of Create Anything's two video frames (Text to Video, Image to Video), apart
// from the picture: 1. Dialogue, 2. Sound effects, 3. Music, 4. Mix (with lip sync), 5. Upscale. Each box has its own models and its own button, and nothing is
// mixed until the Mix button is pressed. The server side is scripts/studio_app/clip_audio_routes.py. Classic script, loaded
// before create_anything.js, which calls window.studioClipAudio: use(key, sound) and clipMade(key, file).
(function () {
  "use strict";

  const FRAMES = { T2v: "Text to Video", I2v: "Image to Video" };
  const frames = {};                       // key -> { $: (name) => element, dialogue: file, sfx: file, music: file, made: clip to enlarge, want: prompt, busy }
  let options = null;
  const NONE = "none";                     // either engine pull-down: that sound is left out of the mix, whatever the other one is
  const keyOf = (text) => String(text || "").split(/\s+/).filter(Boolean).join(" ").replace(/[ ,.]+$/, "");

  function html(key) {
    const id = (name) => `ca${key}${name}`;
    const pick = (name, label) => `<label class="f" for="${id(name)}">${label}</label><select id="${id(name)}"></select>`;
    const volume = (name, label) => `<div class="ca-set"><label class="f" for="${id(name)}">${label}</label><select id="${id(name)}">` +
      [50, 75, 100, 125, 150].map((v) => `<option value="${v}"${v === 100 ? " selected" : ""}>${v}%</option>`).join("") + "</select></div>";
    const status = (name) => `<div id="${id(name)}" class="warn ca-frame__status" role="status" aria-live="polite"></div>`;
    return `
      <fieldset class="ca-audio__box"><legend>🗣 Dialogue</legend>
        <label class="f" for="${id("Dlg")}">What is said, one line each (start a line with B: for the second voice)</label>
        <textarea id="${id("Dlg")}" rows="3" maxlength="1000" placeholder="Did you hear that?&#10;B: It is only the wind." autocomplete="off"></textarea>
        ${pick("DlgEngine", "Voice engine")}
        <div class="ca-settings"><div class="ca-set">${pick("DlgVoice", "Voice")}</div><div class="ca-set">${pick("DlgVoice2", "Second voice (B:)")}</div></div>
        <button type="button" id="b${id("Dlg")}">🗣 Make Dialogue</button>
        ${status("DlgStatus")}<audio id="${id("DlgPlay")}" controls hidden aria-label="Dialogue"></audio><span id="${id("DlgDel")}"></span>
      </fieldset>
      <fieldset class="ca-audio__box"><legend>🔊 Sound effects</legend>
        <label class="f" for="${id("Sfx")}">What is heard</label>
        <textarea id="${id("Sfx")}" rows="2" maxlength="1000" placeholder="rain, distant thunder, footsteps" autocomplete="off"></textarea>
        ${pick("SfxEngine", "Sound effects engine")}
        <button type="button" id="b${id("Sfx")}">🔊 Make Sound Effects</button>
        ${status("SfxStatus")}<audio id="${id("SfxPlay")}" controls hidden aria-label="Sound effects"></audio><span id="${id("SfxDel")}"></span>
      </fieldset>
      <fieldset class="ca-audio__box"><legend>🎵 Music</legend>
        <label class="f" for="${id("Mus")}">What it sounds like</label>
        <textarea id="${id("Mus")}" rows="2" maxlength="1000" placeholder="slow warm piano, soft strings, hopeful" autocomplete="off"></textarea>
        ${pick("MusEngine", "Music engine")}
        <button type="button" id="b${id("Mus")}">🎵 Make Music</button>
        ${status("MusStatus")}<audio id="${id("MusPlay")}" controls hidden aria-label="Music"></audio><span id="${id("MusDel")}"></span>
      </fieldset>
      <fieldset class="ca-audio__box"><legend>🎚 Mix into the video</legend>
        ${pick("MixClip", "Video")}
        ${pick("MixBalance", "Balance")}
        <div class="ca-settings">${volume("MixDlgVol", "Dialogue volume")}${volume("MixSfxVol", "Effects volume")}${volume("MixMusVol", "Music volume")}</div>
        ${pick("MixStart", "Dialogue starts")}
        ${pick("MixOver", "If the dialogue is longer than the video")}
        ${pick("MixLips", "Lip sync (moves the mouth to the dialogue)")}
        <button type="button" id="b${id("Mix")}" class="primary">🎚 Mix</button>
        ${status("MixStatus")}<video id="${id("MixPlay")}" controls playsinline hidden aria-label="The video with sound"></video><span id="${id("MixDel")}"></span>
      </fieldset>
      <fieldset class="ca-audio__box"><legend>🔍 Upscale</legend>
        ${pick("UpEngine", "Make the video twice as large")}
        <small class="ca-frame__note">Enlarges the mixed video above, or the one picked in the Video list.</small>
        <button type="button" id="b${id("Up")}">🔍 Upscale 2x</button>
        ${status("UpStatus")}<video id="${id("UpPlay")}" controls playsinline hidden aria-label="The enlarged video"></video><span id="${id("UpDel")}"></span>
      </fieldset>`;
  }

  function fill(select, items, want) {
    const keep = want !== undefined ? want : select.value;
    select.replaceChildren(...items.map((o) => new Option(o.label, o.id)));
    if (items.some((o) => o.id === keep)) select.value = keep;
  }
  function saved(name) { try { return localStorage.getItem(`studio.ca.audio.${name}`) || undefined; } catch (e) { return undefined; } }
  function remember(select, name) {
    select.addEventListener("change", () => { try { localStorage.setItem(`studio.ca.audio.${name}`, select.value); } catch (e) { /* private window */ } });
  }
  function say(el, text, cls = "warn") { el.textContent = text; el.className = `${cls} ca-frame__status`; }

  function fillVoices(f, first) {
    const eng = (options.voice_engines || []).find((e) => e.id === f.$("DlgEngine").value);
    const voices = eng ? eng.voices : [];
    fill(f.$("DlgVoice"), voices, first ? saved("voice") : undefined);
    const second = first ? saved("voice2") : f.$("DlgVoice2").value;
    fill(f.$("DlgVoice2"), voices, voices.some((v) => v.id === second) ? second : (voices[1] || voices[0] || {}).id);
  }
  // None: that box is off (its words and sound are kept for when an engine is picked again)
  const isOn = (f, name) => f.$(`${name}Engine`).value !== NONE;
  function syncNone(f) {
    ["Dlg", "Sfx", "Mus"].forEach((name) => {
      const off = !isOn(f, name);
      [f.$(name), document.getElementById(`bca${f.key}${name}`), ...(name === "Dlg" ? [f.$("DlgVoice"), f.$("DlgVoice2")] : [])].forEach((e) => { e.disabled = off || (e.tagName === "BUTTON" && (f.busy || Boolean(e.dataset.needsEngine))); });
    });
    const up = document.getElementById(`bca${f.key}Up`);
    up.disabled = !isOn(f, "Up") || f.busy || Boolean(up.dataset.needsEngine);
  }
  function fillClips(f, want) {
    const when = (c) => new Date(c.mtime * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const list = (options.clips || []).map((c) => ({ id: c.file, label: `${when(c)} · ${(c.prompt || c.file).slice(0, 48)} (${c.model || "video"})` }));
    fill(f.$("MixClip"), [{ id: "", label: list.length ? "Make the video above, or pick one" : "No video yet: make one above" }, ...list], want);
  }
  // after "Use this": the newest clip already made from that prompt. None: nothing is picked, never another prompt's clip
  function clipOfPrompt(f) {
    const hit = f.want && (options.clips || []).find((c) => c.prompt === f.want);
    f.$("MixClip").value = hit ? hit.file : "";
  }

  let loading = null;
  function load() {
    loading = loading || (async () => {
      try {
        const first = !options;
        options = await api("/api/clip_audio");
        Object.values(frames).forEach((f) => {
          // the engine lists again after an install (their labels say what is not installed); what is picked stays picked
          const engine = (name, none, list, key, other) => fill(f.$(name), [{ id: NONE, label: none }, ...(list || [])], first ? saved(key) || other : undefined);
          const ready = (list) => ((list || []).find((e) => e.ready !== false) || { id: NONE }).id;
          engine("DlgEngine", "None: no dialogue", options.voice_engines, "voiceEngine", ready(options.voice_engines));
          engine("SfxEngine", "None: no sound effects", options.sfx_engines, "sfxEngine", "synth");
          engine("MusEngine", "None: no music", options.music_engines, "musicEngine", NONE);
          engine("MixLips", "None: leave the mouth as it is", options.lipsyncs, "lipsync", NONE);
          engine("UpEngine", "None: keep its size", options.upscalers, "upscaler", NONE);
          if (first) {
            fillVoices(f, true);
            f.installers.forEach((sync) => sync());
            syncNone(f);
            fill(f.$("MixBalance"), options.balances, saved("balance"));
            fill(f.$("MixStart"), options.starts, saved("start"));
            fill(f.$("MixOver"), options.overflows, saved("overflow"));
          }
          fillClips(f);
        });
      } catch (e) {
        options = options || null;
        Object.values(frames).forEach((f) => say(f.$("MixStatus"), `The sound options could not be loaded: ${e.message}`, "err"));
      } finally { loading = null; }
    })();
    return loading;
  }

  // One step as a background job: the button is off and its status line follows the work.
  async function run(f, btn, statusEl, path, body, done) {
    if (f.busy) { say(statusEl, "Wait for the other sound step to finish.", "warn"); return; }
    f.busy = true; btn.disabled = true; say(statusEl, "⏳ Working…");
    try {
      const res = await runRenderJob(path, body, { onProgress: (p) => say(statusEl, `⏳ ${p.label || "Working"}${p.total ? ` ${p.step}/${p.total}` : ""}…`) });
      done(res);
      const notes = (res.warnings || []).map((w) => ` ⚠ ${w}`).join("") + ((res.credits || []).length ? ` Credits: ${res.credits.join("; ")}` : "");
      say(statusEl, `✓ ${res.seconds} s, saved in projects/prompts/${res.file}.${notes}`, "chip done");
    } catch (e) {
      say(statusEl, `✗ ${e.message}`, "err");
    } finally { f.busy = false; btn.disabled = false; syncNone(f); }
  }
  function play(f, name, url) {
    const el = f.$(`${name}Play`);
    el.src = `${url}?t=${Date.now()}`; el.hidden = false;
    f.$(`${name}Del`).replaceChildren(...(typeof pDeleteButton === "function" ? [pDeleteButton(url)] : []));      // prompts.js
  }
  function unplay(f, name) {
    const el = f.$(`${name}Play`);
    el.pause(); el.removeAttribute("src"); el.hidden = true;
    f.$(`${name}Del`).replaceChildren();
  }
  const setName = () => ((document.getElementById("pset") || {}).value || "").trim();

  function wire(key) {
    const f = frames[key], $ = f.$, btn = (name) => document.getElementById(`bca${key}${name}`);
    const seconds = () => (document.getElementById(`ca${key}Dur`) || {}).value || 6;        // the frame's own Length box
    // an engine that is not installed yet: its Install button, and its Make button is off
    f.installers = window.studioEngines ? ["Dlg", "Sfx", "Mus", "Up"].map((name) => window.studioEngines.installer($(`${name}Engine`), [btn(name)], $(`${name}Status`))) : [];
    $("DlgEngine").addEventListener("change", () => { if (isOn(f, "Dlg")) fillVoices(f, false); syncNone(f); });
    ["SfxEngine", "MusEngine", "UpEngine"].forEach((name) => $(name).addEventListener("change", () => syncNone(f)));
    [["DlgEngine", "voiceEngine"], ["DlgVoice", "voice"], ["DlgVoice2", "voice2"], ["SfxEngine", "sfxEngine"], ["MusEngine", "musicEngine"], ["MixLips", "lipsync"], ["UpEngine", "upscaler"],
     ["MixBalance", "balance"], ["MixStart", "start"], ["MixOver", "overflow"]].forEach(([el, name]) => remember($(el), name));
    // changed words: the old sound no longer says them, so it is not mixed in
    $("Dlg").addEventListener("input", () => forget(f, "dialogue", "Dlg"));
    $("Sfx").addEventListener("input", () => forget(f, "sfx", "Sfx"));
    $("Mus").addEventListener("input", () => forget(f, "music", "Mus"));
    $("MixClip").addEventListener("change", () => { f.made = ""; });       // another clip is picked: that one is enlarged
    btn("Dlg").addEventListener("click", () => {
      if (!$("Dlg").value.trim()) { say($("DlgStatus"), "Type the dialogue first.", "err"); $("Dlg").focus(); return; }
      run(f, btn("Dlg"), $("DlgStatus"), "/api/clip_dialogue", { set: setName(), text: $("Dlg").value, engine: $("DlgEngine").value,
        voice: $("DlgVoice").value, voice2: $("DlgVoice2").value }, (res) => { f.dialogue = res.file; play(f, "Dlg", res.url); });
    });
    btn("Sfx").addEventListener("click", () => {
      if (!$("Sfx").value.trim()) { say($("SfxStatus"), "Type the sound effects first.", "err"); $("Sfx").focus(); return; }
      const engine = $("SfxEngine").value;
      if (engine === "mmaudio_video" && !$("MixClip").value) { say($("SfxStatus"), "This engine watches the video: make the video above, or pick one in the Video list, first.", "err"); return; }
      run(f, btn("Sfx"), $("SfxStatus"), "/api/clip_sfx", { set: setName(), text: $("Sfx").value, engine,
        clip: engine === "mmaudio_video" ? $("MixClip").value : "", seconds: seconds() }, (res) => { f.sfx = res.file; play(f, "Sfx", res.url); });
    });
    btn("Mus").addEventListener("click", () => {
      if (!$("Mus").value.trim()) { say($("MusStatus"), "Describe the music first.", "err"); $("Mus").focus(); return; }
      run(f, btn("Mus"), $("MusStatus"), "/api/clip_music", { set: setName(), text: $("Mus").value, engine: $("MusEngine").value, seconds: seconds() },
        (res) => { f.music = res.file; play(f, "Mus", res.url); });
    });
    btn("Up").addEventListener("click", () => {
      const clip = f.made || $("MixClip").value;
      if (!clip) { say($("UpStatus"), "Make the video above, or pick one in the Video list, first.", "err"); return; }
      run(f, btn("Up"), $("UpStatus"), "/api/clip_upscale", { clip, engine: $("UpEngine").value }, (res) => { play(f, "Up", res.url); refreshLibrary(); });
    });
    btn("Mix").addEventListener("click", () => {
      if (!$("MixClip").value) { say($("MixStatus"), "Make the video above, or pick one in the Video list, first.", "err"); return; }
      const dialogue = isOn(f, "Dlg") ? f.dialogue : "", sfx = isOn(f, "Sfx") ? f.sfx : "", music = isOn(f, "Mus") ? f.music : "";
      if (!["Dlg", "Sfx", "Mus"].some((n) => isOn(f, n))) { say($("MixStatus"), "Dialogue, Sound effects and Music are all set to None: there is nothing to mix, and the video stays silent.", "err"); return; }
      // words typed but no sound made from them yet: say so instead of mixing without them
      const waiting = [["Dlg", dialogue, "dialogue"], ["Sfx", sfx, "sound effects"], ["Mus", music, "music"]].filter(([n, file]) => isOn(f, n) && !file && $(n).value.trim()).map((x) => x[2]);
      if (waiting.length) { say($("MixStatus"), `Make the ${waiting.join(" and the ")} first, or set it to None.`, "err"); return; }
      if (!dialogue && !sfx && !music) { say($("MixStatus"), "Make the dialogue, the sound effects or the music first.", "err"); return; }
      if ($("MixLips").value !== NONE && !dialogue) { say($("MixStatus"), "Lip sync needs dialogue: make the dialogue first, or set Lip sync to None.", "err"); return; }
      run(f, btn("Mix"), $("MixStatus"), "/api/clip_mix", { clip: $("MixClip").value, dialogue, sfx, music, lipsync: $("MixLips").value, balance: $("MixBalance").value,
        start: $("MixStart").value, overflow: $("MixOver").value, dialogue_volume: $("MixDlgVol").value, sfx_volume: $("MixSfxVol").value, music_volume: $("MixMusVol").value },
      (res) => { f.made = res.file; play(f, "Mix", res.url); refreshLibrary(); });
    });
  }
  function refreshLibrary() { if (typeof window.loadPromptLibrary === "function") window.loadPromptLibrary(); }
  // a result was deleted (prompts.js): its player goes, it is not mixed in or enlarged any more, and the Video list is read again
  document.addEventListener("studio:result-deleted", (e) => {
    const file = e.detail.file;
    Object.values(frames).forEach((f) => {
      [["Dlg", "dialogue"], ["Sfx", "sfx"], ["Mus", "music"], ["Mix", "made"], ["Up", ""]].forEach(([name, what]) => {
        const del = f.$(`${name}Del`).querySelector(".p-del");
        if (what && f[what] === file) f[what] = "";
        if (del && del.dataset.file === file) { unplay(f, name); say(f.$(`${name}Status`), "Deleted: it is in the Trash."); }
      });
    });
    load();
  });
  document.addEventListener("studio:engine-installed", () => load().then(() => Object.values(frames).forEach(syncNone)));

  function forget(f, what, name) {
    if (!f[what]) return;
    f[what] = "";
    unplay(f, name);
    say(f.$(`${name}Status`), "The words changed: make it again.");
  }

  function init() {
    Object.keys(FRAMES).forEach((key) => {
      const box = document.getElementById(`ca${key}Audio`);
      if (!box) return;
      box.setAttribute("role", "group");
      box.setAttribute("aria-label", `Sound for ${FRAMES[key]}`);
      box.innerHTML = html(key);
      frames[key] = { key, $: (name) => document.getElementById(`ca${key}${name}`), dialogue: "", sfx: "", music: "", made: "", want: "", busy: false, installers: [] };
      wire(key);
    });
    if (Object.keys(frames).length) load();
  }

  window.studioClipAudio = {
    // "Use this" in the Prompt Library: the prompt's sound in its own boxes, and its newest clip picked when it has one
    use(key, sound) {
      const f = frames[key];
      if (!f) return;
      f.$("Dlg").value = sound.dialogue || ""; f.$("Sfx").value = sound.sfx || "";
      forget(f, "dialogue", "Dlg"); forget(f, "sfx", "Sfx");
      ["DlgStatus", "SfxStatus", "MixStatus"].forEach((s) => say(f.$(s), ""));
      f.want = keyOf(sound.prompt);
      load().then(() => { if (options) clipOfPrompt(f); });
    },
    clipMade(key, file) {                  // the frame made a clip: it is the one to mix into
      const f = frames[key];
      if (f) { f.made = ""; load().then(() => { if (options) fillClips(f, file); }); }
    },
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
