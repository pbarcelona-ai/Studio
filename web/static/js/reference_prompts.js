/* The reference image / video prompt window (scripts/studio_app/reference_prompts.py).
 *
 * Whenever a step imports a reference picture or video, the server writes the prompt that would recreate it
 * (image-to-prompt, or video-to-prompt from three frames). This window shows it next to the reference:
 * the prompt (editable), which model wrote it, and buttons to Regenerate it, Save an edit, and copy it into the
 * item's own prompt (Use as prompt). It stays hidden until the item has an imported reference. While the
 * prompt is still being written it shows "Writing…" and checks again every few seconds.
 *
 *   window.studioRefPrompt.mount(container, { step, name, onUse(prompt) })   one item's window (props, cast, sets, keyframes)
 *   window.studioRefPrompt.mountAll(container, { step })                    every reference of the step (Step 21 videos)
 *   window.studioRefPrompt.show(record)                                     an import's answer: update its windows now
 */
(function () {
  "use strict";

  const POLL_MS = 3000;
  const POLL_MAX = 60;                       // about three minutes
  const cache = new Map();                   // "slug|step" -> Promise<items[]> while a request is open
  const latest = new Map();                  // "slug|step|name" -> record

  function slug() {
    const s = document.getElementById("proj");
    return ((s && s.value) || "").trim();
  }

  async function call(url, body) {
    if (typeof window.api === "function") return window.api(url, body);
    const meta = document.querySelector('meta[name="studio-token"]');
    const tok = (meta && meta.getAttribute("content")) || "";
    const headers = { "Content-Type": "application/json" };
    if (tok && tok !== "__TOKEN__") headers["X-Studio-Token"] = tok;
    const r = await fetch(url, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }

  // one character, set or prop whatever its capitals: the book says "Panther", an older import "PANTHER"
  const keyOf = (project, step, name) => `${project}|${step}|${String(name).toLowerCase()}`;

  function load(project, step) {
    const k = `${project}|${step}`;
    if (!cache.has(k)) {
      const p = call(`/api/reference_prompts?project=${encodeURIComponent(project)}&step=${step}`)
        .then((res) => {
          const items = (res && res.items) || [];
          // oldest first, so the newest of two spellings ("PANTHER (back)", "Panther (back)") is the one shown
          [...items].sort((a, b) => String(a.updated || "").localeCompare(String(b.updated || "")))
            .forEach((it) => latest.set(keyOf(project, step, it.name), it));
          return items;
        })
        .finally(() => setTimeout(() => cache.delete(k), 0));   // one request per render burst, fresh data next time
      cache.set(k, p);
    }
    return cache.get(k);
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function render(box) {
    const rec = latest.get(box.dataset.key);
    box.hidden = !rec;
    if (!rec) return;
    const video = rec.media === "video";
    box.querySelector(".ref-prompt-window__title").textContent = video ? "🎬 Reference video prompt" : "🖼 Reference image prompt";
    box.setAttribute("aria-label", `${video ? "Reference video prompt" : "Reference image prompt"} for ${rec.name}`);
    const meta = box.querySelector(".ref-prompt-window__meta");
    const ta = box.querySelector("textarea");
    const msg = box.querySelector(".ref-prompt-window__msg");
    const writing = rec.status === "writing";
    box.classList.toggle("ref-prompt-window--writing", writing);
    box.classList.toggle("ref-prompt-window--failed", rec.status === "failed");
    meta.textContent = writing ? "writing…" : [rec.edited ? "edited" : rec.engine, rec.updated].filter(Boolean).join(" · ");
    if (document.activeElement !== ta || writing) ta.value = rec.prompt || "";
    ta.placeholder = writing ? `Looking at the ${video ? "video" : "picture"} and writing its prompt…` : "No prompt yet.";
    ta.disabled = writing;
    msg.textContent = writing ? "" : (rec.error || "");
    box.querySelectorAll("button").forEach((b) => { b.disabled = writing; });
    if (writing) poll(box);
  }

  function poll(box) {
    if (box._polling) return;
    box._polling = true;
    let n = 0;
    const [project, step] = box.dataset.key.split("|");
    const tick = async () => {
      n += 1;
      try { await load(project, Number(step)); } catch (_e) { /* try again */ }
      const rec = latest.get(box.dataset.key);
      if (!box.isConnected || !rec || rec.status !== "writing" || n >= POLL_MAX) {
        box._polling = false;
        if (box.isConnected) render(box);
        return;
      }
      setTimeout(tick, POLL_MS);
    };
    setTimeout(tick, POLL_MS);
  }

  function renderAllFor(key) {
    document.querySelectorAll(".ref-prompt-window").forEach((b) => { if (b.dataset.key === key) render(b); });
  }

  function build(project, step, name, onUse) {
    const box = el("section", "ref-prompt-window");
    box.dataset.key = keyOf(project, step, name);
    const savedName = () => (latest.get(box.dataset.key) || {}).name || name;
    box.hidden = true;
    const head = el("div", "ref-prompt-window__head");
    head.append(el("strong", "ref-prompt-window__title", "🖼 Reference image prompt"), el("span", "ref-prompt-window__meta"));
    const ta = el("textarea");
    ta.rows = 4;
    ta.setAttribute("aria-label", `Prompt written from the imported reference of ${name}`);
    const actions = el("div", "ref-prompt-window__actions");
    const msg = el("div", "ref-prompt-window__msg");
    msg.setAttribute("role", "status");
    msg.setAttribute("aria-live", "polite");

    const bRegen = el("button", "btn btn--ghost", "↺ Regenerate");
    bRegen.type = "button";
    bRegen.dataset.act = "regen";
    bRegen.title = "Look at the imported reference again and write a new prompt";
    bRegen.addEventListener("click", async () => {
      try {
        const res = await call("/api/reference_prompt_regen", { project, step, name: savedName() });
        show(res.item);
      } catch (err) { msg.textContent = "Regenerate failed: " + (err.message || err); }
    });
    const bSave = el("button", "btn btn--ghost", "💾 Save");
    bSave.type = "button";
    bSave.title = "Keep your edit of this prompt (also saved in the step's prompts folder)";
    bSave.addEventListener("click", async () => {
      try {
        const res = await call("/api/reference_prompt_save", { project, step, name: savedName(), prompt: ta.value });
        show(res.item);
        msg.textContent = "✓ Saved";
      } catch (err) { msg.textContent = "Save failed: " + (err.message || err); }
    });
    actions.append(bRegen, bSave);
    if (typeof onUse === "function") {
      const bUse = el("button", "btn btn--secondary", "⇩ Use as prompt");
      bUse.type = "button";
      bUse.title = `Copy this into ${name}'s own prompt (then save it there)`;
      bUse.addEventListener("click", () => { if (ta.value.trim()) { onUse(ta.value.trim()); msg.textContent = `✓ Copied into ${name}'s prompt — save it there to keep it.`; } });
      actions.append(bUse);
    }
    box.append(head, ta, actions, msg);
    return box;
  }

  /** One item's window, added to container. */
  function mount(container, opts) {
    const project = slug();
    const step = Number(opts && opts.step);
    const name = String((opts && opts.name) || "").trim();
    if (!container || !project || !step || !name) return null;
    const box = build(project, step, name, opts.onUse);
    container.appendChild(box);
    render(box);
    load(project, step).then(() => render(box)).catch(() => {});
    return box;
  }

  /** A window for every reference of the step (each imported video of Step 21). */
  function mountAll(container, opts) {
    const project = slug();
    const step = Number(opts && opts.step);
    if (!container || !project || !step) return;
    load(project, step).then((items) => {
      container.querySelectorAll(":scope > .ref-prompt-window").forEach((b) => b.remove());
      items.forEach((it) => mount(container, { step, name: it.name }));
    }).catch(() => {});
  }

  /** Show an import's or regeneration's answer in its windows straight away. */
  function show(rec) {
    if (!rec || !rec.name || !rec.step) return;
    const key = keyOf(slug(), rec.step, rec.name);
    latest.set(key, rec);
    renderAllFor(key);
  }

  window.studioRefPrompt = { mount, mountAll, show };
})();
