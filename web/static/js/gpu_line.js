// The line for the graphics card (scripts/studio_app/gpu_line_routes.py): the button in the header says what runs, its
// window lists what runs and what waits. Stop and Next for each.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let timer = 0, view = null, shown = "";
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; return n; };
  const took = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`);
  const open = () => $("gpuLineDlg").open;

  function row(r) {
    const li = el("li"), act = el("span");
    li.append(el("span", `${r.what}: ${r.stop ? "stopping" : r.state === "running" ? `running for ${took(r.seconds)}` : `waiting for ${took(r.seconds)}`}`));
    act.className = "gl-act";
    const button = (text, name, action) => {
      const b = el("button", text);
      b.type = "button"; b.className = "btn btn--ghost"; b.dataset.key = `${r.id} ${action}`;
      b.setAttribute("aria-label", `${name}: ${r.what}`); b.addEventListener("click", () => send(r.id, action));
      act.append(b);
    };
    if (r.state === "waiting" && !r.stop && view.rows.filter((x) => x.state === "waiting").length > 1) button("Next", "Do this next", "ahead");
    if (r.can_stop && !r.stop) button("Stop", "Stop", "stop");
    li.append(act);
    return li;
  }

  function draw(v) {
    view = v;
    const going = v.rows.filter((r) => r.state === "running"), waits = v.rows.length - going.length;
    const badge = $("gpuLineBtn"), text = `${v.warning ? "⚠ " : ""}Card: ${going.length ? going[0].what : "free"}${waits ? `, ${waits} waiting` : ""}`;
    if (badge.textContent !== text) badge.textContent = text;
    badge.title = v.warning || "What runs on the graphics card and what waits for it";
    if (!open()) return;
    const now = JSON.stringify(v);
    if (now === shown) return;
    shown = now;
    const key = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : "";
    $("glRows").replaceChildren(...v.rows.map(row));
    $("glNone").hidden = v.rows.length > 0;
    if ($("glWarn").textContent !== v.warning) $("glWarn").textContent = v.warning;
    $("glCard").textContent = v.total ? `${v.used} of ${v.total} GB in use. ${v.holds.length ? `Loaded: ${v.holds.join(", ")}.` : ""}` : "";
    if (key) { const b = [...$("glRows").querySelectorAll("button")].find((x) => x.dataset.key === key); (b || $("glClose")).focus(); }
  }

  async function read() {
    clearTimeout(timer);
    try { if (!document.hidden) draw(await api("/api/v2_gpu_line")); }
    catch (e) { if (open()) $("glMsg").textContent = e.message || String(e); }
    timer = setTimeout(read, open() ? 2000 : view && view.rows.length ? 5000 : 15000);
  }

  async function send(id, action) {
    try { const v = await api("/api/v2_gpu_line", { id, action }); draw(v); $("glMsg").textContent = v.said; }
    catch (e) { $("glMsg").textContent = e.message || String(e); }
  }

  function show() {
    $("glMsg").textContent = ""; shown = "";
    if (!open()) $("gpuLineDlg").showModal();
    return read();
  }

  function start() {
    $("gpuLineBtn").addEventListener("click", show);
    $("glClose").addEventListener("click", () => $("gpuLineDlg").close());
    document.addEventListener("visibilitychange", () => { if (!document.hidden) read(); });
    read();
  }
  window.GpuLine = { open: show, read };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
