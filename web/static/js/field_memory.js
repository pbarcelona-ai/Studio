/**
 * Keeps what the user types into each step's text boxes, so it can be put back after AI rewrote the box.
 *
 * - Typing in a text box of a step saves it a moment later as <project>/steps/<NN>_<step>/fields/<box name>.txt
 *   (scripts/studio_app/field_memory.py). Only typing (and pasting) is saved: text that AI or the page puts into a box
 *   is not, so the file always holds the user's own words.
 * - Starting to type in a box again keeps the text saved before as an earlier version (the newest 10 are kept).
 * - A box with saved text shows "⟲ Saved text" at its corner while it has focus: it lists the last typed text and the
 *   earlier versions, and puts the chosen one back into the box.
 * - Each step header has "📝 Typed text": every box of the step with saved text, to put back or to find in the folder.
 *
 * A box's name is its data-field-name, aria-label, or <label>, e.g. "Wardrobe, props, and world continuity rules".
 * A box with none of them, a read-only or disabled box, and a box marked data-no-field-memory are not kept.
 */
(function () {
  "use strict";

  const SAVE_AFTER_MS = 1200;
  const LIST_CACHE_MS = 5000;
  const state = new WeakMap();              // box -> {timer, text, slug, step, name, newVersion}
  const lists = new Map();                  // "slug|step" -> {at, names: Set}
  const savedHere = new Set();              // "slug|step|name" saved by this page (a list asked for earlier can miss them)
  let chip = null;
  let chipFor = null;

  const api = window.studioFieldMemory = {
    trustAll: false,                        // tests: jsdom cannot make "typed" (trusted) events
    fieldName, saveNow, flushAll, openMenu, openStepList,
  };

  function sf() { return window.studioStepFiles || {}; }

  function projectSlug() {
    const sel = document.getElementById("proj");
    return ((sel && sel.value) || "").trim();
  }

  function stepOf(el) {
    const panel = el && el.closest ? el.closest("section.step-panel[data-step]") : null;
    const n = panel ? Number(panel.dataset.step) : 0;
    return Number.isInteger(n) && n > 0 ? n : 0;
  }

  async function call(url, body) {
    if (typeof sf().call === "function") return sf().call(url, body);
    return window.api(url, body);
  }

  function toast(text, isError) {
    if (typeof sf().toast === "function") sf().toast(text, 0, "", isError);
  }

  function clean(s) {
    return String(s || "").replace(/\s+/g, " ").replace(/[*:]+\s*$/, "").trim();
  }

  /** The same file name the server makes of a box name (step_files.file_stem), to match saved files to boxes. */
  function stem(name) {
    let s = String(name || "").replace(/[<>:"/\\|?*\x00-\x1f]+/g, " ").replace(/\s+/g, " ");
    s = s.replace(/^[ .]+|[ .]+$/g, "").slice(0, 100).replace(/^[ .]+|[ .]+$/g, "");
    if (!s) s = "field";
    if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(s)) s = "_" + s;
    return s;
  }

  function fieldName(el) {
    if (el.dataset.fieldName) return clean(el.dataset.fieldName);
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return clean(aria);
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const t = by.split(/\s+/).map((id) => document.getElementById(id)).filter(Boolean).map((n) => n.textContent).join(" ");
      if (clean(t)) return clean(t);
    }
    if (el.labels && el.labels.length) {
      const t = clean([...el.labels].map((l) => {
        const c = l.cloneNode(true);
        c.querySelectorAll("textarea, input, select, button").forEach((x) => x.remove());
        return c.textContent;
      }).join(" "));
      if (t) return t;
    }
    return "";
  }

  function tracked(el) {
    return el instanceof HTMLTextAreaElement && !el.readOnly && !el.disabled && !!stepOf(el) &&
      !el.closest("[data-no-field-memory], .ref-prompt-window") && !!fieldName(el);
  }

  // ---- saving
  async function saveNow(el, st) {
    const s = st || state.get(el);
    if (!s || s.text == null) return null;
    clearTimeout(s.timer);
    const body = { project: s.slug, step: s.step, name: s.name, text: s.text, new_version: s.newVersion };
    s.text = null;
    if (!body.project || !body.text.trim()) return null;
    try {
      const res = await call("/api/step_field_save", body);
      s.newVersion = false;
      if (res && res.saved) {
        savedHere.add(`${body.project}|${body.step}|${stem(body.name)}`);
        if (chipFor === el) showChip(el);
      }
      return res;
    } catch (err) {
      toast("Could not keep what you typed: " + (err.message || err), true);
      return null;
    }
  }

  function flushAll() {
    document.querySelectorAll("textarea").forEach((el) => {
      const s = state.get(el);
      if (s && s.text != null) saveNow(el, s);
    });
  }

  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!(e.isTrusted || api.trustAll) || !tracked(el)) return;
    let s = state.get(el);
    if (!s) { s = { newVersion: true }; state.set(el, s); }
    Object.assign(s, { slug: projectSlug(), step: stepOf(el), name: fieldName(el), text: el.value });
    clearTimeout(s.timer);
    s.timer = setTimeout(() => saveNow(el, s), SAVE_AFTER_MS);
  }, true);

  document.addEventListener("focusin", (e) => {
    const el = e.target;
    if (!tracked(el)) return;
    const s = state.get(el);
    if (s && s.text == null) s.newVersion = true;      // typing again: keep what was saved before as an earlier version
    else if (!s) state.set(el, { newVersion: true, text: null });
    maybeShowChip(el);
  });

  document.addEventListener("focusout", (e) => {
    const el = e.target;
    const s = el instanceof HTMLTextAreaElement ? state.get(el) : null;
    if (s && s.text != null) saveNow(el, s);
    const to = e.relatedTarget;
    if (chip && to !== chip && to !== chipFor) setTimeout(() => {
      if (document.activeElement !== chip && document.activeElement !== chipFor) hideChip();
    }, 0);
  });

  window.addEventListener("pagehide", flushAll);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flushAll(); });

  // ---- which boxes of a step have saved text
  async function savedNames(slug, step) {
    const key = `${slug}|${step}`;
    const hit = lists.get(key);
    if (hit && Date.now() - hit.at < LIST_CACHE_MS) return hit.names;
    const res = await call(`/api/step_fields?project=${encodeURIComponent(slug)}&step=${step}`);
    const names = new Set((res.fields || []).map((f) => f.name));
    lists.set(key, { at: Date.now(), names });
    return names;
  }

  // ---- "⟲ Saved text" at the corner of the box in use
  function placeChip() {
    if (!chip || !chipFor || !chipFor.isConnected) { hideChip(); return; }
    const r = chipFor.getBoundingClientRect();
    chip.style.top = `${Math.max(0, r.top + 3)}px`;
    chip.style.left = `${Math.max(0, r.right - chip.offsetWidth - 6)}px`;
  }

  function showChip(el) {
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button";
      chip.className = "field-memory-chip";
      chip.textContent = "⟲ Saved text";
      chip.addEventListener("mousedown", (e) => e.preventDefault());   // keep the box focused until the click
      chip.addEventListener("click", () => { const el2 = chipFor; hideChip(); if (el2) openMenu(el2); });
      chip.addEventListener("focusout", (e) => { if (e.relatedTarget !== chipFor) hideChip(); });
      window.addEventListener("scroll", placeChip, true);
      window.addEventListener("resize", placeChip);
    }
    chipFor = el;
    chip.title = `Put back text you typed into "${fieldName(el)}" before`;
    chip.setAttribute("aria-label", `Saved text of ${fieldName(el)}`);
    if (chip.previousSibling !== el) el.after(chip);                  // next in Tab order after the box
    chip.hidden = false;
    placeChip();
  }

  function hideChip() {
    if (chip) chip.hidden = true;
    chipFor = null;
  }

  async function maybeShowChip(el) {
    const slug = projectSlug();
    const step = stepOf(el);
    if (!slug || !step) return;
    try {
      const name = stem(fieldName(el));
      const has = savedHere.has(`${slug}|${step}|${name}`) || (await savedNames(slug, step)).has(name);
      if (has && document.activeElement === el) showChip(el);
    } catch (_e) { /* no chip without the list */ }
  }

  // ---- putting text back
  function findBox(step, name) {
    const panel = document.querySelector(`section.step-panel[data-step="${step}"]`);
    if (!panel) return null;
    return [...panel.querySelectorAll("textarea")].find((t) => tracked(t) && stem(fieldName(t)) === stem(name)) || null;
  }

  function putBack(el, text) {
    el.value = text;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));   // the step's own saving runs as if it was typed
    const s = state.get(el) || {};
    state.set(el, Object.assign(s, { slug: projectSlug(), step: stepOf(el), name: fieldName(el), text, newVersion: true }));
    saveNow(el, s);                                              // it is the last typed text again
    el.focus();
  }

  function dialog(titleText) {
    const dlg = document.createElement("dialog");
    dlg.className = "step-files-dialog field-memory-dialog";
    const close = () => { if (typeof dlg.close === "function" && dlg.open) dlg.close(); dlg.remove(); };
    const h = document.createElement("h2");
    h.id = "fieldMemoryDlgTitle";
    h.textContent = titleText;
    dlg.setAttribute("aria-labelledby", h.id);
    dlg.appendChild(h);
    dlg.addEventListener("close", () => dlg.remove());
    return { dlg, close };
  }

  function entry(label, when, text, onUse, useLabel) {
    const li = document.createElement("li");
    li.className = "field-memory-entry";
    const head = document.createElement("div");
    head.className = "field-memory-entry__head";
    const t = document.createElement("strong");
    t.textContent = label;
    const w = document.createElement("span");
    w.className = "field-memory-entry__when";
    w.textContent = when;
    head.append(t, w);
    const pre = document.createElement("pre");
    pre.className = "field-memory-entry__text";
    pre.textContent = text;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn btn--secondary";
    b.textContent = useLabel || "⟲ Put back";
    if (onUse) b.addEventListener("click", onUse); else b.disabled = true;
    head.appendChild(b);
    li.append(head, pre);
    return li;
  }

  function actions(step, close) {
    const row = document.createElement("div");
    row.className = "card-head__actions step-files-actions";
    const bFolder = document.createElement("button");
    bFolder.type = "button";
    bFolder.className = "btn btn--ghost";
    bFolder.textContent = "📁 Show folder";
    bFolder.addEventListener("click", () => sf().openFolder && sf().openFolder(step, "fields"));
    const bClose = document.createElement("button");
    bClose.type = "button";
    bClose.className = "btn btn--ghost";
    bClose.textContent = "Close";
    bClose.addEventListener("click", close);
    row.append(bFolder, bClose);
    return row;
  }

  function show(dlg) {
    document.body.appendChild(dlg);
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  }

  /** The saved text of one box and its earlier versions, to put one back. */
  async function openMenu(el) {
    const slug = projectSlug();
    const step = stepOf(el);
    const name = fieldName(el);
    if (!slug || !step) { toast("Pick a project first.", true); return; }
    const s = state.get(el);
    if (s && s.text != null) await saveNow(el, s);
    let res;
    try {
      res = await call(`/api/step_field?project=${encodeURIComponent(slug)}&step=${step}&name=${encodeURIComponent(name)}`);
    } catch (err) {
      toast("Could not read the saved text: " + (err.message || err), true);
      return;
    }
    const { dlg, close } = dialog(`Saved text — ${name}`);
    const f = res.field;
    if (!f) {
      const p = document.createElement("p");
      p.textContent = "Nothing typed into this box has been saved yet.";
      dlg.appendChild(p);
    } else {
      const ul = document.createElement("ul");
      ul.className = "field-memory-list";
      const use = (text) => () => { close(); putBack(findBoxAgain(el, step, name), text); };
      ul.appendChild(entry("Last typed", f.updated, f.text, use(f.text)));
      (f.earlier || []).forEach((v) => ul.appendChild(entry("Earlier", v.updated, v.text, use(v.text))));
      dlg.appendChild(ul);
      const where = document.createElement("p");
      where.className = "field-memory-file";
      where.textContent = `File: ${f.file}`;
      dlg.appendChild(where);
    }
    dlg.appendChild(actions(step, close));
    show(dlg);
  }

  function findBoxAgain(el, step, name) {
    return el.isConnected ? el : (findBox(step, name) || el);   // the card may have been drawn again meanwhile
  }

  /** Every box of the step with saved text. */
  async function openStepList(step) {
    const slug = projectSlug();
    if (!slug) { toast("Pick a project first.", true); return; }
    flushAll();
    let res;
    try {
      res = await call(`/api/step_fields?project=${encodeURIComponent(slug)}&step=${step}`);
    } catch (err) {
      toast("Could not list the saved text: " + (err.message || err), true);
      return;
    }
    const label = typeof sf().stepLabel === "function" ? sf().stepLabel(step) : `Step ${step}`;
    const { dlg, close } = dialog(`Typed text — ${label}`);
    if (!(res.fields || []).length) {
      const p = document.createElement("p");
      p.textContent = "Nothing typed in this step has been saved yet. Text you type into the step's boxes is kept here.";
      dlg.appendChild(p);
    } else {
      const ul = document.createElement("ul");
      ul.className = "field-memory-list";
      res.fields.forEach((f) => {
        const box = findBox(step, f.name);
        const onUse = box ? async () => {
          const one = await call(`/api/step_field?project=${encodeURIComponent(slug)}&step=${step}&name=${encodeURIComponent(f.name)}`);
          close();
          if (one.field) putBack(findBox(step, f.name) || box, one.field.text);
        } : null;
        const li = entry(f.name, f.updated + (f.earlier ? ` · ${f.earlier} earlier` : ""), f.preview + (f.chars > f.preview.length ? "…" : ""), onUse);
        if (!box) li.querySelector("button").title = "This box is not on the page now (open its card first)";
        ul.appendChild(li);
      });
      dlg.appendChild(ul);
    }
    dlg.appendChild(actions(step, close));
    show(dlg);
  }

  function addStepButtons() {
    document.querySelectorAll("section.step-panel[data-step] > .step-zone-header").forEach((hdr) => {
      if (hdr.querySelector(":scope > .field-memory-btn")) return;
      const step = stepOf(hdr);
      if (!step) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--ghost step-folder-btn field-memory-btn";
      b.textContent = "📝 Typed text";
      b.title = "Text you typed into this step's boxes, kept as files: put it back after AI changed it";
      b.setAttribute("aria-label", `Text typed in step ${step}`);
      b.addEventListener("click", () => openStepList(step));
      const folderBtn = hdr.querySelector(":scope > .step-folder-btn");
      if (folderBtn) folderBtn.after(b);
      else hdr.appendChild(b);
    });
  }

  document.addEventListener("change", (e) => {
    if (e.target && e.target.id === "proj") lists.clear();
  });

  function init() { addStepButtons(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
