// The Models & Hardware tab's downloaded models (GET /api/models/inventory, model_inventory.py).
//  - The "Downloaded models" card: one column per function, the first six in Create Anything's order and with its names.
//  - The Video / Image / Audio Models frames: each model that is on this computer is marked, and the other downloaded
//    models of that kind (the ones Create Anything and the steps use, which the movie runner does not) are listed in it as
//    entries, so each frame shows what Downloaded models shows. All of it is read again when Studio finds a model added
//    or deleted (inventory_check.js, "studio:inventory-checked").
//  - Each downloaded model can be picked for the open project's film steps ("Use for: Step 19 Video"): the same pick as
//    Step 03's picker (POST /api/v2_step_models), offered only for the steps that really draw with it
//    (GET /api/models/step_choices). Suggested Models uses the same picks (window.studioStepChoices).
//  - The Suggested Models table: a column with every downloaded model that can do each step.
//  - A model too big for this computer's GPU is taken out of all of them, and out of the model packs offered for download.
//  - Run on this computer, the Video / Image / Audio Models frames show the downloaded models (and any ticked one); the
//    others fold away behind a button, so the frames, Downloaded models and Suggested Models list the same models.
// It only reads: nothing here starts a model.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => (typeof escapeHtml === "function" ? escapeHtml(String(s ?? "")) : String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`));
  let INV = null;

  // the Suggested Models step -> the column of models that can do it
  const STEP_COLUMN = { image: "t2i", keyframe: "t2i", video_i2v: "i2v", video_t2v: "t2v", dialogue: "sound", narration: "sound",
                        foley: "sound", music: "sound", upscale: "polish" };
  // a Models-tab frame -> its checkbox list, and the columns whose other models are listed under it
  const FRAMES = [["vmodels", ["t2v", "i2v"]], ["imodels", ["t2i", "i2i"]], ["amodels", ["sound"]]];

  // a movie-runner model id -> the id Downloaded models lists it under (gpus.py _HELD_AS)
  const HELD_AS = { pika_h3_flex_i2v: "pika_h3_flex", upscale_seedvr2_3b: "engine:seedvr2_3b", upscale_flashvsr: "engine:flashvsr",
                    upscale_x2: "engine:realesrgan" };
  const onThisComputer = () => ((document.querySelector("input[name=svc]:checked") || {}).value || "") === "computer";
  const tooBig = () => new Set(((INV && INV.too_big) || []).map((t) => t.id));

  // ---- picking a downloaded model for the open project's film steps (the same pick as Step 03's picker)
  let CH = null;                                   // GET /api/models/step_choices: {project, models: {id: [{step, pick, title, picked}]}}
  // the project whose film steps the boxes set: chosen on this page (#dlPickProject), else the open project
  const openProject = () => ((($("dlPickProject") || {}).value || ($("proj") || {}).value || "")).trim();
  function fillProjects() {
    const sel = $("dlPickProject"), proj = $("proj");
    if (!sel || !proj) return;
    const keep = sel.value || proj.value;
    const slugs = [...proj.options].map((o) => o.value).filter(Boolean);
    sel.innerHTML = '<option value="">Pick a project…</option>' + slugs.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
    if (keep && slugs.includes(keep)) sel.value = keep;
  }
  function choicesOf(id) {
    if (!CH || !CH.models) return [];
    return CH.models[id] || CH.models[HELD_AS[id] || ""] || [];
  }
  async function loadChoices() {
    fillProjects();
    try { CH = await api(`/api/models/step_choices?project=${encodeURIComponent(openProject())}`); } catch (e) { CH = null; }
    const help = $("dlPickProjectHelp");                 // said once, by the project choice, not under every model
    if (help) {
      help.textContent = openProject() ? "The \"Use for\" boxes under each downloaded model set this project's model for the step, the same as Step 03."
        : "Pick a project to turn on the \"Use for\" boxes under each downloaded model: a step's model is kept in its project.";
      help.classList.toggle("warn", !openProject());
    }
    if (INV) markFrames();
    document.dispatchEvent(new CustomEvent("studio:step-choices", { detail: CH }));        // Suggested Models re-ticks (models.js)
  }
  // on: the model becomes the pick of each of `steps` (all its steps when none are named); off: a step it is the pick of
  // goes back to Auto. Throws when no project is open.
  async function pickForSteps(id, steps, on) {
    const project = openProject();
    if (!project) throw new Error("Pick a project first (Film steps of project): a step's model pick is kept in that project.");
    const todo = choicesOf(id).filter((c) => (!steps || steps.includes(c.step)) && (on || c.picked));
    for (const c of todo) await api("/api/v2_step_models", { project, step: String(c.step), model_id: on ? c.pick : "auto" });
    await loadChoices();
    document.dispatchEvent(new CustomEvent("studio:step-models-changed", { detail: { project, model: id, steps: todo.map((c) => c.step), on } }));
    return todo.length;
  }
  window.studioStepChoices = { choicesOf, pickForSteps };
  function useHtml(id) {
    const ch = choicesOf(id);
    if (!ch.length) return "";
    const project = openProject();
    const boxes = ch.map((c) => `<label class="dl-use__step"><input type="checkbox" class="dl-use-pick" data-model="${esc(id)}" data-step="${c.step}"`
      + `${c.picked ? " checked" : ""}${project ? "" : " disabled"}> ${esc(c.title)}</label>`).join("");
    return `<div class="dl-use" data-model="${esc(id)}"><span class="dl-use__lead">Use for:</span> ${boxes}</div>`;
  }
  const column = (id) => ((INV && INV.columns) || []).find((c) => c.id === id) || { models: [] };
  const gb = (n) => (n ? `${Math.round(n * 10) / 10} GB` : "");

  function modelLine(m) {
    const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
    const bits = [m.where, m.need_gb ? `needs ${gb(m.need_gb)} of GPU memory` : "", m.note].filter(Boolean).map((t) => cap(t) + ".");
    const li = document.createElement("li");
    li.className = "dl-model" + (m.state === "partial" ? " is-partial" : "");
    li.innerHTML = `<span class="dl-model__name">${esc(m.label)}</span><small>${esc(bits.join(" "))}</small>`;
    if (m.state === "partial" && m.pack) {
      const why = document.createElement("small");
      why.className = "warn";
      why.textContent = `${gb(m.missing_gb)} of its files are still to download.`;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--secondary dl-model__get";
      b.textContent = `Download the rest (${gb(m.missing_gb)})`;
      b.addEventListener("click", async () => {
        b.disabled = true;
        b.textContent = "Starting the download…";
        try {
          await api(`/api/packs/${encodeURIComponent(m.pack)}/download`, {});
          b.textContent = "Downloading: see Local Model Packs below";
          if (typeof window.initPacksVram === "function") window.initPacksVram();        // the pack card shows how far it is
          document.querySelectorAll(`#packsVramHost .pack-card[data-pack-id="${CSS.escape(m.pack)}"]`).forEach((c) => c.scrollIntoView({ block: "nearest" }));
        } catch (e) {
          b.disabled = false;
          b.textContent = `Download the rest (${gb(m.missing_gb)})`;
          why.textContent = "Could not start the download: " + (e.message || e);
        }
      });
      li.append(why, b);
    }
    return li;
  }

  function renderCard() {
    const host = $("dlModelsHost"), sub = $("dlModelsFor");
    if (!host) return;
    host.textContent = "";
    if (sub) {
      sub.textContent = "What is on this computer, sorted by what it makes. The first six columns are Create Anything's frames, in its order. " +
        (INV.vram_gb
          ? `This computer has the ${INV.gpu}: models that need more than ${gb(INV.vram_gb)} of GPU memory are not listed anywhere on this page.`
          : "No graphics card was found, so nothing is left out for its size.");
    }
    INV.columns.forEach((c, i) => {
      const sec = document.createElement("section");
      sec.className = "dl-col" + (i >= 6 ? " dl-col--extra" : "");
      sec.setAttribute("aria-labelledby", `dlCol_${c.id}`);
      const h = document.createElement("h3");
      h.id = `dlCol_${c.id}`;
      h.className = "dl-col__title";
      h.innerHTML = `${esc(c.title)} <span class="dl-col__count">${c.models.length}</span>`;
      sec.append(h);
      if (c.models.length) {
        const ul = document.createElement("ul");
        ul.className = "dl-col__list";
        c.models.forEach((m) => ul.append(modelLine(m)));
        sec.append(ul);
      } else {
        const p = document.createElement("p");
        p.className = "dl-col__empty";
        p.textContent = "Nothing downloaded for this yet.";
        sec.append(p);
      }
      host.append(sec);
    });
  }

  // ---- the Video / Image / Audio Models frames
  function markFrames() {
    if (!INV) return;
    const big = tooBig();
    // every ready model, not only the Movies runner's own: a runner model held as another (pika_h3_flex_i2v runs on this
    // computer with the downloaded Pika H3 Flex, run_local_model.LOCAL_APP_I2V) is here too; it was dimmed as not here
    const here = new Set(INV.columns.flatMap((c) => c.models.filter((m) => m.state === "ready").map((m) => m.id)));
    let removed = false;
    FRAMES.forEach(([listId, cols]) => {
      const list = $(listId);
      if (!list) return;
      list.querySelectorAll("input[type=checkbox]").forEach((inp) => {
        const lab = inp.closest("label");
        if (!lab) return;
        if (big.has(inp.value)) { lab.remove(); removed = true; return; }          // too big for this computer: not offered at all
        const span = lab.querySelector("span");
        const isHere = here.has(inp.value) || here.has(HELD_AS[inp.value] || "");
        if (isHere && span && !span.querySelector(".dl-tag")) span.insertAdjacentHTML("beforeend", ' <span class="dl-tag">downloaded</span>');
        // this computer: the list shows what Downloaded models has; the rest fold away, a ticked one too (the Movies
        // runner's default "wan" is Wan 2.1, not the downloaded Wan2GP: shown on its own it read as a separate Wan)
        lab.classList.toggle("dl-hidden", onThisComputer() && !isHere);
        lab.classList.toggle("dl-here", isHere);         // downloaded: shown even when experimental models are hidden
        const next = lab.nextElementSibling;
        if (next && next.classList.contains("dl-use")) next.remove();
        const use = isHere ? useHtml(here.has(inp.value) ? inp.value : HELD_AS[inp.value]) : "";
        if (use) lab.insertAdjacentHTML("afterend", use);         // beside the label, not in it: its own boxes, not the label's
        const away = span && span.querySelector(".dl-away");                       // a ticked one that is not here says so
        if (onThisComputer() && !isHere && inp.checked) {
          if (span && !away) span.insertAdjacentHTML("beforeend", ' <span class="dl-away warn">not downloaded: downloads on first use</span>');
        } else if (away) away.remove();
      });
      const frame = list.closest("fieldset");
      if (!frame) return;
      const hidden = list.querySelectorAll("label.dl-hidden").length;
      let more = frame.querySelector(".dl-more");
      if (!more) {
        more = document.createElement("button");
        more.type = "button";
        more.className = "btn btn--secondary dl-more";
        more.addEventListener("click", () => {
          const open = list.classList.toggle("dl-show-all");
          more.setAttribute("aria-expanded", String(open));
          more.textContent = open ? "Show only the downloaded models" : more.dataset.closed;
        });
        list.after(more);
      }
      const ticked = list.querySelectorAll("label.dl-hidden input:checked").length;
      more.dataset.closed = `Show ${hidden} model${hidden === 1 ? "" : "s"} not on this computer (they download on first use)`
        + (ticked ? `, ${ticked} of them ticked for the Movies runner` : "");
      if (!list.classList.contains("dl-show-all")) more.textContent = more.dataset.closed;
      more.setAttribute("aria-expanded", String(list.classList.contains("dl-show-all")));
      more.hidden = !hidden;
      const ids = new Set();
      // a model a runner entry above already stands for (Pika H3 Flex, held by pika_h3_flex_i2v) is not listed twice
      list.querySelectorAll("label.opt.dl-here input").forEach((inp) => { if (HELD_AS[inp.value]) ids.add(HELD_AS[inp.value]); });
      const others = cols.flatMap((c) => column(c).models).filter((m) => !m.pick && !ids.has(m.id) && ids.add(m.id));
      let also = frame.querySelector(".dl-also");
      if (!also) {
        also = document.createElement("div");
        also.className = "dl-also";
        list.after(also);
      }
      // the frame lists the same models as Downloaded models: these are entries like the ones above (the film steps and
      // Create Anything use them; the movie runner's checkboxes do not), each tagged as downloaded
      also.innerHTML = others.length
        ? `<h3 class="model-group__title dl-also__title">Downloaded on this computer (used by the film steps and Create Anything)</h3>`
          + `<ul class="dl-also__list">${others.map((m) => {
            const bits = [m.where, m.note].filter(Boolean).join(". ");
            const partial = m.state === "partial" ? ` <small class="warn">(${esc(gb(m.missing_gb))} still to download)</small>` : "";
            const tag = m.state === "partial" ? "" : ' <span class="dl-tag">downloaded</span>';
            return `<li class="opt dl-also__item"><span>${esc(m.label)}${tag}${partial}${bits ? `<small>${esc(bits)}</small>` : ""}`
              + `${m.state === "partial" ? "" : useHtml(m.id)}</span></li>`;
          }).join("")}</ul>`
        : "";
    });
    if (removed && typeof fillPGenModels === "function") fillPGenModels();      // Create Anything's pull-downs copy these lists
  }

  // ---- the Suggested Models table
  function markSuggestions() {
    const table = document.querySelector("#suggestBody table.sugg-table");
    if (!INV || !table) return;
    const big = tooBig();
    table.querySelectorAll("label.sugg-choice").forEach((l) => {
      const i = l.querySelector("input.sugg-pick");
      if (i && big.has(i.value)) l.remove();
    });
    if (table.dataset.dl) return;
    table.dataset.dl = "1";
    const head = table.querySelector("thead tr");
    if (head) head.insertAdjacentHTML("beforeend", '<th scope="col">Downloaded on this computer</th>');
    // the rows follow the suggestions' steps in order (models.js renderSuggestions); a row with no choice has no input to ask
    const steps = typeof SUGG !== "undefined" && SUGG && SUGG.steps ? Object.keys(SUGG.steps) : [];
    table.querySelectorAll("tbody tr").forEach((tr, n) => {
      const step = steps[n] || (tr.querySelector("input.sugg-pick") || {}).dataset?.step || "";
      const shown = new Set([...tr.querySelectorAll("input.sugg-pick")].flatMap((i) => [i.value, HELD_AS[i.value] || ""]));
      const models = column(STEP_COLUMN[step] || "").models.filter((m) => !shown.has(m.id));
      const td = document.createElement("td");
      td.className = "dl-sugg";
      td.innerHTML = models.length ? `<ul>${models.map((m) => `<li>${esc(m.label)}${m.state === "partial" ? " <small>(not all downloaded)</small>" : ""}</li>`).join("")}</ul>` : "<small>none</small>";
      tr.append(td);
    });
  }

  // ---- the model packs offered for download
  function hidePacks() {
    const big = tooBig();
    if (!big.size) return;
    document.querySelectorAll("#packsVramHost .pack-card[data-pack-id]").forEach((c) => {
      if (big.has(`pack:${c.dataset.packId}`)) c.remove();
    });
  }

  function markAll() { markFrames(); markSuggestions(); hidePacks(); }

  async function load() {
    const host = $("dlModelsHost");
    if (host) host.innerHTML = '<p class="warn">Reading what is on this computer…</p>';
    try {
      INV = await api("/api/models/inventory");
    } catch (e) {
      if (host) host.innerHTML = `<p class="err">Could not read the downloaded models: ${esc(e.message || e)}</p>`;
      return;
    }
    renderCard();
    markAll();
    loadChoices();
    document.dispatchEvent(new CustomEvent("studio:models-inventory", { detail: INV }));   // Create Anything's picture lists
  }

  function watch() {
    // the lists are redrawn by core.js / models.js / packs_vram.js: mark them again each time
    const again = () => { if (INV) markAll(); };
    ["vmodels", "imodels", "amodels", "suggestBody"].forEach((id) => { const n = $(id); if (n) new MutationObserver(again).observe(n, { childList: true }); });
    document.querySelectorAll("input[name=svc]").forEach((r) => r.addEventListener("change", again));    // where to run changed
    const packs = $("packsVramHost");
    if (packs) new MutationObserver(() => { if (INV) hidePacks(); }).observe(packs, { childList: true, subtree: true });
    const btn = $("dlModelsRefresh");
    if (btn) btn.addEventListener("click", load);
    document.addEventListener("studio:inventory-checked", load);         // Studio's own check at start (inventory_check.js)
    const proj = $("proj");
    if (proj) proj.addEventListener("change", () => {                    // the open project changed: follow it here
      const sel = $("dlPickProject");
      fillProjects();
      if (sel && proj.value) sel.value = proj.value;
      loadChoices();
    });
    const pick = $("dlPickProject");
    if (pick) {
      pick.addEventListener("focus", fillProjects);                        // projects made since the page loaded
      pick.addEventListener("change", loadChoices);                        // another project: its own picks
    }
    document.addEventListener("change", async (ev) => {
      const box = ev.target.closest && ev.target.closest("input.dl-use-pick");
      if (!box) return;
      // one model per step: ticking a step here unticks that step under every other model at once (the server keeps one
      // pick per step; the page used to show several ticked until it read the picks back)
      const others = box.checked ? [...document.querySelectorAll(`input.dl-use-pick[data-step="${box.dataset.step}"]:checked`)]
        .filter((b) => b !== box && b.dataset.model !== box.dataset.model) : [];
      others.forEach((b) => { b.checked = false; });
      box.disabled = true;
      try {
        await pickForSteps(box.dataset.model, [Number(box.dataset.step)], box.checked);
      } catch (e) {
        box.checked = !box.checked;
        others.forEach((b) => { b.checked = true; });
        alert(e.message || e);
      } finally { box.disabled = false; }
    });
  }

  function init() {
    if (!$("dlModelsHost")) return;
    watch();
    load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
  window.studioDownloadedModels = { load, get: () => INV };
})();
