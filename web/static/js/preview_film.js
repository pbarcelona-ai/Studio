// The film before any clip is made (scripts/studio_app/preview_film.py): the keyframes with the voices, effects and music at the
// real timing. The shots' lengths can be changed here and the film previewed again.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id), URL_ = "/api/v2_preview";
  let slug = "", view = { shots: [] }, busy = false, watching = 0;
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; return n; };
  const say = (text, bad) => { const m = $("pvMsg"); m.textContent = text; m.className = bad ? "err" : ""; };
  const time = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
  const boxes = () => [...$("pvRows").querySelectorAll("input")];
  const changed = () => Object.fromEntries(boxes().filter((b) => b.value !== b.dataset.was).map((b) => [b.dataset.shot, b.value]));
  const answer = (out) => { if (out && out.error) throw new Error(out.error); return out; };
  const get = async () => answer(await api(`${URL_}?project=${encodeURIComponent(slug)}`));

  function row(s) {
    const tr = el("tr"), name = el("th", s.shot), at = el("td"), len = el("td"), box = el("input"), go = el("button", time(s.start));
    name.scope = "row";
    go.type = "button"; go.className = "btn btn--ghost"; go.setAttribute("aria-label", `Play from ${s.shot}, at ${time(s.start)}`);
    go.addEventListener("click", () => { const v = $("pvFilm"); if (!v.src) return; v.currentTime = s.start + 0.02; const p = v.play(); if (p && p.catch) p.catch(() => {}); });
    at.append(go);
    box.type = "number"; box.min = view.low; box.max = view.high; box.step = "0.1"; box.value = box.dataset.was = String(s.asked); box.dataset.shot = s.shot;
    if (s.own_length) box.dataset.own = "1";
    box.setAttribute("aria-label", `Seconds of ${s.shot}`); box.addEventListener("input", enable);
    len.append(box);
    const why = [s.own_length ? `its length is set in the timeline editor (Step 21): ${s.seconds} s` : s.seconds > s.asked + 0.005 ? `lasts ${s.seconds} s: its line needs it` : "",
      s.picture ? "" : "no keyframe yet", s.silent ? "its line is not recorded yet" : ""].filter(Boolean).join("; ");
    tr.append(name, at, len, el("td", why), el("td", s.action));
    return tr;
  }
  function draw(v) {
    const fresh = !!v.url && v.url !== view.url; view = v;
    $("pvRows").replaceChildren(...v.shots.map(row));
    const film = $("pvFilm"); film.hidden = !v.url;
    if (fresh || (v.url && !film.src)) film.src = v.url;
    if (!v.url) film.removeAttribute("src");
    $("pvTotal").textContent = `${v.shots.length} shots, ${time(v.total)} long.`;
    $("pvOld").hidden = !v.url || v.current; $("pvLocked").hidden = !v.locked;
    enable();
  }
  function enable() {
    const n = Object.keys(changed()).length;
    $("pvMake").disabled = busy || !view.shots.length;
    $("pvMake").textContent = n ? `Keep the ${n} new length${n > 1 ? "s" : ""} and preview` : view.url ? "Preview again" : "Make the preview";
    boxes().forEach((b) => { b.disabled = busy || view.locked || !!b.dataset.own; });
    $("pvStop").hidden = !busy;
  }
  async function make() {
    if (busy) return;
    const lengths = changed(), mine = ++watching;
    busy = true; enable(); say("Starting…");
    try {
      if (Object.keys(lengths).length) draw(answer(await api(URL_, { project: slug, action: "lengths", lengths })));
      const job = answer(await api(URL_, { project: slug, action: "make" }));
      $("pvStop").dataset.job = job.job_id;
      for (;;) {
        await new Promise((r) => setTimeout(r, 700));
        if (mine !== watching) return;
        const { job: rec } = await api(`/api/v2_render_job?id=${encodeURIComponent(job.job_id)}`);
        if (rec.status === "queued" || rec.status === "running") { say((rec.progress && rec.progress.label) || "Making the preview…"); continue; }
        if (rec.status !== "done") { say(rec.status === "error" ? `Not made: ${rec.error}` : "Stopped. The preview before is still there.", rec.status === "error"); break; }
        draw(await get());
        const no = rec.result.no_picture || [];
        say(`Made, ${time(rec.result.seconds)} long. No clip was made.${no.length ? ` Without a keyframe: ${no.join(", ")}.` : ""}`);
        break;
      }
    } catch (e) { say(e.message || String(e), true); } finally { if (mine === watching) { busy = false; enable(); } }
  }
  async function open() {
    slug = (($("proj") || {}).value || "").trim(); if (!slug) { alert("Open a film first."); return; }
    watching++; busy = false; say(""); view = { shots: [] }; $("pvFilm").removeAttribute("src");
    try { draw(await get()); } catch (e) { alert(e.message || e); return; }
    if (!$("previewDlg").open) $("previewDlg").showModal();
    $("pvTitle").focus();
  }
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-preview-film]").forEach((b) => b.addEventListener("click", open));
    $("pvMake").addEventListener("click", make);
    $("pvStop").addEventListener("click", () => api("/api/v2_render_job_cancel", { id: $("pvStop").dataset.job }).catch(() => {}));
    $("pvClose").addEventListener("click", () => $("previewDlg").close());
    $("previewDlg").addEventListener("close", () => $("pvFilm").pause());
  });
  window.PreviewFilm = { open };
})();
