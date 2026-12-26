// The "Auditor" pull-down under every step's model pull-down (GET /api/v2_audit_models, audit_models.py): the model on this
// computer that does that step's AI checks. Kept in the open project under "<step>audit" (POST /api/v2_step_models).
// A step whose audit has only built-in checks starts without a model; one picked there also reads what the step saved.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const slugNow = () => (($("proj") && $("proj").value) || "").trim();
  let shownFor = null;                                  // the project whose picks the lists show; null before the first load
  let shown = null;                                     // the last answer, for a list placed after it
  let asked = 0;

  // One list per step, right under the step's model pull-down (.v2-step-hw-picker). studio_v2.js makes that pull-down when
  // the step is first opened, then calls place().
  function lists() {
    const out = [];
    document.querySelectorAll("section.step-panel[data-step]").forEach((panel) => {
      const n = Number(panel.getAttribute("data-step") || 0);
      const picker = panel.querySelector(".v2-step-hw-picker");
      if (!n || !picker) return;
      let sel = $(`v2AuditModel${n}`);
      if (!sel) {
        const stack = document.createElement("div");
        stack.className = "v2-step-model-stack";
        stack.style.cssText = "display:inline-flex;flex-direction:column;align-items:stretch;gap:4px;flex-shrink:0";
        picker.replaceWith(stack);
        const label = document.createElement("label");
        label.className = "v2-audit-model";
        label.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;background:var(--c-sunk);"
          + "border:1px solid var(--c-line);border-radius:8px;padding:3px 8px;font-size:10.5px;font-weight:700;white-space:nowrap";
        label.append("🔍 Auditor");
        sel = document.createElement("select");
        sel.id = `v2AuditModel${n}`;
        sel.style.cssText = "background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:5px;"
          + "padding:2px 6px;font-size:11px;max-width:210px;width:auto";
        sel.disabled = true;
        sel.addEventListener("change", () => save(n, sel));
        label.append(sel);
        stack.append(picker, label);
      }
      out.push([n, sel]);
    });
    return out;
  }

  function place() {
    lists();
    if (shown && slugNow() === shownFor) fill(shown, shownFor);
    else load();
  }

  function fill(info, slug) {
    shown = info;
    lists().forEach(([n, sel]) => {
      const st = (info.steps || {})[String(n)] || {};
      if (!st.ai && !info.review) {                                 // a Studio started before audit_ai_review.py
        sel.replaceChildren(new Option("Built-in checks (no AI)", ""));
        sel.disabled = true;
        sel.title = "Restart Studio to pick a model for this step.";
        return;
      }
      const models = info.models || [];
      const none = st.ai ? `Auto (${info.auto || "no local model found"})` : "Built-in checks (no AI)";
      const opts = [new Option(none, "auto"), ...models.map((m) => new Option(m.label, m.id))];
      if (st.pick && !models.some((m) => m.id === st.pick)) opts.push(new Option(`${st.pick} (not found)`, st.pick));
      sel.replaceChildren(...opts);
      sel.value = st.pick || "auto";
      sel.dataset.saved = sel.value;
      sel.disabled = !slug;
      sel.title = !slug ? "Open a project first: the pick is kept in it."
        : (info.reason && !models.length ? info.reason : (st.ai ? "The model on this computer that does this step's AI checks."
          : "Pick a model to also have it read what this step saved. It only reports; it changes nothing.") + " Used from the next audit on.");
    });
  }

  async function load() {
    const slug = slugNow(), mine = ++asked;
    shownFor = slug;
    shown = null;
    lists().forEach(([, sel]) => { sel.disabled = true; });         // never save one project's pick into another
    try {
      const info = await api(`/api/v2_audit_models?project=${encodeURIComponent(slug)}`);
      if (mine === asked) fill(info, slug);
    } catch (err) {
      if (mine !== asked) return;
      shownFor = null;                                              // asked again at the next click
      lists().forEach(([, sel]) => {
        sel.replaceChildren(new Option("Not available", ""));
        sel.title = `Could not read the audit models: ${err.message || err}. Restart Studio if it was just updated.`;
      });
    }
  }

  async function save(n, sel) {
    const slug = slugNow();
    if (!slug || slug !== shownFor) { load(); return; }
    sel.disabled = true;
    try {
      await api("/api/v2_step_models", { project: slug, step: `${n}audit`, model_id: sel.value });
      sel.dataset.saved = sel.value;
      if (shown && slug === shownFor && shown.steps[String(n)]) shown.steps[String(n)].pick = sel.value === "auto" ? "" : sel.value;
    } catch (err) {
      sel.value = sel.dataset.saved || "auto";
      alert(`Could not save the audit model: ${err.message || err}`);
    } finally {
      if (slug === shownFor) sel.disabled = false;
    }
  }

  window.studioAuditModels = { place };

  function start() {
    if (typeof api !== "function") return;
    load();
    if ($("proj")) $("proj").addEventListener("change", load);
    // the menus and Home open a project without a change event: look again after a click
    document.addEventListener("click", () => setTimeout(() => { if (slugNow() !== shownFor) load(); }, 300));
    document.addEventListener("studio:inventory-checked", load);     // a model was added or deleted
  }
  // after studio_v2.js has opened the first step
  if (document.readyState === "complete") setTimeout(start, 0);
  else window.addEventListener("load", () => setTimeout(start, 0));
})();
