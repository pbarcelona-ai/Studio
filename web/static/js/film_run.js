// The Make Full Film window, also File > Film Steps and Log (scripts/studio_app/film_run.py): what each of the 23 steps
// made, what is missing, and the running log. Pause, stop, change a step, continue, make a step again, accept it.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const EVERY = 3000;
  let project = "", view = null, since = 0, timer = 0, busy = false, log = [];
  const MEDIA = /\.(png|jpg|mp4|wav|srt)$/i;          // the kinds handler.py MEDIA serves
  const rows = new Map();                              // step -> its elements

  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const say = (text, bad) => { const m = $("frMsg"); m.textContent = text; m.className = bad ? "err" : ""; };
  const nn = (n) => String(n).padStart(2, "0");
  const took = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`);
  const button = (text, name, act, cls) => {
    const b = el("button", `btn ${cls || "btn--ghost"}`, text);
    b.type = "button"; b.setAttribute("aria-label", name); b.addEventListener("click", act);
    return b;
  };
  const list = (title, items, cls) => {
    const box = el("div", cls || "");
    box.append(el("h4", "", title));
    const ul = el("ul"); for (const i of items) { const li = el("li"); li.append(i); ul.append(li); }
    box.append(ul);
    return box;
  };

  async function send(body, said) {
    if (busy) return false;
    busy = true; say("…");
    try { draw(await api("/api/v2_film_run", { project, ...body })); say(said); await readLog(); plan(); return true; }
    catch (e) { say(e.message || String(e), true); return false; }
    finally { busy = false; }
  }

  // ----- one step
  function info(s) {
    const box = el("div", "fr-info");
    if (s.why) box.append(el("p", "", `${s.why[0].toUpperCase()}${s.why.slice(1)}.`));
    if (s.problems.length) box.append(list("Not made or needs you", s.problems.map((p) => p.text + (p.accepted ? " (accepted)" : "")), "fr-problems"));
    if ((s.mended || []).length) box.append(list("Made again and right now", s.mended.map((i) => i.replace(":", " "))));
    if (s.warnings.length) box.append(list("Warnings", s.warnings));
    if (s.products.length) {
      const d = el("details"); d.append(el("summary", "", `Made or changed: ${s.products.length} file${s.products.length > 1 ? "s" : ""}`));
      const ul = el("ul");
      for (const f of s.products) {
        const li = el("li"), name = f.split("/").slice(2).join("/");
        if (!MEDIA.test(f)) { li.append(name); ul.append(li); continue; }      // a text file has no address of its own
        const a = el("a", "", name);
        a.href = `/file/${encodeURIComponent(project)}/${f.split("/").map(encodeURIComponent).join("/")}`; a.target = "_blank"; a.rel = "noopener noreferrer";
        li.append(a); ul.append(li);
      }
      d.append(ul); box.append(d);
    }
    const used = s.used.settings ? s.used : s.used[nn(s.step)] || {};
    const sets = Object.entries(used.settings || {}), from = Object.keys(used.steps || {});
    if (sets.length || from.length) {
      const d = el("details"); d.append(el("summary", "", "Made from"));
      if (from.length) d.append(el("p", "", `Steps ${from.map((k) => k.replace("fx", " (effects)")).join(", ")}, as they were then.`));
      if (sets.length) d.append(list("Settings", sets.map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`)));
      box.append(d);
    }
    const act = el("div", "fr-actions"), name = `Step ${s.step}`, going = view.running;
    if (window.FilmItems) act.append(button(s.state === "error" ? "Look and fix" : "Look at its items", `Look at the items of ${name}`, () => window.FilmItems.open(project, s.step), s.state === "error" ? "btn--primary" : ""));
    act.append(button("Edit this step", `Edit ${name}`, () => { close(); go(s.step); }));
    if (!going) {
      if (s.state !== "waiting") act.append(button("Check", `Check ${name}`, () => send({ action: "check", step: s.step }, `${name} was checked.`)));
      if (!s.locked) {
        const redo = (part) => send({ action: "redo", step: s.step, ...(part ? { part } : {}), ...args() }, `${name} is being made again. What is there is kept, what is missing is made.`);
        act.append(button("Redo this step", `Redo ${name}`, () => redo()));
        if (s.step === 17) act.append(button("Redo the sound effects", "Redo the sound effects of Step 17", () => redo("effects")));
      }
    }
    box.append(act);
    if (s.state === "error" && !going) {
      const f = el("form", "fr-accept"), id = `frWhy${s.step}`, lb = el("label", "", "Why it is good enough (optional)"), i = el("input");
      lb.htmlFor = id; i.id = id; i.type = "text"; i.maxLength = 500;
      const b = el("button", "btn btn--secondary", "Accept as it is"); b.type = "submit"; b.setAttribute("aria-label", `Accept ${name} as it is`);
      f.append(lb, i, b);
      f.addEventListener("submit", (e) => { e.preventDefault(); send({ action: "accept", step: s.step, reason: i.value }, `${name} is accepted. Press Continue to go on.`); });
      box.append(f);
    }
    return box;
  }

  function row(s) {
    let r = rows.get(s.step);
    if (!r) {
      r = { box: el("details", "fr-step"), sum: el("summary"), info: el("div"), log: el("ol", "fr-lines"), was: "" };
      r.box.dataset.step = String(s.step);
      const t = el("h4", "", "Log of this step");
      r.box.append(r.sum, r.info, t, r.log);
      r.box.addEventListener("toggle", () => { if (r.box.open) lines(s.step); });
      rows.set(s.step, r); $("frSteps").append(r.box);
    }
    const now = JSON.stringify([s, view.running]);
    if (now === r.was) return;
    r.was = now;
    const open = s.problems.filter((p) => !p.accepted).length;
    const more = [open && s.state === "error" ? `${open} to look at` : "", s.warnings.length ? `${s.warnings.length} warning${s.warnings.length > 1 ? "s" : ""}` : "",
      s.try > 1 ? `try ${s.try}` : "", s.seconds >= 1 ? took(s.seconds) : ""].filter(Boolean).join(" · ");
    r.sum.replaceChildren(el("span", "fr-name", `${nn(s.step)} ${s.title}`), el("span", `fr-state fr-state--${s.state}`, s.label), el("span", "fr-more", more + (s.locked ? `${more ? " · " : ""}locked by you` : "")));
    r.info.replaceChildren(info(s));
  }

  function lines(step) {
    const r = rows.get(step); if (!r || !r.box.open) return;
    const mine = log.filter((x) => x.step === step).slice(-300);
    r.log.replaceChildren(...mine.map(line));
    if (!mine.length) r.log.append(el("li", "", "Nothing yet."));
  }

  // ----- the running log
  const line = (x) => {
    const li = el("li", `fr-line fr-line--${x.level}`);
    li.append(el("time", "", x.at.slice(5, 16).replace("T", " ")), el("span", "", x.step && !x.text.startsWith("Step ") ? `${nn(x.step)}  ${x.text}` : x.text));
    return li;
  };
  const wanted = (x) => {
    const step = $("frStep").value, what = $("frWhat").value;
    return (!step || x.step === Number(step)) && (what === "all" || x.level === "problem" || (what === "notes" && x.level === "note"));
  };
  function show(fresh) {
    const box = $("frLog"), down = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    if (!fresh) box.replaceChildren();
    const add = (fresh || log).filter(wanted).slice(-3000);
    const none = box.querySelector(".fr-none"); if (none && add.length) none.remove();
    box.append(...add.map(line));
    while (box.childElementCount > 3000) box.firstElementChild.remove();
    if (!box.childElementCount) box.append(el("li", "fr-none", "Nothing to show."));
    if (!fresh || down) box.scrollTop = box.scrollHeight;
  }
  async function readLog() {
    const of = project, d = await api(`/api/v2_film_run_log?project=${encodeURIComponent(of)}&since=${since}`);
    if (of !== project) return;
    if (d.next < since) log = [];                       // another log than before
    since = d.next;
    if (!d.rows.length) return;
    log.push(...d.rows);
    show(d.rows);
    for (const n of new Set(d.rows.map((x) => x.step))) lines(n);
  }

  function save() {
    const text = log.map((x) => `${x.at.replace("T", " ")}  ${x.step ? `Step ${nn(x.step)}` : "       "}  ${x.level === "problem" ? "PROBLEM" : x.level === "note" ? "WARNING" : "       "}  ${x.text}`).join("\r\n");
    const a = el("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" })); a.download = `${project} - film log.txt`;
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    say(`The log is saved as ${a.download}.`);
  }

  // ----- the window
  const args = () => (typeof window.v2FilmRunArgs === "function" ? window.v2FilmRunArgs() : {});
  const go = (n) => { const pill = document.querySelector(`#pipelinePhasesBar .step-pill[data-step="${n}"]`); if (pill) pill.click(); };

  function draw(v) {
    const ended = view && view.running && !v.running;
    view = v;
    for (const s of v.steps) row(s);
    const next = v.steps.find((s) => s.step === v.next_step), needs = v.steps.filter((s) => s.state === "error");
    const p = v.progress || {}, now = v.running && p.phase && p.phase !== "clip" && typeof window.renderProgressText === "function" ? ` · ${window.renderProgressText(p)}` : "";
    $("frStage").textContent = v.running ? (v.pausing ? "Pausing after what is being made now. " : "") + ((v.stage.text || "Starting…") + now)
      : !v.next_step ? "The film is done: every step passed."
        : needs.length ? `Waiting for you: ${needs.map((s) => `Step ${s.step} ${s.title}`).join(", ")}.`
          : v.started ? `Not running. It goes on at Step ${next.step} ${next.title}.` : "Not started.";
    const done = v.steps.filter((s) => s.state === "passed" || s.state === "accepted").length;
    $("frBar").value = done; $("frBar").setAttribute("aria-valuetext", `${done} of ${v.steps.length} steps done`);
    $("frPause").hidden = $("frStop").hidden = !v.running;
    $("frPause").disabled = v.pausing;
    $("frGo").hidden = v.running || !v.next_step;
    $("frGo").textContent = v.started ? "Continue" : "Make Full Film";
    $("frWatch").hidden = v.running || !!v.next_step;
    if (needs.length && !v.running && window.FilmItems && $("filmRunDlg").open) window.FilmItems.open(project, needs[0].step, "", true);      // not when the user closed it for these errors
    if (ended && needs.length) { const r = rows.get(needs[0].step); r.box.open = true; r.box.scrollIntoView({ block: "nearest" }); }
  }

  function plan() { clearTimeout(timer); if ($("filmRunDlg").open || (view && view.running)) timer = setTimeout(tick, view && view.running ? EVERY : EVERY * 5); }
  async function tick() {
    const of = project;
    try {
      const v = await api(`/api/v2_film_run?project=${encodeURIComponent(of)}`);
      const was = view && view.running;
      if (of === project && !busy) { draw(v); await readLog(); if ($("frMsg").dataset.lost) { delete $("frMsg").dataset.lost; say(""); } }
      if (was && !v.running && !$("filmRunDlg").open && v.steps.some((s) => s.state === "error") && ($("proj") || {}).value === of) await open(of);      // it waits for the user, who closed the window
    } catch (e) { $("frMsg").dataset.lost = "1"; say("Studio does not answer. Trying again…", true); }
    plan();
  }

  async function open(slug) {
    const dlg = $("filmRunDlg"); if (!dlg) return;
    const now = slug || (($("proj") || {}).value || "").trim();
    if (!now) { alert("Open a project first."); return; }
    if (now !== project) { project = now; since = 0; log = []; rows.clear(); $("frSteps").replaceChildren(); $("frLog").replaceChildren(); view = null; }
    say("");
    try { draw(await api(`/api/v2_film_run?project=${encodeURIComponent(project)}`)); await readLog(); } catch (e) { alert(e.message || e); return; }
    if (!$("frLog").childElementCount) show();
    $("frTitle").textContent = `Making the film: ${project}`;
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    $("frLog").scrollTop = $("frLog").scrollHeight;
    draw(view); plan();
  }
  function close() { const dlg = $("filmRunDlg"); if (typeof dlg.close === "function") dlg.close(); else { dlg.removeAttribute("open"); dlg.dispatchEvent(new Event("close")); } }

  function init() {
    const dlg = $("filmRunDlg"); if (!dlg) return;
    for (let n = 1; n <= 23; n++) { const o = el("option", "", `Step ${n}`); o.value = String(n); $("frStep").append(o); }
    $("frStep").addEventListener("change", () => show());
    $("frWhat").addEventListener("change", () => show());
    $("frClose").addEventListener("click", close);
    $("frSave").addEventListener("click", save);
    $("frPause").addEventListener("click", () => send({ action: "pause" }, "It pauses after the picture, clip or line it is making now."));
    $("frStop").addEventListener("click", () => send({ action: "stop" }, "Stopped. Everything made so far is kept."));
    $("frGo").addEventListener("click", () => { const first = !view.started; if (first) close(); window.v2LaunchFullFilm({ continueRun: !first }); });
    $("frWatch").addEventListener("click", () => { close(); go(23); });
    dlg.addEventListener("close", () => { plan(); const at = document.querySelector("#pipelinePhasesBar .step-pill.active"); if (at) at.click(); });   // the step shows what was made
  }
  window.FilmRun = { open, tell: (text) => say(text), edit: (n) => { close(); go(n); } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
