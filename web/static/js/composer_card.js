// studio/composer_card.js - Film Studio's "Multi-Runtime Composer & Pre-Render QA" card: the runtime is the one of Step 21 (either
// pull-down sets both), and the four buttons run on the open project (scripts/studio_app/film_tools.py). Classic script.
(function () {
  "use strict";
  const card = document.getElementById("composerQaCard"), runtime = document.getElementById("composerRuntime"), step21 = document.getElementById("v2TlRuntime");
  if (!card) return;
  const status = document.getElementById("composerStatus"), result = document.getElementById("composerResult"), stop = document.getElementById("bComposerStop");
  const TOOLS = { bRunSlideshowQa: "qa", bRunVisualCritic: "critic", bRunSilenceCutter: "silence", bRunAutoReframe: "reframe" };
  const buttons = Object.keys(TOOLS).map((id) => document.getElementById(id)).filter(Boolean);
  const file = (url) => `${url}?t=${encodeURIComponent(TOKEN)}&v=${Date.now()}`;
  const add = (parent, tag, props) => { const e = Object.assign(document.createElement(tag), props); parent.append(e); return e; };

  if (runtime && step21) {
    runtime.value = step21.value;
    runtime.addEventListener("change", () => { step21.value = runtime.value; });
    step21.addEventListener("change", () => { runtime.value = step21.value; });
  }

  const VERDICTS = { strong: "strong", acceptable: "acceptable", revise: "needs work", fail: "reads like a slideshow" };
  function headline(r) {
    if (r.tool === "qa") return `Shot list: ${VERDICTS[r.verdict] || r.verdict} (slideshow risk ${r.average} of 5, lower is better). ${r.ready} of ${r.shots} shots are ready for the film.`;
    if (r.tool === "critic") return `${r.film}: ${r.notes.length ? "check these points" : "no black pictures, and the sound is fine"}.`;
    return r.files.length ? `✓ Made from ${r.film}, which is unchanged.` : `${r.film} is unchanged.`;
  }
  function show(r) {
    status.textContent = headline(r);
    if (r.notes.length) { const ul = add(result, "ul", { style: "margin:0 0 8px;padding-left:20px" }); r.notes.forEach((n) => add(ul, "li", { textContent: n })); }
    if (r.frames) {
      const row = add(result, "div", { style: "display:flex;gap:8px;flex-wrap:wrap" });
      r.frames.forEach((f) => {
        const fig = add(row, "figure", { style: "margin:0;width:180px" });
        add(fig, "img", { src: file(f.url), alt: `The film at ${f.seconds} seconds`, style: "width:100%;height:auto" });
        add(fig, "figcaption", { textContent: `${f.seconds} s`, className: "warn" });
      });
    }
    (r.files || []).forEach((f) => {
      add(result, "p", { className: "f", style: "margin:8px 0 4px", textContent: f.name });
      add(result, "video", { controls: true, preload: "metadata", src: file(f.url), style: "max-width:100%;max-height:360px" }).setAttribute("aria-label", f.name);
    });
  }

  buttons.forEach((btn) => btn.addEventListener("click", async () => {
    const project = (document.getElementById("proj")?.value || "").trim();
    if (!project) { status.textContent = "Pick a project first."; return; }
    buttons.forEach((b) => { b.disabled = true; });
    result.replaceChildren();
    status.textContent = `${btn.textContent.trim()}: working…`;
    try {
      show(await runRenderJob("/api/film_tool", { project, tool: TOOLS[btn.id] }, {
        onStart: (cancel) => { stop.hidden = false; stop.onclick = cancel; },
        onProgress: (p) => { if (p.label) status.textContent = `${p.label}…`; },
      }));
    } catch (err) {
      status.textContent = err.name === "RenderCancelled" ? "Stopped." : `✗ ${err.message}`;
    } finally {
      stop.hidden = true;
      buttons.forEach((b) => { b.disabled = false; });
    }
  }));
})();
