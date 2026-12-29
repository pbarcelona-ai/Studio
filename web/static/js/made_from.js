// Keyframes and clips made with a picture that has changed since (scripts/studio_app/made_from.py). The button in the header is
// there when there are any; its window lists them, and the chosen ones are made again or kept as they are.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id), URL_ = "/api/v2_made_from";
  let slug = "", view = { items: [], running: false }, busy = false, watching = 0, timer = 0;
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; return n; };
  const project = () => (($("proj") || {}).value || "").trim();
  const say = (text, bad) => { const m = $("mfMsg"); m.textContent = text; m.className = bad ? "err" : ""; };
  const boxes = () => [...$("mfRows").querySelectorAll("input")];
  const chosen = () => boxes().filter((b) => b.checked).map((b) => b.value);
  const get = async () => { const v = await api(`${URL_}?project=${encodeURIComponent(slug)}`); if (v && v.error) throw new Error(v.error); return v; };

  function badge() {
    const n = view.items.length, b = $("madeFromBtn");
    b.hidden = !n; b.textContent = `${n} made with old pictures`;
  }
  function row(x) {
    const li = el("li"), lb = el("label"), box = el("input"), text = el("span");
    box.type = "checkbox"; box.value = x.id; box.disabled = !!x.no;
    box.addEventListener("change", () => {                            // a keyframe made again leaves its clip behind: both are chosen
      const clip = x.step === 18 && box.checked && boxes().find((b) => b.value === `clip:${x.shot}` && !b.disabled);
      if (clip) clip.checked = true;
      enable();
    });
    text.append(el("strong", `${x.step === 18 ? "Keyframe" : "Clip"} ${x.shot}${x.no ? ` (${x.no}: not made again)` : ""}`), el("small", x.why.join(", ")));
    const pic = el("img"); pic.alt = ""; if (x.picture) pic.src = x.picture; pic.loading = "lazy";
    lb.append(box, pic, text); li.append(lb);
    return li;
  }
  function draw(v) {
    const had = new Set(chosen()); view = v;
    $("mfRows").replaceChildren(...v.items.map(row));
    boxes().forEach((b) => { b.checked = had.has(b.value) && !b.disabled; });
    $("mfNone").hidden = v.items.length > 0; $("mfAllBox").hidden = !v.items.some((x) => !x.no);
    badge(); enable();
  }
  function enable() {
    const off = busy || view.running, n = chosen().length, can = boxes().filter((b) => !b.disabled).length;
    $("mfRedraw").disabled = $("mfKeep").disabled = off || !n;
    $("mfRedraw").textContent = n ? `Make the ${n} chosen again` : "Make the chosen again";
    $("mfAll").checked = can > 0 && n === can; $("mfAll").disabled = off;
    $("mfStop").hidden = !view.running;
  }
  async function send(action, doing) {
    if (busy) return null;
    busy = true; enable(); say(doing);
    try {
      const out = await api(URL_, { project: slug, action, ids: chosen() });
      if (out && out.error) throw new Error(out.error);
      return out;
    } catch (e) { say(e.message || String(e), true); return null; } finally { busy = false; enable(); }
  }
  async function redraw() {
    const job = await send("redraw", "Starting…"); if (!job) return;
    const mine = ++watching; view.running = true; enable();
    for (;;) {
      await new Promise((r) => setTimeout(r, 900));
      if (mine !== watching) return;
      const { job: rec } = await api(`/api/v2_render_job?id=${encodeURIComponent(job.job_id)}`);
      if (rec.status === "queued" || rec.status === "running") { say((rec.stage && rec.stage.text) || "Making them again…"); continue; }
      draw(await get());
      const res = rec.result || {}, bad = res.failed || [], wrong = res.wrong || [];
      if (rec.status !== "done") say(rec.status === "error" ? `Not made: ${rec.error}` : "Stopped. What was made is kept.", rec.status === "error");
      else say(`${(res.made || []).length} made again.${bad.length ? ` Not made: ${bad.map((f) => `${f.id.split(":")[1]} (${f.why})`).join("; ")}` : ""}${wrong.length ? ` The check found: ${wrong.map((f) => f.why).join("; ")}. Open the item to make it again or to keep it.` : ""}`, bad.length + wrong.length > 0);
      return;
    }
  }
  async function keep() { const v = await send("keep", "…"); if (v) { draw(v); say("Kept. They are listed again when a picture changes once more."); } }

  async function open() {
    slug = project(); if (!slug) return;
    say(""); boxes().forEach((b) => { b.checked = false; });
    try { draw(await get()); } catch (e) { alert(e.message || e); return; }
    if (!$("madeFromDlg").open) $("madeFromDlg").showModal();
    $("mfTitle").focus();
  }
  async function read() {                                             // only the count, unless the window is open
    const now = project();
    if (!now) { view = { items: [], running: false }; badge(); return; }
    if ($("madeFromDlg").open) { if (!busy && !view.running) draw(await get()); return; }
    slug = now;
    try { const v = await get(); if (now === project()) { view = v; badge(); } } catch { /* a film that is not there yet */ }
  }
  const soon = () => { clearTimeout(timer); timer = setTimeout(() => read().catch(() => {}), 1500); };

  function init() {
    if (!$("madeFromDlg")) return;
    const on = (id, fn) => $(id).addEventListener("click", fn);
    on("madeFromBtn", open); on("mfRedraw", redraw); on("mfKeep", keep); on("mfClose", () => $("madeFromDlg").close());
    on("mfStop", () => { api("/api/v2_film_run", { project: slug, action: "stop" }).then(() => say("Stopping…")).catch((e) => say(e.message || String(e), true)); });
    $("mfAll").addEventListener("change", (e) => { boxes().forEach((b) => { b.checked = e.target.checked && !b.disabled; }); enable(); });
    $("madeFromDlg").addEventListener("close", () => { watching += 1; soon(); });
    document.addEventListener("studio:media-changed", soon);
    if ($("proj")) $("proj").addEventListener("change", soon);
    soon();
  }
  window.MadeFrom = { open, read };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
