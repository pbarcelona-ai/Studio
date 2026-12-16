// studio/marketing_hooks.js - Step 23's "Marketing hooks" card: three options each for the tagline, poster, thumbnail, YouTube title, teaser
// captions and posts, written by the local AI. "Use" keeps a line (as edited in its box) and the marketing kit then takes it.
// Uses api, runRenderJob and renderProgressText from core.js. Server: studio_app/marketing_hooks.py. studio_v2.js calls loadMarketingHooks.
(function () {
  const list = document.getElementById("v2HooksList"), go = document.getElementById("bV2Hooks");
  const stop = document.getElementById("bV2HooksStop"), status = document.getElementById("v2HooksStatus");
  if (!list || !go || !stop || !status) return;
  let slug = "", data = null, busy = false, cancel = null;

  const say = (text, isErr) => { status.textContent = text; status.style.color = isErr ? "var(--c-red)" : "var(--c-ok)"; };
  function el(tag, css, text) {
    const e = document.createElement(tag);
    if (css) e.style.cssText = css;
    if (text) e.textContent = text;
    return e;
  }
  function button(text, title, onClick) {
    const b = el("button", "padding:4px 10px;font-size:var(--text-xs)", text);
    b.type = "button";
    b.className = "btn btn--ghost";
    b.title = title;
    b.addEventListener("click", onClick);
    return b;
  }

  async function choose(kind, text, on, old) {
    const at = slug;
    try {
      const res = await api("/api/marketing_hooks_choose", { project: at, kind: kind.id, text, on, old: old || "" });
      if (at !== slug) return;
      data = { ...data, ...res };
      draw();
      say(on ? `✓ ${kind.label}: in use.` : `${kind.label}: no longer in use.`);
      const again = [...list.querySelectorAll("[data-kind]")].find(b => b.dataset.kind === kind.id && b.dataset.text === text);
      if (again) again.focus();                                // the rows were drawn anew
    } catch (e) { say(e.message || String(e), true); }
  }

  function row(kind, x, i) {
    const used = (data.chosen[kind.id] || []).includes(x.text);
    const li = el("li", `display:flex;gap:6px;flex-wrap:wrap;align-items:flex-start;padding:6px 8px;margin:0 0 4px;border-radius:6px;border:1px solid ${used ? "#10b981" : "#1e293b"}`);
    const box = el("textarea", "flex:1;min-width:200px;padding:5px 8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:4px;font-size:var(--text-xs);resize:vertical");
    box.rows = kind.id === "post" ? 3 : 1;
    box.maxLength = 300;
    box.value = x.text;
    box.setAttribute("aria-label", `${kind.label}, option ${i + 1}`);
    const use = button(used ? "✓ In use" : "Use", used ? "Stop using this line" : `Use this line${kind.use > 1 ? ` (up to ${kind.use})` : ""}`, () => {
      const text = box.value.trim().replace(/\s+/g, " ");
      if (text) choose(kind, text, !used); else say("The line is empty.", true);
    });
    use.dataset.kind = kind.id;
    use.dataset.text = x.text;
    use.setAttribute("aria-label", `${used ? "Stop using" : "Use"} ${kind.label} option ${i + 1}`);
    if (used) box.addEventListener("change", () => {           // a line in use is edited: the new words take its place
      const text = box.value.trim().replace(/\s+/g, " ");
      if (text && text !== x.text) choose(kind, text, true, x.text);
    });
    const copy = button("Copy", "Copy this line", async () => {
      try { await navigator.clipboard.writeText(box.value.trim()); say(`✓ Copied: ${kind.label}.`); }
      catch (e) { box.focus(); box.select(); say("Press Ctrl+C to copy the selected line.", true); }
    });
    copy.setAttribute("aria-label", `Copy ${kind.label} option ${i + 1}`);
    const about = [x.angle, x.why].filter(Boolean).join(": ");
    li.append(box, use, copy);
    if (about) li.append(el("small", "flex-basis:100%;color:#94a3b8;font-size:11px", about));
    if (x.was) li.append(el("small", "flex-basis:100%;color:#94a3b8;font-size:11px", `Rewritten from ${x.was}`));
    if (x.note) li.append(el("small", "flex-basis:100%;color:#fbbf24;font-size:11px", `Check: ${x.note}`));
    return li;
  }

  function draw() {
    list.textContent = "";
    const any = Object.values(data.options).some(v => v.length) || Object.values(data.chosen).some(v => v.length);
    go.textContent = any ? "✨ Write new hooks" : "✨ Write hooks";
    if (!any) return;
    data.kinds.forEach(kind => {
      const options = data.options[kind.id] || [];
      const mine = (data.chosen[kind.id] || []).filter(t => !options.some(x => x.text === t)).map(text => ({ text, angle: "Your pick" }));
      const box = el("div", "margin-top:12px");
      box.className = "v2-hook-kind";
      const head = el("div", "display:flex;gap:8px;align-items:center;margin-bottom:4px");
      const h = el("h4", "margin:0;font-size:var(--text-xs);color:#cbd5e1", kind.label + (kind.use > 1 ? ` (use up to ${kind.use})` : ""));
      const more = button("↻ 3 new", `Write three new options for ${kind.label}`, () => write([kind.id]));
      more.setAttribute("aria-label", more.title);
      more.disabled = busy;
      head.append(h, more);
      const ul = el("ul", "list-style:none;margin:0;padding:0");
      [...mine, ...options].forEach((x, i) => ul.append(row(kind, x, i)));
      box.append(head, ul);
      list.append(box);
    });
  }

  function setBusy(on) {
    busy = on;
    go.disabled = on;
    stop.hidden = !on;
    stop.style.display = on ? "" : "none";                     // .btn's display beats [hidden]
    if (data) draw();
  }

  async function write(kinds) {
    if (busy || !slug) { if (!slug) say("Open a project first.", true); return; }
    const at = slug;
    setBusy(true);
    say("Reading the first part of the screenplay…");
    try {
      const res = await window.runRenderJob("/api/marketing_hooks_write", { project: at, ...(kinds ? { kinds } : {}) },
        { onStart: c => { cancel = c; }, onProgress: p => { if (at === slug) say(window.renderProgressText(p)); } });
      if (at !== slug) return;
      data = { ...data, ...res };
      say(`✓ Written by ${res.model}. They are drafts: pick a line with Use, and edit it if you like.`
        + (res.short && res.short.length ? ` Fewer than three usable lines for: ${res.short.join(", ")}.` : ""));
    } catch (e) {
      if (at === slug) say(e.name === "RenderCancelled" ? "Stopped. The lines you had are kept." : e.message || String(e), e.name !== "RenderCancelled");
    } finally { cancel = null; setBusy(false); }
  }

  go.addEventListener("click", () => write());
  stop.addEventListener("click", () => { if (cancel) { cancel(); say("Stopping…"); } });

  window.loadMarketingHooks = async project => {
    if (project === slug && (busy || list.contains(document.activeElement))) return;      // leave a line being edited alone
    slug = String(project || "");
    const at = slug;
    if (!slug) return;
    try {
      const got = await api(`/api/marketing_hooks?project=${encodeURIComponent(at)}`);
      if (at !== slug) return;
      data = got;
      draw();
      if (!busy) say(got.reason || "", Boolean(got.reason));
    } catch (e) { if (at === slug) { data = null; list.textContent = ""; say(e.message || String(e), true); } }
  };
})();
