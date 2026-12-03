// studio/prompt_chat.js - the "Paste the chat's reply" boxes of Steps 13 and 18 (index.html: <details class="v2-chat-paste">).
// The llama.cpp chat button (step_apps.js) opens a chat that knows the film; the user pastes the model's reply here.
// Check sends it to POST /api/prompt_chat/apply with dry_run and lists what would change; Apply writes it (Step 13: the
// shots' composition / lighting / action; Step 18: the keyframe prompts) and reloads the step. Uses api from core.js.
(function () {
  function project() {
    if (typeof window.studioActiveProject === "function") {
      try { const s = window.studioActiveProject(); if (s) return String(s); } catch (e) {}
    }
    const sel = document.getElementById("proj");
    return sel && sel.value ? String(sel.value).trim() : "";
  }

  function short(v) {
    const t = typeof v === "string" ? v : Object.entries(v || {}).map(([k, x]) => `${k}: ${x}`).join(" | ");
    return t.length > 160 ? t.slice(0, 157) + "..." : t;
  }

  function setup(box) {
    const step = Number(box.dataset.step);
    const text = box.querySelector("textarea");
    const check = box.querySelector('[data-act="check"]');
    const apply = box.querySelector('[data-act="apply"]');
    const status = box.querySelector(".v2-chat-paste__status");
    const list = box.querySelector(".v2-chat-paste__list");
    let checked = "";

    function say(msg, err) {
      status.textContent = msg;
      status.classList.toggle("v2-chat-paste__status--err", !!err);
    }

    function show(res) {
      list.textContent = "";
      (res.applied || []).forEach(a => {
        const li = document.createElement("li");
        li.textContent = `${a.id}: ${short(a.after)}` + (a.note ? ` (${a.note})` : "");
        list.appendChild(li);
      });
      (res.skipped || []).forEach(s => {
        const li = document.createElement("li");
        li.className = "skip";
        li.textContent = `${s.id}: skipped (${s.why})`;
        list.appendChild(li);
      });
    }

    async function send(dryRun) {
      const slug = project();
      if (!slug) { say("Open a project first.", true); return null; }
      if (!text.value.trim()) { say("Paste the chat's reply first.", true); return null; }
      return api("/api/prompt_chat/apply", { project: slug, step, text: text.value, dry_run: dryRun });
    }

    text.addEventListener("input", () => { apply.disabled = true; checked = ""; });

    check.addEventListener("click", async () => {
      check.disabled = true;
      try {
        const res = await send(true);
        if (!res) return;
        show(res);
        const n = (res.applied || []).length, k = (res.skipped || []).length;
        say(n ? `${n} shot${n === 1 ? "" : "s"} would change${k ? `, ${k} skipped` : ""}. Press Apply to save.` : "No shot would change.", !n);
        apply.disabled = !n;
        apply.textContent = n ? `Apply to ${n} shot${n === 1 ? "" : "s"}` : "Apply";
        checked = n ? text.value : "";
      } catch (e) {
        list.textContent = "";
        say(`Could not read the reply: ${e.message || e}`, true);
      } finally { check.disabled = false; }
    });

    apply.addEventListener("click", async () => {
      if (!checked || checked !== text.value) { apply.disabled = true; return; }
      apply.disabled = true;
      try {
        const res = await send(false);
        if (!res) return;
        show(res);
        const n = (res.applied || []).length, k = (res.skipped || []).length;
        say(`Saved ${n} shot${n === 1 ? "" : "s"}${k ? `, ${k} skipped` : ""}.` + (step === 18 ? " Generate those keyframes again to use the new prompts." : ""), false);
        checked = "";
        if (typeof window.studioReloadStep === "function") window.studioReloadStep(step);
      } catch (e) {
        say(`Could not save: ${e.message || e}`, true);
      }
    });
  }

  function start() {
    if (typeof api !== "function") return;
    document.querySelectorAll(".v2-chat-paste[data-step]").forEach(setup);
  }

  window.studioPromptChat = { start };
  start();
})();
