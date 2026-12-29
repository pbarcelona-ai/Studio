// The pop-up of Make Full Film (scripts/studio_app/film_items.py): one item of a step, what was expected and received, its
// tries, every field it is made from, and what to do with it. It opens when a step ends with an error, and from any step.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const URL_ = "/api/v2_film_item", MOST = 5.5 * 1024 * 1024;       // a file must fit in one request of 8 MB
  let project = "", view = null, busy = false, making = 0, warned = false, leaving = false;

  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const say = (text, bad) => { const m = $("fiMsg"); m.textContent = text; m.className = bad ? "err" : ""; };
  const button = (text, act, name) => { const b = el("button", "btn btn--ghost", text); b.type = "button"; if (name) b.setAttribute("aria-label", name); b.addEventListener("click", act); return b; };
  const key = () => `filmItemClosed:${project}`;
  const boxes = () => [...$("fiFields").querySelectorAll("[data-field]")];
  const values = () => Object.fromEntries(boxes().filter((b) => b.value !== b.dataset.was).map((b) => [b.dataset.field, b.value]));
  const dirty = () => Object.keys(values()).length > 0 || $("fiNote").value !== $("fiNote").dataset.was;

  function media(kind, url, name) {
    if (kind === "picture") { const i = el("img"); i.src = url; i.alt = name; i.dataset.noSaveAs = "1"; return i; }
    const m = el(kind === "video" ? "video" : "audio"); m.src = url; m.controls = true; m.preload = "metadata"; m.setAttribute("aria-label", name);
    return m;
  }

  // ----- the tries: the one in the film now, and the earlier ones
  function tries(it) {
    const box = $("fiTries"); box.replaceChildren(el("legend", "", "Which one to use"));
    const all = [...it.tries.map((t) => ({ n: t.n, url: t.url, name: `Try ${t.n}` })), ...(it.now ? [{ n: 0, url: it.now, name: it.tries.length ? `Try ${it.tries.length + 1}, in the film now` : "In the film now" }] : [])];
    for (const t of all) {
      const card = el("div", "fi-try"), lb = el("label"), r = el("input");
      r.type = "radio"; r.name = "fiTry"; r.value = String(t.n); r.checked = t.n === 0;
      r.addEventListener("change", enable);
      lb.append(r, el("span", "", t.name)); card.append(media(it.media, t.url, `${it.title}, ${t.name}`), lb); box.append(card);
    }
    if (!all.length) box.append(el("p", "", "Nothing was made yet."));
    box.hidden = !it.media;
    $("fiUse").hidden = !it.tries.length;
  }
  const chosen = () => Number((document.querySelector('#fiTries input[name="fiTry"]:checked') || {}).value || 0);

  // ----- the fields
  function field(f, off) {
    const row = el("div", "fi-field"), id = `fi_${f.name}`, lb = el("label", "", f.label);
    lb.htmlFor = id;
    const b = el(f.kind === "area" ? "textarea" : f.kind === "select" ? "select" : "input");
    if (f.kind === "select") for (const o of f.options) { const x = el("option", "", o.label); x.value = o.id; b.append(x); }
    else if (f.kind === "number") { b.type = "number"; b.min = f.low; b.max = f.high; b.step = "0.05"; }
    else if (f.kind !== "area") b.type = "text";
    b.id = id; b.dataset.field = f.name; b.value = f.value; b.dataset.was = b.value; b.disabled = off;
    if (f.kind === "area") b.rows = Math.min(10, Math.max(2, Math.ceil(f.value.length / 70)));
    b.addEventListener("input", enable); b.addEventListener("change", enable);
    const head = el("div", "fi-label"); head.append(lb);
    if (f.yours) head.append(el("span", "fi-yours", "yours"));
    row.append(head, b);
    if (f.hint) { const h = el("p", "fi-hint", f.hint); h.id = `${id}_h`; b.setAttribute("aria-describedby", h.id); row.append(h); }
    const put = (text) => { b.value = text; enable(); b.focus(); };
    const more = el("div", "fi-more");
    if (f.name === "prompt" && view.item.suggested) more.append(button("Use QA's suggested text", () => put(view.item.suggested)));
    if (f.before !== undefined && f.before !== f.value && f.kind !== "select") more.append(button("Back to the text before", () => put(f.before), `${f.label}: back to the text before`));
    if (more.childElementCount && !off) row.append(more);
    return row;
  }

  // ----- the window
  function draw(v) {
    view = v; warned = leaving = false;
    const it = v.item, off = v.locked || v.running, bad = v.items.filter((i) => i.problem).length;
    $("fiTitle").textContent = `Step ${v.step} ${v.title}`;
    $("fiState").textContent = [v.label.toLowerCase(), v.items.length ? `${bad} of ${v.items.length} item${v.items.length > 1 ? "s" : ""} to look at` : "", v.locked ? "locked by you" : ""].filter(Boolean).join(" · ");
    const pick = $("fiItem"); pick.replaceChildren();
    for (const i of v.items) { const o = el("option", "", (i.problem ? "✗ " : "") + i.title); o.value = i.id; pick.append(o); }
    $("fiPick").hidden = !v.items.length;
    $("fiNone").hidden = !!it;
    $("fiBody").hidden = !it;
    if (it) {
      pick.value = it.id;
      const n = it.tries.length + (it.now ? 1 : 0);
      $("fiName").textContent = it.title + (n > 1 ? ` (tried ${n} times)` : "");
      const w = $("fiWhat"); w.replaceChildren();
      for (const p of it.problems) {
        const d = el("div", "fi-problem"); d.append(el("p", "", p.text + (p.accepted ? " (accepted by you)" : "")));
        if (p.expected || p.received) {
          const dl = el("dl");
          dl.append(el("dt", "", "Expected"), el("dd", "", p.expected || ""), el("dt", "", "Received"), el("dd", "", p.received || ""));
          d.append(dl);
        }
        w.append(d);
      }
      if (!it.problems.length) w.append(el("p", "", "No error was found on it."));
      if (it.from) w.append(el("p", "fi-hint", `From: ${it.from}`));
      const made = $("fiMade"); made.hidden = !(it.made || []).length; made.lastElementChild.replaceChildren(...(it.made || []).flatMap((m) => [el("dt", "", m.label), el("dd", "", m.text)]));
      tries(it);
      $("fiFields").replaceChildren(...it.fields.map((f) => field(f, off)));
      if (!it.fields.length) $("fiFields").append(el("p", "", "It has nothing to edit here: open the step to change it."));
      $("fiUploadBox").hidden = !it.can_upload; $("fiUploadText").textContent = it.media === "audio" ? "Use my own recording" : "Use my own picture";
      $("fiUpload").accept = it.media === "audio" ? "audio/*" : "image/png,image/jpeg,image/webp";
      $("fiReferBox").hidden = !it.can_refer;
      $("fiReference").replaceChildren(...(it.reference ? [media("picture", it.reference, `Your reference picture of ${it.title}`)] : []));
      $("fiNote").value = $("fiNote").dataset.was = it.note;
    }
    $("fiLeave").textContent = "Leave it out"; $("fiLeave").hidden = !it || !it.leave;
    $("fiTry").hidden = !it || !it.can_try;
    $("fiAccept").hidden = !it || !it.problems.some((p) => !p.accepted);
    $("fiStop").hidden = !v.running;
    enable();
  }
  function enable() {
    const off = busy || (view && (view.running || view.locked));
    for (const id of ["fiTry", "fiLeave", "fiSave", "fiGo", "fiUpload", "fiRefer", "fiNote"]) $(id).disabled = !!off;
    $("fiSave").disabled = !!off || !view.item || !dirty();
    $("fiUse").disabled = !!off || !chosen();
    $("fiAccept").disabled = busy || !!(view && view.running);
    $("fiItem").disabled = busy;
  }

  async function post(action, more) {
    const out = await api(URL_, { project, step: view.step, id: view.item ? view.item.id : "", action, ...more });
    if (out && out.error) throw new Error(out.error);
    return out;
  }
  async function act(doing, fn) {
    if (busy) return;
    busy = true; enable(); say(doing);
    try { await fn(); } catch (e) { say(e.message || String(e), true); } finally { busy = false; if (view) enable(); }
  }
  const words = () => ({ values: values(), ...($("fiNote").value !== $("fiNote").dataset.was ? { note: $("fiNote").value } : {}) });
  const reached = (v) => (v.reached && v.reached.length ? ` These steps were made from it and are looked at again: ${v.reached.join(", ")}.` : "");
  const load = async (step, id) => draw(await api(`${URL_}?project=${encodeURIComponent(project)}&step=${step}&id=${encodeURIComponent(id || "")}`));

  function redraw(v) {                                             // what was typed and is not saved yet is still there
    const typed = values(), id = view.item.id, note = $("fiNote").value; draw(v);
    if (!v.item || v.item.id !== id) return;
    for (const b of boxes()) if (typed[b.dataset.field] !== undefined) b.value = typed[b.dataset.field];
    $("fiNote").value = note; enable();
  }
  const save = () => act("Saving…", async () => { draw(await post("save", words())); say("Saved. What you wrote stays as you wrote it."); });
  const accept = () => act("…", async () => { redraw(await post("accept", { reason: $("fiNote").value, note: $("fiNote").value })); say("Accepted, until it is changed."); });
  const use = () => act("…", async () => { const v = await post("use", { n: chosen() }); redraw(v); say(`That one is in the film now.${reached(v)}`); });
  const again = () => act("Making it again…", async () => {
    const { step, item } = view, had = item.tries.length, job = await post("try", words());
    const mine = ++making; view.running = true; $("fiStop").hidden = false; enable();
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      if (mine !== making) return;
      const { job: rec } = await api(`/api/v2_render_job?id=${encodeURIComponent(job.job_id)}`);
      if (rec.status === "queued" || rec.status === "running") { say((rec.stage && rec.stage.text) || "Making it again…"); continue; }
      await load(step, job.id || item.id);
      if (rec.status === "done") say(view.item && view.item.tries.length > had ? "It was made again. The one before is kept: choose it above if you like it better." : "It was made.");
      else say(rec.status === "error" ? `Not made: ${rec.error}` : "Stopped. The one before is back.", rec.status === "error");
      return;
    }
  });
  function leave() {
    if (!leaving) { leaving = true; $("fiLeave").textContent = "Yes, leave it out"; say(`${view.item.leave} Press again to leave it out.`); return; }
    act("…", async () => { const name = view.item.title, v = await post("leave"); draw(v); say(`${name} is left out.${reached(v)}`); });
  }
  const goOn = () => act("Saving and checking…", async () => {
    const v = await post("ready", words()), text = reached(v), id = view.item && view.item.id;
    const other = v.items.find((i) => i.problem && i.id !== id && !(v.item && i.id === v.item.id));
    if (other) { await load(v.step, other.id); say(`Saved. ${other.title} also needs you.${text}`); return; }
    draw(v); shut();
    await window.v2LaunchFullFilm({ continueRun: true });
    if (window.FilmRun && window.FilmRun.tell) window.FilmRun.tell(`It goes on.${text}`);
  });
  const stop = () => { api("/api/v2_film_run", { project, action: "stop" }).then(() => say("Stopping…")).catch((e) => say(e.message || String(e), true)); };

  // ----- files
  const data = (blob) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] || ""); r.onerror = () => no(new Error("The file could not be read.")); r.readAsDataURL(blob); });
  async function fit(f) {
    if (f.size <= MOST) return f;
    if (!f.type.startsWith("image/")) throw new Error("The file is too large: at most 5.5 MB.");
    const im = await createImageBitmap(f), k = Math.min(1, 2560 / Math.max(im.width, im.height)), c = el("canvas");
    c.width = Math.round(im.width * k); c.height = Math.round(im.height * k); c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
    return new Promise((ok) => { c.toBlob(ok, "image/jpeg", 0.92); });
  }
  function file(input, action, said) {
    const f = input.files && input.files[0]; if (!f) return;
    act("Reading the file…", async () => {
      try {
        const v = await post(action, { data: await data(await fit(f)), name: f.name }); redraw(v);
        say(said + reached(v));
      } finally { input.value = ""; }
    });
  }

  // ----- open and close
  const same = (v) => JSON.stringify([v.step, v.items.filter((i) => i.problem).map((i) => i.id)]);
  async function open(slug, step, id, auto) {
    const dlg = $("filmItemDlg"); if (!dlg || (auto && dlg.open)) return;
    project = slug; making += 1;
    let v;
    try { v = await api(`${URL_}?project=${encodeURIComponent(slug)}&step=${step}&id=${encodeURIComponent(id || "")}`); } catch (e) { if (!auto) alert(e.message || e); return; }
    if (auto && localStorage.getItem(key()) === same(v)) return;      // closed by the user: it stays closed until something else is wrong
    say(""); draw(v);
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    dlg.scrollTop = 0; $("fiTitle").focus();
  }
  function shut() {
    if (view) localStorage.setItem(key(), same(view));
    making += 1;
    for (const m of $("filmItemDlg").querySelectorAll("audio,video")) m.pause();
    const dlg = $("filmItemDlg"); if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open");
  }
  function close() {
    if (view && view.item && dirty() && !warned) { warned = true; say("What you changed is not saved. Close again to drop it, or press Save.", true); return; }
    shut();
  }

  function init() {
    const dlg = $("filmItemDlg"); if (!dlg) return;
    const on = (id, fn) => $(id).addEventListener("click", fn);
    on("fiTry", again); on("fiAccept", accept); on("fiLeave", leave); on("fiSave", save); on("fiGo", goOn); on("fiStop", stop); on("fiUse", use); on("fiClose", close);
    on("fiOpen", () => {
      if (view.item && dirty() && !warned) { warned = true; say("What you changed is not saved. Press again to drop it, or press Save.", true); return; }
      const n = view.step; shut(); if (window.FilmRun) window.FilmRun.edit(n);
    });
    $("fiNote").addEventListener("input", enable);
    $("fiUpload").addEventListener("change", (e) => file(e.target, "upload", "Your own file is in the film now."));
    $("fiRefer").addEventListener("change", (e) => file(e.target, "reference", "Your reference picture is kept. Press Try this item again to draw from it."));
    $("fiItem").addEventListener("change", (e) => {
      if (dirty() && !warned) { warned = true; e.target.value = view.item.id; say("What you changed is not saved. Choose again to drop it, or press Save.", true); return; }
      act("…", async () => { await load(view.step, e.target.value); say(""); });
    });
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  }
  window.FilmItems = { open };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
