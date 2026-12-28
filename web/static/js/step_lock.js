"use strict";
/* The lock of a step (scripts/step_lock.py): once a step is approved, only the user changes it.
   - Under each step's title: whether it is locked, with Approve & lock, Unlock, What changed and Go back to approved.
   - A request that would have the AI rewrite a locked step is answered 423; the user is asked here, and only after a
     yes are those steps unlocked and the request sent again. */
window.V2StepLock = (() => {
  const pad = (n) => String(n).padStart(2, "0");
  const slugNow = () => { const p = document.getElementById("proj"); return (p && p.value) || ""; };
  const token = () => { const m = document.querySelector('meta[name="studio-token"]'); return (m && m.getAttribute("content")) || ""; };
  const send = window.fetch.bind(window);
  let state = { project: "", locks: {}, compare: [] };

  async function ask(url, body) {
    const headers = { "Content-Type": "application/json", "X-Studio-Token": token() };
    const r = await send(url, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }

  // every caller on the page goes through fetch, so the question is asked in one place
  window.fetch = async (url, opts) => {
    const r = await send(url, opts);
    if (r.status !== 423 || !opts || opts.method !== "POST" || typeof opts.body !== "string") return r;
    const said = await r.clone().json().catch(() => ({}));
    const steps = said.locked_steps || [];
    let project = "";
    try { project = JSON.parse(opts.body).project || slugNow(); } catch (_) { return r; }
    if (!steps.length || !project) return r;
    const one = steps.length === 1;
    if (!confirm(`${said.error}\n\nThis button would let the AI or another step rewrite ${one ? "it" : "them"}.\n\n`
      + `OK: unlock ${one ? "it" : "them"} and go on (approve again when you are happy with the result).\nCancel: leave everything as you approved it.`)) return r;
    for (const step of steps) await ask("/api/v2_step_lock", { project, step, locked: false });
    refresh();
    return send(url, opts);
  };

  function el(tag, props, ...kids) {
    const n = Object.assign(document.createElement(tag), props || {});
    n.append(...kids);
    return n;
  }
  const button = (text, title, run) => {
    const b = el("button", { type: "button", className: "btn btn--ghost", textContent: text, title });
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await run(); } catch (e) { alert(e.message || e); } finally { b.disabled = false; }
    });
    return b;
  };

  async function showChanges(step, box) {
    const old = box.querySelector(".step-lock__changes");
    if (old) { old.remove(); return; }
    const d = await ask(`/api/v2_step_changes?project=${encodeURIComponent(state.project)}&step=${step}`);
    const out = el("div", { className: "step-lock__changes" });
    if (!d.files.length) out.append(el("p", { textContent: "Nothing changed since you approved it." }));
    d.files.forEach((f) => {
      out.append(el("h4", { textContent: f.file }));
      f.removed.forEach((t) => out.append(el("p", { className: "step-lock__was", textContent: `was: ${t}` })));
      f.added.forEach((t) => out.append(el("p", { className: "step-lock__now", textContent: `now: ${t}` })));
    });
    box.append(out);
  }

  function draw() {
    document.querySelectorAll(".step-panel[data-step]").forEach((panel) => {
      const step = Number(panel.dataset.step), head = panel.querySelector(".step-zone-header");
      if (!step || !head) return;
      let box = panel.querySelector(".step-lock");
      if (!box) { box = el("div", { className: "step-lock" }); box.setAttribute("role", "status"); head.after(box); }
      box.hidden = !state.project;
      const lock = state.locks[step];
      box.classList.toggle("step-lock--on", Boolean(lock));
      const when = lock && lock.at ? ` on ${lock.at.replace("T", " at ").slice(0, 19)}` : "";
      box.replaceChildren(el("span", { className: "step-lock__say", textContent: lock
        ? `🔒 Approved${when}. Only you change this step: audits only suggest, and other steps and Make Full Film leave it alone. Your own edits keep it locked.`
        : "🔓 Not locked: audits, other steps and Make Full Film may change this step. Approve it to lock it." }));
      if (lock) {
        box.append(button("🔓 Unlock", "Let the AI and other steps change this step again", async () => {
          if (!confirm(`Unlock Step ${pad(step)}? Audits, other steps and Make Full Film may then change it again.`)) return;
          await ask("/api/v2_step_lock", { project: state.project, step, locked: false });
          await refresh();
        }));
      } else {
        box.append(button("🔒 Approve & lock", "Approve this step and stay here", async () => {
          if (window.v2ApproveStep) await window.v2ApproveStep(step);
          await refresh();
        }));
      }
      if (state.compare.includes(step)) {
        box.append(button("What changed", "Compare with the text you approved", () => showChanges(step, box)),
          button("↩ Go back to approved", "Put back the text you approved", async () => {
            if (!confirm(`Put Step ${pad(step)} back to the text you approved? What it says now is kept in the project's history.`)) return;
            const r = await ask("/api/v2_step_restore", { project: state.project, step });
            await refresh();
            alert(r.restored.length ? `Put back: ${r.restored.join(", ")}` : "It already is the text you approved.");
            document.querySelector(`.step-pill[data-step="${step}"]`)?.click();
          }));
      }
    });
    document.querySelectorAll(".step-pill[data-step]").forEach((p) => p.classList.toggle("step-locked", Boolean(state.locks[p.dataset.step])));
  }

  async function refresh() {
    const project = slugNow();
    let got = { locks: {}, compare: [] };
    if (project) {
      try { got = await ask(`/api/v2_step_locks?project=${encodeURIComponent(project)}`); }
      catch (e) { console.warn("step locks:", e); return; }
    }
    if (project !== slugNow()) return;                 // another project was opened meanwhile
    state = { project, locks: got.locks || {}, compare: got.compare || [] };
    draw();
  }

  document.addEventListener("change", (e) => { if (e.target && e.target.id === "proj") refresh(); });
  refresh();
  return { refresh };
})();
