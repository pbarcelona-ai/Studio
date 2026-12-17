// The Models & Hardware tab's downloaded models (GET /api/models/inventory, model_inventory.py).
//  - The "Downloaded models" card: one column per function, the first six in Create Anything's order and with its names.
//  - The Video / Image / Audio Models frames: each model that is on this computer is marked, and the other downloaded
//    models of that kind (the ones Create Anything and the steps use, which the movie runner does not) are listed under it.
//  - The Suggested Models table: a column with every downloaded model that can do each step.
//  - A model too big for this computer's GPU is taken out of all of them, and out of the model packs offered for download.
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

  const tooBig = () => new Set(((INV && INV.too_big) || []).map((t) => t.id));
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
    const here = new Set(INV.columns.flatMap((c) => c.models.filter((m) => m.pick && m.state === "ready").map((m) => m.id)));
    let removed = false;
    FRAMES.forEach(([listId, cols]) => {
      const list = $(listId);
      if (!list) return;
      list.querySelectorAll("input[type=checkbox]").forEach((inp) => {
        const lab = inp.closest("label");
        if (!lab) return;
        if (big.has(inp.value)) { lab.remove(); removed = true; return; }          // too big for this computer: not offered at all
        const span = lab.querySelector("span");
        if (here.has(inp.value) && span && !span.querySelector(".dl-tag")) span.insertAdjacentHTML("beforeend", ' <span class="dl-tag">downloaded</span>');
      });
      const frame = list.closest("fieldset");
      if (!frame) return;
      const ids = new Set();
      const others = cols.flatMap((c) => column(c).models).filter((m) => !m.pick && !ids.has(m.id) && ids.add(m.id));
      let also = frame.querySelector(".dl-also");
      if (!also) {
        also = document.createElement("div");
        also.className = "dl-also";
        list.after(also);
      }
      also.innerHTML = others.length
        ? `<p class="dl-also__title">Also on this computer, used by Create Anything and the steps</p><ul>${others.map((m) =>
            `<li>${esc(m.label)}${m.state === "partial" ? ` <small class="warn">(${esc(gb(m.missing_gb))} still to download)</small>` : ""}</li>`).join("")}</ul>`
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
      const shown = new Set([...tr.querySelectorAll("input.sugg-pick")].map((i) => i.value));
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
    document.dispatchEvent(new CustomEvent("studio:models-inventory", { detail: INV }));   // Create Anything's picture lists
  }

  function watch() {
    // the lists are redrawn by core.js / models.js / packs_vram.js: mark them again each time
    const again = () => { if (INV) markAll(); };
    ["vmodels", "imodels", "amodels", "suggestBody"].forEach((id) => { const n = $(id); if (n) new MutationObserver(again).observe(n, { childList: true }); });
    const packs = $("packsVramHost");
    if (packs) new MutationObserver(() => { if (INV) hidePacks(); }).observe(packs, { childList: true, subtree: true });
    const btn = $("dlModelsRefresh");
    if (btn) btn.addEventListener("click", load);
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
