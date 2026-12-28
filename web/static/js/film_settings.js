// File > Film Settings (scripts/studio_app/film_settings_routes.py): every setting of the film, its default and who set it.
// They are kept in the film's .pstudio file. Each change is saved at once and written where the steps read it.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const WHO = { default: "Default", user: "You", audit: "Audit", autopilot: "Make Full Film" };
  let project = "", changed = false;

  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const say = (text, bad) => { const m = $("fsMsg"); m.textContent = text; m.className = bad ? "err" : ""; };
  const stepName = (n) => {
    if (!n) return "Make Full Film window";
    const pill = document.querySelector(`#pipelinePhasesBar .step-pill[data-step="${n}"]`);
    const name = pill ? (pill.dataset.name || pill.textContent).replace(/\s+/g, " ").replace(/^\s*\d+[.:]?\s*/, "").trim() : "";
    return `Step ${n}${name ? ` ${name}` : ""}`;
  };
  const shown = (s, v) => {
    if (s.kind === "bool") return v ? "On" : "Off";
    const c = s.choices.find((x) => x.id === v);
    if (c) return c.name;
    if (s.kind === "json") return v && v.enabled ? "On" : "Off";
    return v === "" ? "(empty)" : `${v}${s.unit ? ` ${s.unit}` : ""}`;
  };

  function field(s, id) {
    if (s.in_step) {
      const box = el("div", "fs-instep");
      box.append(el("span", "fs-value", shown(s, s.value)));
      const go = el("button", "btn btn--ghost", `Change in Step ${s.step}`);
      go.type = "button"; go.dataset.go = String(s.step);
      go.setAttribute("aria-label", `Change ${s.label} in Step ${s.step}`);
      box.append(go);
      return box;
    }
    let f;
    if (s.kind === "bool") { f = el("input"); f.type = "checkbox"; f.checked = !!s.value; }
    else if (s.kind === "choice") {
      f = el("select");
      for (const c of s.choices) { const o = el("option", "", c.name); o.value = c.id; f.append(o); }
      f.value = s.value;
    } else if (s.kind === "text") {
      const long = String(s.value).length > 60 || s.key.startsWith("style.");
      f = el(long ? "textarea" : "input"); if (long) f.rows = 3; else f.type = "text";
      f.value = s.value;
    } else {
      f = el("input"); f.type = "number"; f.step = s.kind === "integer" ? "1" : "any";
      if (s.low !== null) f.min = s.low;
      if (s.high !== null) f.max = s.high;
      f.value = s.value;
    }
    f.id = id; f.dataset.key = s.key;
    return f;
  }

  function row(s) {
    const li = el("li", "fs-row"), id = `fs_${s.key.replace(/\W/g, "_")}`;
    li.dataset.key = s.key;
    const head = s.in_step ? el("span", "fs-label", s.label) : el("label", "fs-label", s.label);
    if (!s.in_step) head.htmlFor = id;
    if (s.unit && !s.in_step) head.textContent += ` (${s.unit})`;
    const info = el("p", "fs-info");
    info.append(el("span", `fs-who fs-who--${s.set_by}`, `Set by: ${WHO[s.set_by] || s.set_by}`));
    info.append(` Default: ${shown(s, s.default)}.`);
    if (s.used_by.length) info.append(` Used by step${s.used_by.length > 1 ? "s" : ""} ${s.used_by.join(", ")}.`);
    li.append(head, field(s, id));
    if (s.conflict.length) {
      const box = el("div", "fs-conflict"); box.setAttribute("role", "group"); box.setAttribute("aria-label", `Which ${s.label} is right?`);
      box.append(el("p", "", "Two copies of this setting disagree. Which one is right?"));
      const seen = new Set();
      for (const c of s.conflict) {
        const k = JSON.stringify(c.value); if (seen.has(k)) continue; seen.add(k);
        const b = el("button", "btn btn--secondary", shown(s, c.value)); b.type = "button"; b.dataset.pick = k; b.dataset.key = s.key;
        box.append(b);
      }
      li.append(box);
    }
    if (s.set_by !== "default" && !s.in_step) {
      const b = el("button", "btn btn--ghost fs-reset", "Back to default"); b.type = "button"; b.dataset.reset = s.key;
      b.setAttribute("aria-label", `${s.label}: back to default`);
      info.append(b);
    }
    li.append(info);
    return li;
  }

  function draw(data) {
    const box = $("fsList"), open = new Set([...box.querySelectorAll("details[open]")].map((d) => d.dataset.step)), first = !box.childElementCount;
    box.replaceChildren();
    const steps = new Map();
    for (const s of data.settings) { if (!steps.has(s.step)) steps.set(s.step, []); steps.get(s.step).push(s); }
    for (const [n, list] of steps) {
      const d = el("details", "fs-step"); d.dataset.step = String(n);
      const mine = list.filter((s) => s.set_by === "user").length, ask = list.some((s) => s.conflict.length);
      d.open = ask || (first ? n === 2 || n === 6 : open.has(String(n)));
      d.append(el("summary", "", `${stepName(n)}: ${list.length} setting${list.length > 1 ? "s" : ""}${mine ? `, ${mine} set by you` : ""}`));
      const ul = el("ul"); for (const s of list) ul.append(row(s));
      d.append(ul); box.append(d);
    }
    $("fsFile").textContent = `Kept in ${data.file}`;
    const n = data.settings.filter((s) => s.conflict.length).length;
    $("fsAsk").hidden = !n;
    $("fsAsk").textContent = n ? `${n} setting${n > 1 ? "s have" : " has"} two different values. Choose the right one below.` : "";
  }

  async function send(body, label) {
    say("Saving…");
    try {
      const data = await api("/api/film_settings", { project, ...body });
      changed = true;
      const at = document.activeElement && document.activeElement.id;
      draw(data);
      if (at && $(at)) $(at).focus();
      say(`Saved: ${label}.`);
    } catch (e) { say(e.message || String(e), true); }
  }

  async function open() {
    const dlg = $("filmSettingsDlg"); if (!dlg) return;
    project = (($("proj") || {}).value || "").trim();
    if (!project) { alert("Open a project first."); return; }
    changed = false; $("fsList").replaceChildren(); say("");
    try { draw(await api(`/api/film_settings?project=${encodeURIComponent(project)}`)); } catch (e) { alert(e.message || e); return; }
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
  }
  window.openFilmSettings = open;

  function close() { const dlg = $("filmSettingsDlg"); if (typeof dlg.close === "function") dlg.close(); else { dlg.removeAttribute("open"); dlg.dispatchEvent(new Event("close")); } }

  function init() {
    const dlg = $("filmSettingsDlg"); if (!dlg) return;
    $("fsClose").addEventListener("click", close);
    dlg.addEventListener("close", () => { if (changed && window.v2ReloadSettings) window.v2ReloadSettings(); });   // the steps show the new values
    $("fsList").addEventListener("change", (ev) => {
      const f = ev.target, key = f.dataset && f.dataset.key; if (!key) return;
      if (f.type === "number" && (f.value === "" || !f.checkValidity())) { say(f.validationMessage || "Enter a number.", true); return; }
      send({ key, value: f.type === "checkbox" ? f.checked : f.type === "number" ? Number(f.value) : f.value },
        document.querySelector(`#fsList li[data-key="${key}"] .fs-label`).textContent);
    });
    $("fsList").addEventListener("click", (ev) => {
      const b = ev.target.closest("button"); if (!b) return;
      if (b.dataset.reset) send({ key: b.dataset.reset, reset: true }, "back to default");
      else if (b.dataset.pick) send({ key: b.dataset.key, value: JSON.parse(b.dataset.pick) }, b.textContent);
      else if (b.dataset.go) { close(); const pill = document.querySelector(`#pipelinePhasesBar .step-pill[data-step="${b.dataset.go}"]`); if (pill) pill.click(); }
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
