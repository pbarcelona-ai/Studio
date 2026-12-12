// studio/describe_frames.js - Create Anything's Image to Text and Video to Text frames: a picture or a video goes in, a vision
// model of this computer writes the text (scripts/studio_app/describe_routes.py). Each text can be changed, copied, deleted, or
// sent to the frame that makes something from it. Classic script, loaded after create_anything.js.
(function () {
  "use strict";
  const el = (id) => document.getElementById(id);
  const MB = 1024 * 1024;
  const KINDS = {
    I2t: { kind: "image", thing: "picture", max: 20, types: /^image\/(png|jpeg|webp)$/, names: /\.(png|jpe?g|webp)$/i, bad: "Pick a PNG, JPEG or WebP picture." },
    V2t: { kind: "video", thing: "video", max: 500, types: /^video\//, names: /\.(mp4|mov|webm|mkv|m4v)$/i, bad: "Pick an MP4, MOV, WEBM, MKV or M4V video." },
  };
  const remember = (key, value) => { try { localStorage.setItem(key, value); } catch (e) { /* private window */ } };
  const recall = (key) => { try { return localStorage.getItem(key) || ""; } catch (e) { return ""; } };

  function frame(key) {
    const K = KINDS[key], $ = (name) => el(`ca${key}${name}`), b = (name) => el(`bCa${key}${name}`);
    const go = b("Go"), stop = b("Stop"), preview = $("Preview");
    if (!go || !preview) return null;
    let source = null;                       // { b64 | rel, url } picture, { file | clip, url } video; label = its name
    let last = null, busy = false, blobUrl = "";
    const say = (text, cls = "warn") => { $("Status").textContent = text; $("Status").className = `${cls} ca-frame__status`; };

    function show(next) {
      if (blobUrl && (!next || next.url !== blobUrl)) { URL.revokeObjectURL(blobUrl); blobUrl = ""; }
      source = next;
      preview.hidden = !next;
      if (next) { preview.src = next.b64 || next.url; if (K.kind === "image") preview.alt = next.label; }
      else { preview.removeAttribute("src"); if (K.kind === "video" && preview.load) preview.load(); else preview.alt = ""; }
      $("DropText").textContent = next ? next.label : `Drop a ${K.thing} here`;
      b("Clear").hidden = !next;
      say("");
    }
    async function take(file) {
      if (!file) return;
      if (!K.types.test(file.type) && !(file.type === "" && K.names.test(file.name))) { say(K.bad, "err"); return; }
      if (file.size > K.max * MB) { say(`That ${K.thing} is over ${K.max} MB. Pick a smaller one.`, "err"); return; }
      if (K.kind === "video") { const url = URL.createObjectURL(file); show({ file, url, label: file.name }); blobUrl = url; return; }
      try { show({ b64: await window.studioCreateAnything.readPicture(file), label: file.name }); }
      catch (e) { say("Could not read that picture.", "err"); }
    }

    b("Pick").addEventListener("click", () => $("File").click());
    $("File").addEventListener("change", () => { take($("File").files && $("File").files[0]); $("File").value = ""; });
    b("Clear").addEventListener("click", () => show(null));
    b("UseLast").addEventListener("click", () => { if (last) show({ ...last }); });
    const drop = $("Drop");
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("is-over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("is-over"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault(); e.stopPropagation();                 // not the page-wide book drop zone (shell.js)
      drop.classList.remove("is-over");
      take(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]);
    });
    if (K.kind === "image") document.addEventListener("studio:picture-made", (e) => {
      last = { rel: e.detail.rel, url: e.detail.url, label: e.detail.rel.split("/").pop() }; b("UseLast").disabled = false;
    });
    else document.addEventListener("studio:clip-made", (e) => {
      last = { clip: e.detail.file, url: `/file/${e.detail.file}`, label: e.detail.file.split("/").pop() }; b("UseLast").disabled = false;
    });
    document.addEventListener("studio:result-deleted", (e) => {
      const gone = (s) => s && (s.clip === e.detail.file || s.rel === `projects/prompts/${e.detail.file}`);
      if (gone(last)) { last = null; b("UseLast").disabled = true; }
      if (gone(source)) show(null);
    });

    // What does not matter for the picked text is off: the speech is written by Whisper, without a vision model
    const task = $("Task");
    const sync = () => {
      const speech = task.value === "speech";
      $("Model").disabled = speech; $("Prompt").disabled = speech;
      $("Length").disabled = speech || task.value === "read";
      if ($("Speech")) $("Speech").disabled = speech;
    };
    const saved = recall(`studio.ca.task.${key}`);
    if ([...task.options].some((o) => o.value === saved)) task.value = saved;
    task.addEventListener("change", () => { remember(`studio.ca.task.${key}`, task.value); sync(); });
    $("Model").addEventListener("change", () => remember(`studio.ca.model.${key}`, $("Model").value));
    sync();

    function card(text, from, res, madeTask) {
      const box = document.createElement("div");
      box.className = "ca-text";
      const area = document.createElement("textarea");
      area.value = text; area.rows = 8; area.setAttribute("aria-label", `Text written from ${from.label}`);
      const note = document.createElement("small");
      note.className = "ca-frame__note"; note.textContent = `${from.label} · ${res.model}`;
      const row = document.createElement("div");
      row.className = "ca-text__btns";
      const button = (label, act) => { const x = document.createElement("button"); x.type = "button"; x.textContent = label; x.addEventListener("click", act); row.append(x); return x; };
      const copy = button("📋 Copy", async () => {
        try { await navigator.clipboard.writeText(area.value); } catch (e) { area.select(); document.execCommand("copy"); }
        copy.textContent = "✓ Copied"; setTimeout(() => { copy.textContent = "📋 Copy"; }, 1500);
      });
      const CA = window.studioCreateAnything || {};
      if (madeTask !== "read" && madeTask !== "speech") {
        if (K.kind === "video") button("➡ Use in Text to Video", () => CA.useTextToVideo(area.value));
        else {
          if (madeTask !== "video") button("➡ Use in Text to Image", () => CA.useTextToImage(area.value));
          if (madeTask !== "image") button("➡ Use in Image to Video", () => CA.usePictureFrame("I2v", area.value, {}, from));
        }
      }
      button("🗑 Delete", () => box.remove());
      box.append(note, area, row);
      $("Result").prepend(box);
    }

    async function upload(file) {
      const r = await fetch(`/api/describe_upload?filename=${encodeURIComponent(file.name)}`, { method: "POST", headers: { "X-Studio-Token": TOKEN }, body: file });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.statusText);
      return j.upload;
    }

    go.addEventListener("click", async () => {
      if (busy) return;
      if (!source) { say(`Choose or drop a ${K.thing} first.`, "err"); b("Pick").focus(); return; }
      const from = source, madeTask = task.value;
      if (madeTask !== "speech" && !$("Model").value) { say("No vision model is ready: see the note under the pull-down.", "err"); return; }
      busy = true; go.disabled = true;
      try {
        const body = { kind: K.kind, task: madeTask, model: $("Model").value, length: $("Length").value, focus: $("Prompt").value.trim() };
        if (K.kind === "image") { if (from.b64) body.picture = from.b64; else body.file = from.rel; }
        else {
          body.speech = Boolean($("Speech").value);
          if (from.clip) body.clip = from.clip;
          else { say("Reading the video…"); body.upload = await upload(from.file); }
        }
        say("Starting…");
        const res = await runRenderJob("/api/clip_describe", body, {
          onStart: (cancel) => { stop.hidden = false; stop.onclick = cancel; },
          onProgress: (p) => { if (p.label) say(`${p.label}…`); },
        });
        card(res.text, from, res, madeTask);
        say(res.note || "✓ Done", res.note ? "warn" : "chip done");
      } catch (e) {
        if (e.name === "RenderCancelled") say("Stopped."); else say(e.message, "err");
      } finally { busy = false; go.disabled = false; stop.hidden = true; }
    });
    $("Prompt").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go.click(); } });

    return (answer) => {                     // the installed models
      const sel = $("Model"), want = sel.value || recall(`studio.ca.model.${key}`);
      sel.replaceChildren(...answer.models.map((m) => new Option(m.label, m.id)));
      if (answer.models.some((m) => m.id === want)) sel.value = want;
      $("ModelNote").textContent = answer.models.length ? "" : answer.running
        ? "Ollama has no model that reads pictures. Install one, such as qwen2.5vl:7b." : "Ollama is not running. Start it, then click here again.";
    };
  }

  function init() {
    const fills = Object.keys(KINDS).map(frame).filter(Boolean);
    if (!fills.length) return;
    let ready = false, asking = false;
    const load = async () => {
      if (ready || asking) return;
      asking = true;
      try { const a = await api("/api/describe_models"); ready = a.models.length > 0; fills.forEach((f) => f(a)); }
      catch (e) { fills.forEach((f) => f({ running: false, models: [] })); }
      asking = false;
    };
    load();
    Object.keys(KINDS).forEach((key) => el(`ca${key}`).addEventListener("focusin", load));      // Ollama may have been started since
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
