// studio/step_apps.js - "Open in" app buttons under step headings (index.html: <div class="v2-app-bar" data-apps="...">).
// Shows a button for each listed app that is installed with a window to open (GET /api/external_tools: tool.gui, or
// tool.web for ComfyUI). Desktop apps start through POST /api/external_tools/launch with the project, so the server can
// open the project's newest file the app understands (Blender: the previs .blend, Trelby: the .trelby screenplay,
// Kdenlive: the .kdenlive timeline, Subtitle Edit: the captions .srt). ComfyUI is started if needed and opened in a
// new tab; KoboldCpp the same way (started with its model, then its writing page with the project's screenplay). Its
// Stable UI (pictures, Steps 07/09/10/12/18) and Music UI (Step 17) pages restart it in that mode first. While it runs, a
// "Close KoboldCpp" button ends it (its pages have no exit, and it holds GPU memory). The bars stay hidden when none of their apps is installed. Uses api from core.js at run time only.
(function () {
  const APPS = {
    blender: { label: "Blender", what: "3D previs, set layout and camera blocking (opens this project's newest .blend)" },
    krita: { label: "Krita", what: "Paint, fix or sketch over pictures and storyboards" },
    darktable: { label: "Darktable", what: "Color-grade and match the look of reference photos" },
    trelby: { label: "Trelby", what: "Edit the screenplay in a screenwriting app (opens the exported .trelby)" },
    audacity: { label: "Audacity", what: "Clean up, trim and edit dialogue, music and sound files" },
    kdenlive: { label: "Kdenlive", what: "Edit the film on a full timeline (opens the exported .kdenlive project)" },
    subtitle_edit: { label: "Subtitle Edit", what: "Check and fix caption timing (opens the newest .srt)" },
    handbrake: { label: "HandBrake", what: "Convert the finished film for other devices and sizes" },
    comfyui: { label: "ComfyUI", what: "Build and run your own image and video workflows (starts ComfyUI if needed)", web: true },
    koboldcpp: { label: "KoboldCpp", what: "Draft or polish scenes with the local writing model, with this screenplay as the story (starts KoboldCpp if needed)", web: true },
    koboldcpp_chat: { label: "llama.cpp chat", what: "Chat with the local writing model: on Step 06 about this screenplay, on Steps 13 and 18 to write shot descriptions or keyframe prompts (it gets the style, characters, sets and every shot; paste its reply in the box below)", web: true, via: "koboldcpp" },
    koboldcpp_image: { label: "Stable UI", what: "Try picture ideas by hand with Z-Image-Turbo (KoboldCpp's image page; restarts KoboldCpp in image mode, about 20 s; save pictures from the page)", web: true, via: "koboldcpp", needs: "image_ready" },
    koboldcpp_music: { label: "Music UI", what: "Audition music ideas by hand with ACE-Step 1.5 (KoboldCpp's music page; restarts KoboldCpp in music mode, about 20 s; download songs from the page)", web: true, via: "koboldcpp", needs: "music_ready" },
  };
  const isKobold = id => id === "koboldcpp" || (APPS[id] && APPS[id].via === "koboldcpp");
  let tools = null, loading = null;

  function project() {
    if (typeof window.studioActiveProject === "function") {
      try { const s = window.studioActiveProject(); if (s) return String(s); } catch (e) {}
    }
    const sel = document.getElementById("proj");
    return sel && sel.value ? String(sel.value).trim() : "";
  }

  async function loadTools(force) {
    if (tools && !force) return tools;
    if (!loading) {
      loading = api("/api/external_tools").then(d => {
        tools = {};
        (d.tools || []).forEach(t => { tools[t.id] = t; });
        return tools;
      }).finally(() => { loading = null; });
    }
    return loading;
  }

  function usable(t) {
    return !!t && t.installed && (APPS[t.id] && APPS[t.id].web ? !!t.web : !!t.gui);
  }

  function shows(id) {                                       // the image and music pages also need their model files
    const t = toolFor(id), need = APPS[id].needs;
    return usable(t) && (!need || !!t[need]);
  }

  function toolFor(id) {                                     // llama.cpp chat is a page of KoboldCpp, so it follows KoboldCpp's entry
    return tools[(APPS[id] && APPS[id].via) || id];
  }

  function say(bar, text, isErr) {
    const st = bar.querySelector(".v2-app-bar__status");
    st.textContent = text;
    st.classList.toggle("v2-app-bar__status--err", !!isErr);
  }

  async function openWeb(bar, id) {
    // open the tab now, while the click still counts as the user's, then send it to the app's page once it answers
    const name = APPS[id].label;
    const win = window.open("", "_blank");
    if (win) {
      try { win.opener = null; win.document.title = name; win.document.body.textContent = `Starting ${name}... (up to a minute the first time)`; } catch (e) {}
    }
    say(bar, `Starting ${name}...`, false);
    try {
      // KoboldCpp opens with this project's screenplay as its story (ComfyUI ignores the project)
      const kobold = isKobold(id);
      const story = id === "koboldcpp" || id === "koboldcpp_chat";   // the image and music pages take no project
      const step = Number(bar.dataset.step) || 0;
      const body = story ? { tool: id, project: project() } : { tool: id };
      if (id === "koboldcpp_chat" && (step === 13 || step === 18)) body.step = step;   // Steps 13 and 18 get the prompt-writing brief, not the screenplay
      const r = await api("/api/external_tools/launch", body);
      if (!/^https?:\/\//.test(r.url || "")) throw new Error(`${name} gave no address`);
      if (win) win.location.href = r.url; else window.open(r.url, "_blank", "noopener");
      if (kobold) setRunning(true);
      const where = r.url.split("?")[0];
      const how = {
        preload: ` (if the page still shows another story, press Load and pick exports/${r.file}).`,
        message: " as its first message; the model reads it, then waits for your questions.",
        brief: " and every shot as its first message. Ask it for prompts, then paste its reply in the box below.",
        brief_attach: `: it is too long to send for you, so attach exports/${r.file} with the chat's Add files button, then paste the reply in the box below.`,
        attach: `: it is too long to send for you, so attach exports/${r.file} with the chat's Add files button.`,
      }[r.brief ? (r.how === "attach" ? "brief_attach" : "brief") : r.how] || ".";
      const mode = { image: " KoboldCpp now runs in image mode; the writer comes back by itself the next time Studio writes.",
        music: " KoboldCpp now runs in music mode; the writer comes back by itself the next time Studio writes." }[r.how];
      if (mode) say(bar, `${name} is open in a new tab (${where}).${mode}`, false);
      else if (r.brief) say(bar, `${name} is open in a new tab (${where}) with the style, characters, sets${how}`, false);
      else say(bar, r.title ? `${name} is open in a new tab (${where}) with the screenplay of "${r.title}"${how}`
        : `${name} is open in a new tab (${where}).`, false);
    } catch (e) {
      if (win) win.close();
      say(bar, `Could not open ${name}: ${e.message || e}`, true);
    }
  }

  function setRunning(on) {                                // show or hide every Close KoboldCpp button
    if (tools && tools.koboldcpp) tools.koboldcpp.running = !!on;
    document.querySelectorAll(".v2-app-btn--close").forEach(b => { b.hidden = !on; });
  }

  async function closeKobold(bar, btn) {
    btn.disabled = true;
    say(bar, "Closing KoboldCpp...", false);
    try {
      const r = await api("/api/external_tools/koboldcpp/close", {});
      setRunning(false);
      say(bar, r.closed ? "KoboldCpp is closed and its GPU memory is free. Close its browser tab too." : "KoboldCpp was not running.", false);
    } catch (e) {
      say(bar, `Could not close KoboldCpp: ${e.message || e}`, true);
    } finally { btn.disabled = false; }
  }

  async function openApp(bar, id, btn) {
    btn.disabled = true;
    try {
      if (APPS[id].web) { await openWeb(bar, id); return; }
      const name = APPS[id].label;
      say(bar, `Opening ${name}...`, false);
      // the step tells the server which file of that step to open (or make, for Trelby and Kdenlive)
      const r = await api("/api/external_tools/launch", { tool: id, project: project(), step: Number(bar.dataset.step) || undefined });
      say(bar, r.file ? `${name} is opening ${r.file}.` : `${name} is opening.`, false);
    } catch (e) {
      say(bar, `Could not open ${APPS[id].label}: ${e.message || e}`, true);
      loadTools(true).then(fillAll).catch(() => {});      // an app removed since the page loaded: drop its button
    } finally { btn.disabled = false; }
  }

  function fill(bar) {
    const ids = String(bar.dataset.apps || "").split(",").map(s => s.trim()).filter(id => APPS[id] && shows(id));
    const shown = ids.join(",");
    const running = !!(tools.koboldcpp && tools.koboldcpp.running);
    if (bar.dataset.shown === shown && bar.childElementCount) {         // same apps: keep the buttons and the status text
      bar.querySelectorAll(".v2-app-btn--close").forEach(b => { b.hidden = !running; });
      return;
    }
    bar.dataset.shown = shown;
    bar.textContent = "";
    bar.hidden = !ids.length;
    if (!ids.length) return;
    const label = document.createElement("span");
    label.className = "v2-app-bar__label";
    label.textContent = "Open in";
    bar.appendChild(label);
    ids.forEach(id => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "v2-app-btn";
      b.dataset.app = id;
      b.textContent = APPS[id].label + (APPS[id].web ? " ↗" : "");
      b.title = APPS[id].what;
      b.setAttribute("aria-label", `Open ${APPS[id].label}: ${APPS[id].what}`);
      b.addEventListener("click", () => openApp(bar, id, b));
      bar.appendChild(b);
      if (id === ids.filter(isKobold).pop()) {               // one Close button, after the last KoboldCpp page
        const c = document.createElement("button");
        c.type = "button";
        c.className = "v2-app-btn v2-app-btn--close";
        c.textContent = "Close KoboldCpp";
        c.title = "End KoboldCpp and free its GPU memory (closing its browser tab does not)";
        c.hidden = !running;
        c.addEventListener("click", () => closeKobold(bar, c));
        bar.appendChild(c);
      }
    });
    const st = document.createElement("span");
    st.className = "v2-app-bar__status";
    st.setAttribute("role", "status");
    st.setAttribute("aria-live", "polite");
    bar.appendChild(st);
  }

  function fillAll() {
    if (!tools) return;
    document.querySelectorAll(".v2-app-bar[data-apps]").forEach(fill);
  }

  async function start(force) {
    if (typeof api !== "function" || !document.querySelector(".v2-app-bar[data-apps]")) return;
    try { await loadTools(force); fillAll(); } catch (e) { /* no tool list: the bars stay hidden */ }
  }

  // an app installed while Studio is open shows up the next time the user comes back to the tab
  document.addEventListener("visibilitychange", () => { if (!document.hidden) start(true); });
  window.studioStepApps = { refresh: () => start(true), apps: APPS };
  start(false);
})();
