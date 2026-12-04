/* "📥 Import prompt": put a prompt saved in the step's own folder into a prompt box (scripts/studio_app/step_files.py).
 *
 * Every prompt box of a pipeline step (a textarea inside section.step-panel whose id, name, aria-label, placeholder or
 * data-field-name says "prompt") shows a small "📥 Import prompt" button at its lower right while it has focus. The
 * button lists the .txt files of <project>/steps/<NN>_<step>/prompts/ (each named after what it describes) and puts the
 * chosen one into the box. The box gets an input event, so the step treats it like typed text (and saves it as usual).
 * Uses window.studioStepFiles (step_files.js) for the API call, the toast and the step's label.
 */
(function () {
  "use strict";

  let chip = null;
  let chipFor = null;

  const SF = () => window.studioStepFiles || {};

  function projectSlug() {
    const sel = document.getElementById("proj");
    return ((sel && sel.value) || "").trim();
  }

  function stepOf(el) {
    const panel = el && el.closest ? el.closest("section.step-panel[data-step]") : null;
    const n = panel ? Number(panel.dataset.step) : 0;
    return Number.isInteger(n) && n > 0 ? n : 0;
  }

  function isPromptBox(el) {
    if (!el || el.tagName !== "TEXTAREA" || el.disabled || el.readOnly || !stepOf(el)) return false;
    if (el.hasAttribute("data-no-prompt-import")) return false;
    const words = ["id", "name", "aria-label", "placeholder", "data-field-name", "class"]
      .map((a) => el.getAttribute(a) || "").join(" ");
    return /prompt/i.test(words);
  }

  async function call(url) {
    const f = SF().call;
    if (typeof f === "function") return f(url);
    const r = await fetch(url);
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }

  function place() {
    if (!chip || !chipFor || !chipFor.isConnected) { hideChip(); return; }
    const r = chipFor.getBoundingClientRect();
    chip.style.top = `${Math.max(0, r.bottom - chip.offsetHeight - 4)}px`;
    chip.style.left = `${Math.max(0, r.right - chip.offsetWidth - 6)}px`;
  }

  function hideChip() {
    if (chip) chip.hidden = true;
    chipFor = null;
  }

  function showChip(el) {
    if (!chip) {
      chip = document.createElement("button");
      chip.type = "button";
      chip.className = "prompt-import-chip";
      chip.textContent = "📥 Import prompt";
      chip.addEventListener("mousedown", (e) => e.preventDefault());   // keep the box focused until the click
      chip.addEventListener("click", () => { const el2 = chipFor; hideChip(); if (el2) openChooser(el2); });
      chip.addEventListener("focusout", (e) => { if (e.relatedTarget !== chipFor) hideChip(); });
    }
    chipFor = el;
    chip.title = "Put a prompt saved in this step's folder into this box";
    chip.setAttribute("aria-label", "Import a saved prompt into this box");
    if (chip.previousSibling !== el) el.after(chip);                     // next in Tab order after the box
    chip.hidden = false;
    place();
  }

  function putText(el, text) {
    el.focus();
    el.value = text;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function openChooser(el) {
    const slug = projectSlug();
    const step = stepOf(el);
    const toast = SF().toast || ((t) => window.alert(t));
    if (!slug) { toast("Pick a project first.", step, "prompts", true); return; }
    let files = [];
    try {
      const res = await call(`/api/step_files?project=${encodeURIComponent(slug)}&step=${step}&kind=prompts`);
      files = (res && res.files) || [];
    } catch (e) {
      toast(`Could not list the saved prompts: ${e.message || e}`, step, "prompts", true);
      return;
    }
    const label = typeof SF().stepLabel === "function" ? SF().stepLabel(step) : `Step ${String(step).padStart(2, "0")}`;
    if (!files.length) { toast(`${label} has no saved prompts yet.`, step, "prompts", false); return; }

    const dlg = document.createElement("dialog");
    dlg.className = "prompt-import-dialog";
    const h = document.createElement("h3");
    h.id = `promptImportTitle${Date.now()}`;
    h.textContent = `Import a saved prompt — ${label}`;
    dlg.setAttribute("aria-labelledby", h.id);
    const find = document.createElement("input");
    find.type = "search";
    find.placeholder = "Filter by title";
    find.setAttribute("aria-label", "Filter the saved prompts by title");
    const list = document.createElement("ul");
    list.className = "prompt-import-list";
    const close = () => { dlg.close(); dlg.remove(); };
    files.forEach((f) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--ghost prompt-import-entry";
      b.textContent = String(f.name || "").replace(/\.txt$/i, "");      // text only: titles name characters and shots
      b.addEventListener("click", async () => {
        try {
          const res = await call(`/api/step_prompt?project=${encodeURIComponent(slug)}&step=${step}&name=${encodeURIComponent(f.name)}`);
          close();
          putText(el, String((res && res.text) || "").trim());
          toast(`Imported "${b.textContent}".`, step, "prompts", false);
        } catch (e) {
          toast(`Could not read that prompt: ${e.message || e}`, step, "prompts", true);
        }
      });
      li.appendChild(b);
      list.appendChild(li);
    });
    find.addEventListener("input", () => {
      const q = find.value.trim().toLowerCase();
      list.querySelectorAll("li").forEach((li) => { li.hidden = !!q && !li.textContent.toLowerCase().includes(q); });
    });
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "btn btn--secondary";
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", close);
    dlg.append(h, find, list, cancel);
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
    document.body.appendChild(dlg);
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    find.focus();
  }

  document.addEventListener("focusin", (e) => {
    const el = e.target;
    if (isPromptBox(el)) showChip(el);
    else if (el !== chip) hideChip();
  });
  window.addEventListener("scroll", place, true);
  window.addEventListener("resize", place);

  window.studioPromptImport = { isPromptBox, openChooser };
})();
