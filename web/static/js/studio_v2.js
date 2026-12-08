// studio_v2.js - Studio v2 Architecture: 23-Step Guided Pipeline + Creative Workbench,
// Strict Top-to-Bottom Flow (Zero Cards Below Approve), Direct Story Input Saving,
// Audio Redo, Storyline Drift Sync, Chapter Editing in Flow, and Autopilot Model Recommendations.

(function () {
  "use strict";

  // ===== COMPLETE 23-STEP GUIDED FLOW (same list as scripts/studio_app/step_numbers.py) =====
  const V2_STEPS = [
    // Phase 1: Story & Script
    { num: 1, id: "ingest", name: "01 Ingest", title: "Story Ingest & Source", phase: 1, phaseName: "Story & Script" },
    { num: 2, id: "chapters", name: "02 Chapters", title: "Check & Split Chapters", phase: 1, phaseName: "Story & Script" },
    { num: 3, id: "coverage", name: "03 Coverage", title: "Coverage & Logline", phase: 1, phaseName: "Story & Script" },
    { num: 4, id: "format", name: "04 Scope", title: "Format & Runtime Scope", phase: 1, phaseName: "Story & Script" },
    { num: 5, id: "structure", name: "05 Outline", title: "Story Outline & Beat Sheet", phase: 1, phaseName: "Story & Script" },
    { num: 6, id: "screenplay", name: "06 Script", title: "Screenplay Editor", phase: 1, phaseName: "Story & Script" },

    // Phase 2: Cast & World
    { num: 7, id: "look", name: "07 Style", title: "Art Direction & Style Recipe", phase: 2, phaseName: "Cast & World" },
    { num: 8, id: "continuity", name: "08 Continuity", title: "Continuity & World Rules", phase: 2, phaseName: "Cast & World" },
    { num: 9, id: "props", name: "09 Props", title: "Visual Props & Dynamic Backdrops", phase: 2, phaseName: "Cast & World" },
    { num: 10, id: "cast", name: "10 Cast", title: "Cast & Characters", phase: 2, phaseName: "Cast & World" },
    { num: 11, id: "lookdev", name: "11 Turnaround", title: "Look Development & Turnarounds", phase: 2, phaseName: "Cast & World" },
    { num: 12, id: "locations", name: "12 Static Sets", title: "Static Sets", phase: 2, phaseName: "Cast & World" },

    // Phase 3: Cinematography & Hardware
    { num: 13, id: "shots", name: "13 Shots", title: "Shot List & Cinematography", phase: 3, phaseName: "Camera & Compute" },
    { num: 14, id: "hardware", name: "14 Hardware", title: "Hardware & Where to Run", phase: 3, phaseName: "Camera & Compute" },

    // Phase 4: Audio & Voices
    { num: 15, id: "voices", name: "15 Voices", title: "Voice Casting & Dialects", phase: 4, phaseName: "Audio & Voices" },
    { num: 16, id: "dialogue", name: "16 Dialogue", title: "Spoken Dialogue Delivery", phase: 4, phaseName: "Audio & Voices" },
    { num: 17, id: "score", name: "17 Score & Foley", title: "Score & Foley Sound Design", phase: 4, phaseName: "Audio & Voices" },

    // Phase 5: Visuals & Motion
    { num: 18, id: "keyframes", name: "18 Keyframes", title: "Storyboard Keyframes", phase: 5, phaseName: "Visuals & Motion" },
    { num: 19, id: "video", name: "19 Video", title: "Motion & Video Synthesis", phase: 5, phaseName: "Visuals & Motion" },
    { num: 20, id: "polish", name: "20 Polish", title: "Lip-Sync & Polish", phase: 5, phaseName: "Visuals & Motion" },

    // Phase 6: Post & Premiere
    { num: 21, id: "timeline", name: "21 Timeline", title: "Sequence Timeline Assembly", phase: 6, phaseName: "Post & Premiere" },
    { num: 22, id: "mix", name: "22 Audio Mix", title: "Stem Audio Mix", phase: 6, phaseName: "Post & Premiere" },
    { num: 23, id: "premiere", name: "23 Premiere", title: "Premiere & Export", phase: 6, phaseName: "Post & Premiere" },
  ];

  let currentStep = 1;
  let activeProject = "";

  function $(id) {
    return document.getElementById(id);
  }

  const INSTALLABLE_ENGINES = [
    { key: "gemini-sdk", label: "Google Gemini SDK", pkgs: "google-genai", match: /google-genai|no module named ['"]?google\.genai/i },
    { key: "kokoro", label: "Kokoro-82M Neural TTS", pkgs: "kokoro, soundfile", match: /kokoro(?:-82m)?.*not installed|pip install kokoro|no module named ['"]?kokoro/i },
    { key: "huggingface", label: "Hugging Face Spaces Client", pkgs: "gradio_client, huggingface_hub", match: /gradio_client|huggingface_hub/i },
    { key: "pillow", label: "Pillow Image Library", pkgs: "pillow", match: /no module named ['"]?pil['"]?|pip install pillow/i },
  ];

  function showInstallApprovalModal(title, message) {
    return new Promise((resolve) => {
      const existing = $("v2InstallApprovalBackdrop");
      if (existing) existing.remove();

      const backdrop = document.createElement("div");
      backdrop.id = "v2InstallApprovalBackdrop";
      backdrop.style.cssText = "position:fixed;inset:0;background:rgba(2,6,23,0.78);backdrop-filter:blur(4px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";

      const box = document.createElement("div");
      box.style.cssText = "background:#0f172a;border:1px solid #334155;border-radius:12px;max-width:460px;width:100%;padding:20px;box-shadow:0 20px 50px rgba(0,0,0,0.6);color:#f8fafc;";

      const h = document.createElement("h3");
      h.style.cssText = "margin:0 0 8px;font-size:16px;color:#f59e0b;";
      h.textContent = title;

      const p = document.createElement("p");
      p.style.cssText = "margin:0 0 18px;font-size:13px;line-height:1.5;color:#cbd5e1;white-space:pre-line;";
      p.textContent = message;

      const row = document.createElement("div");
      row.style.cssText = "display:flex;justify-content:flex-end;gap:10px;";

      const btnCancel = document.createElement("button");
      btnCancel.type = "button";
      btnCancel.className = "btn btn--ghost";
      btnCancel.textContent = "Cancel";

      const btnOk = document.createElement("button");
      btnOk.type = "button";
      btnOk.className = "btn btn--primary";
      btnOk.textContent = "OK";

      const cleanup = (val) => {
        backdrop.remove();
        resolve(val);
      };
      btnCancel.addEventListener("click", () => cleanup(false));
      btnOk.addEventListener("click", () => cleanup(true));
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) cleanup(false);
      });

      row.appendChild(btnCancel);
      row.appendChild(btnOk);
      box.appendChild(h);
      box.appendChild(p);
      box.appendChild(row);
      backdrop.appendChild(box);
      document.body.appendChild(backdrop);
      btnOk.focus();
    });
  }

  async function requestInstallWithApproval(engineKey, label, pkgs) {
    const ok = await showInstallApprovalModal(
      `Install ${label}?`,
      `This feature requires ${label} (${pkgs}) in Studio's Python environment.\n\nClick OK to install it automatically now, or Cancel to skip.`
    );
    if (!ok) return false;
    await rawCallApi("/api/v2_install_engine", { engine: engineKey, approved: true });
    return true;
  }

  async function rawCallApi(url, body, signal) {
    if (!signal && typeof window.api === "function") {
      return window.api(url, body);
    }
    const token = (document.querySelector('meta[name="studio-token"]') || {}).content || "";
    const headers = { "Content-Type": "application/json" };
    if (token && token !== "__TOKEN__") headers["X-Studio-Token"] = token;
    const opts = body !== undefined ? {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      ...(signal ? { signal } : {})
    } : { method: "GET", headers, ...(signal ? { signal } : {}) };
    const r = await fetch(url, opts);
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || j.detail || j.message || r.statusText);
    return j;
  }

  // ===== ACTIVE GENERATION VISUAL FEEDBACK (BUTTON + CARD + FLOATING LIVE PILL) =====
  let _v2LastClickedBtn = null;
  let _v2ActivityTimer = null;
  let _v2ActiveTasks = 0;

  document.addEventListener("click", (e) => {
    const btn = e.target && e.target.closest ? e.target.closest("button") : null;
    if (btn) _v2LastClickedBtn = btn;
  }, true);

  function _ensureActivityPill() {
    let pill = $("v2GlobalActivityPill");
    if (!pill) {
      pill = document.createElement("div");
      pill.id = "v2GlobalActivityPill";
      pill.setAttribute("role", "status");
      pill.setAttribute("aria-live", "polite");
      const sp = document.createElement("span");
      sp.className = "v2-pill-spinner";
      const txt = document.createElement("span");
      txt.id = "v2GlobalActivityText";
      pill.appendChild(sp);
      pill.appendChild(txt);
      document.body.appendChild(pill);
    }
    return pill;
  }

  function startBusyFeedback(btn, cards, label) {
    const targetBtn = btn || _v2LastClickedBtn;
    const cardList = Array.isArray(cards)
      ? cards.filter(Boolean)
      : cards
        ? [cards]
        : (targetBtn && targetBtn.closest ? [targetBtn.closest(".v2-dlg-card, .deliverable-card, .direct-story-card")].filter(Boolean) : []);

    let origText = null;
    let origDisabled = false;
    if (targetBtn && !targetBtn.classList.contains("v2-busy-btn")) {
      origText = targetBtn.textContent;
      origDisabled = targetBtn.disabled;
      targetBtn.classList.add("v2-busy-btn");
      targetBtn.disabled = true;
    }
    cardList.forEach(c => c.classList.add("v2-busy-card"));

    _v2ActiveTasks++;
    const pill = _ensureActivityPill();
    const txtEl = $("v2GlobalActivityText");
    const startedAt = Date.now();
    const baseLabel = label || "Working…";
    const updatePill = () => {
      const secs = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      if (txtEl) txtEl.textContent = secs > 0 ? `${baseLabel} (${secs}s)` : baseLabel;
    };
    updatePill();
    pill.classList.add("visible");
    if (_v2ActivityTimer) clearInterval(_v2ActivityTimer);
    _v2ActivityTimer = setInterval(updatePill, 1000);

    return function stopBusyFeedback() {
      if (targetBtn && origText !== null) {
        targetBtn.classList.remove("v2-busy-btn");
        targetBtn.disabled = origDisabled;
        targetBtn.textContent = origText;
      }
      cardList.forEach(c => c.classList.remove("v2-busy-card"));
      _v2ActiveTasks = Math.max(0, _v2ActiveTasks - 1);
      if (_v2ActiveTasks === 0) {
        if (_v2ActivityTimer) { clearInterval(_v2ActivityTimer); _v2ActivityTimer = null; }
        pill.classList.remove("visible");
      }
    };
  }

  // ===== LIVE INLINE AI JOB PROGRESS WIDGET (REUSABLE ACROSS STEPS 03, 05, 07, 12, 13) =====
  const _v2JobWatchers = new Map();

  function _ensureV2JobProgressStyles() {
    if (document.getElementById("v2JobProgressStyles")) return;
    const st = document.createElement("style");
    st.id = "v2JobProgressStyles";
    st.textContent = `
      @keyframes v2JobPulse { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.45; transform: scale(0.85); } }
      @keyframes v2JobShimmer { 0% { background-position: 0% 0%; } 100% { background-position: 40px 0%; } }
      .v2-job-panel { margin-top: 10px; padding: 10px 12px; background: #070b12; border: 1px solid #263248; border-radius: 8px; display: flex; flex-direction: column; gap: 8px; }
      .v2-job-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
      .v2-job-dot { width: 8px; height: 8px; border-radius: 999px; background: #f59e0b; flex: 0 0 auto; animation: v2JobPulse 1.3s ease-in-out infinite; }
      .v2-job-dot.done { background: #10b981; animation: none; }
      .v2-job-dot.err { background: #ef4444; animation: none; }
      .v2-job-dot.stopped { background: #94a3b8; animation: none; }
      .v2-job-title { font-weight: 600; color: #f8fafc; flex: 1; min-width: 180px; }
      .v2-job-meta { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: #fbbf24; background: rgba(245,158,11,0.12); border: 1px solid rgba(245,158,11,0.32); padding: 2px 7px; border-radius: 999px; }
      .v2-job-meta.done { color: #6ee7b7; background: rgba(16,185,129,0.12); border-color: rgba(16,185,129,0.32); }
      .v2-job-meta.err { color: #fca5a5; background: rgba(239,68,68,0.12); border-color: rgba(239,68,68,0.35); }
      .v2-job-track { width: 100%; height: 8px; background: #111827; border-radius: 999px; overflow: hidden; border: 1px solid #1f2937; }
      .v2-job-fill { height: 100%; width: 10%; border-radius: 999px; transition: width 0.5s ease, background 0.3s ease; background: repeating-linear-gradient(-45deg, #f59e0b 0px, #f59e0b 10px, #fbbf24 10px, #fbbf24 20px); background-size: 40px 40px; animation: v2JobShimmer 1.1s linear infinite; }
      .v2-job-fill.done { background: #10b981; animation: none; }
      .v2-job-fill.err { background: #ef4444; animation: none; }
      .v2-job-fill.stopped { background: #64748b; animation: none; }
      .v2-job-log-card { margin-top: 14px; padding: 10px 12px; background: #070b12; border: 1px solid #263248; border-radius: 8px; display: flex; flex-direction: column; gap: 6px; }
      .v2-job-log-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 11px; color: #94a3b8; font-weight: 600; }
      .v2-job-log { margin: 0; padding: 8px 10px; background: #020617; color: #cbd5e1; border: 1px solid #1e293b; border-radius: 6px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; line-height: 1.45; max-height: 220px; overflow-y: auto; white-space: pre-wrap; word-break: break-word; }
    `;
    document.head.appendChild(st);
  }

  function _fmtElapsed(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  function _inferJobProgressPct(logText, elapsedSec, stepIdx, stepTotal) {
    const txt = String(logText || "");
    // Explicit percentage in log (e.g. "45%")
    const pctMatches = [...txt.matchAll(/(\d{1,3})\s*%/g)];
    if (pctMatches.length) {
      const last = parseInt(pctMatches[pctMatches.length - 1][1], 10);
      if (Number.isFinite(last) && last > 0 && last <= 99) return last;
    }
    // Explicit fraction (e.g. "scene 3/12", "round 2 of 3", "4 / 10")
    const fracMatches = [...txt.matchAll(/(?:scene|chapter|round|step|shot|pass|part)?\s*(\d{1,3})\s*(?:\/|of)\s*(\d{1,3})/gi)];
    for (let i = fracMatches.length - 1; i >= 0; i--) {
      const a = parseInt(fracMatches[i][1], 10);
      const b = parseInt(fracMatches[i][2], 10);
      if (b > 1 && a >= 0 && a <= b) {
        return Math.max(8, Math.min(95, Math.round((a / b) * 95)));
      }
    }
    if (stepTotal > 1 && stepIdx > 0) {
      return Math.max(10, Math.min(92, Math.round((stepIdx / stepTotal) * 90)));
    }
    // Smooth asymptotic estimate while AI is thinking (12% -> 92%)
    return Math.min(92, Math.max(10, Math.round(12 + 80 * (1 - Math.exp(-(elapsedSec || 0) / 50)))));
  }

  function watchV2JobProgress(cfg) {
    const key = cfg.key;
    const anchor = cfg.anchorEl || (cfg.buttonEl && cfg.buttonEl.closest(".direct-story-card"));
    if (!key || !anchor) return;
    _ensureV2JobProgressStyles();

    // Stop any previous watcher on this step key
    const prev = _v2JobWatchers.get(key);
    if (prev) {
      clearInterval(prev.tickTimer);
      clearTimeout(prev.pollTimer);
    }

    let panel = anchor.querySelector(`.v2-job-panel[data-job-key="${key}"]`);
    if (!panel) {
      panel = document.createElement("div");
      panel.className = "v2-job-panel";
      panel.dataset.jobKey = key;
      panel.innerHTML = `
        <div class="v2-job-head">
          <span class="v2-job-dot"></span>
          <span class="v2-job-title"></span>
          <span class="v2-job-meta">⏱ 00:00 · 10%</span>
          <button type="button" class="btn btn--ghost v2-job-stop" style="padding:2px 8px;font-size:11px;color:#f87171">⏹ Stop</button>
          <button type="button" class="btn btn--ghost v2-job-toggle" style="padding:2px 8px;font-size:11px">Hide Log</button>
          <button type="button" class="btn btn--ghost v2-job-close hidden" style="padding:2px 7px;font-size:11px" title="Dismiss">✕</button>
        </div>
        <div class="v2-job-track"><div class="v2-job-fill"></div></div>
      `;
      anchor.appendChild(panel);
    }
    panel.classList.remove("hidden");

    // Mount the live AI log window at the bottom of the respective step tab (inside .step-zone-workspace, above .step-zone-dock)
    const stepPanel = anchor.closest(".step-panel");
    const logHost = (stepPanel && stepPanel.querySelector(".step-zone-workspace")) || stepPanel || anchor;
    let logCard = logHost.querySelector(`.v2-job-log-card[data-job-key="${key}"]`);
    if (!logCard) {
      logCard = document.createElement("div");
      logCard.className = "v2-job-log-card";
      logCard.dataset.jobKey = key;
      logCard.innerHTML = `
        <div class="v2-job-log-head">
          <span>📟 Live AI Log Output</span>
          <span class="v2-job-log-status">Streaming…</span>
        </div>
        <pre class="v2-job-log">Starting AI worker…</pre>
      `;
      logHost.appendChild(logCard);
    } else {
      // Ensure the log window always sits at the very bottom of the step workspace
      logHost.appendChild(logCard);
    }
    logCard.classList.remove("hidden");

    const dotEl = panel.querySelector(".v2-job-dot");
    const titleEl = panel.querySelector(".v2-job-title");
    const metaEl = panel.querySelector(".v2-job-meta");
    const fillEl = panel.querySelector(".v2-job-fill");
    const logEl = logCard.querySelector(".v2-job-log");
    const logStatusEl = logCard.querySelector(".v2-job-log-status");
    const btnStop = panel.querySelector(".v2-job-stop");
    const btnToggle = panel.querySelector(".v2-job-toggle");
    const btnClose = panel.querySelector(".v2-job-close");

    dotEl.className = "v2-job-dot";
    metaEl.className = "v2-job-meta";
    fillEl.className = "v2-job-fill";
    fillEl.style.width = "10%";
    titleEl.textContent = cfg.title || "Running AI job…";
    if (logStatusEl) logStatusEl.textContent = "Streaming…";
    if (cfg.fresh !== false) logEl.textContent = "Starting AI worker…";
    btnToggle.textContent = "Hide Log";
    btnStop.classList.remove("hidden");
    btnStop.disabled = false;
    btnClose.classList.add("hidden");

    if (cfg.buttonEl) cfg.buttonEl.disabled = true;
    if (cfg.badgeEl) {
      cfg.badgeEl.textContent = "AI Working…";
      cfg.badgeEl.className = "status-badge status-badge--working";
    }

    const state = {
      active: true,
      since: 0,
      startedMs: Date.now(),
      lastStepIdx: 0,
      lastStepTotal: 1,
      hasLines: false,
      tickTimer: null,
      pollTimer: null,
    };
    _v2JobWatchers.set(key, state);

    btnToggle.onclick = () => {
      const hidden = logCard.classList.toggle("hidden");
      btnToggle.textContent = hidden ? "Show Log" : "Hide Log";
      if (!hidden) logCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    };
    btnClose.onclick = () => {
      panel.classList.add("hidden");
      logCard.classList.add("hidden");
    };
    btnStop.onclick = async () => {
      btnStop.disabled = true;
      titleEl.textContent = "Stopping AI job…";
      try { await callApi("/api/stop", {}); } catch (e) {}
    };

    const renderTimer = () => {
      if (!state.active) return;
      const elapsed = Math.max(0, (Date.now() - state.startedMs) / 1000);
      const pct = _inferJobProgressPct(state.hasLines ? logEl.textContent : "", elapsed, state.lastStepIdx, state.lastStepTotal);
      metaEl.textContent = `⏱ ${_fmtElapsed(elapsed)} · ${pct}%`;
      fillEl.style.width = `${pct}%`;
    };
    renderTimer();
    state.tickTimer = setInterval(renderTimer, 1000);

    const poll = async () => {
      if (!state.active) return;
      try {
        const r = await callApi(`/api/log?since=${state.since}`);
        if (!state.active) return;
        if (typeof r.elapsed_sec === "number" && r.elapsed_sec > 0) {
          state.startedMs = Date.now() - r.elapsed_sec * 1000;
        }
        state.lastStepIdx = Number(r.step_index || 0);
        state.lastStepTotal = Number(r.step_total || 1);
        if (r.current) {
          titleEl.textContent = r.current;
          if (cfg.statusEl) cfg.statusEl.textContent = `⏳ ${r.current}…`;
        }
        const newLines = Array.isArray(r.lines) ? r.lines.filter(x => x !== null && x !== undefined) : [];
        if (newLines.length) {
          const stick = logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 24;
          const chunk = newLines.join("\n");
          logEl.textContent = state.hasLines ? `${logEl.textContent}\n${chunk}` : chunk;
          state.hasLines = true;
          if (stick) logEl.scrollTop = logEl.scrollHeight;
        }
        if (typeof r.next === "number" && r.next > state.since) {
          state.since = r.next;
        }

        if (r.running) {
          renderTimer();
          state.pollTimer = setTimeout(poll, 1500);
          return;
        }

        // Job finished (or stopped / failed)
        state.active = false;
        clearInterval(state.tickTimer);
        clearTimeout(state.pollTimer);
        _v2JobWatchers.delete(key);

        const elapsed = typeof r.elapsed_sec === "number" && r.elapsed_sec > 0
          ? r.elapsed_sec
          : Math.max(0, (Date.now() - state.startedMs) / 1000);
        const stopped = String(r.status || "").toLowerCase() === "stopped" || logEl.textContent.includes("(stopped)");
        const failed = !stopped && ((typeof r.exit_code === "number" && r.exit_code !== 0) || /\n!!\s|^!!\s/.test(logEl.textContent));

        btnStop.classList.add("hidden");
        btnClose.classList.remove("hidden");
        if (cfg.buttonEl) cfg.buttonEl.disabled = false;

        if (stopped) {
          dotEl.className = "v2-job-dot stopped";
          metaEl.className = "v2-job-meta";
          metaEl.textContent = `⏹ Stopped · ${_fmtElapsed(elapsed)}`;
          fillEl.className = "v2-job-fill stopped";
          fillEl.style.width = "100%";
          titleEl.textContent = "Job stopped";
          if (logStatusEl) logStatusEl.textContent = `Stopped (${_fmtElapsed(elapsed)})`;
          if (cfg.statusEl) cfg.statusEl.textContent = `⏹ Stopped after ${_fmtElapsed(elapsed)}.`;
          if (cfg.badgeEl) {
            cfg.badgeEl.textContent = "Stopped";
            cfg.badgeEl.className = "status-badge status-badge--drift";
          }
        } else if (failed) {
          dotEl.className = "v2-job-dot err";
          metaEl.className = "v2-job-meta err";
          metaEl.textContent = `✗ Error · ${_fmtElapsed(elapsed)}`;
          fillEl.className = "v2-job-fill err";
          fillEl.style.width = "100%";
          titleEl.textContent = typeof r.exit_code === "number" ? `AI job exited with code ${r.exit_code}` : "AI job encountered an error";
          if (logStatusEl) logStatusEl.textContent = `Failed (${_fmtElapsed(elapsed)})`;
          if (cfg.statusEl) cfg.statusEl.textContent = "✗ AI job failed — check live log at the bottom of this tab.";
          if (cfg.badgeEl) {
            cfg.badgeEl.textContent = "Error";
            cfg.badgeEl.className = "status-badge status-badge--drift";
          }
        } else {
          dotEl.className = "v2-job-dot done";
          metaEl.className = "v2-job-meta done";
          metaEl.textContent = `✓ Done · ${_fmtElapsed(elapsed)} · 100%`;
          fillEl.className = "v2-job-fill done";
          fillEl.style.width = "100%";
          titleEl.textContent = `${cfg.doneTitle || "AI generation complete"} — reloaded automatically`;
          if (logStatusEl) logStatusEl.textContent = `Completed (${_fmtElapsed(elapsed)})`;
          if (typeof cfg.onComplete === "function") {
            try { await cfg.onComplete(); } catch (e) {}
          }
        }
      } catch (e) {
        if (state.active) {
          state.pollTimer = setTimeout(poll, 2500);
        }
      }
    };
    poll();
  }

  function _v2JobConfigForStep(stepNum) {
    if (stepNum === 3) {
      return {
        key: "step3_coverage",
        anchorEl: $("v2CovBuild") && $("v2CovBuild").closest(".direct-story-card"),
        buttonEl: $("v2CovBuild"),
        statusEl: $("v2CovMeta"),
        badgeEl: $("v2CovBadge"),
        title: "Analyzing book & generating coverage…",
        doneTitle: "Coverage & logline ready",
        scripts: ["read_it_in.py"],
        onComplete: () => loadV2Coverage(),
      };
    }
    if (stepNum === 5) {
      return {
        key: "step5_beats",
        anchorEl: $("v2BeatsBuild") && $("v2BeatsBuild").closest(".direct-story-card"),
        buttonEl: $("v2BeatsBuild"),
        statusEl: $("v2BeatsSummary"),
        badgeEl: $("v2BeatsBadge"),
        title: "Generating story breakdown & beat sheet…",
        doneTitle: "Story breakdown ready",
        scripts: ["read_it_in.py"],
        onComplete: () => loadV2StoryBreakdown(),
      };
    }
    if (stepNum === 8) {
      return {
        key: "step8_continuity",
        anchorEl: $("bV2ContGenerate") && $("bV2ContGenerate").closest(".direct-story-card"),
        buttonEl: $("bV2ContGenerate"),
        statusEl: $("v2ContBookStatus"),
        badgeEl: $("v2ContBadge"),
        title: "Writing continuity book from screenplay…",
        doneTitle: "Continuity book ready",
        scripts: ["continuity_book.py"],
        onComplete: () => loadV2Continuity(),
      };
    }
    if (stepNum === 12) {
      return {
        key: "step12_sets",
        anchorEl: $("bV2LocBuild") && $("bV2LocBuild").closest(".direct-story-card"),
        buttonEl: $("bV2LocBuild"),
        statusEl: $("v2LocSummary"),
        badgeEl: $("v2LocBadge"),
        title: "Extracting static sets from script…",
        doneTitle: "Static sets extracted",
        scripts: ["continuity_book.py"],
        onComplete: () => loadV2Locations(),
      };
    }
    if (stepNum === 13) {
      return {
        key: "step13_shots",
        anchorEl: $("bV2ShotsBuild") && $("bV2ShotsBuild").closest(".direct-story-card"),
        buttonEl: $("bV2ShotsBuild"),
        statusEl: $("v2ShotsSummary"),
        badgeEl: $("v2ShotsBadge"),
        title: "Writing director's breakdown & shot list…",
        doneTitle: "Shot list ready",
        scripts: ["shot_list.py"],
        onComplete: () => {
          if ($("bV2ShotsBuild")) $("bV2ShotsBuild").disabled = false;
          if ($("bV2ShotsSync")) $("bV2ShotsSync").disabled = false;
          loadV2ShotList();
        },
      };
    }
    return null;
  }

  async function resumeV2JobIfRunning(cfg) {
    if (!cfg || !cfg.key || _v2JobWatchers.has(cfg.key)) return;
    try {
      const r = await callApi("/api/log?since=0");
      if (!r || !r.running) return;
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      if (r.project && slug && r.project !== slug) return;
      const allowed = Array.isArray(cfg.scripts) ? cfg.scripts : [];
      if (allowed.length && r.script && !allowed.includes(r.script)) return;
      watchV2JobProgress({ ...cfg, fresh: false, title: r.current || cfg.title });
    } catch (e) {}
  }

  // ===== APP-WIDE "NEEDS ATTENTION" FLASHING ALERT HELPER (ANY STEP) =====
  function flagNeedsAttention(cardEl, reason) {
    if (!cardEl) return;
    cardEl.classList.add("v2-needs-attention");
    let banner = cardEl.querySelector(".v2-attention-banner");
    if (!banner) {
      banner = document.createElement("div");
      banner.className = "v2-attention-banner";
      banner.style.marginBottom = "6px";
      cardEl.insertBefore(banner, cardEl.firstChild);
    }
    banner.textContent = "⚠️ Needs Attention: " + (reason || "Please add a specific description");
  }

  function clearNeedsAttention(cardEl) {
    if (!cardEl) return;
    cardEl.classList.remove("v2-needs-attention");
    const banner = cardEl.querySelector(".v2-attention-banner");
    if (banner) banner.remove();
  }

  // ===== BI-DIRECTIONAL WORKFLOW SYNC QUEUE & PERSISTENT TOP BANNER =====
  let v2WorkflowState = { project: "", queue: { active: false, items: [] }, banner: { active: false } };
  let v2FurthestStep = 1;
  let v2BiDirCompleteTimer = null;
  let v2BiDirDismissed = false;
  let v2BiDirLastQueueSig = "";
  const V2_BIDIR_HELPER_KEY = "studio_bidir_helper_enabled";

  function isV2BiDirHelperEnabled() {
    try {
      return localStorage.getItem(V2_BIDIR_HELPER_KEY) === "true";
    } catch (_) {
      return false;
    }
  }

  window.setV2BiDirHelperEnabled = function (enabled) {
    try {
      localStorage.setItem(V2_BIDIR_HELPER_KEY, enabled ? "true" : "false");
    } catch (_) {}
    if (enabled) v2BiDirDismissed = false;
    tellServerBiDirHelper(enabled);
    renderV2BiDirBanner();
  };

  // The server keeps the same setting (upstream_policy.py): while the helper is off, a later step never rewrites an
  // earlier one. Sent on every switch and once when the page opens, so a server restart or another browser agrees.
  function tellServerBiDirHelper(enabled) {
    rawCallApi("/api/bidir_helper", { enabled: !!enabled }).catch(() => {});
  }
  setTimeout(() => tellServerBiDirHelper(isV2BiDirHelperEnabled()), 0);

  // Map every Studio tool/edit endpoint to its owning step so running tools or making edits
  // automatically updates the persistent bi-directional top banner.
  const V2_API_WORKFLOW_MAP = [
    [/\/api\/save_story|\/api\/v2_ingest_book/, { step: 1, label: "Updated story source", isEdit: true }],
    [/\/api\/chapters_save|\/api\/chapter_shots/, { step: 2, label: "Updated chapters", isEdit: true }],
    [/\/api\/readin|\/api\/read_it_in|\/api\/v2_coverage_save/, { step: 3, label: "Updated coverage", isEdit: true }],
    [/\/api\/v2_scope_save/, { step: 4, label: "Updated format & runtime scope", isEdit: true }],
    [/\/api\/v2_beats_save|\/api\/v2_story_breakdown|\/api\/adaptation/, { step: 5, label: "Updated story structure & beats", isEdit: true }],
    [/\/api\/v2_screenplay_save|\/api\/screenplay|\/api\/v2_humanize_script/, { step: 6, label: "Updated screenplay", isEdit: true }],
    [/\/api\/v2_continuity_save|\/api\/continuity_book|\/api\/continuity_bootstrap|\/api\/continuity_edit|\/api\/continuity_approve|\/api\/project_rules/, { step: 8, label: "Updated continuity book", isEdit: true }],
    [/\/api\/characters(?:\?|$)|\/api\/cast_lock|\/api\/v2_cast_save|\/api\/v2_cast_delete|\/api\/v2_character_ref_upload|\/api\/v2_character_identity_link|\/api\/v2_wardrobe_states_save|\/api\/v2_wardrobe_save|\/api\/character_token/, { step: 10, label: "Updated cast / wardrobe", isEdit: true, includeUpstream: true }],
    [/\/api\/global_params|\/api\/v2_style_apply/, { step: 7, label: "Updated visual style recipe", isEdit: true }],
    [/\/api\/v2_turnaround_render|\/api\/v2_turnaround_sheet|\/api\/v2_turnaround_restyle/, { step: 11, label: "Updated character turnaround", isEdit: true }],
    [/\/api\/v2_set_render|\/api\/v2_set_ref_upload|\/api\/v2_set_baseline|\/api\/v2_set_analyze_sync|\/api\/v2_set_save|\/api\/v2_set_view_save|\/api\/v2_set_order/, { step: 12, label: "Updated location / set plate", isEdit: true }],
    [/\/api\/shot_list|\/api\/shot_list_approve|\/api\/shot_edit|\/api\/v2_shots_save|\/api\/v2_shot_continuity_audit/, { step: 13, label: "Updated shot list", isEdit: true }],
    [/\/api\/v2_voice_cast_save|\/api\/redo_audio|\/api\/v2_voice_profile_apply/, { step: 15, label: "Updated voice casting", isEdit: true }],
    [/\/api\/v2_dialogue_render|\/api\/v2_dialogue_upload|\/api\/v2_dialogue_save|\/api\/v2_voice_baseline_set/, { step: 16, label: "Updated spoken dialogue", isEdit: true, includeUpstream: false }],
    [/\/api\/v2_sound_design_render|\/api\/v2_sound_design_save|\/api\/v2_sound_preset_save|\/api\/v2_sound_sfx_propagate/, { step: 17, label: "Updated score / foley SFX", isEdit: true, includeUpstream: false }],
    [/\/api\/v2_keyframe_render|\/api\/v2_keyframe_sync_prompts|\/api\/v2_keyframe_clone_edit|\/api\/v2_keyframe_mask_inpaint|\/api\/v2_keyframe_angle_shift|\/api\/v2_keyframe_hybrid_pass|\/api\/v2_keyframe_edit/, { step: 18, label: "Updated storyboard keyframe", isEdit: true, includeUpstream: false }],
    [/\/api\/v2_video_render|\/api\/v2_local_video_render|\/api\/gemini_omni_generate/, { step: 19, label: "Updated video clip", isEdit: true }],
    [/\/api\/v2_postprod_save|\/api\/v2_editing_style_analyze|\/api\/v2_code_drawn_render/, { step: 21, label: "Updated timeline sequence", isEdit: false }],
    [/\/api\/v2_audio_mix_render|\/api\/v2_lufs_normalize/, { step: 22, label: "Updated audio stem mix", isEdit: true }],
    [/\/api\/v2_export_make/, { step: 23, label: "Exported premiere video", isEdit: false }],
  ];

  function _activeBookSlug() {
    const selProj = $("proj");
    return (selProj && selProj.value) ? selProj.value.trim() : (activeProject || "");
  }

  function renderV2BiDirBanner(overrideBlockedMsg = "") {
    const el = $("v2BiDirBanner");
    if (!el) return;

    // Clear all previous step-pill attention & approve pulse states
    document.querySelectorAll(".step-pill.v2-needs-attention").forEach(p => p.classList.remove("v2-needs-attention"));
    document.querySelectorAll(".btn-step-next.v2-approve-pulse").forEach(b => b.classList.remove("v2-approve-pulse"));

    const q = (v2WorkflowState && v2WorkflowState.queue) || { active: false, items: [] };
    const items = Array.isArray(q.items) ? q.items : [];
    const pending = items.filter(it => it && it.status !== "done");
    if (!q.active || !pending.length) {
      if (!el.classList.contains("phase-completed")) {
        el.style.display = "none";
      }
      return;
    }

    // Highlight every pending step pill in the top phase navigation bar (always stays active).
    // BiDir Helper off: the pipeline only moves forward, so a step behind the current one is never flagged.
    const helperOn = isV2BiDirHelperEnabled();
    pending.forEach(it => {
      if (!helperOn && Number(it.step) < currentStep) return;
      const pill = document.querySelector(`.step-pill[data-step="${it.step}"]`);
      if (pill) pill.classList.add("v2-needs-attention");
    });

    const queueSig = `${q.origin_step || ""}|${q.reason || ""}|${items.map(it => it.step).join(",")}`;
    if (queueSig !== v2BiDirLastQueueSig) {
      v2BiDirLastQueueSig = queueSig;
      v2BiDirDismissed = false;
    }

    if (!isV2BiDirHelperEnabled() || (v2BiDirDismissed && !overrideBlockedMsg)) {
      if (!el.classList.contains("phase-completed")) {
        el.style.display = "none";
      }
      return;
    }

    const target = pending[0];
    const tStep = Number(target.step);
    const doneCount = items.length - pending.length;
    const originStep = Number(q.origin_step || tStep);
    const onTarget = currentStep === tStep;
    const phase = !onTarget ? "go_to_step" : (target.status === "needs_approve" ? "needs_approve" : "needs_run");

    el.className = "v2-bidir-banner phase-" + phase + (overrideBlockedMsg ? " is-blocked-flash" : "");
    el.style.display = "flex";
    el.textContent = "";

    const top = document.createElement("div");
    top.className = "v2-bidir-banner__top";

    const copy = document.createElement("div");
    copy.className = "v2-bidir-banner__copy";

    const headline = document.createElement("div");
    headline.className = "v2-bidir-banner__headline";
    const pill = document.createElement("span");
    pill.className = "v2-bidir-banner__pill";
    pill.textContent = `Sync ${doneCount + 1}/${items.length} · Return → Step ${String(originStep).padStart(2, "0")}`;
    const hText = document.createElement("span");
    if (phase === "needs_approve") {
      hText.textContent = `✅ Step ${String(tStep).padStart(2, "0")} (${target.title}) Completed — Click the Approval Button to Continue!`;
    } else if (phase === "needs_run") {
      hText.textContent = `⚡ Action Required on Step ${String(tStep).padStart(2, "0")}: ${target.title}`;
    } else {
      hText.textContent = `🔄 Bi-Directional Update Required — Go to Step ${String(tStep).padStart(2, "0")} (${target.title})`;
    }
    headline.appendChild(pill);
    headline.appendChild(hText);

    const inst = document.createElement("div");
    inst.className = "v2-bidir-banner__inst";
    if (overrideBlockedMsg) {
      inst.textContent = overrideBlockedMsg;
    } else if (phase === "needs_approve") {
      const nextAfter = pending[1];
      const nextDesc = nextAfter
        ? `Step ${String(nextAfter.step).padStart(2, "0")} (${nextAfter.title})`
        : `finish syncing and return to Step ${String(originStep).padStart(2, "0")}`;
      inst.textContent = `Tool run complete! Now click the "Approve & Next ➔" button at the bottom of Step ${String(tStep).padStart(2, "0")} to proceed to ${nextDesc}.`;
    } else if (phase === "needs_run") {
      inst.textContent = `${target.action}. When it finishes, this banner will prompt you to click the Approval button to move to the next step.`;
    } else {
      const reasonTxt = target.reason || q.change_summary || "a recent modification";
      const chainTxt = pending.map(it => `Step ${String(it.step).padStart(2, "0")} (${it.title})`).join(" ➔ ");
      inst.textContent = `Because of "${reasonTxt}", complete these steps in order: ${chainTxt}. Start now on Step ${String(tStep).padStart(2, "0")} (${target.action}), then click Approve & Next at each step.`;
    }

    copy.appendChild(headline);
    copy.appendChild(inst);

    const actions = document.createElement("div");
    actions.className = "v2-bidir-banner__actions";
    if (phase === "go_to_step") {
      const btnGo = document.createElement("button");
      btnGo.type = "button";
      btnGo.className = "btn btn--primary";
      btnGo.style.cssText = "padding:6px 13px;font-size:12px;font-weight:700;";
      btnGo.textContent = `⬅ Go to Step ${String(tStep).padStart(2, "0")} Now`;
      btnGo.addEventListener("click", () => activateStep(tStep));
      actions.appendChild(btnGo);
    } else if (phase === "needs_run") {
      const btnReviewed = document.createElement("button");
      btnReviewed.type = "button";
      btnReviewed.className = "btn btn--secondary";
      btnReviewed.style.cssText = "padding:6px 12px;font-size:12px;font-weight:600;";
      btnReviewed.textContent = "✓ Reviewed — No Changes Needed";
      btnReviewed.title = `Confirm you reviewed Step ${String(tStep).padStart(2, "0")} and no re-render is needed, unlocking Approve & Next.`;
      btnReviewed.addEventListener("click", async () => {
        const slug = _activeBookSlug();
        if (!slug) return;
        btnReviewed.disabled = true;
        await v2WorkflowMarkToolDone(slug, tStep, `Reviewed Step ${String(tStep).padStart(2, "0")} (no changes needed)`);
      });
      actions.appendChild(btnReviewed);
    } else if (phase === "needs_approve") {
      const activePanel = document.querySelector(`.step-panel[data-step="${currentStep}"]`);
      const nextBtn = activePanel ? activePanel.querySelector(".btn-step-next") : null;
      if (nextBtn) nextBtn.classList.add("v2-approve-pulse");
      const btnJumpApprove = document.createElement("button");
      btnJumpApprove.type = "button";
      btnJumpApprove.className = "btn btn--primary";
      btnJumpApprove.style.cssText = "padding:6px 13px;font-size:12px;font-weight:700;background:#10b981;border-color:#34d399;color:#022c22;";
      btnJumpApprove.textContent = "⬇ Jump to Approval Button";
      btnJumpApprove.addEventListener("click", () => {
        if (nextBtn) {
          nextBtn.scrollIntoView({ behavior: "smooth", block: "center" });
          nextBtn.focus();
        }
      });
      actions.appendChild(btnJumpApprove);
    }

    const btnDismiss = document.createElement("button");
    btnDismiss.type = "button";
    btnDismiss.className = "btn btn--ghost";
    btnDismiss.style.cssText = "padding:5px 10px;font-size:12px;color:#cbd5e1;";
    btnDismiss.textContent = "✕ Dismiss";
    btnDismiss.title = "Dismiss helper window (flashing steps remain; re-enable from View → Enable BiDir Helper)";
    btnDismiss.addEventListener("click", () => {
      v2BiDirDismissed = true;
      el.style.display = "none";
    });
    actions.appendChild(btnDismiss);

    top.appendChild(copy);
    top.appendChild(actions);
    el.appendChild(top);

    // Ordered step-by-step vertical catch-up pipeline (mirrors horizontal pipeline vertically)
    const strip = document.createElement("div");
    strip.className = "v2-bidir-steps";
    items.forEach((it, idx) => {
      const ch = document.createElement("button");
      ch.type = "button";
      const isCurTarget = it.step === tStep && it.status !== "done";
      ch.className = "v2-bidir-chip" +
        (it.status === "done" ? " is-done" : (isCurTarget ? (it.status === "needs_approve" ? " is-approve" : " is-active") : ""));
      const stepNum = String(it.step).padStart(2, "0");
      const lbl = document.createElement("span");
      lbl.className = "v2-bidir-chip__label";
      lbl.textContent = `${stepNum} ${it.short || it.title || ("Step " + stepNum)}`;
      const badge = document.createElement("span");
      badge.className = "v2-bidir-chip__badge";
      badge.textContent = it.status === "done" ? "✓" : (it.status === "needs_approve" ? "✔" : (isCurTarget ? "●" : "○"));
      ch.appendChild(lbl);
      ch.appendChild(badge);
      ch.title = `${it.title}: ${it.status === "done" ? "Completed & Approved" : (it.status === "needs_approve" ? "Tool done — click Approve & Next" : it.action)}`;
      ch.addEventListener("click", () => activateStep(Number(it.step)));
      strip.appendChild(ch);
      if (idx < items.length - 1) {
        const arr = document.createElement("span");
        arr.className = "v2-bidir-arrow";
        arr.setAttribute("aria-hidden", "true");
        arr.textContent = "↓";
        strip.appendChild(arr);
      }
    });
    el.appendChild(strip);
  }

  function showV2BiDirCompletedBanner(originStep) {
    if (!isV2BiDirHelperEnabled()) return;
    const el = $("v2BiDirBanner");
    if (!el) return;
    if (v2BiDirCompleteTimer) clearTimeout(v2BiDirCompleteTimer);
    el.className = "v2-bidir-banner phase-completed";
    el.style.display = "flex";
    el.textContent = "";
    const row = document.createElement("div");
    row.className = "v2-bidir-banner__top";
    const msg = document.createElement("div");
    msg.className = "v2-bidir-banner__headline";
    msg.textContent = `✅ Bi-Directional Sync Complete — All required steps were re-run & approved! You are back at Step ${String(originStep || currentStep).padStart(2, "0")}.`;
    const btnOk = document.createElement("button");
    btnOk.type = "button";
    btnOk.className = "btn btn--ghost";
    btnOk.style.cssText = "padding:4px 10px;font-size:11px;color:#ecfdf5;";
    btnOk.textContent = "Done";
    btnOk.addEventListener("click", () => {
      el.classList.remove("phase-completed");
      el.style.display = "none";
    });
    row.appendChild(msg);
    row.appendChild(btnOk);
    el.appendChild(row);
    v2BiDirCompleteTimer = setTimeout(() => {
      if (el.classList.contains("phase-completed")) {
        el.classList.remove("phase-completed");
        el.style.display = "none";
      }
    }, 7000);
  }

  async function loadV2WorkflowSync(slugOverride = "") {
    const slug = slugOverride || _activeBookSlug();
    if (!slug) {
      v2WorkflowState = { project: "", queue: { active: false, items: [] }, banner: { active: false } };
      renderV2BiDirBanner();
      return;
    }
    try {
      const res = await rawCallApi(`/api/v2_workflow_sync?project=${encodeURIComponent(slug)}&current_step=${currentStep}`);
      v2WorkflowState = {
        project: slug,
        queue: (res && res.queue) || { active: false, items: [] },
        banner: (res && res.banner) || { active: false },
      };
      renderV2BiDirBanner();
    } catch (e) {}
  }

  async function v2WorkflowRecordModification(slug, stepNum, summary, { includeUpstream = false, upstreamSteps = null, originStep = null, showPlanPopup = false } = {}) {
    if (!slug || !stepNum) return null;
    try {
      const prevPendingSteps = ((v2WorkflowState && v2WorkflowState.queue && v2WorkflowState.queue.items) || [])
        .filter(it => it && it.status !== "done")
        .map(it => Number(it.step))
        .join(",");
      const payload = {
        project: slug,
        action: "modify",
        step: stepNum,
        current_step: currentStep,
        summary: summary || `Modified Step ${String(stepNum).padStart(2, "0")}`,
        origin_step: originStep || Math.max(v2FurthestStep, currentStep, stepNum),
        include_upstream: Boolean(includeUpstream),
      };
      if (Array.isArray(upstreamSteps)) payload.upstream_steps = upstreamSteps;
      const res = await rawCallApi("/api/v2_workflow_sync_event", payload);
      if (res && res.queue) {
        v2WorkflowState = { project: slug, queue: res.queue, banner: res.banner || { active: false } };
        renderV2BiDirBanner();
        const newPending = (res.queue.items || []).filter(it => it && it.status !== "done");
        const newPendingSteps = newPending.map(it => Number(it.step)).join(",");
        if (isV2BiDirHelperEnabled() && showPlanPopup && newPending.length > 0 && newPendingSteps !== prevPendingSteps && Array.isArray(res.plan_lines) && res.plan_lines.length) {
          const firstStep = Number(newPending[0].step);
          const roadmap = res.plan_lines.join("\n");
          const goNow = await showInstallApprovalModal(
            `🔄 Bi-Directional Update Required (${newPending.length} Step${newPending.length === 1 ? "" : "s"})`,
            `Because you updated Step ${String(stepNum).padStart(2, "0")} (${summary || "change"}), complete these steps in order:\n\n${roadmap}\n\nClick OK to jump to Step ${String(firstStep).padStart(2, "0")} now, or Cancel to stay here (the top banner will stay pinned until all steps are completed & approved).`
          );
          if (goNow && firstStep && firstStep !== currentStep) {
            activateStep(firstStep);
          }
        }
      }
      return res;
    } catch (e) {
      return null;
    }
  }

  async function v2WorkflowMarkToolDone(slug, stepNum, toolLabel = "") {
    if (!slug || !stepNum) return;
    try {
      const res = await rawCallApi("/api/v2_workflow_sync_event", {
        project: slug,
        action: "tool_done",
        step: stepNum,
        current_step: currentStep,
        tool_label: toolLabel,
      });
      if (res && res.queue) {
        v2WorkflowState = { project: slug, queue: res.queue, banner: res.banner || { active: false } };
        renderV2BiDirBanner();
      }
    } catch (e) {}
  }

  // BiDir Helper off: Approve & Next is when this step's changes reach the later steps that use them (and this step
  // and every earlier step are done in the queue). Server: POST /api/v2_step_approved (upstream_policy_routes.py).
  async function approveV2StepForward(slug, stepNum) {
    try {
      const res = await rawCallApi("/api/v2_step_approved", { project: slug, step: stepNum });
      if (res && res.queue) v2WorkflowState = { project: slug, queue: res.queue, banner: { active: false } };
      _showV2SyncToast({ updated_steps: (res && res.updated_steps) || [], preserved: (res && res.preserved) || [],
                         held_back: (res && res.held_back) || [] });
      return res;
    } catch (e) {
      return null;
    }
  }

  async function handleV2ApproveNextClick() {
    const slug = _activeBookSlug();
    const q = (v2WorkflowState && v2WorkflowState.queue) || { active: false, items: [] };
    if (slug && !isV2BiDirHelperEnabled()) {
      const approvedStep = currentStep;
      await approveV2StepForward(slug, approvedStep);
      activateStep(approvedStep + 1);
      renderV2BiDirBanner();
      return;
    }
    if (slug && q.active) {
      try {
        const res = await rawCallApi("/api/v2_workflow_sync_event", {
          project: slug,
          action: "approve",
          step: currentStep,
          current_step: currentStep,
        });
        if (res && res.queue) {
          v2WorkflowState = { project: slug, queue: res.queue, banner: res.banner || { active: false } };
        }
        if (res && res.blocked_needs_run) {
          const reqItem = ((res.queue && res.queue.items) || []).find(it => Number(it.step) === Number(currentStep));
          const reqAction = (res.required_action || (reqItem && reqItem.action) || "").trim();
          const blockedMsg = reqAction
            ? `Action needed before approving Step ${String(currentStep).padStart(2, "0")}: ${reqAction} — or click "✓ Reviewed — No Changes Needed" in the BiDir Helper.`
            : `Complete the required update on Step ${String(currentStep).padStart(2, "0")} BEFORE clicking Approve & Next!`;
          renderV2BiDirBanner("⚠️ " + blockedMsg);
          const banner = $("v2BiDirBanner");
          if (banner && banner.style.display !== "none") {
            banner.scrollIntoView({ behavior: "smooth", block: "start" });
          } else {
            alert(blockedMsg);
          }
          return;
        }
        if (res && res.completed) {
          renderV2BiDirBanner();
          const retStep = Number(res.origin_step || (currentStep + 1));
          activateStep(retStep);
          showV2BiDirCompletedBanner(retStep);
          return;
        }
        if (res && res.advanced && res.next_step) {
          activateStep(Number(res.next_step));
          return;
        }
      } catch (e) {}
    }
    activateStep(currentStep + 1);
  }

  // ===== UPSTREAM FEEDBACK SYNC (LATER STEP -> EARLIER STEPS WITH FULL TRANSITIVE ROADMAP POPUP) =====
  async function proposeUpstreamSync({ project, kind, affectedStepNums, title, message, payload, onSynced }) {
    if (!project || !kind) return false;
    if (!isV2BiDirHelperEnabled()) return false;   // helper off: a later step never flags or changes an earlier one
    // Preview the FULL transitive chain (e.g. Step 18 -> Step 13 -> Step 08 -> Step 13 -> Step 18) BEFORE showing the popup!
    let previewLines = [];
    let allAffectedNums = Array.isArray(affectedStepNums) ? affectedStepNums.slice() : [];
    try {
      const prev = await rawCallApi("/api/v2_workflow_sync_event", {
        project,
        action: "preview",
        step: currentStep,
        current_step: currentStep,
        origin_step: currentStep,
        summary: title || `Modified Step ${String(currentStep).padStart(2, "0")}`,
        upstream_steps: affectedStepNums || [],
      });
      if (prev && Array.isArray(prev.plan_lines) && prev.plan_lines.length) {
        previewLines = prev.plan_lines;
      }
      if (prev && prev.queue && Array.isArray(prev.queue.items)) {
        allAffectedNums = prev.queue.items.map(it => Number(it.step)).filter(Boolean);
      }
    } catch (e) {}

    const pills = allAffectedNums
      .map(n => document.querySelector(`.step-pill[data-step="${n}"]`))
      .filter(Boolean);
    pills.forEach(p => p.classList.add("v2-needs-attention"));

    const roadmapBlock = previewLines.length
      ? `\n\nFull step-by-step action plan required:\n${previewLines.join("\n")}`
      : "";
    try {
      const ok = await showInstallApprovalModal(
        title || "🔄 Bi-Directional Update Required",
        message +
          roadmapBlock +
          "\n\nClick OK to sync upstream data and start this guided catch-up (or Cancel to leave these steps queued in the top banner for manual update)."
      );
      if (!ok) {
        await v2WorkflowRecordModification(project, currentStep, title || "Upstream change requires step update", {
          upstreamSteps: affectedStepNums || [],
          originStep: currentStep,
        });
        return false;
      }
      const res = await rawCallApi("/api/v2_sync_upstream", { project, kind, approved: true, payload });
      if (typeof onSynced === "function") onSynced(res);
      const qRes = await v2WorkflowRecordModification(project, currentStep, title || "Synced upstream change", {
        upstreamSteps: affectedStepNums || [],
        originStep: currentStep,
      });
      const firstPending = qRes && qRes.queue && (qRes.queue.items || []).find(it => it && it.status !== "done");
      if (firstPending && Number(firstPending.step) !== currentStep) {
        activateStep(Number(firstPending.step));
      }
      return true;
    } catch (e) {
      return false;
    } finally {
      pills.forEach(p => p.classList.remove("v2-needs-attention"));
      renderV2BiDirBanner();
    }
  }

  const BUSY_API_LABELS = [
    [/\/api\/v2_dialogue_render/, "Generating dialogue audio…"],
    [/\/api\/v2_sound_design_render/, "Generating Score / Foley audio…"],
    [/\/api\/v2_keyframe_render/, "Generating storyboard keyframe…"],
    [/\/api\/v2_keyframe_edit/, "Modifying keyframe aspect…"],
    [/\/api\/v2_turnaround_render/, "Generating character turnaround…"],
    [/\/api\/v2_audio_mix_render/, "Mixing master audio stems…"],
    [/\/api\/v2_export_make/, "Building export deliverable…"],
    [/\/api\/save_story/, "Saving & reading book into chapters…"],
    [/\/api\/v2_ingest_book/, "Reading book & splitting chapters…"],
    [/\/api\/gemini_omni_generate/, "Generating video via Gemini Omni 1.2 Flash…"],
    [/\/api\/v2_install_engine/, "Installing package into Studio…"],
    [/\/api\/v2_voice_baseline_set/, "Saving character voice baseline…"],
    [/\/api\/v2_voice_profile_apply/, "Applying voice profile across all scenes…"],
    [/\/api\/v2_dialogue_upload/, "Uploading custom audio take…"],
    [/\/api\/redo_audio/, "Updating voice cast & dialect…"],
    [/\/api\/shot_list/, "Generating shot list…"],
    [/\/api\/continuity_bootstrap/, "Building continuity book…"],
    [/\/api\/continuity/, "Generating continuity book…"],
    [/\/api\/readin/, "Analyzing story & beats…"],
    [/\/api\/run/, "Running studio pipeline step…"],
  ];

  let _v2SyncToastTimer = null;
  // Earlier steps a later step did not change because the BiDir Helper is off (upstream_policy.py), from any part of a reply
  function _heldBackOf(res) {
    const out = [];
    [res, res && res.sync_report, res && res.vision_sync, res && res.sync, res && res.bidirectional_sync].forEach((o) => {
      (o && Array.isArray(o.held_back) ? o.held_back : []).forEach((t) => { if (t && !out.includes(t)) out.push(String(t)); });
    });
    return out;
  }

  // Changes to later steps that wait until this step is approved (BiDir Helper off; upstream_policy.py "deferred")
  function _deferredOf(res) {
    const out = [];
    [res, res && res.sync_report, res && res.vision_sync, res && res.sync, res && res.bidirectional_sync].forEach((o) => {
      (o && Array.isArray(o.deferred) ? o.deferred : []).forEach((t) => { if (t && !out.includes(t)) out.push(String(t)); });
    });
    return out;
  }

  function _showV2SyncToast(report) {
    if (!report || typeof report !== "object") return;
    const steps = Array.isArray(report.updated_steps) ? report.updated_steps.filter(Boolean) : [];
    const preserved = Array.isArray(report.preserved) ? report.preserved.filter(Boolean) : [];
    const held = Array.isArray(report.held_back) ? report.held_back.filter(Boolean) : [];
    const waiting = Array.isArray(report.deferred) ? report.deferred.filter(Boolean) : [];
    if (!steps.length && !preserved.length && !held.length && !waiting.length) return;
    let el = document.getElementById("v2RealTimeSyncToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "v2RealTimeSyncToast";
      el.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:9999;max-width:440px;padding:10px 14px;border-radius:10px;background:#0f172a;border:1px solid rgba(16,185,129,0.55);box-shadow:0 10px 28px rgba(0,0,0,0.45);color:#e2e8f0;font-size:12px;line-height:1.45;transition:opacity 0.25s ease;";
      document.body.appendChild(el);
    }
    const parts = [];
    if (steps.length) parts.push(`<strong style="color:#34d399">🔄 Synced real-time:</strong> ${steps.join(" · ")}`);
    if (preserved.length) parts.push(`<span style="color:#94a3b8;font-size:11px">🔒 Preserved untouched: ${preserved.slice(0, 3).join(", ")}${preserved.length > 3 ? ` (+${preserved.length - 3} more)` : ""}</span>`);
    el.innerHTML = parts.join("<br>");
    if (held.length) {                       // text only: the notes name characters, sets and props
      if (parts.length) el.appendChild(document.createElement("br"));
      const h = document.createElement("span");
      h.style.cssText = "color:#fbbf24;font-size:11px";
      h.textContent = `⏸ Earlier steps left as they were (BiDir Helper off): ${held.slice(0, 3).join(" · ")}${held.length > 3 ? ` (+${held.length - 3} more)` : ""}`;
      el.appendChild(h);
    }
    if (waiting.length) {                    // text only, like the notes above
      if (el.childNodes.length) el.appendChild(document.createElement("br"));
      const w = document.createElement("span");
      w.style.cssText = "color:#93c5fd;font-size:11px";
      w.textContent = `⏳ Later steps update when you click Approve & Next: ${waiting.slice(0, 3).join(" · ")}${waiting.length > 3 ? ` (+${waiting.length - 3} more)` : ""}`;
      el.appendChild(w);
    }
    el.style.opacity = "1";
    el.style.display = "block";
    if (_v2SyncToastTimer) clearTimeout(_v2SyncToastTimer);
    _v2SyncToastTimer = setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => { if (el.style.opacity === "0") el.style.display = "none"; }, 260);
    }, 5200);
  }

  const _DEBUG_MEDIA_URL_RE = /\/api\/(?:v2_prop_backdrop_render|v2_keyframe_render|v2_turnaround_render|v2_set_render|v2_video_render|v2_clip_render|v2_cast_sheet_render|v2_shot_render|prompt_ref_generate|generate|run)(?:\?|$)/i;
  const _inlineDebugRegistry = new Set();

  function _isStudioDebugOn() {
    try { return localStorage.getItem("studio_debug_mode") === "true"; } catch (_) { return false; }
  }

  function _syncV2DebugTileVisibility() {
    const on = _isStudioDebugOn();
    document.body.classList.toggle("studio-debug-on", on);
    document.querySelectorAll(".v2-debug-card-wrap").forEach(el => {
      el.classList.toggle("debug-active", on);
    });
  }

  function attachInlineDebugPane({ card, mediaUrl, getBody, promptTextarea, onReload }) {
    if (!card || typeof getBody !== "function") return;
    card.classList.add("v2-debug-card-wrap");
    if (_isStudioDebugOn()) card.classList.add("debug-active");

    const pane = document.createElement("div");
    pane.className = "v2-inline-debug-pane";
    pane.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
        <strong style="font-size:11px;color:#38bdf8">🐛 Debug Payload</strong>
        <span class="v2-dbg-st status-badge" style="font-size:10px">Ready</span>
      </div>
      <div class="v2-dbg-ep" style="font-size:10px;color:#94a3b8;font-family:monospace;word-break:break-all"></div>
      <textarea class="v2-dbg-ta" rows="8" spellcheck="false" data-no-field-memory aria-label="Exact generation payload JSON" style="width:100%;padding:6px;background:#0b0f19;color:#e2e8f0;border:1px solid #334155;border-radius:5px;font-family:monospace;font-size:10.5px;line-height:1.35"></textarea>
      <div style="display:flex;gap:5px;flex-wrap:wrap">
        <button type="button" class="btn btn--primary v2-dbg-run" style="padding:3px 8px;font-size:10.5px">▶ Re-Generate from Edit</button>
        <button type="button" class="btn btn--secondary v2-dbg-srv" style="padding:3px 8px;font-size:10.5px" title="Show exact server-resolved prompt/negative/seed">🔄 Server Dispatch</button>
        <button type="button" class="btn btn--ghost v2-dbg-copy" style="padding:3px 8px;font-size:10.5px">📋</button>
      </div>
      <pre class="v2-dbg-srvbox" style="display:none;margin:0;padding:6px;background:#0b0f19;border:1px solid #1e293b;border-radius:5px;font-size:10px;color:#94a3b8;max-height:140px;overflow:auto;white-space:pre-wrap"></pre>
    `;

    const epEl = pane.querySelector(".v2-dbg-ep");
    const stEl = pane.querySelector(".v2-dbg-st");
    const ta = pane.querySelector(".v2-dbg-ta");
    const btnRun = pane.querySelector(".v2-dbg-run");
    const btnSrv = pane.querySelector(".v2-dbg-srv");
    const btnCopy = pane.querySelector(".v2-dbg-copy");
    const srvBox = pane.querySelector(".v2-dbg-srvbox");

    if (epEl) epEl.textContent = `POST ${mediaUrl}`;
    let userEditedJson = false;
    const syncFromCard = () => {
      if (userEditedJson) return;
      try { ta.value = JSON.stringify(getBody(), null, 2); } catch (_) {}
    };
    syncFromCard();
    ta.addEventListener("input", () => { userEditedJson = true; });
    if (promptTextarea) {
      promptTextarea.addEventListener("input", () => {
        userEditedJson = false;
        syncFromCard();
      });
    }

    const entry = {
      url: String(mediaUrl),
      getBody,
      onUpdate: (phase, body, detail) => {
        if (!document.body.contains(pane)) { _inlineDebugRegistry.delete(entry); return; }
        if (phase === "start") {
          ta.value = JSON.stringify(body || getBody(), null, 2);
          stEl.textContent = "⏳ Sending…";
          stEl.className = "v2-dbg-st status-badge status-badge--working";
        } else if (phase === "done") {
          stEl.textContent = `✓ ${(detail && detail.model) || "Done"}`;
          stEl.className = "v2-dbg-st status-badge status-badge--synced";
          if (_isStudioDebugOn()) {
            rawCallApi("/api/debug_media_payload").then((srv) => {
              if (srv && srv.payload && Object.keys(srv.payload).length) {
                srvBox.style.display = "block";
                srvBox.textContent = JSON.stringify(srv.payload, null, 2);
              }
            }).catch(() => {});
          }
        } else if (phase === "err") {
          stEl.textContent = "✕ Error";
          stEl.className = "v2-dbg-st status-badge status-badge--drift";
        }
      },
    };
    _inlineDebugRegistry.add(entry);

    btnRun.addEventListener("click", async () => {
      let nextBody = getBody();
      const raw = ta.value.trim();
      if (raw) {
        try { nextBody = JSON.parse(raw); } catch (_) { nextBody = { ...nextBody, prompt: raw }; }
      }
      if (promptTextarea && typeof nextBody.prompt === "string") {
        promptTextarea.value = nextBody.prompt;
      }
      btnRun.disabled = true;
      try {
        await callApi(mediaUrl, nextBody);
        if (typeof onReload === "function") await onReload();
      } catch (err) {
        stEl.textContent = "✕ " + (err.message || err);
        stEl.className = "v2-dbg-st status-badge status-badge--drift";
      } finally {
        btnRun.disabled = false;
      }
    });

    btnSrv.addEventListener("click", async () => {
      try {
        const srv = await rawCallApi("/api/debug_media_payload");
        srvBox.style.display = "block";
        srvBox.textContent = JSON.stringify((srv && srv.payload) || {}, null, 2);
      } catch (err) {
        srvBox.style.display = "block";
        srvBox.textContent = "Error: " + (err.message || err);
      }
    });

    btnCopy.addEventListener("click", () => {
      if (navigator.clipboard) navigator.clipboard.writeText(ta.value).catch(() => {});
    });

    if (promptTextarea && promptTextarea.parentNode) {
      const rowWrap = document.createElement("div");
      rowWrap.className = "v2-prompt-debug-row";
      promptTextarea.parentNode.insertBefore(rowWrap, promptTextarea);
      rowWrap.appendChild(promptTextarea);
      rowWrap.appendChild(pane);
    } else {
      card.appendChild(pane);
    }
  }

  function _captureDebugMediaCall(url, body, phase, detail) {
    if (body === undefined || !_DEBUG_MEDIA_URL_RE.test(String(url || ""))) return;
    _inlineDebugRegistry.forEach((entry) => {
      if (entry.url !== String(url)) return;
      const eb = entry.getBody ? entry.getBody() : {};
      const matchId = eb.id && body.id && eb.id === body.id;
      const matchShot = eb.shot_id && body.shot_id && eb.shot_id === body.shot_id;
      const matchName = eb.name && body.name && eb.name === body.name;
      const matchChar = eb.character && body.character && eb.character === body.character
        && (!eb.view || !body.view || eb.view === body.view)
        && (!eb.outfit_id || !body.outfit_id || eb.outfit_id === body.outfit_id);
      if (matchId || matchShot || matchName || matchChar || (!eb.id && !eb.shot_id && !eb.name && !eb.character)) {
        entry.onUpdate(phase, body, detail);
      }
    });
  }

  function initV2DebugMediaTile() {
    _syncV2DebugTileVisibility();
    const prevHook = window.setStudioDebugMode;
    window.setStudioDebugMode = (enabled) => {
      if (typeof prevHook === "function") prevHook(enabled);
      _syncV2DebugTileVisibility();
    };
  }

  // Every audit runs inside a log frame that shows its progress (audit_log.js); without it the audit just runs.
  function _v2AuditWithLog(host, title, fn) {
    const L = window.studioAuditLog;
    return (L && host) ? L.run(host, title, fn) : fn("");
  }

  // A model pack downloads in the background (the POST answers at once); follow GET /api/packs until it is in or stops.
  async function waitForPack(packId, onTick) {
    let idle = 0;
    for (;;) {
      await new Promise(res => setTimeout(res, 3000));
      let j;
      try { j = await callApi("/api/packs"); } catch (_e) { continue; }
      const list = Array.isArray(j && j.packs) ? j.packs : Object.values((j && j.packs) || {});
      const p = list.find(x => String(x.pack || x.id || "") === packId);
      if (!p || p.installed) return true;
      const job = j.downloads && j.downloads.job;
      if (p.downloading && job) { idle = 0; if (onTick) onTick(job); continue; }
      if (++idle >= 2) return false;
    }
  }

  // A Step 18 clip render as a background job: its steps show in statusEl ("S001-01: Denoising · step 3/8 ..."), and a
  // Cancel button beside it stops the render on the server. Rejects with an Error named "RenderCancelled" when cancelled.
  async function runV2ClipWithProgress(body, statusEl, prefix) {
    let cancelBtn = null;
    try {
      return await window.runRenderJob("/api/v2_video_render", body, {
        onStart: cancel => {
          if (!statusEl || !statusEl.parentNode) return;
          cancelBtn = document.createElement("button");
          cancelBtn.type = "button";
          cancelBtn.className = "btn btn--secondary";
          cancelBtn.textContent = "⏹ Cancel";
          cancelBtn.style.cssText = "margin-left:8px;min-height:40px";
          cancelBtn.addEventListener("click", () => { cancelBtn.disabled = true; cancelBtn.textContent = "Cancelling…"; cancel(); });
          statusEl.parentNode.insertBefore(cancelBtn, statusEl.nextSibling);
        },
        onProgress: prog => {
          if (statusEl && prog && prog.phase) statusEl.textContent = `${prefix}: ${window.renderProgressText(prog)}`;
        },
      });
    } finally {
      if (cancelBtn) cancelBtn.remove();
    }
  }

  async function callApi(url, body) {
    let stopBusy = null;
    _captureDebugMediaCall(url, body, "start");
    if (body !== undefined) {
      const hit = BUSY_API_LABELS.find(([re]) => re.test(url));
      if (hit) {
        stopBusy = startBusyFeedback(null, null, hit[1]);
      }
    }
    try {
      const res = await rawCallApi(url, body);
      _captureDebugMediaCall(url, body, "done", res);
      if (body !== undefined && res && (res.sync_report || _heldBackOf(res).length || _deferredOf(res).length)) {
        _showV2SyncToast(Object.assign({}, res.sync_report || {}, { held_back: _heldBackOf(res), deferred: _deferredOf(res) }));
      }
      if (body !== undefined && !url.includes("/api/v2_workflow_sync") && !url.includes("/api/v2_step_sync")) {
        const wfHit = V2_API_WORKFLOW_MAP.find(([re]) => re.test(url));
        const slugForWf = (body && (body.project || body.slug)) || _activeBookSlug();
        if (wfHit && slugForWf) {
          const meta = wfHit[1];
          // Top-priority bidirectional auto-refresh: cascade updates automatically to all upstream & downstream dependents
          rawCallApi("/api/v2_step_sync", {
            project: slugForWf,
            step: meta.step,
            force: false,
            bidirectional: true,
          }).then((syncRes) => {
            if (syncRes && typeof applyAiSyncStatusBadges === "function") {
              applyAiSyncStatusBadges(syncRes.ai_sync_required || {});
            }
            if (syncRes && Array.isArray(syncRes.ai_steps_needed) && syncRes.ai_steps_needed.length && typeof _showV2SyncToast === "function") {
              _showV2SyncToast({
                title: "⚠️ AI Sync Required for Dependent Steps",
                updated_steps: syncRes.ai_steps_needed.map(x => `${x.title}: ${x.reason}`),
              });
            }
            if (syncRes && Array.isArray(syncRes.synced_steps) && syncRes.synced_steps.includes(currentStep) && currentStep !== meta.step) {
              if (typeof reloadV2Step === "function") reloadV2Step(currentStep);
            }
          }).catch(() => {});
          const q = (v2WorkflowState && v2WorkflowState.queue) || { active: false, items: [] };
          const isPendingThisStep = Boolean(
            q.active && (q.items || []).some(it => it && Number(it.step) === meta.step && it.status !== "done")
          );
          if (isPendingThisStep) {
            v2WorkflowMarkToolDone(slugForWf, meta.step, meta.label);
          } else if (meta.isEdit) {
            v2WorkflowRecordModification(slugForWf, meta.step, meta.label, {
              includeUpstream: Boolean(meta.includeUpstream),
              showPlanPopup: true,
            });
          }
        }
      }
      return res;
    } catch (err) {
      _captureDebugMediaCall(url, body, "err", err);
      const msg = String((err && err.message) || err || "");
      if (url !== "/api/v2_install_engine") {
        const hit = INSTALLABLE_ENGINES.find(e => e.match.test(msg));
        if (hit) {
          if (stopBusy) { stopBusy(); stopBusy = null; }
          const installed = await requestInstallWithApproval(hit.key, hit.label, hit.pkgs);
          if (installed) {
            const retryRes = await rawCallApi(url, body);
            if (body !== undefined && retryRes && retryRes.sync_report) {
              _showV2SyncToast(retryRes.sync_report);
            }
            return retryRes;
          }
        }
      }
      throw err;
    } finally {
      if (stopBusy) stopBusy();
    }
  }

  // ===== DIRECT STORY INPUT BOX SAVING =====
  function initDirectStoryInput() {
    const btnSave = $("bSaveStory");
    const inputFn = $("storyFilename");
    const inputText = $("storyInputText");
    const statusMsg = $("storySaveStatus");
    const btnClear = $("bClearStory");
    if (btnClear && inputText) btnClear.addEventListener("click", () => { inputText.value = ""; });
    const btnApproveMaster = $("bApproveMaster");
    if (btnApproveMaster) btnApproveMaster.addEventListener("click", () => { alert("Film generation complete! All deliverables ready."); });

    const btnBuildPrompt = $("bBuildStoryPrompt");
    if (btnBuildPrompt && inputText) {
      btnBuildPrompt.addEventListener("click", async () => {
        const stEl = $("spbStatus");
        btnBuildPrompt.disabled = true;
        if (stEl) {
          stEl.style.display = "inline-block";
          stEl.className = "status-badge status-badge--working";
          stEl.textContent = "Building genre-aware story prompt…";
        }
        try {
          const o = typeof window.options === "function" ? window.options() : {};
          const res = await callApi("/api/build_story_prompt", {
            format: ($("spbFormat")?.value || "Short Film"),
            genre: ($("spbGenre")?.value || "Drama"),
            tone: ($("spbTone")?.value || "Cinematic & Grounded"),
            length: ($("spbLength")?.selectedOptions?.[0]?.textContent || $("spbLength")?.value || "Short Film (5 min)"),
            topic: ($("spbTopic")?.value || "").trim(),
            engine: o.engine || "claude",
            claude_model: o.claude_model,
          });
          if (res && res.story_text) {
            inputText.value = res.story_text;
            if (inputFn && (!inputFn.value.trim() || inputFn.value.trim() === "my_story.txt") && res.suggested_filename) {
              inputFn.value = res.suggested_filename;
            }
          }
          if (stEl) {
            stEl.className = "status-badge status-badge--synced";
            stEl.textContent = `✓ Built "${res?.title || "Story Prompt"}"`;
          }
        } catch (err) {
          if (stEl) {
            stEl.className = "status-badge status-badge--drift";
            stEl.textContent = "Could not build prompt: " + (err.message || err);
          }
        } finally {
          btnBuildPrompt.disabled = false;
        }
      });
    }

    ["spbFormat", "spbGenre", "spbTone"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) return;
        callApi("/api/v2_scope_save", {
          project: slug,
          story_format: ($("spbFormat")?.value || "").trim(),
          story_genre: ($("spbGenre")?.value || "").trim(),
          story_tone: ($("spbTone")?.value || "").trim(),
        }).catch(() => {});
      });
    });

    const spbLenEl = $("spbLength");
    if (spbLenEl) {
      spbLenEl.addEventListener("change", () => {
        const opt = spbLenEl.selectedOptions && spbLenEl.selectedOptions[0];
        const mins = opt && opt.dataset ? parseFloat(opt.dataset.minutes || "0") : 0;
        if ($("v2Duration") && Array.from($("v2Duration").options).some((o) => o.value === spbLenEl.value)) {
          $("v2Duration").value = spbLenEl.value;
        }
        if (mins > 0 && $("v2CustomMinutes")) {
          $("v2CustomMinutes").value = String(mins);
          if (typeof updateV2ScopeEstimate === "function") updateV2ScopeEstimate();
        }
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (slug && mins > 0) {
          callApi("/api/v2_scope_save", { project: slug, target_minutes: mins }).catch(() => {});
        }
      });
    }

    if (!btnSave || !inputFn || !inputText) return;

    btnSave.addEventListener("click", async () => {
      const text = inputText.value.trim();
      let filename = inputFn.value.trim();

      if (!text) {
        alert("Please enter or paste your story text first.");
        inputText.focus();
        return;
      }

      if (!filename) {
        filename = prompt("Enter a filename for your story (saved to books/<filename>.txt):", "my_story.txt") || "";
        filename = filename.trim();
        if (!filename) return;
        inputFn.value = filename;
      }

      btnSave.disabled = true;
      if (statusMsg) {
        statusMsg.textContent = "Saving story to books/" + filename + "…";
        statusMsg.className = "status-badge status-badge--working";
      }

      try {
        const res = await callApi("/api/save_story", { filename, text });
        if (statusMsg) {
          statusMsg.textContent = `✓ Saved & read books/${res.filename} (${res.chapters || 1} chapter(s))`;
          statusMsg.className = "status-badge status-badge--synced";
        }

        // Auto-refresh the book dropdown with the exact ingested project slug
        const selProj = $("proj");
        if (selProj) {
          const optSlug = res.slug || res.filename.replace(/\.[^/.]+$/, "").toLowerCase().replace(/[^a-z0-9]+/g, "_");
          let found = false;
          for (let i = 0; i < selProj.options.length; i++) {
            if (selProj.options[i].value === optSlug) {
              selProj.selectedIndex = i;
              found = true;
              break;
            }
          }
          if (!found) {
            const opt = document.createElement("option");
            opt.value = optSlug;
            opt.text = res.filename;
            opt.selected = true;
            selProj.add(opt);
          }
          selProj.dispatchEvent(new Event("change"));
        }
        if (typeof window.loadChapters === "function") {
          try { window.loadChapters(); } catch (e) {}
        }
      } catch (err) {
        if (statusMsg) {
          statusMsg.textContent = "Error saving story: " + err.message;
          statusMsg.className = "status-badge status-badge--drift";
        }
        alert("Could not save story: " + err.message);
      } finally {
        btnSave.disabled = false;
      }
    });

    // Also auto-ingest when a book file (.pdf, .epub, .docx, .txt) is picked in Step 01
    const fileInput = $("file");
    if (fileInput) {
      fileInput.addEventListener("change", async () => {
        const f = fileInput.files && fileInput.files[0];
        if (!f) return;
        const stopBusy = startBusyFeedback(null, fileInput.closest(".card"), `Uploading & reading ${f.name}…`);
        if (statusMsg) {
          statusMsg.textContent = `Uploading & reading ${f.name}…`;
          statusMsg.className = "status-badge status-badge--working";
        }
        try {
          const token = (document.querySelector('meta[name="studio-token"]') || {}).content || "";
          const headers = {};
          if (token && token !== "__TOKEN__") headers["X-Studio-Token"] = token;
          const upResp = await fetch(`/api/upload?filename=${encodeURIComponent(f.name)}`, {
            method: "POST",
            headers,
            body: f,
          });
          const upJson = await upResp.json().catch(() => ({}));
          if (!upResp.ok) throw new Error(upJson.error || upResp.statusText);
          const uploadedName = upJson.filename || upJson.saved || upJson.name || f.name;
          const ing = await callApi("/api/v2_ingest_book", { filename: uploadedName });
          const selProj = $("proj");
          if (selProj && ing.slug) {
            let found = false;
            for (let i = 0; i < selProj.options.length; i++) {
              if (selProj.options[i].value === ing.slug) { selProj.selectedIndex = i; found = true; break; }
            }
            if (!found) {
              const opt = document.createElement("option");
              opt.value = ing.slug;
              opt.text = uploadedName;
              opt.selected = true;
              selProj.add(opt);
            }
            selProj.dispatchEvent(new Event("change"));
          }
          if (typeof window.loadChapters === "function") {
            try { window.loadChapters(); } catch (e) {}
          }
          if (statusMsg) {
            statusMsg.textContent = ing.kind === "script"
              ? `✓ Imported script "${uploadedName}" into Step 06 & backfilled Steps 01–05 (${ing.scenes || 0} scene(s))`
              : `✓ Ingested "${uploadedName}" (${ing.chapters || 1} chapter(s) ready)`;
            statusMsg.className = "status-badge status-badge--synced";
          }
        } catch (err) {
          if (statusMsg) {
            statusMsg.textContent = "Ingest error: " + (err.message || err);
            statusMsg.className = "status-badge status-badge--drift";
          }
        } finally {
          stopBusy();
        }
      });
    }

    // Step 02: Manual "Read Book & Split Chapters" button for any unread book
    const btnIngest = $("bV2IngestBook");
    if (btnIngest) {
      btnIngest.addEventListener("click", async () => {
        const slug = ($("proj")?.value || "").trim() || activeProject || "";
        if (!slug) { alert("Select or upload a book in Step 01 first."); return; }
        const note = $("chapNote");
        if (note) note.textContent = `Reading & splitting chapters for "${slug}"…`;
        try {
          const res = await callApi("/api/v2_ingest_book", { project: slug });
          if (note) note.textContent = `✓ Read "${res.source || slug}" (${res.chapters || 1} chapter(s)).`;
          if (typeof window.loadChapters === "function") window.loadChapters({ slug });
          if (v2WorkflowState && v2WorkflowState.queue && v2WorkflowState.queue.active) {
            await v2WorkflowMarkToolDone(slug, 2, "Read & split chapters");
          }
        } catch (err) {
          if (note) note.textContent = "Could not read book: " + (err.message || err);
        }
      });
    }

    // Step 01: One-Click Autopilot "Make Full Film" button with Film Type & Voices Popup
    const btnAuto = $("bV2AutopilotFilm");
    if (btnAuto) {
      btnAuto.addEventListener("click", () => launchV2AutopilotFilm());
    }

    // Step 01: Firecrawl MCP Research Buttons
    const btnResearch = $("bStep1Research");
    const btnResearchGenre = $("bStep1ResearchGenre");
    const btnResearchScreenplay = $("bStep1ResearchScreenplay");
    const researchInput = $("step1ResearchQuery");
    const researchResults = $("step1ResearchResults");

    if (btnResearch && researchInput && researchResults) {
      btnResearch.addEventListener("click", async () => {
        const query = researchInput.value.trim();
        if (!query) { alert("Enter a research query first."); return; }
        try {
          btnResearch.disabled = true;
          btnResearch.textContent = "🔍 Searching…";
          researchResults.style.display = "block";
          researchResults.textContent = "Searching…";
          const result = await callApi("/api/mcp/firecrawl/search", { query, limit: 10 });
          if (result.error) throw new Error(result.error);
          researchResults.innerHTML = formatFirecrawlResults(result);
        } catch (err) {
          console.error("Firecrawl search failed:", err);
          researchResults.textContent = "Error: " + err.message;
        } finally {
          btnResearch.disabled = false;
          btnResearch.textContent = "🔍 Search";
        }
      });
    }

    if (btnResearchGenre && researchResults) {
      btnResearchGenre.addEventListener("click", async () => {
        const genre = prompt("Enter film genre (e.g., sci-fi, thriller, romance, action):", "sci-fi");
        if (!genre) return;
        const year = prompt("Enter year (optional):", "");
        try {
          btnResearchGenre.disabled = true;
          btnResearchGenre.textContent = "🎬 Loading…";
          researchResults.style.display = "block";
          researchResults.textContent = "Researching comparable films…";
          const result = await callApi("/api/mcp/firecrawl/research_comparables", { genre, year: year ? parseInt(year) : null });
          if (result.error) throw new Error(result.error);
          researchResults.innerHTML = formatFirecrawlResults(result);
        } catch (err) {
          console.error("Firecrawl genre research failed:", err);
          researchResults.textContent = "Error: " + err.message;
        } finally {
          btnResearchGenre.disabled = false;
          btnResearchGenre.textContent = "🎬 Film Comparables";
        }
      });
    }

    if (btnResearchScreenplay && researchResults) {
      btnResearchScreenplay.addEventListener("click", async () => {
        const title = prompt("Enter film title for screenplay analysis:", "");
        if (!title) return;
        try {
          btnResearchScreenplay.disabled = true;
          btnResearchScreenplay.textContent = "📝 Analyzing…";
          researchResults.style.display = "block";
          researchResults.textContent = "Analyzing screenplay structure…";
          const result = await callApi("/api/mcp/firecrawl/research_screenplay", { title });
          if (result.error) throw new Error(result.error);
          researchResults.innerHTML = formatFirecrawlResults(result);
        } catch (err) {
          console.error("Firecrawl screenplay research failed:", err);
          researchResults.textContent = "Error: " + err.message;
        } finally {
          btnResearchScreenplay.disabled = false;
          btnResearchScreenplay.textContent = "📝 Screenplay Analysis";
        }
      });
    }

    function formatFirecrawlResults(result) {
      // Firecrawl returns different formats depending on the tool
      if (result.data && Array.isArray(result.data)) {
        return result.data.map(item => `
          <div style="margin-bottom:12px;padding:10px;background:#0a0d14;border:1px solid #1e293b;border-radius:6px">
            <div style="font-weight:600;color:#f59e0b;margin-bottom:4px">${escapeHtml(item.title || item.url || "Result")}</div>
            <div style="font-size:var(--text-xs);color:#94a3b8;margin-bottom:4px">${escapeHtml(item.url || "")}</div>
            <div style="color:#cbd5e1;font-size:var(--text-sm)">${escapeHtml(item.description || item.content || item.markdown || JSON.stringify(item)).slice(0, 500)}</div>
          </div>
        `).join("");
      }
      if (result.results && Array.isArray(result.results)) {
        return result.results.map(item => `
          <div style="margin-bottom:12px;padding:10px;background:#0a0d14;border:1px solid #1e293b;border-radius:6px">
            <div style="font-weight:600;color:#f59e0b;margin-bottom:4px">${escapeHtml(item.title || item.url || "Result")}</div>
            <div style="font-size:var(--text-xs);color:#94a3b8;margin-bottom:4px">${escapeHtml(item.url || "")}</div>
            <div style="color:#cbd5e1;font-size:var(--text-sm)">${escapeHtml(item.description || item.content || item.snippet || JSON.stringify(item)).slice(0, 500)}</div>
          </div>
        `).join("");
      }
      return `<pre style="color:#cbd5e1;font-size:var(--text-xs);white-space:pre-wrap">${escapeHtml(JSON.stringify(result, null, 2))}</pre>`;
    }

    function escapeHtml(text) {
      const div = document.createElement("div");
      div.textContent = text;
      return div.innerHTML;
    }
  }

  // ===== ONE-CLICK AUTOPILOT: FULL FILM CREATION (STEPS 01 -> 23) =====
  function showAutopilotFilmModal(bookSlug) {
    return new Promise((resolve) => {
      const existing = $("v2AutopilotModalBackdrop");
      if (existing) existing.remove();

      const backdrop = document.createElement("div");
      backdrop.id = "v2AutopilotModalBackdrop";
      backdrop.style.cssText = "position:fixed;inset:0;background:rgba(2,6,23,0.82);backdrop-filter:blur(5px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";

      const box = document.createElement("div");
      box.style.cssText = "background:#0f172a;border:1px solid #f59e0b;border-radius:14px;max-width:520px;width:100%;padding:22px;box-shadow:0 24px 60px rgba(0,0,0,0.7);color:#f8fafc;";
      box.innerHTML = `
        <h3 style="margin:0 0 6px;font-size:18px;color:#f59e0b">🚀 One-Click Full Film Autopilot</h3>
        <p style="margin:0 0 14px;font-size:13px;color:#cbd5e1;line-height:1.45">
          Automatically runs <strong>${bookSlug}</strong> from book ingest through chapters, screenplay, continuity, shot list, spoken dialogue, score &amp; foley, keyframes, audio mix, and final MP4 premiere.
        </p>
        <div style="display:flex;flex-direction:column;gap:10px;margin-bottom:18px">
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoLook">Film Visual Style / Type</label>
              <select id="v2AutoLook" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="pixar_3d" selected>Pixar 3D Animated Feature</option>
                <option value="pixar_disney">Classic 3D Storybook Feature</option>
                <option value="live_action">Cinematic Live Action (35mm)</option>
                <option value="claymation">Stop-Motion Claymation</option>
                <option value="travel_poster">Vintage Illustrated Travel Poster</option>
                <option value="cyberpunk_3d">Stylized 3D Sci-Fi / Cyberpunk</option>
              </select>
            </div>
            <div>
              <label class="f" for="v2AutoLength">Target Film Length</label>
              <select id="v2AutoLength" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="0" selected>Auto (Match Book Length)</option>
                <option value="0.5">30 sec (0.5 min) — Micro-Short</option>
                <option value="1">1 min — Flash Short / Teaser</option>
                <option value="2">2 min — Micro Short / Teaser</option>
                <option value="5">5 min — Short Film</option>
                <option value="10">10 min — Extended Short</option>
                <option value="15">15 min — Featurette</option>
                <option value="30">30 min — TV Episode</option>
                <option value="60">60 min — Feature Film</option>
                <option value="90">90 min — Full Cinema Feature</option>
              </select>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoVoiceEng">Voice Engine</label>
              <select id="v2AutoVoiceEng" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="kokoro" selected>🎙️ Kokoro-82M Local Neural (Default)</option>
                <option value="gemini-tts">✨ Gemini Neural TTS (Cloud)</option>
                <option value="macos-say">⚡ Fast Scratch Preview (macOS)</option>
              </select>
            </div>
            <div>
              <label class="f" for="v2AutoVisualEng">Visual &amp; Keyframe Engine</label>
              <select id="v2AutoVisualEng" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="local" selected>💻 Local GPU (ComfyUI / sd-cli)</option>
                <option value="gemini">✨ Google Gemini API</option>
              </select>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoDialect">Voice Dialect</label>
              <select id="v2AutoDialect" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="american" selected>🇺🇸 American English</option>
                <option value="british">🇬🇧 British RP</option>
              </select>
            </div>
            <div>
              <label class="f" for="v2AutoScoreMood">Musical Score Mood</label>
              <select id="v2AutoScoreMood" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
                <option value="drama" selected>Drama — Emotional Strings &amp; Piano</option>
                <option value="noir">Noir — Smoky Jazz &amp; Muted Brass</option>
                <option value="thriller">Thriller — Tense Pulse &amp; Suspense</option>
                <option value="horror">Horror — Dread Drone &amp; Dissonance</option>
                <option value="action">Action — Driving Percussion &amp; Brass</option>
                <option value="comedy">Comedy — Bouncy Pizzicato &amp; Woodwinds</option>
                <option value="romance">Romance — Warm Piano &amp; Sweeping Strings</option>
                <option value="wonder">Wonder &amp; Discovery</option>
                <option value="cozy">Warm &amp; Cozy Family</option>
                <option value="mysterious">Mystery &amp; Intrigue</option>
                <option value="epic">Epic Adventure</option>
                <option value="playful">Playful &amp; Whimsical</option>
                <option value="none">Silent (No Score)</option>
              </select>
            </div>
          </div>
          <div>
            <label class="f" for="v2AutoKfLimit">Keyframes to Generate</label>
            <select id="v2AutoKfLimit" style="width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:13px">
              <option value="12" selected>First 12 Shots (Fast Film Cut)</option>
              <option value="30">First 30 Shots (Extended Cut)</option>
              <option value="9999">All Shots in Film</option>
            </select>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:10px">
          <button type="button" class="btn btn--ghost" id="bV2AutoCancel">Cancel</button>
          <button type="button" class="btn btn--primary" id="bV2AutoStart">🚀 OK — Make Full Film</button>
        </div>
      `;
      backdrop.appendChild(box);
      document.body.appendChild(backdrop);

      const lookSel = box.querySelector("#v2AutoLook");
      const defaultLook = (typeof v2SelectedLook === "string" && v2SelectedLook) ? v2SelectedLook : "pixar_3d";
      if (v2CharTypesCache && Array.isArray(v2CharTypesCache.styles) && v2CharTypesCache.styles.length) {
        populateStyleSelect(lookSel, defaultLook, null);
      } else {
        loadV2CharacterTypes().then((reg) => {
          if (reg && Array.isArray(reg.styles) && reg.styles.length && lookSel && lookSel.isConnected) {
            populateStyleSelect(lookSel, lookSel.value || defaultLook, null);
          }
        }).catch(() => {});
      }

      const finish = (val) => { backdrop.remove(); resolve(val); };
      box.querySelector("#bV2AutoCancel").addEventListener("click", () => finish(null));
      backdrop.addEventListener("click", (e) => { if (e.target === backdrop) finish(null); });
      box.querySelector("#bV2AutoStart").addEventListener("click", () => {
        finish({
          look: box.querySelector("#v2AutoLook").value,
          lengthMin: parseFloat(box.querySelector("#v2AutoLength").value) || 0,
          voiceEngine: box.querySelector("#v2AutoVoiceEng").value,
          visualEngine: box.querySelector("#v2AutoVisualEng")?.value || "local",
          dialect: box.querySelector("#v2AutoDialect").value,
          scoreMood: box.querySelector("#v2AutoScoreMood").value,
          kfLimit: parseInt(box.querySelector("#v2AutoKfLimit").value, 10) || 12,
        });
      });
    });
  }

  function _sleepAbortable(ms, signal) {
    return new Promise((resolve) => {
      if (signal && signal.aborted) return resolve();
      const tid = setTimeout(() => {
        if (signal) signal.removeEventListener("abort", onAbort);
        resolve();
      }, ms);
      const onAbort = () => {
        clearTimeout(tid);
        resolve();
      };
      if (signal) signal.addEventListener("abort", onAbort, { once: true });
    });
  }

  async function waitForStudioJob(isCancelled, onLine, signal) {
    let since = 0;
    let idleStreak = 0;
    while (!isCancelled()) {
      await _sleepAbortable(1200, signal);
      if (isCancelled()) return false;
      try {
        const lg = await rawCallApi(`/api/log?since=${since}`, undefined, signal);
        since = lg.next || since;
        if (lg.lines && lg.lines.length && onLine) {
          onLine(String(lg.lines[lg.lines.length - 1] || "").slice(0, 120));
        }
        if (!lg.running && !(lg.queued > 0)) {
          idleStreak++;
          if (idleStreak >= 2) return true; // confirm job is truly idle before starting next stage
        } else {
          idleStreak = 0;
        }
      } catch (e) {
        if (isCancelled() || (e && e.name === "AbortError")) return false;
      }
    }
    return false;
  }

  let _v2AutopilotRunning = false;

  async function launchV2AutopilotFilm() {
    if (_v2AutopilotRunning) return;
    // If user typed a story in Step 01 but hasn't clicked Save yet, save & ingest it first!
    let slug = ($("proj")?.value || "").trim();
    const typedText = ($("storyInputText")?.value || "").trim();
    if (!slug && typedText) {
      const fn = ($("storyFilename")?.value || "my_story.txt").trim();
      const sv = await callApi("/api/save_story", { filename: fn, text: typedText });
      slug = sv.slug;
    }
    if (!slug) {
      alert("Paste a story, upload a book file, or select a book in Step 01 first.");
      return;
    }

    const cfg = await showAutopilotFilmModal(slug);
    if (!cfg) return;

    _v2AutopilotRunning = true;

    // Show live Autopilot progress overlay with graceful Stop button
    let cancelled = false;
    const ac = new AbortController();
    const makeCancelErr = () => {
      const e = new Error("Autopilot stopped by user");
      e.name = "AutopilotCancelled";
      return e;
    };
    const checkCancelled = () => {
      if (cancelled || ac.signal.aborted) throw makeCancelErr();
    };
    const autoApi = async (url, body) => {
      checkCancelled();
      const res = await rawCallApi(url, body, ac.signal);
      checkCancelled();
      return res;
    };
    // Long renders (local video models take minutes per clip) run as server jobs and are polled here,
    // so no single request stays open long enough for the browser to time it out.
    let autoJobId = "";                    // the render job running now: Stop cancels it on the server too
    const autoJob = async (url, body) => {
      const job = await autoApi(url, { ...body, async: true });
      if (!job || !job.poll_url) return job;
      autoJobId = job.job_id || "";
      try {
        for (;;) {
          await new Promise(r => setTimeout(r, 3000));
          const st = await autoApi(job.poll_url);
          const rec = (st && st.job) || {};
          if (rec.progress && rec.progress.phase && stageEl && typeof window.renderProgressText === "function") {
            stageEl.textContent = `${rec.label || "Render"}: ${window.renderProgressText(rec.progress)}`;
          }
          if (rec.status === "done") return rec.result;
          if (rec.status === "cancelled") throw makeCancelErr();
          if (rec.status === "error") throw new Error(rec.error || "render job failed");
        }
      } finally {
        autoJobId = "";
      }
    };

    const overlay = document.createElement("div");
    overlay.id = "v2AutopilotProgressOverlay";
    overlay.style.cssText = "position:fixed;inset:0;background:rgba(2,6,23,0.86);backdrop-filter:blur(6px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";
    overlay.innerHTML = `
      <div style="background:#0f172a;border:1px solid #f59e0b;border-radius:14px;max-width:560px;width:100%;padding:22px;color:#f8fafc;box-shadow:0 24px 60px rgba(0,0,0,0.75)">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:#f59e0b;font-size:17px">🎬 Making Full Film: ${slug}</h3>
          <button type="button" class="btn btn--ghost" id="bV2AutoStop" style="color:#f87171;padding:4px 10px;font-size:12px">⏹ Stop</button>
        </div>
        <div id="v2AutoStageText" style="font-size:13px;color:#fde68a;font-weight:600;margin-bottom:8px">Starting Autopilot…</div>
        <div style="background:#1e293b;height:8px;border-radius:999px;overflow:hidden;margin-bottom:12px">
          <div id="v2AutoBar" style="height:100%;width:5%;background:linear-gradient(90deg,#f59e0b,#10b981);transition:width 0.35s"></div>
        </div>
        <pre id="v2AutoLog" style="background:#0a0d14;border:1px solid #1e293b;border-radius:8px;padding:10px;max-height:220px;overflow:auto;font-size:11px;color:#cbd5e1;white-space:pre-wrap;margin:0"></pre>
      </div>
    `;
    document.body.appendChild(overlay);
    const stageEl = overlay.querySelector("#v2AutoStageText");
    const barEl = overlay.querySelector("#v2AutoBar");
    const logEl = overlay.querySelector("#v2AutoLog");
    const btnStop = overlay.querySelector("#bV2AutoStop");
    const log = (msg) => {
      if (logEl) { logEl.textContent += msg + "\n"; logEl.scrollTop = logEl.scrollHeight; }
    };
    const setStage = (pct, msg) => {
      if (stageEl) stageEl.textContent = msg;
      if (barEl) barEl.style.width = `${pct}%`;
      log("▸ " + msg);
    };

    let canDismiss = false;
    const closeOverlay = () => {
      document.removeEventListener("keydown", handleKeyDown);
      overlay.remove();
      try { activateStep(currentStep); } catch (e) {}
    };
    const handleKeyDown = (e) => {
      if (e.key === "Escape" && canDismiss) closeOverlay();
    };
    document.addEventListener("keydown", handleKeyDown);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay && canDismiss) closeOverlay();
    });

    const enableCloseButton = () => {
      canDismiss = true;
      btnStop.disabled = false;
      btnStop.textContent = "Close";
      btnStop.style.color = "#e2e8f0";
      btnStop.onclick = closeOverlay;
    };

    btnStop.onclick = () => {
      if (cancelled) return;
      cancelled = true;
      btnStop.disabled = true;
      btnStop.textContent = "Stopping safely…";
      if (stageEl) stageEl.textContent = "⏹ Stopping safely — halting active job…";
      if (barEl) barEl.style.background = "#64748b";
      log("⏹ Stop requested — halting current task safely…");
      // Tell backend to gracefully stop any running job and clear queued steps
      rawCallApi("/api/stop", {}).catch(() => {});
      // and the clip render running now (a background render job: /api/stop does not reach it)
      if (autoJobId) rawCallApi("/api/v2_render_job_cancel", { id: autoJobId }).catch(() => {});
      // Abort any in-flight autopilot HTTP request immediately
      try { ac.abort(); } catch (e) {}
    };

    try {
      // 1. Ensure book is read & chapters split
      setStage(8, "Step 02: Reading book & splitting chapters…");
      let autoChapters = [];
      try {
        const ch = await autoApi(`/api/chapters?project=${encodeURIComponent(slug)}`);
        if (!ch || !(ch.chapters || []).length) throw new Error("not read");
        autoChapters = ch.chapters || [];
        log(`  ✓ ${autoChapters.length} chapter(s) already ready.`);
      } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
        const ing = await autoApi("/api/v2_ingest_book", { project: slug });
        log(`  ✓ Book read & split into ${ing.chapters || 1} chapter(s).`);
        try {
          const ch2 = await autoApi(`/api/chapters?project=${encodeURIComponent(slug)}`);
          if (ch2 && Array.isArray(ch2.chapters)) autoChapters = ch2.chapters;
        } catch (_) {}
      }
      checkCancelled();

      // Resolve effective target runtime: when Auto (0), respect the book's actual word-count estimate
      // instead of falling back to production.defaults()'s 10.0 min.
      let effectiveMin = cfg.lengthMin > 0 ? cfg.lengthMin : 0;
      if (effectiveMin <= 0) {
        const totalWords = autoChapters.reduce((acc, c) => acc + (Number(c.words) || 0), 0);
        if (totalWords > 0) {
          const readMin = roundHalf(totalWords / 145);
          effectiveMin = Math.min(180, roundHalf(readMin * 0.7));
          log(`  ✓ Auto length matched book (${totalWords.toLocaleString()} words → ~${effectiveMin} min).`);
        }
      }

      // 2. Save chosen film style & target runtime
      const lenLbl = effectiveMin > 0 ? `${effectiveMin} min` : "auto";
      setStage(16, `Step 07: Locking visual style (${cfg.look}) & target length (${lenLbl})…`);
      const lookRecipe = V2_STYLE_RECIPES[cfg.look] || {};
      await autoApi("/api/global_params", {
        project: slug,
        look: cfg.look,
        ...(lookRecipe.positives ? { positives: lookRecipe.positives } : {}),
        ...(lookRecipe.negatives ? { negatives: lookRecipe.negatives } : {}),
        ...(lookRecipe.motion_cadence ? { motion_cadence: lookRecipe.motion_cadence } : {}),
        ...(effectiveMin > 0 ? { target_minutes: effectiveMin } : {}),
      });
      checkCancelled();

      // 3. Ensure Coverage & Screenplay exist
      setStage(26, "Steps 03–06: Checking coverage, beats & screenplay…");
      let sp = null;
      try { sp = await autoApi(`/api/screenplay?project=${encodeURIComponent(slug)}`); } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      if (!sp || !(sp.scenes || []).length) {
        log(`  Writing coverage, beats & screenplay (target: ${lenLbl})…`);
        await autoApi("/api/read_it_in", {
          project: slug,
          ...(effectiveMin > 0 ? { minutes: effectiveMin } : {}),
        });
        const ok = await waitForStudioJob(() => cancelled, (ln) => log("  " + ln), ac.signal);
        if (!ok) throw makeCancelErr();
      } else {
        log(`  ✓ Screenplay ready (${sp.scenes.length} scenes).`);
      }
      checkCancelled();

      // 4. Continuity Book + Approve
      setStage(38, "Step 07: Building & approving continuity book…");
      let cb = null;
      try { cb = await autoApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`); } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      if (!cb || !cb.book || !(cb.book.characters || []).length) {
        await autoApi("/api/continuity_bootstrap", { project: slug });
      }
      try { await autoApi("/api/continuity_approve", { project: slug }); } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      log("  ✓ Continuity book locked & approved.");
      checkCancelled();

      // 4b. Step 10 Cast, Step 11 Character Turnarounds & Step 12 Static Set Plates
      setStage(42, "Step 08: Syncing cast dossiers…");
      try {
        await autoApi(`/api/characters?project=${encodeURIComponent(slug)}`);
      } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      checkCancelled();

      setStage(44, "Step 11: Generating character front turnarounds…");
      try {
        const turnData = await autoApi(`/api/v2_turnarounds?project=${encodeURIComponent(slug)}`);
        const tChars = (turnData && Array.isArray(turnData.characters)) ? turnData.characters : [];
        for (const tc of tChars) {
          checkCancelled();
          const outfits = Array.isArray(tc.outfits) ? tc.outfits : [];
          const defOf = outfits[0] || {};
          const frontView = (defOf.views && defOf.views.front) || {};
          if (!frontView.has_image && tc.name) {
            log(`  Rendering Step 11 front turnaround for ${tc.name}…`);
            await autoApi("/api/v2_turnaround_render", {
              project: slug,
              character: tc.name,
              outfit_id: defOf.id || "default",
              view: "front",
              desc: tc.desc || tc.description || "",
              wardrobe: defOf.wardrobe || "",
              look: cfg.look,
              engine: cfg.visualEngine || "local",
            });
          }
        }
      } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
        log(`  ⚠ Step 11 turnaround step note: ${e.message || e}`);
      }
      checkCancelled();

      setStage(46, "Step 12: Generating static set plates…");
      try {
        const cbNow = await autoApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
        const hidNow = await autoApi(`/api/v2_sets_hidden?project=${encodeURIComponent(slug)}`).catch(() => ({}));
        const existingSetImgs = (hidNow && hidNow.set_images) || {};
        const deletedSetSet = new Set(((hidNow && hidNow.deleted) || []).map(x => String(x || "").toLowerCase()));
        const locs = (cbNow && cbNow.book && Array.isArray(cbNow.book.locations)) ? cbNow.book.locations : [];
        const seenLocNorm = new Set();
        let setsRendered = 0;
        for (const loc of locs) {
          checkCancelled();
          if (setsRendered >= 6) break;
          const lname = typeof loc === "string" ? loc : String(loc.name || "");
          const lclean = lname.trim();
          const llow = lclean.toLowerCase();
          if (!lclean || deletedSetSet.has(llow) || seenLocNorm.has(llow)) continue;
          seenLocNorm.add(llow);
          const safeStem = llow.replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
          if (existingSetImgs[llow] || existingSetImgs[safeStem]) continue;
          const ldesc = typeof loc === "object" ? String(loc.description || loc.token || "") : "";
          const llight = typeof loc === "object" ? String(loc.lighting || "") : "";
          log(`  Rendering Step 12 set plate for ${lclean}…`);
          await autoApi("/api/v2_set_render", {
            project: slug,
            name: lclean,
            view_id: "main",
            view_label: "Establishing View",
            description: ldesc,
            lighting: llight,
            engine: cfg.visualEngine || "local",
          });
          setsRendered++;
        }
      } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
        log(`  ⚠ Step 12 set plate step note: ${e.message || e}`);
      }
      checkCancelled();

      // 5. Shot List + Approve
      setStage(48, "Step 13: Checking & approving shot list…");
      let sl = null;
      try { sl = await autoApi(`/api/shot_list?project=${encodeURIComponent(slug)}`); } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      if (!sl || !sl.list || !(sl.list.scenes || []).length) {
        // Ensure any earlier background job has completely finished before starting shot_list
        const curJob = await autoApi("/api/log?since=0").catch(() => ({}));
        if (curJob && (curJob.running || curJob.queued > 0)) {
          log("  Waiting for active background job to finish before starting shot list…");
          const ok = await waitForStudioJob(() => cancelled, (ln) => log("  " + ln), ac.signal);
          if (!ok) throw makeCancelErr();
        }
        checkCancelled();
        log("  Generating shot list…");
        await autoApi("/api/shot_list", { project: slug, queue: true });
        const ok = await waitForStudioJob(() => cancelled, (ln) => log("  " + ln), ac.signal);
        if (!ok) throw makeCancelErr();
      }
      try { await autoApi("/api/shot_list_approve", { project: slug }); } catch (e) {
        if (cancelled || e?.name === "AbortError" || e?.name === "AutopilotCancelled") throw makeCancelErr();
      }
      log("  ✓ Shot list ready & approved.");
      checkCancelled();

      // 6. Voice Casting & Spoken Dialogue (scoped to scenes covered by kfLimit shots)
      setStage(58, `Steps 15–16: Casting voices (${cfg.dialect}) & rendering dialogue via ${cfg.voiceEngine}…`);
      await autoApi("/api/redo_audio", { project: slug, mode: "dialogue", dialect: cfg.dialect });
      let allowedSceneKeys = null;
      if (cfg.kfLimit < 9999) {
        try {
          const kfScope = await autoApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
          const scShots = (kfScope.scenes || []).flatMap(sc => (sc.shots || []).map(sh => ({ ...sh, _scene: sc.id || sc.scene || "" })));
          const existingShots = scShots.filter(s => s.has_image || s.locked);
          const plannedNew = scShots.filter(s => !s.has_image && !s.locked).slice(0, cfg.kfLimit);
          const normSc = (x) => { const m = String(x || "").match(/(\d+)/); return m ? String(parseInt(m[1], 10)) : String(x || "").toLowerCase(); };
          allowedSceneKeys = new Set([...existingShots, ...plannedNew].map(s => normSc(s._scene || (s.id || "").split("-")[0])));
        } catch (_) {}
      }
      const dlg = await autoApi(`/api/v2_dialogue?project=${encodeURIComponent(slug)}`);
      const normScKey = (x) => { const m = String(x || "").match(/(\d+)/); return m ? String(parseInt(m[1], 10)) : String(x || "").toLowerCase(); };
      const scopedDlg = allowedSceneKeys
        ? (dlg.lines || []).filter(l => allowedSceneKeys.has(normScKey(l.scene || (l.id || "").split("-")[0])))
        : (dlg.lines || []);
      const unrenderedDlg = scopedDlg.filter(l => !l.has_audio);
      if (unrenderedDlg.length) {
        // IndexTTS loads a large model once per request, so it gets bigger batches than the other engines.
        const per = cfg.voiceEngine === "indextts2" ? 20 : 4;
        for (let i = 0; i < unrenderedDlg.length; i += per) {
          checkCancelled();
          const batch = unrenderedDlg.slice(i, i + per);
          log(`  Rendering dialogue lines ${i + 1}–${Math.min(i + per, unrenderedDlg.length)} of ${unrenderedDlg.length}…`);
          const dres = await autoApi("/api/v2_dialogue_render", {
            project: slug,
            dialect: cfg.dialect,
            engine: cfg.voiceEngine,
            lines: batch,
          });
          (dres && dres.failed || []).forEach(f => log(`  ⚠ ${f.id} was not rendered: ${f.error}`));
        }
      }
      log(`  ✓ Spoken dialogue ready (${scopedDlg.length} line(s) scoped to rendered shots).`);
      checkCancelled();

      // 7. Score & Foley (SFX silent by default unless user customizes Step 17)
      setStage(70, `Step 17: Generating Cinematic Score (${cfg.scoreMood}) & Silent SFX track…`);
      // No duration: the server renders whole-film stems at the planned Step 13 runtime (no audible loop seams).
      await autoApi("/api/v2_sound_design_render", { project: slug, kind: "foley", preset: "silent" });
      await autoApi("/api/v2_sound_design_render", { project: slug, kind: "score", mood: cfg.scoreMood });
      log("  ✓ Score & Silent SFX tracks rendered.");
      checkCancelled();

      // 8. Storyboard Keyframes (resumable, per-shot error recovery, skipping already rendered/locked)
      setStage(80, `Step 18: Rendering storyboard keyframes (up to ${cfg.kfLimit === 9999 ? "all" : cfg.kfLimit} shots)…`);
      const kf = await autoApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
      const allShots = (kf.scenes || []).flatMap(sc => sc.shots || []);
      const todoShots = allShots.filter(s => !s.has_image && !s.locked).slice(0, cfg.kfLimit);
      let kfFailed = 0;
      for (let i = 0; i < todoShots.length; i++) {
        checkCancelled();
        const sh = todoShots[i];
        log(`  Rendering keyframe ${sh.id} (${i + 1}/${todoShots.length}) via ${cfg.visualEngine || "local"}…`);
        try {
          await autoApi("/api/v2_keyframe_render", {
            project: slug,
            id: sh.id,
            prompt: sh.prompt,
            aspect_ratio: "16:9",
            engine: cfg.visualEngine || "local",
            fix_findings: true,             // a character twice or movement: fixed before it is drawn
          });
        } catch (kfErr) {
          if (cancelled || kfErr?.name === "AbortError" || kfErr?.name === "AutopilotCancelled") throw makeCancelErr();
          kfFailed++;
          log(`  ⚠ Keyframe ${sh.id} failed (${kfErr.message || kfErr}) — continuing queue.`);
        }
      }
      log(`  ✓ Keyframes ready` + (kfFailed ? ` (${kfFailed} failed — re-run to resume).` : `.`));
      checkCancelled();

      // 8b. Step 19 motion clips for every keyframed shot (resumable: skips already-rendered clips, per-shot error recovery).
      setStage(85, "Step 19: Animating keyframes into video clips…");
      const kfVid = await autoApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
      const allVidShots = (kfVid.scenes || []).flatMap(sc => sc.shots || []).filter(s => s.has_image);
      const vidShots = allVidShots.filter(s => !s.has_video);
      if (allVidShots.length > vidShots.length) {
        log(`  ↻ Resuming: skipping ${allVidShots.length - vidShots.length} already-rendered video clip(s).`);
      }
      let vidFailed = 0;
      for (let i = 0; i < vidShots.length; i++) {
        checkCancelled();
        const sh = vidShots[i];
        log(`  Animating ${sh.id} (${i + 1}/${vidShots.length})…`);
        try {
          const vr = await autoJob("/api/v2_video_render", { project: slug, id: sh.id, engine: "auto" });
          if (vr && vr.fallback_reason) log(`    ↳ ${sh.id}: used animatic (${vr.fallback_reason})`);
        } catch (vErr) {
          if (cancelled || vErr?.name === "AbortError" || vErr?.name === "AutopilotCancelled") throw makeCancelErr();
          vidFailed++;
          log(`  ⚠ Video clip ${sh.id} failed (${vErr.message || vErr}) — continuing queue.`);
        }
      }
      log(`  ✓ Video clips ready` + (vidFailed ? ` (${vidFailed} failed — re-run to resume).` : `.`));
      checkCancelled();

      // 9. Mix Master Audio
      setStage(90, "Step 22: Mixing Dialogue, Foley & Score stems…");
      await autoApi("/api/v2_audio_mix_render", { project: slug, dialogue_db: 0, foley_db: -3, score_db: -6, ducking: true });
      log("  ✓ Master audio mixed.");
      checkCancelled();

      // 10. Assemble Master MP4 & jump to Step 23 Premiere
      setStage(96, "Step 23: Assembling 16:9 Master Cinema MP4…");
      await autoApi("/api/v2_export_make", { project: slug, target: "master_mp4" });
      setStage(100, "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…");
      await new Promise(r => setTimeout(r, 900));
      document.removeEventListener("keydown", handleKeyDown);
      overlay.remove();
      activateStep(23);
    } catch (err) {
      if (cancelled || err?.name === "AutopilotCancelled" || err?.name === "AbortError") {
        // Wait briefly for any backend job to finish winding down cleanly so Studio is immediately ready
        for (let k = 0; k < 8; k++) {
          try {
            const st = await rawCallApi("/api/log?since=0");
            if (!st || (!st.running && !(st.queued > 0))) break;
          } catch (e) { break; }
          await new Promise(r => setTimeout(r, 500));
        }
        log("✓ Stopped cleanly. All completed steps were saved — you can edit or resume from any step.");
        if (stageEl) stageEl.textContent = "⏹ Autopilot stopped cleanly — completed work saved";
        enableCloseButton();
        return;
      }
      log("❌ Autopilot paused on error: " + (err.message || err));
      if (stageEl) stageEl.textContent = "⚠️ Autopilot paused — see log below";
      enableCloseButton();
      return;
    } finally {
      _v2AutopilotRunning = false;
    }
  }

  // ===== SCROLL POSITION PRESERVATION =====
  function preserveScroll(container, fn) {
    const x = window.scrollX || 0;
    const y = window.scrollY || 0;
    let prevMinH = "";
    if (container && container.offsetHeight > 0) {
      prevMinH = container.style.minHeight || "";
      container.style.minHeight = container.offsetHeight + "px";
    }
    try {
      return fn();
    } finally {
      const restore = () => {
        window.scrollTo({ left: x, top: y, behavior: "instant" });
      };
      restore();
      requestAnimationFrame(() => {
        restore();
        if (container) container.style.minHeight = prevMinH;
      });
    }
  }

  function enableHorizontalWheelScroll(el) {
    if (!el || el.dataset.hWheelBound === "1") return;
    el.dataset.hWheelBound = "1";
    el.addEventListener("wheel", (e) => {
      if (el.scrollWidth <= el.clientWidth) return;
      const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      if (!delta) return;
      const atStart = el.scrollLeft <= 0 && delta < 0;
      const atEnd = el.scrollLeft + el.clientWidth >= el.scrollWidth - 1 && delta > 0;
      if (atStart || atEnd) return;
      e.preventDefault();
      el.scrollLeft += delta;
    }, { passive: false });
  }

  function preserveHorizontalScroll(el, fn) {
    enableHorizontalWheelScroll(el);
    const prevLeft = el ? el.scrollLeft : 0;
    try {
      return fn();
    } finally {
      if (el) {
        el.scrollLeft = prevLeft;
        requestAnimationFrame(() => {
          el.scrollLeft = prevLeft;
        });
      }
    }
  }

  // ===== NAVIGATION & TOP-TO-BOTTOM STEP CONTROLLER =====
  function reloadV2Step(stepNum) {
    const n = Number(stepNum);
    if (n === 2 && typeof window.loadChapters === "function") {
      try { window.loadChapters(); } catch (e) {}
    } else if (n === 3) {
      loadV2Coverage();
      resumeV2JobIfRunning(_v2JobConfigForStep(3));
    } else if (n === 4) {
      loadV2Scope();
    } else if (n === 5) {
      loadV2StoryBreakdown();
      resumeV2JobIfRunning(_v2JobConfigForStep(5));
    } else if (n === 6) {
      loadV2Screenplay();
    } else if (n === 7) {
      loadV2Style();
    } else if (n === 8) {
      loadV2Continuity();
      resumeV2JobIfRunning(_v2JobConfigForStep(8));
    } else if (n === 9) {
      loadV2PropsBackdrops();
    } else if (n === 10) {
      loadV2Cast();
    } else if (n === 11) {
      loadV2Turnarounds();
    } else if (n === 12) {
      loadV2Locations();
      resumeV2JobIfRunning(_v2JobConfigForStep(12));
    } else if (n === 13) {
      loadV2ShotList();
      resumeV2JobIfRunning(_v2JobConfigForStep(13));
    } else if (n === 14 || n === 19) {
      loadV2GeminiStatus();
      if (n === 19) loadV2VideoClips();
    } else if (n === 15) {
      loadV2VoiceCast();
    } else if (n === 16) {
      loadV2Dialogue();
    } else if (n === 17) {
      loadV2SoundDesign();
    } else if (n === 18) {
      loadV2Keyframes();
    } else if (n >= 20 && n <= 23) {
      loadV2PostProd();
    }
  }

  // ===== LIVE MEDIA (media_live.js): new pictures / clips made locally appear in the open step =====
  // Steps that show generated pictures or clips. Other steps are left alone (their panels hold forms).
  const V2_MEDIA_STEPS = new Set([9, 10, 11, 12, 18, 19, 20, 21, 22, 23]);
  let v2MediaReloadAt = 0, v2MediaReloadTimer = null;

  function v2UserIsEditing() {
    const el = document.activeElement;
    if (!el || el === document.body) return false;
    const panel = document.querySelector(".step-panel.active");
    if (!panel || !panel.contains(el)) return false;
    return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
  }

  function v2ReloadForNewMedia() {
    v2MediaReloadTimer = null;
    if (!V2_MEDIA_STEPS.has(currentStep)) return;
    if (v2UserIsEditing() || document.querySelector("dialog[open]")) {
      v2MediaReloadTimer = setTimeout(v2ReloadForNewMedia, 3000);       // try again once the user leaves the box
      return;
    }
    v2MediaReloadAt = Date.now();
    reloadV2Step(currentStep);
  }

  window.studioActiveProject = () => _activeBookSlug();
  window.studioReloadStep = n => reloadV2Step(Number(n));        // prompt_chat.js after a pasted reply is applied
  document.addEventListener("studio:media-changed", ev => {
    const d = ev.detail || {};
    if (!d.unseen || !d.unseen.length || d.project !== _activeBookSlug() || v2MediaReloadTimer) return;
    // a batch render adds files every few seconds: reload the step at most every 4 s
    v2MediaReloadTimer = setTimeout(v2ReloadForNewMedia, Math.max(0, 4000 - (Date.now() - v2MediaReloadAt)));
  });

  function applyAiSyncStatusBadges(aiReqMap) {
    const reqMap = aiReqMap || {};
    document.querySelectorAll(".step-panel[data-step]").forEach(panel => {
      const sNum = String(panel.dataset.step || "");
      const badge = panel.querySelector(".step-zone-header .status-badge");
      if (!badge) return;
      const reason = reqMap[sNum];
      if (reason) {
        badge.classList.remove("status-badge--synced");
        badge.classList.add("status-badge--dirty");
        badge.textContent = "⚠️ AI Rebuild Needed";
        badge.title = reason;
      }
    });
  }

  async function syncV2Step(stepNum, btnEl) {
    const slug = ($("proj")?.value || activeProject || "").trim();
    if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
    const origText = btnEl ? btnEl.textContent : "🔄 Sync";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "⏳ Syncing…";
    }
    try {
      const res = await rawCallApi("/api/v2_step_sync", {
        project: slug,
        step: Number(stepNum),
        force: true,
        bidirectional: true,
      });
      reloadV2Step(stepNum);
      checkStepStorylineDrift();
      renderV2BiDirBanner();
      if (res) applyAiSyncStatusBadges(res.ai_sync_required || {});
      if (res && typeof _showV2SyncToast === "function") {
        const up = (res.upstream_steps || []).map(s => `Step ${String(s).padStart(2, "0")}`);
        const dn = (res.downstream_steps || []).map(s => `Step ${String(s).padStart(2, "0")}`);
        const updatedSteps = [...up, ...dn];
        if (res.keyframes_updated) updatedSteps.push(`Step 18 Keyframes (${res.keyframes_updated} prompts)`);
        if (Array.isArray(res.ai_steps_needed) && res.ai_steps_needed.length) {
          res.ai_steps_needed.forEach(x => updatedSteps.push(`⚠️ Uses AI: ${x.reason}`));
        }
        _showV2SyncToast({
          title: (res.ai_steps_needed && res.ai_steps_needed.length)
            ? `Step ${String(stepNum).padStart(2, "0")} Synced — AI Rebuild Required`
            : `Step ${String(stepNum).padStart(2, "0")} Bidirectional Sync Complete`,
          updated_steps: updatedSteps.length ? updatedSteps : ["All upstream & downstream data is up to date"],
        });
      }
      if (btnEl) {
        btnEl.textContent = "✓ Synced";
        setTimeout(() => { btnEl.textContent = origText; }, 1600);
      }
    } catch (err) {
      alert("Sync failed: " + (err.message || err));
      if (btnEl) btnEl.textContent = origText;
    } finally {
      if (btnEl) btnEl.disabled = false;
    }
  }

  function initUniversalStepSyncButtons() {
    document.querySelectorAll(".step-panel[data-step]").forEach(panel => {
      const stepNum = parseInt(panel.dataset.step, 10);
      if (!stepNum) return;
      const hdr = panel.querySelector(".step-zone-header");
      if (!hdr || hdr.querySelector(".btn-step-sync")) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn--secondary btn-step-sync";
      btn.dataset.syncStep = String(stepNum);
      btn.style.cssText = "padding:4px 10px;font-size:var(--text-xs);margin-left:auto;margin-right:8px;white-space:nowrap";
      btn.title = "Force bidirectional sync for this step and cascade updates to all upstream & downstream dependents";
      btn.textContent = "🔄 Sync";
      btn.addEventListener("click", () => syncV2Step(stepNum, btn));
      const badge = hdr.querySelector(".status-badge");
      if (badge) {
        hdr.insertBefore(btn, badge);
      } else {
        hdr.appendChild(btn);
      }
    });
  }

  let _v2StepHwCache = { slug: "", ts: 0, data: null };

  function _syncNativeStepEngineControl(stepNum, effectiveId) {
    if (!effectiveId) return;
    if (stepNum === 19 && $("v2LocalVideoEngine")) {
      const sel = $("v2LocalVideoEngine");
      if ([...sel.options].some(o => o.value === effectiveId)) sel.value = effectiveId;
    } else if (stepNum === 20 && $("v2PolishLipMode")) {
      const sel = $("v2PolishLipMode");
      if ([...sel.options].some(o => o.value === effectiveId)) sel.value = effectiveId;
    } else if ((stepNum === 15 || stepNum === 16) && typeof selectV2DialogueEngine === "function") {
      if (["kokoro", "indextts2", "gemini-tts", "macos-say"].includes(effectiveId) && v2DialogueState.engine !== effectiveId) {
        selectV2DialogueEngine(effectiveId, false);
      }
    } else if ([1, 2, 3, 4, 5, 6, 7, 8, 13, 14].includes(stepNum) && $("engine")) {
      const sel = $("engine");
      if ([...sel.options].some(o => o.value === effectiveId)) {
        sel.value = effectiveId;
        sel.dispatchEvent(new Event("change"));
      }
    }
  }

  async function refreshV2StepHardwareBar(stepNum, force = false) {
    const step = Number(stepNum || currentStep || 1);
    const panel = document.querySelector(`.step-panel[data-step="${step}"]`);
    if (!panel) return;
    const header = panel.querySelector(".step-zone-header");
    if (!header) return;

    const slug = ($("proj")?.value || activeProject || "").trim();
    const now = Date.now();
    if (force || !_v2StepHwCache.data || _v2StepHwCache.slug !== slug || (now - _v2StepHwCache.ts) > 20000) {
      try {
        const qs = slug ? `?project=${encodeURIComponent(slug)}` : "";
        const data = await callApi(`/api/v2_step_hardware${qs}`);
        _v2StepHwCache = { slug, ts: now, data };
      } catch (_) {
        return;
      }
    }
    const plan = _v2StepHwCache.data;
    const info = plan && plan.steps && plan.steps[String(step)];
    if (!info) return;

    let wrap = header.querySelector(".v2-step-hw-picker");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "v2-step-hw-picker";
      wrap.style.cssText = "display:inline-flex;align-items:center;gap:6px;background:#0a0d14;border:1px solid #334155;border-radius:8px;padding:3px 8px;font-size:11.5px;flex-shrink:0";
      const badge = document.createElement("span");
      badge.className = "v2-step-hw-badge";
      badge.style.cssText = "font-weight:700;font-size:10.5px;white-space:nowrap";
      const sel = document.createElement("select");
      sel.className = "v2-step-hw-select";
      sel.setAttribute("aria-label", `Step ${step} hardware engine override`);
      sel.style.cssText = "background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:5px;padding:2px 6px;font-size:11px;cursor:pointer;max-width:210px";
      sel.addEventListener("change", async () => {
        const chosen = sel.value || "auto";
        const curSlug = ($("proj")?.value || activeProject || "").trim();
        try {
          const savedMap = JSON.parse(localStorage.getItem("studio_v2_step_overrides") || "{}");
          if (chosen === "auto") delete savedMap[String(step)];
          else savedMap[String(step)] = chosen;
          localStorage.setItem("studio_v2_step_overrides", JSON.stringify(savedMap));
        } catch (_) {}
        try {
          await callApi("/api/v2_step_models", { project: curSlug, step: String(step), model_id: chosen });
        } catch (_) {}
        _v2StepHwCache.ts = 0;
        await refreshV2StepHardwareBar(step, true);
        const updated = _v2StepHwCache.data && _v2StepHwCache.data.steps && _v2StepHwCache.data.steps[String(step)];
        if (updated) {
          _syncNativeStepEngineControl(step, chosen === "auto" ? updated.auto_engine : chosen);
        }
      });
      wrap.append(badge, sel);
      header.appendChild(wrap);
    }

    const badge = wrap.querySelector(".v2-step-hw-badge");
    const sel = wrap.querySelector(".v2-step-hw-select");
    const isOverride = Boolean(info.override);
    if (badge) {
      badge.textContent = isOverride ? "📌 Sticky" : "⚡ Auto";
      badge.style.color = isOverride ? "#fbbf24" : "#34d399";
    }
    wrap.style.borderColor = isOverride ? "#f59e0b" : "#334155";
    const hw = plan.hardware || {};
    wrap.title = isOverride
      ? `Sticky override active for Step ${step}: ${info.effective_label} (Hardware auto: ${info.reason})`
      : `Hardware-aware Auto (${hw.name || hw.backend || "CPU"}): ${info.reason}`;

    if (sel) {
      sel.textContent = "";
      const optAuto = document.createElement("option");
      optAuto.value = "auto";
      optAuto.textContent = `⚡ Auto (${info.auto_label})`;
      sel.appendChild(optAuto);
      (info.options || []).forEach((o) => {
        const opt = document.createElement("option");
        opt.value = o.id;
        opt.textContent = `${o.label}${o.ready === false ? " (not installed)" : ""}`;
        sel.appendChild(opt);
      });
      sel.value = isOverride ? info.override : "auto";
    }
    if (isOverride) {
      _syncNativeStepEngineControl(step, info.override);
    }
  }

  function activateStep(stepNum) {
    const prevStep = currentStep;
    currentStep = Math.max(1, Math.min(V2_STEPS.length, stepNum));
    if (currentStep > v2FurthestStep) v2FurthestStep = currentStep;

    // Ensure we are in pipeline mode so zero legacy cards render below the approve button
    document.body.classList.remove("mode-workbench");
    document.body.classList.add("mode-pipeline");

    // Update Step Pills
    document.querySelectorAll(".step-pill").forEach(pill => {
      const pNum = parseInt(pill.dataset.step, 10);
      const isCurrent = pNum === currentStep;
      const isDone = pNum < currentStep;
      pill.classList.toggle("active", isCurrent);
      pill.classList.toggle("done", isDone);
      pill.setAttribute("aria-selected", String(isCurrent));
    });

    // Update Step Panels
    document.querySelectorAll(".step-panel").forEach(panel => {
      const pNum = parseInt(panel.dataset.step, 10);
      const isCurrent = pNum === currentStep;
      panel.classList.toggle("active", isCurrent);
      panel.setAttribute("aria-hidden", String(!isCurrent));
    });

    // Update Phase Highlights
    document.querySelectorAll(".phase-group").forEach(group => {
      const phaseNum = parseInt(group.dataset.phase, 10);
      const stepMeta = V2_STEPS.find(s => s.num === currentStep);
      group.classList.toggle("phase-active", stepMeta && stepMeta.phase === phaseNum);
    });

    // Only scroll to top when actually navigating to a different step
    if (prevStep !== currentStep) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    refreshV2StepHardwareBar(currentStep);

    // Save step progress to localStorage
    try {
      localStorage.setItem("studio_v2_active_step", String(currentStep));
    } catch (e) {}

    // Auto-refresh active step data on entry so upstream/downstream edits are always live
    reloadV2Step(currentStep);

    // Check for storyline drift, update bi-directional top banner, and load step autopilot
    checkStepStorylineDrift();
    renderV2BiDirBanner();
    loadStepAutopilot();
  }

  // ===== STEP 03: COVERAGE & LOGLINE =====
  async function loadV2Coverage() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const loglineEl = $("v2Logline");
    const synopsisEl = $("v2Synopsis");
    const metaEl = $("v2CovMeta");
    const badgeEl = $("v2CovBadge");
    const extraEl = $("v2CovExtra");

    if (!loglineEl || !synopsisEl) return;

    // Immediately clear previous book's values so stale text never persists
    loglineEl.value = "";
    synopsisEl.value = "";
    if (extraEl) {
      extraEl.textContent = "";
      extraEl.classList.add("hidden");
    }

    if (!slug) {
      if (metaEl) metaEl.textContent = "Pick or save a book in Step 01 first.";
      if (badgeEl) {
        badgeEl.textContent = "No Book Selected";
        badgeEl.className = "status-badge status-badge--drift";
      }
      return;
    }

    if (metaEl) metaEl.textContent = `Loading coverage for "${slug}"…`;
    if (badgeEl) {
      badgeEl.textContent = "Loading…";
      badgeEl.className = "status-badge status-badge--working";
    }

    let readin = null, adapt = null;
    try { readin = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`); } catch (e) {}
    try { adapt = await callApi(`/api/adaptation?project=${encodeURIComponent(slug)}`); } catch (e) {}

    const cov = readin && readin.coverage ? readin.coverage : null;
    const plan = adapt && adapt.exists ? adapt.plan : null;

    if (cov && (cov.logline || cov.synopsis || cov.genre || cov.premise || (cov.key_events && cov.key_events.length))) {
      loglineEl.value = cov.logline || (plan && plan.logline) || "";
      const synParts = [];
      if (cov.synopsis && String(cov.synopsis).trim()) {
        synParts.push(String(cov.synopsis).trim());
      } else if (cov.premise && String(cov.premise).trim()) {
        synParts.push(String(cov.premise).trim());
      }
      if (Array.isArray(cov.key_events) && cov.key_events.length) {
        const cleanEvents = cov.key_events.filter(e => e && !/^\s*\(?not in source\)?\b/i.test(String(e)));
        if (cleanEvents.length) {
          synParts.push("Key Events:\n" + cleanEvents.map(e => `• ${e}`).join("\n"));
        }
      }
      if (plan && plan.ending && !synParts.some(p => p.includes(plan.ending))) {
        synParts.push(`Ending: ${plan.ending}`);
      }
      if (!synParts.length && readin && readin.treatment && readin.treatment.trim()) {
        synParts.push(readin.treatment.trim().slice(0, 600));
      }
      synopsisEl.value = synParts.join("\n\n");

      const metaBits = [`Book: ${slug}`];
      if (cov.verdict) metaBits.push(`Verdict: ${cov.verdict}`);
      if (cov.genre) metaBits.push(`Genre: ${cov.genre}`);
      if (cov.tone) metaBits.push(`Tone: ${cov.tone}`);
      if (cov.length) metaBits.push(`Target: ${cov.length}`);
      if (metaEl) metaEl.textContent = metaBits.join(" · ");

      if (extraEl) {
        const extras = [];
        if (cov.verdict) {
          const vColor = cov.verdict === "Recommend" ? "#34d399" : (cov.verdict === "Pass" ? "#f87171" : "#fbbf24");
          extras.push(`<div><strong style="color:${vColor}">Coverage Verdict: ${cov.verdict}</strong>${cov.verdict_reason ? ` — ${cov.verdict_reason}` : ""}</div>`);
        }
        if (cov.coverage_notes && typeof cov.coverage_notes === "object") {
          const cn = cov.coverage_notes;
          ["premise", "structure", "characters", "dialogue"].forEach(k => {
            if (cn[k]) extras.push(`<div><strong style="color:#f59e0b">${k.charAt(0).toUpperCase() + k.slice(1)} Notes:</strong> ${cn[k]}</div>`);
          });
        } else if (cov.notes) {
          extras.push(`<div><strong style="color:#f59e0b">Coverage Notes:</strong> ${cov.notes}</div>`);
        }
        if (Array.isArray(cov.themes) && cov.themes.length) {
          extras.push(`<div><strong style="color:#f59e0b">Themes:</strong> ${cov.themes.join(", ")}</div>`);
        }
        if (Array.isArray(cov.characters) && cov.characters.length) {
          extras.push(`<div><strong style="color:#f59e0b">Key Characters:</strong> ${cov.characters.map(c => `${c.name}${c.role ? ` (${c.role})` : ""}`).join(", ")}</div>`);
        }
        if (cov.filmable) {
          extras.push(`<div><strong style="color:#f59e0b">Filmability Notes:</strong> ${cov.filmable}</div>`);
        }
        if (extras.length) {
          extraEl.innerHTML = extras.join("");
          extraEl.classList.remove("hidden");
        }
      }

      if (badgeEl) {
        badgeEl.textContent = "✓ Coverage Loaded";
        badgeEl.className = "status-badge status-badge--synced";
      }
      return;
    }

    if (plan && (plan.logline || (plan.scenes && plan.scenes.length))) {
      loglineEl.value = plan.logline || "";
      const lines = [];
      if (plan.ending) lines.push(`Ending: ${plan.ending}`);
      if (Array.isArray(plan.scenes) && plan.scenes.length) {
        lines.push("Scenes Overview:\n" + plan.scenes.slice(0, 8).map(s => `• ${s.id} ${s.title}: ${s.summary || ""}`).join("\n"));
      }
      synopsisEl.value = lines.join("\n\n");
      if (metaEl) metaEl.textContent = `Book: ${slug} · Loaded from Film Plan (${(plan.scenes || []).length} scenes)`;
      if (badgeEl) {
        badgeEl.textContent = "✓ Plan Logline Loaded";
        badgeEl.className = "status-badge status-badge--synced";
      }
      return;
    }

    // No coverage or plan generated yet for this book
    if (metaEl) metaEl.textContent = `Book: "${slug}" — No coverage or logline generated yet. Click ✨ Generate Coverage to analyze this book.`;
    if (badgeEl) {
      badgeEl.textContent = "Not Generated Yet";
      badgeEl.className = "status-badge status-badge--drift";
    }
  }

  function initV2Coverage() {
    const btnReload = $("v2CovReload");
    const btnBuild = $("v2CovBuild");
    if (btnReload) btnReload.addEventListener("click", () => loadV2Coverage());
    if (btnBuild) {
      btnBuild.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnBuild.disabled = true;
        const metaEl = $("v2CovMeta");
        const cfg = _v2JobConfigForStep(3);
        if (metaEl) metaEl.textContent = `Starting coverage analysis for "${slug}"…`;
        try {
          const o = typeof window.options === "function" ? window.options() : {};
          await callApi("/api/read_it_in", { project: slug, engine: o.engine || "claude", claude_model: o.claude_model, force: true });
          watchV2JobProgress({ ...cfg, fresh: true });
        } catch (err) {
          if (/already running/i.test(String(err.message || ""))) {
            watchV2JobProgress({ ...cfg, fresh: false });
          } else {
            if (metaEl) metaEl.textContent = "Could not start coverage: " + err.message;
            btnBuild.disabled = false;
          }
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        activeProject = selProj.value || "";
        // Always refresh coverage & dynamic scope immediately on book change
        loadV2Coverage();
        loadV2Scope();
      });
    }
  }

  // ===== STEP 04: DYNAMIC BOOK-BASED FORMAT & RUNTIME SCOPE =====
  let v2ScopeChapters = [];
  let v2ScopeTotalWords = 0;

  function roundHalf(n) {
    return Math.max(0.5, Math.round(n * 2) / 2);
  }

  function updateV2ScopeEstimate() {
    const minEl = $("v2CustomMinutes");
    const clipEl = $("v2ClipSec");
    const aspectEl = $("v2Aspect");
    const modeEl = $("v2ScopeMode");
    const fromEl = $("v2ScopeFromCh");
    const toEl = $("v2ScopeToCh");
    const rangeBox = $("v2ScopeRangeBox");
    const estEl = $("v2ScopeEstimate");
    const badgeEl = $("v2ScopeBadge");

    const mode = modeEl ? modeEl.value : "full";
    if (rangeBox) {
      const showRange = mode === "range";
      rangeBox.classList.toggle("hidden", !showRange);
      rangeBox.style.display = showRange ? "flex" : "none";
    }

    const minutes = Math.max(0.5, parseFloat(minEl ? minEl.value : "5") || 5);
    const clipSec = Math.max(1, parseInt(clipEl ? clipEl.value : "5", 10) || 5);
    const aspect = aspectEl ? aspectEl.value : "16:9";
    const clips = Math.max(1, Math.ceil((minutes * 60) / clipSec));

    let scopeLabel = "Full Book";
    if (mode === "pilot_ch1") {
      scopeLabel = "Pilot (Chapter 1 only)";
    } else if (mode === "trailer") {
      scopeLabel = "Trailer / Key Highlights";
    } else if (mode === "range" && fromEl && toEl && fromEl.value && toEl.value) {
      scopeLabel = `Chapters ${fromEl.value}–${toEl.value}`;
    } else if (v2ScopeChapters.length > 0) {
      scopeLabel = `All ${v2ScopeChapters.length} chapter(s)`;
    }

    if (estEl) {
      estEl.textContent = `Estimated Output: ${minutes} min · ~${clips} video clips (at ${clipSec}s/clip) · ${aspect} · Scope: ${scopeLabel}`;
    }
    if (badgeEl) {
      badgeEl.textContent = `✓ ${minutes} min · ${aspect}`;
    }

    // Keep underlying legacy adaptation runtime box synced if present
    const legacyMin = $("adapt_minutes");
    if (legacyMin) legacyMin.value = String(Math.round(minutes));
  }

  function rebuildV2DurationOptions(slug, chapters, savedMinutes) {
    const sel = $("v2Duration");
    const minEl = $("v2CustomMinutes");
    const clipEl = $("v2ClipSec");
    if (!sel) return;

    const clipSec = Math.max(1, parseInt(clipEl ? clipEl.value : "5", 10) || 5);
    const mkClips = m => Math.max(1, Math.ceil((m * 60) / clipSec));
    const totalWords = chapters.reduce((acc, c) => acc + (Number(c.words) || 0), 0);
    v2ScopeChapters = chapters;
    v2ScopeTotalWords = totalWords;

    sel.textContent = "";

    // Group 1: Dynamic options computed directly from the current book's reading
    if (totalWords > 0) {
      const grpBook = document.createElement("optgroup");
      grpBook.label = `Dynamic Options for "${slug}" (${totalWords.toLocaleString()} words)`;

      const readMin = roundHalf(totalWords / 145);          // ~145 wpm spoken reading pace
      const faithfulMin = roundHalf(readMin * 0.7);         // ~70% dramatic adaptation
      const condensedMin = roundHalf(readMin * 0.3);        // ~30% fast-cut highlights
      const dynamicOpts = [
        { val: `book_faithful:${faithfulMin}`, min: faithfulMin, label: `🎬 Faithful Adaptation (~${faithfulMin} min · ~${mkClips(faithfulMin)} clips — 70% of this book)` },
        { val: `book_unabridged:${readMin}`, min: readMin, label: `📖 Unabridged / Full Reading (~${readMin} min · ~${mkClips(readMin)} clips — 100% of ${totalWords.toLocaleString()} words)` },
        { val: `book_condensed:${condensedMin}`, min: condensedMin, label: `⚡ Condensed Highlights (~${condensedMin} min · ~${mkClips(condensedMin)} clips — 30% fast cut)` },
      ];

      if (chapters.length > 1) {
        const epMin = roundHalf(faithfulMin / chapters.length);
        dynamicOpts.push({
          val: `book_episodic:${faithfulMin}`,
          min: faithfulMin,
          label: `📚 Episodic Series (${chapters.length} episodes × ~${epMin} min/ch · ${faithfulMin} min total)`
        });
        const ch1Words = Number(chapters[0].words) || Math.round(totalWords / chapters.length);
        const ch1Min = roundHalf(ch1Words / 145);
        dynamicOpts.push({
          val: `book_ch1:${ch1Min}`,
          min: ch1Min,
          label: `🎯 Chapter 1 Pilot (~${ch1Min} min · ~${mkClips(ch1Min)} clips — "${chapters[0].title || "Chapter 1"}")`
        });
      }

      dynamicOpts.forEach(o => {
        const opt = document.createElement("option");
        opt.value = o.val;
        opt.dataset.minutes = String(o.min);
        opt.textContent = o.label;
        grpBook.appendChild(opt);
      });
      sel.appendChild(grpBook);
    }

    // Group 2: Standard film, short, episode, and feature formats
    const grpStd = document.createElement("optgroup");
    grpStd.label = "Standard Film & Short Formats";
    const stdOpts = [
      { id: "std_micro30", min: 0.5, label: `Micro-Short (30 sec · ~${mkClips(0.5)} clips)` },
      { id: "std_trailer", min: 1, label: `Trailer / Teaser (1 min · ~${mkClips(1)} clips)` },
      { id: "std_reel", min: 1.5, label: `Social Short / Reel (90 sec · ~${mkClips(1.5)} clips)` },
      { id: "std_mini", min: 3, label: `Mini-Short (3 min · ~${mkClips(3)} clips)` },
      { id: "std_short", min: 5, label: `Short Film (5 min · ~${mkClips(5)} clips)` },
      { id: "std_ext_short", min: 10, label: `Extended Short (10 min · ~${mkClips(10)} clips)` },
      { id: "std_ep22", min: 22, label: `Half-Hour Episode (22 min · ~${mkClips(22)} clips)` },
      { id: "std_ep45", min: 45, label: `Featurette / TV Hour (45 min · ~${mkClips(45)} clips)` },
      { id: "std_feature90", min: 90, label: `Feature Film (90 min · ~${mkClips(90)} clips)` },
      { id: "std_epic120", min: 120, label: `Epic Feature (120 min · ~${mkClips(120)} clips)` },
      { id: "custom", min: savedMinutes || 5, label: "✂️ Custom Minutes (enter exact runtime below)" },
    ];
    stdOpts.forEach(o => {
      const opt = document.createElement("option");
      opt.value = `${o.id}:${o.min}`;
      opt.dataset.minutes = String(o.min);
      opt.textContent = o.label;
      grpStd.appendChild(opt);
    });
    sel.appendChild(grpStd);

    // Mirror Target Runtime & Adaptation Depth options into Step 01 Story Prompt Builder (#spbLength)
    const spbLen = $("spbLength");
    if (spbLen) {
      const prevSpb = spbLen.value;
      spbLen.textContent = "";
      Array.from(sel.children).forEach((grp) => {
        const cloned = grp.cloneNode(true);
        Array.from(cloned.querySelectorAll('option[value^="custom:"]')).forEach((o) => o.remove());
        if (cloned.children.length) spbLen.appendChild(cloned);
      });
      const targetMin = savedMinutes || (minEl ? parseFloat(minEl.value || "5") : 5);
      const matchByMin = Array.from(spbLen.options).find((o) => Math.abs(parseFloat(o.dataset.minutes || "0") - targetMin) < 0.26);
      const matchByPrev = Array.from(spbLen.options).find((o) => o.value === prevSpb);
      if (savedMinutes && matchByMin) {
        spbLen.value = matchByMin.value;
      } else if (matchByPrev) {
        spbLen.value = matchByPrev.value;
      } else if (matchByMin) {
        spbLen.value = matchByMin.value;
      }
    }

    // Select best default: saved plan minutes if present, otherwise Faithful Adaptation (or 5 min short)
    if (savedMinutes && savedMinutes > 0) {
      if (minEl) minEl.value = String(savedMinutes);
      sel.value = `custom:${savedMinutes}`;
    } else if (sel.options.length > 0) {
      sel.selectedIndex = 0;
      const pickedMin = parseFloat(sel.options[0].dataset.minutes || "5") || 5;
      if (minEl) minEl.value = String(pickedMin);
    }

    // Populate chapter range dropdowns from this book's chapters
    const fromEl = $("v2ScopeFromCh");
    const toEl = $("v2ScopeToCh");
    if (fromEl && toEl) {
      fromEl.textContent = "";
      toEl.textContent = "";
      chapters.forEach(c => {
        const label = `Ch ${c.n}: ${c.title || ""} (${c.words || 0}w)`;
        const o1 = document.createElement("option");
        o1.value = String(c.n);
        o1.textContent = label;
        const o2 = document.createElement("option");
        o2.value = String(c.n);
        o2.textContent = label;
        fromEl.appendChild(o1);
        toEl.appendChild(o2);
      });
      if (chapters.length > 0) {
        fromEl.value = String(chapters[0].n);
        toEl.value = String(chapters[chapters.length - 1].n);
      }
    }

    updateV2ScopeEstimate();
  }

  async function loadV2Scope() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const statsEl = $("v2ScopeBookStats");

    if (!slug) {
      if (statsEl) statsEl.textContent = "Pick or save a book in Step 01 to dynamically calculate runtime options from its text.";
      rebuildV2DurationOptions("", [], null);
      return;
    }

    if (statsEl) statsEl.textContent = `Reading "${slug}" word count and chapters…`;
    let chaps = [], savedMinutes = null;
    try {
      const ch = await callApi(`/api/chapters?project=${encodeURIComponent(slug)}`);
      if (ch && Array.isArray(ch.chapters)) chaps = ch.chapters;
    } catch (e) {}
    try {
      const ad = await callApi(`/api/adaptation?project=${encodeURIComponent(slug)}`);
      if (ad && ad.exists && ad.plan && ad.plan.runtime_minutes) {
        savedMinutes = Number(ad.plan.runtime_minutes);
      }
    } catch (e) {}
    if (!savedMinutes) {
      try {
        const gp = await callApi(`/api/global_params?project=${encodeURIComponent(slug)}`);
        if (gp && gp.target_minutes) {
          savedMinutes = Number(gp.target_minutes);
        }
      } catch (e) {}
    }

    const totalWords = chaps.reduce((acc, c) => acc + (Number(c.words) || 0), 0);
    if (statsEl) {
      if (totalWords > 0) {
        const readMin = roundHalf(totalWords / 145);
        statsEl.innerHTML = `<strong style="color:#f59e0b">${slug}</strong> · <strong>${chaps.length}</strong> chapter(s) · <strong>${totalWords.toLocaleString()}</strong> words · ~<strong>${readMin} min</strong> unabridged spoken reading time`;
      } else {
        statsEl.textContent = `Book "${slug}" has not been split into chapters yet — showing standard film formats. Run Read Book in Step 01/02 to unlock word-count-based options.`;
      }
    }

    // Restore the aspect ratio saved with the last approval (production.json, else the adaptation plan)
    try {
      const aspEl = $("v2Aspect");
      if (aspEl) {
        let savedAspect = "";
        try {
          const pr = await callApi(`/api/production?project=${encodeURIComponent(slug)}`);
          savedAspect = (pr && pr.settings && pr.settings.aspect) || "";
        } catch (e) {}
        if (!savedAspect) {
          try {
            const ad2 = await callApi(`/api/adaptation?project=${encodeURIComponent(slug)}`);
            savedAspect = (ad2 && ad2.exists && ad2.plan && ad2.plan.aspect) || "";
          } catch (e) {}
        }
        if (savedAspect && [...aspEl.options].some(o => o.value === savedAspect)) aspEl.value = savedAspect;
      }
    } catch (e) {}

    rebuildV2DurationOptions(slug, chaps, savedMinutes);
  }

  function initV2Scope() {
    const sel = $("v2Duration");
    const minEl = $("v2CustomMinutes");
    const clipEl = $("v2ClipSec");
    const aspectEl = $("v2Aspect");
    const modeEl = $("v2ScopeMode");
    const fromEl = $("v2ScopeFromCh");
    const toEl = $("v2ScopeToCh");
    const btnReload = $("v2ScopeReload");

    const persistScopeMinutes = () => {
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      const mins = parseFloat(minEl ? minEl.value : "0") || 0;
      const aspect = aspectEl ? aspectEl.value : "";
      const clipSec = clipEl ? (parseInt(clipEl.value, 10) || 5) : 5;
      const scopeMode = modeEl ? modeEl.value : "";
      if (slug && (mins > 0 || aspect)) {
        callApi("/api/v2_scope_save", {
          project: slug,
          target_minutes: mins,
          aspect,
          clip_sec: clipSec,
          scope_mode: scopeMode,
        }).catch(() => {});
      }
    };

    if (sel) {
      sel.addEventListener("change", () => {
        const opt = sel.options[sel.selectedIndex];
        if (opt && opt.dataset.minutes && minEl) {
          minEl.value = opt.dataset.minutes;
        }
        // If user picks the Chapter 1 Pilot preset, auto-sync Scope Mode
        if (opt && opt.value.startsWith("book_ch1:") && modeEl) {
          modeEl.value = "pilot_ch1";
        } else if (opt && opt.value.startsWith("std_trailer:") && modeEl) {
          modeEl.value = "trailer";
        }
        updateV2ScopeEstimate();
        persistScopeMinutes();
      });
    }

    if (minEl) {
      minEl.addEventListener("input", updateV2ScopeEstimate);
      minEl.addEventListener("change", persistScopeMinutes);
    }
    if (clipEl) {
      clipEl.addEventListener("change", () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const curMin = parseFloat(minEl ? minEl.value : "5") || 5;
        rebuildV2DurationOptions(slug, v2ScopeChapters, curMin);
        persistScopeMinutes();
      });
    }
    [aspectEl, modeEl, fromEl, toEl].forEach(el => {
      if (el) el.addEventListener("change", () => {
        updateV2ScopeEstimate();
        persistScopeMinutes();
      });
    });
    const step4NextBtn = document.querySelector("#panel-step-4 .btn-step-next");
    if (step4NextBtn) {
      step4NextBtn.addEventListener("click", persistScopeMinutes);
    }
    if (btnReload) btnReload.addEventListener("click", () => loadV2Scope());
  }

  // ===== STEP 05: STORY STRUCTURE, BEATS & SCENE BREAKDOWN =====
  async function v2AdaptEdit(body) {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;
    try {
      await callApi("/api/adaptation_edit", { project: slug, ...body });
      await loadV2StoryBreakdown();
      checkStepStorylineDrift();
    } catch (err) {
      alert("Could not update scene breakdown: " + err.message);
    }
  }

  async function loadV2StoryBreakdown() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const summaryEl = $("v2BeatsSummary");
    const badgeEl = $("v2BeatsBadge");
    const emptyEl = $("v2BeatsEmpty");
    const gridEl = $("v2BeatsGrid");
    const tbody = $("v2BreakdownBody");
    const countEl = $("v2BreakdownCount");
    const treatDetails = $("v2TreatmentDetails");
    const treatText = $("v2TreatmentText");

    if (!gridEl || !tbody) return;
    if (!slug) {
      if (summaryEl) summaryEl.textContent = "Pick or save a story in Step 01 first.";
      if (emptyEl) emptyEl.classList.remove("hidden");
      gridEl.textContent = "";
      tbody.textContent = "";
      return;
    }

    if (summaryEl) summaryEl.textContent = "Loading story acts, beats, and scene breakdown…";
    let adapt = null, readin = null, chaps = null;
    try { adapt = await callApi(`/api/adaptation?project=${encodeURIComponent(slug)}`); } catch (e) {}
    try { readin = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`); } catch (e) {}
    if (!adapt || !adapt.exists) {
      try { chaps = await callApi(`/api/chapters?project=${encodeURIComponent(slug)}`); } catch (e) {}
    }

    const plan = adapt && adapt.exists ? adapt.plan : null;
    const scenes = (plan && Array.isArray(plan.scenes)) ? plan.scenes : [];
    const beatsActs = (readin && readin.beats && Array.isArray(readin.beats.acts)) ? readin.beats.acts : [];
    const treatment = (readin && readin.treatment) ? readin.treatment.trim() : "";

    // Treatment panel
    if (treatDetails && treatText) {
      if (treatment) {
        treatText.textContent = treatment;
        treatDetails.classList.remove("hidden");
      } else {
        treatDetails.classList.add("hidden");
      }
    }

    // 1. Render Act-by-Act Beat Sheet
    gridEl.textContent = "";
    if (beatsActs.length > 0) {
      beatsActs.forEach((act, idx) => {
        const card = document.createElement("div");
        card.className = "deliverable-card";
        const pct = act.share ? ` (${Math.round(act.share * 100)}%)` : "";
        const h = document.createElement("span");
        h.className = "deliverable-title";
        h.textContent = `${act.name || `Act ${idx + 1}`}${pct}`;
        card.appendChild(h);

        if (act.purpose) {
          const p = document.createElement("p");
          p.className = "deliverable-desc";
          p.style.marginBottom = "8px";
          p.textContent = act.purpose;
          card.appendChild(p);
        }

        const ol = document.createElement("ol");
        ol.style.cssText = "margin:0;padding-left:18px;font-size:var(--text-xs);color:#cbd5e1;display:flex;flex-direction:column;gap:6px;";
        (act.beats || []).forEach((b, bIdx) => {
          const li = document.createElement("li");
          const titleEl = document.createElement("strong");
          titleEl.style.color = "#f59e0b";
          titleEl.textContent = b.name || b.beat || `Beat ${b.n ?? (bIdx + 1)}`;
          li.appendChild(titleEl);
          const descText = b.description || b.summary || "";
          if (descText) li.appendChild(document.createTextNode(`: ${descText}`));
          if (b.viewer_expectation || b.open_loop) {
            const meta = document.createElement("div");
            meta.style.cssText = "margin-top:3px;padding-left:8px;border-left:2px solid #334155;color:#94a3b8;font-size:11px;display:flex;flex-direction:column;gap:2px";
            if (b.viewer_expectation) {
              const ex = document.createElement("span");
              ex.textContent = `👁 Expects: ${b.viewer_expectation}`;
              meta.appendChild(ex);
            }
            if (b.open_loop) {
              const lp = document.createElement("span");
              lp.style.color = "#38bdf8";
              lp.textContent = `🪝 Open loop: ${b.open_loop}`;
              meta.appendChild(lp);
            }
            li.appendChild(meta);
          }
          ol.appendChild(li);
        });
        card.appendChild(ol);
        gridEl.appendChild(card);
      });
    } else if (scenes.length > 0) {
      // Group plan scenes by Act so every story beat is visible even without readin beats
      const byAct = new Map();
      scenes.forEach(s => {
        const a = s.act || 1;
        if (!byAct.has(a)) byAct.set(a, []);
        byAct.get(a).push(s);
      });
      [...byAct.entries()].sort((a, b) => a[0] - b[0]).forEach(([actNum, actScenes]) => {
        const card = document.createElement("div");
        card.className = "deliverable-card";
        const h = document.createElement("span");
        h.className = "deliverable-title";
        const sec = actScenes.reduce((acc, s) => acc + (Number(s.seconds) || 0), 0);
        h.textContent = `Act ${actNum} · ${actScenes.length} scene(s) (${Math.round(sec)}s)`;
        card.appendChild(h);

        const ol = document.createElement("ol");
        ol.style.cssText = "margin:6px 0 0;padding-left:18px;font-size:var(--text-xs);color:#cbd5e1;display:flex;flex-direction:column;gap:6px;";
        actScenes.forEach(s => {
          const li = document.createElement("li");
          li.innerHTML = `<strong style="color:#f59e0b">${s.id} ${s.title || ""}</strong>: ${s.summary || ""}`;
          ol.appendChild(li);
        });
        card.appendChild(ol);
        gridEl.appendChild(card);
      });
    } else {
      const p = document.createElement("p");
      p.style.cssText = "color:#94a3b8;font-size:var(--text-sm);margin:0;";
      p.textContent = "No act/beat sheet generated yet. Click '✨ Generate / Rebuild Beats' above to analyze the book into acts and beats.";
      gridEl.appendChild(p);
    }

    // 2. Render Complete Scene-by-Scene Story Breakdown Table
    tbody.textContent = "";
    if (scenes.length > 0) {
      if (emptyEl) emptyEl.classList.add("hidden");
      const rt = adapt.runtime || {};
      const totalBeats = beatsActs.reduce((acc, a) => acc + (a.beats ? a.beats.length : 0), 0);
      if (summaryEl) {
        summaryEl.innerHTML = `<strong style="color:#f59e0b">${scenes.length} scenes</strong>` +
          (totalBeats ? ` · <strong>${totalBeats} story beats</strong>` : "") +
          ` · ${adapt.active_clips || 0} clips · ${rt.minutes || "?"} min planned` +
          (plan.logline ? `<div style="margin-top:4px;color:#94a3b8;font-size:var(--text-xs)">${plan.logline}</div>` : "");
      }
      if (badgeEl) {
        badgeEl.textContent = plan.stale ? "⚠️ Chapters Changed — Rebuild Recommended" : `✓ ${scenes.length} Scenes Planned`;
        badgeEl.className = "status-badge " + (plan.stale ? "status-badge--drift" : "status-badge--synced");
      }
      if (countEl) countEl.textContent = `Showing all ${scenes.length} scenes`;

      scenes.forEach((s, i) => {
        const tr = document.createElement("tr");
        tr.dataset.sceneId = s.id;
        tr.style.borderBottom = "1px solid #1e293b";

        const tdId = document.createElement("td");
        tdId.style.cssText = "padding:8px;font-weight:700;color:#f59e0b;white-space:nowrap;";
        tdId.textContent = s.id;

        const tdAct = document.createElement("td");
        tdAct.style.padding = "8px";
        tdAct.textContent = String(s.act || 1);

        const tdTitle = document.createElement("td");
        tdTitle.style.padding = "8px";
        const inpTitle = document.createElement("input");
        inpTitle.type = "text";
        inpTitle.value = s.title || "";
        inpTitle.maxLength = 100;
        inpTitle.dataset.beatField = "title";
        inpTitle.setAttribute("aria-label", `Scene ${s.id} title`);
        inpTitle.style.cssText = "width:100%;min-width:140px;padding:4px 6px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:4px;";
        inpTitle.addEventListener("change", () => v2AdaptEdit({ action: "rename", id: s.id, title: inpTitle.value }));
        tdTitle.appendChild(inpTitle);

        const tdCh = document.createElement("td");
        tdCh.style.cssText = "padding:8px;white-space:nowrap;color:#94a3b8;";
        tdCh.textContent = Array.isArray(s.chapters) ? s.chapters.join(", ") : "";

        const tdClips = document.createElement("td");
        tdClips.style.padding = "8px";
        const inpClips = document.createElement("input");
        inpClips.type = "number";
        inpClips.min = 1;
        inpClips.max = 500;
        inpClips.value = s.clips || 1;
        inpClips.dataset.beatField = "clips";
        inpClips.setAttribute("aria-label", `Scene ${s.id} clips`);
        inpClips.style.cssText = "width:58px;padding:4px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:4px;";
        inpClips.addEventListener("change", () => v2AdaptEdit({ action: "set_clips", id: s.id, clips: Number(inpClips.value) }));
        tdClips.appendChild(inpClips);

        const tdSec = document.createElement("td");
        tdSec.style.cssText = "padding:8px;white-space:nowrap;color:#94a3b8;";
        tdSec.textContent = `${s.seconds || 0}s`;

        const tdSum = document.createElement("td");
        tdSum.style.cssText = "padding:8px;color:#e2e8f0;min-width:280px;";
        const inpSum = document.createElement("textarea");
        inpSum.rows = 3;
        inpSum.value = s.summary || "";
        inpSum.dataset.beatField = "summary";
        inpSum.setAttribute("aria-label", `Scene ${s.id} scene breakdown summary`);
        inpSum.style.cssText = "width:100%;min-width:260px;box-sizing:border-box;padding:5px 7px;background:#0a0d14;color:#e2e8f0;border:1px solid #334155;border-radius:4px;font-family:inherit;font-size:var(--text-xs);line-height:1.45;resize:vertical;";
        inpSum.addEventListener("change", () => v2AdaptEdit({ action: "save_rows", rows: [{ id: s.id, summary: inpSum.value }] }));
        tdSum.appendChild(inpSum);

        const hasTags = Boolean(s.scene_type || s.sequence || (Array.isArray(s.story_beats) && s.story_beats.length));
        const arcEntries = [
          ["Purpose", s.purpose],
          ["Goal", s.goal],
          ["Conflict", s.conflict],
          ["Change", s.turning_point],
          ["Outcome", s.outcome],
        ].filter(([, val]) => Boolean(val));
        if (hasTags || arcEntries.length) {
          const metaBox = document.createElement("div");
          metaBox.style.cssText = "margin-top:5px;display:flex;flex-direction:column;gap:4px;font-size:11px;color:#94a3b8;line-height:1.35;";
          if (hasTags) {
            const tagsRow = document.createElement("div");
            tagsRow.style.cssText = "display:flex;flex-wrap:wrap;gap:4px;";
            if (s.scene_type) {
              const st = document.createElement("span");
              st.style.cssText = "background:rgba(59,130,246,0.16);color:#93c5fd;border:1px solid rgba(59,130,246,0.35);padding:1px 6px;border-radius:999px;font-size:10.5px;font-weight:700";
              st.textContent = s.scene_type;
              tagsRow.appendChild(st);
            }
            if (s.sequence) {
              const sq = document.createElement("span");
              sq.style.cssText = "background:rgba(16,185,129,0.14);color:#6ee7b7;border:1px solid rgba(16,185,129,0.35);padding:1px 6px;border-radius:999px;font-size:10.5px";
              sq.textContent = `Seq: ${s.sequence}`;
              tagsRow.appendChild(sq);
            }
            (Array.isArray(s.story_beats) ? s.story_beats : []).forEach(sb => {
              const b = document.createElement("span");
              b.style.cssText = "background:rgba(245,158,11,0.14);color:#fde68a;border:1px solid rgba(245,158,11,0.35);padding:1px 6px;border-radius:999px;font-size:10.5px";
              b.textContent = `⚡ ${sb}`;
              tagsRow.appendChild(b);
            });
            metaBox.appendChild(tagsRow);
          }
          if (arcEntries.length) {
            const arcDiv = document.createElement("div");
            arcEntries.forEach(([k, val], idx) => {
              if (idx > 0) arcDiv.appendChild(document.createTextNode(" · "));
              const strong = document.createElement("strong");
              strong.textContent = `${k}: `;
              arcDiv.appendChild(strong);
              arcDiv.appendChild(document.createTextNode(val));
            });
            metaBox.appendChild(arcDiv);
          }
          tdSum.appendChild(metaBox);
        }

        const tdActs = document.createElement("td");
        tdActs.style.cssText = "padding:8px;white-space:nowrap;display:flex;gap:4px;flex-wrap:wrap;";
        const mkBtn = (label, fn, cls = "btn btn--ghost") => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = cls;
          b.style.cssText = "padding:3px 7px;font-size:var(--text-xs);";
          b.textContent = label;
          b.addEventListener("click", fn);
          return b;
        };
        if (i > 0) tdActs.appendChild(mkBtn("↑", () => v2AdaptEdit({ action: "move", id: s.id, direction: -1 })));
        if (i + 1 < scenes.length) {
          tdActs.appendChild(mkBtn("↓", () => v2AdaptEdit({ action: "move", id: s.id, direction: 1 })));
          tdActs.appendChild(mkBtn("Join", () => {
            if (confirm(`Join ${s.id} with the next scene?`)) v2AdaptEdit({ action: "merge", id: s.id });
          }));
        }
        tdActs.appendChild(mkBtn("Drop", () => {
          if (confirm(`Drop scene ${s.id} ("${s.title}")?`)) v2AdaptEdit({ action: "drop", id: s.id });
        }));
        tdActs.appendChild(mkBtn("Script ➔", () => {
          spActiveIdx = i;
          spViewMode = "single";
          activateStep(6);
        }, "btn btn--secondary"));

        [tdId, tdAct, tdTitle, tdCh, tdClips, tdSec, tdSum, tdActs].forEach(td => tr.appendChild(td));
        tbody.appendChild(tr);
      });
    } else if (chaps && Array.isArray(chaps.chapters) && chaps.chapters.length > 0) {
      if (emptyEl) emptyEl.classList.remove("hidden");
      if (summaryEl) summaryEl.textContent = `No scene breakdown yet — showing ${chaps.chapters.length} source chapter(s) ready to be broken into beats & scenes.`;
      if (badgeEl) {
        badgeEl.textContent = `${chaps.chapters.length} Chapters (Plan Pending)`;
        badgeEl.className = "status-badge status-badge--working";
      }
      if (countEl) countEl.textContent = `${chaps.chapters.length} chapters`;
      chaps.chapters.forEach(c => {
        const tr = document.createElement("tr");
        tr.style.borderBottom = "1px solid #1e293b";
        tr.innerHTML = `<td style="padding:8px;font-weight:700;color:#f59e0b">CH${String(c.n).padStart(2, "0")}</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px;color:#f8fafc">${c.title || `Chapter ${c.n}`}</td>` +
          `<td style="padding:8px">${c.n}</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px;color:#94a3b8">${c.starts_with || ""} (${c.words || 0} words)</td>` +
          `<td style="padding:8px;color:#64748b">Pending plan</td>`;
        tbody.appendChild(tr);
      });
    } else {
      if (emptyEl) emptyEl.classList.remove("hidden");
      if (summaryEl) summaryEl.textContent = "No breakdown found yet for this project.";
      if (badgeEl) {
        badgeEl.textContent = "Not Planned Yet";
        badgeEl.className = "status-badge status-badge--drift";
      }
      if (countEl) countEl.textContent = "0 scenes";
    }
  }

  function initV2StoryBreakdown() {
    const btnReload = $("v2BeatsReload");
    const btnBuild = $("v2BeatsBuild");
    const btnSyncFromScript = $("v2BeatsSyncFromScript");
    if (btnReload) btnReload.addEventListener("click", () => loadV2StoryBreakdown());
    if (btnSyncFromScript) {
      btnSyncFromScript.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or open a project first."); return; }
        btnSyncFromScript.disabled = true;
        const summaryEl = $("v2BeatsSummary");
        if (summaryEl) summaryEl.textContent = "Syncing Step 05 Story Outline & Beat Sheet from Step 06 Screenplay…";
        try {
          const res = await callApi("/api/v2_beats_sync_from_screenplay", { project: slug });
          await loadV2StoryBreakdown();
          if (summaryEl) summaryEl.textContent = `✓ Synced ${res.scenes_synced || 0} scene(s) & ${res.beats_synced || 0} beat(s) from Screenplay.`;
        } catch (err) {
          if (summaryEl) summaryEl.textContent = "Could not sync from screenplay: " + (err.message || err);
        } finally {
          btnSyncFromScript.disabled = false;
        }
      });
    }
    if (btnBuild) {
      btnBuild.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnBuild.disabled = true;
        const summaryEl = $("v2BeatsSummary");
        const cfg = _v2JobConfigForStep(5);
        if (summaryEl) summaryEl.textContent = "Starting story breakdown & beat sheet generation…";
        try {
          const o = typeof window.options === "function" ? window.options() : {};
          await callApi("/api/read_it_in", { project: slug, engine: o.engine || "claude", claude_model: o.claude_model, force: true });
          watchV2JobProgress({ ...cfg, fresh: true });
        } catch (err) {
          if (/already running/i.test(String(err.message || ""))) {
            watchV2JobProgress({ ...cfg, fresh: false });
          } else {
            if (summaryEl) summaryEl.textContent = "Could not start breakdown: " + err.message;
            btnBuild.disabled = false;
          }
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 5) loadV2StoryBreakdown();
      });
    }
  }

  // ===== STEP 06: MULTI-SCENE SCREENPLAY EDITOR =====
  let spScenesData = [];
  let spFlagsData = {};
  let spActiveIdx = 0;
  let spViewMode = "single"; // "single" | "all"
  let spSourceKind = "adaptation"; // "adaptation" | "readin" | "chapters"
  let spFilter = "D"; // "A" | "D" | "T" | "AD" | "AT" | "DT" | "ADT" - default to Dialogue only

  function spElementsToText(els, filter) {
    if (!Array.isArray(els)) return "";
    const f = (filter || spFilter).toUpperCase();
    // Parse filter: can be single letters (A, D, T) or combinations (AD, AT, DT, ADT)
    const allowed = new Set(f.split(""));
    return els.filter(e => {
      const typeChar = e.type === "dialogue" ? "D" : (e.type === "transition" ? "T" : "A");
      return allowed.has(typeChar);
    }).map(e => {
      if (e.type === "dialogue") {
        return `D ${e.character}${e.note ? ` (${e.note})` : ""}: ${e.text}`;
      }
      return `${e.type === "transition" ? "T" : "A"}: ${e.text}`;
    }).join("\n");
  }

  function spTextToElements(text) {
    const els = [];
    for (const raw of String(text || "").split("\n")) {
      const line = raw.trim();
      if (!line) continue;
      let m;
      if ((m = line.match(/^A:\s*(.+)$/))) {
        els.push({ type: "action", text: m[1] });
      } else if ((m = line.match(/^T:\s*(.+)$/))) {
        els.push({ type: "transition", text: m[1] });
      } else if ((m = line.match(/^D\s+([^():]+?)\s*(?:\(([^)]*)\))?\s*:\s*(.+)$/))) {
        els.push({ type: "dialogue", character: m[1].trim(), note: m[2] || undefined, text: m[3] });
      } else {
        // Treat plain lines as action so novices don't get blocked by syntax errors
        els.push({ type: "action", text: line });
      }
    }
    return els;
  }

  let spDraftEdits = {};

  function _spMergeFilteredElements(origElements, editedText, filterStr) {
    const parsed = spTextToElements(editedText);
    const f = String(filterStr || "ADT").toUpperCase();
    if (f === "ADT" || !Array.isArray(origElements) || !origElements.length) {
      return parsed;
    }
    const allowed = new Set();
    if (f.includes("A")) allowed.add("action");
    if (f.includes("D")) allowed.add("dialogue");
    if (f.includes("T")) allowed.add("transition");
    // Replace only the visible types in order, keeping hidden element types intact
    const out = [];
    let pIdx = 0;
    for (const el of origElements) {
      const typ = String((el && el.type) || "action").toLowerCase();
      if (allowed.has(typ)) {
        if (pIdx < parsed.length) {
          out.push(parsed[pIdx++]);
        }
      } else {
        out.push(el);
      }
    }
    while (pIdx < parsed.length) {
      out.push(parsed[pIdx++]);
    }
    return out;
  }

  function _spCaptureCurrentSingleDraft() {
    if (spViewMode !== "single" || spSourceKind !== "adaptation") return;
    const s = spScenesData[spActiveIdx];
    if (!s) return;
    const headingEl = $("v2SpHeading");
    const bodyEl = $("v2SpBody");
    if (!headingEl || !bodyEl) return;
    const origHeading = (s.screenplay && s.screenplay.heading) || s.heading || "";
    const origBody = s.screenplay ? spElementsToText(s.screenplay.elements, spFilter) : (s.text || "");
    if (headingEl.value !== origHeading || bodyEl.value !== origBody) {
      const origEls = (s.screenplay && Array.isArray(s.screenplay.elements)) ? s.screenplay.elements : [];
      spDraftEdits[s.id] = {
        heading: headingEl.value,
        elements: _spMergeFilteredElements(origEls, bodyEl.value, spFilter),
      };
    }
  }

  function renderV2Screenplay() {
    const pills = $("v2SpPills");
    const countEl = $("v2SpCount");
    const emptyEl = $("v2SpEmpty");
    const singleBox = $("v2SpSingleBox");
    const allBox = $("v2SpAllBox");
    const prevBtn = $("v2SpPrev");
    const nextBtn = $("v2SpNext");
    const btnSingle = $("v2SpViewSingle");
    const btnAll = $("v2SpViewAll");

    if (!pills || !countEl) return;

    if (!spScenesData.length) {
      pills.innerHTML = "";
      countEl.textContent = "0 scenes";
      if (emptyEl) emptyEl.classList.remove("hidden");
      if (singleBox) singleBox.classList.add("hidden");
      if (allBox) allBox.classList.add("hidden");
      if (prevBtn) prevBtn.disabled = true;
      if (nextBtn) nextBtn.disabled = true;
      return;
    }

    if (emptyEl) emptyEl.classList.add("hidden");
    spActiveIdx = Math.max(0, Math.min(spScenesData.length - 1, spActiveIdx));
    countEl.textContent = `Scene ${spActiveIdx + 1} of ${spScenesData.length}`;
    if (prevBtn) prevBtn.disabled = spActiveIdx <= 0;
    if (nextBtn) nextBtn.disabled = spActiveIdx >= spScenesData.length - 1;

    // Render scene pills (preserving horizontal scroll position across selections)
    preserveHorizontalScroll(pills, () => {
      pills.textContent = "";
      spScenesData.forEach((s, idx) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "step-pill scene-pill" + (idx === spActiveIdx && spViewMode === "single" ? " active" : "");
        const hasFlag = spFlagsData && spFlagsData[s.id] && spFlagsData[s.id].length > 0;
        const isDirty = !!spDraftEdits[s.id];
        b.textContent = `${s.id}: ${s.title || "Untitled"}${isDirty ? " •" : ""}${hasFlag ? " ⚠️" : ""}`;
        b.title = s.summary || s.title || s.id;
        b.addEventListener("click", () => {
          _spCaptureCurrentSingleDraft();
          spActiveIdx = idx;
          spViewMode = "single";
          renderV2Screenplay();
        });
        pills.appendChild(b);
      });
    });

    // View mode toggle buttons
    if (btnSingle) {
      btnSingle.className = "btn " + (spViewMode === "single" ? "btn--primary" : "btn--ghost");
    }
    if (btnAll) {
      btnAll.className = "btn " + (spViewMode === "all" ? "btn--primary" : "btn--ghost");
    }
    const saveAllBtns = [ $("v2SpSaveAll"), ...Array.from(document.querySelectorAll(".v2-sp-save-all-btn")) ].filter(Boolean);
    saveAllBtns.forEach((b) => {
      b.disabled = spSourceKind !== "adaptation" || !spScenesData.length;
    });

    if (spViewMode === "single") {
      if (singleBox) singleBox.classList.remove("hidden");
      if (allBox) {
        allBox.classList.add("hidden");
        allBox.style.display = "none";
      }
      const s = spScenesData[spActiveIdx];
      const draft = spDraftEdits[s.id];
      const meta = $("v2SpSceneMeta");
      const heading = $("v2SpHeading");
      const body = $("v2SpBody");
      const saveBtn = $("v2SpSave");
      const saveMsg = $("v2SpSaveMsg");

      if (meta) {
        const dur = s.seconds ? ` · ${s.seconds}s` : "";
        const summary = s.summary ? ` — ${s.summary}` : "";
        meta.innerHTML = `<strong style="color:#f59e0b">${s.id}</strong>: <strong style="color:#f8fafc">${s.title || ""}</strong>${dur}${summary}`;
      }
      if (heading) {
        heading.value = draft ? draft.heading : ((s.screenplay && s.screenplay.heading) || s.heading || "");
      }
      if (body) {
        body.value = draft
          ? spElementsToText(draft.elements, spFilter)
          : (s.screenplay ? spElementsToText(s.screenplay.elements, spFilter) : (s.text || ""));
      }
      if (saveBtn) {
        saveBtn.disabled = spSourceKind !== "adaptation";
        saveBtn.title = spSourceKind === "adaptation" ? "Save changes to this scene" : "Read-only preview (plan/write screenplay to edit)";
      }
      if (saveMsg) saveMsg.textContent = "";
    } else {
      if (singleBox) singleBox.classList.add("hidden");
      if (allBox) {
        allBox.classList.remove("hidden");
        allBox.style.display = "flex";
        allBox.textContent = "";
        spScenesData.forEach((s, idx) => {
          const draft = spDraftEdits[s.id];
          const card = document.createElement("div");
          card.dataset.spSceneId = s.id;
          card.style.cssText = "background:#0a0d14;border:1px solid #232d3f;border-radius:8px;padding:12px;";
          const headRow = document.createElement("div");
          headRow.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;";
          const title = document.createElement("strong");
          title.style.color = "#f59e0b";
          title.textContent = `${s.id}: ${s.title || "Untitled"}${s.seconds ? ` (${s.seconds}s)` : ""}`;
          const editBtn = document.createElement("button");
          editBtn.type = "button";
          editBtn.className = "btn btn--secondary";
          editBtn.style.cssText = "padding:3px 10px;font-size:var(--text-xs)";
          editBtn.textContent = "Edit Scene";
          editBtn.addEventListener("click", () => {
            spActiveIdx = idx;
            spViewMode = "single";
            renderV2Screenplay();
          });
          headRow.appendChild(title);
          headRow.appendChild(editBtn);
          card.appendChild(headRow);

          const curHeading = draft ? draft.heading : ((s.screenplay && s.screenplay.heading) || s.heading || "");
          const curBody = draft
            ? spElementsToText(draft.elements, spFilter)
            : (s.screenplay ? spElementsToText(s.screenplay.elements, spFilter) : (s.text || s.summary || ""));

          if (spSourceKind === "adaptation") {
            const hInp = document.createElement("input");
            hInp.type = "text";
            hInp.value = curHeading;
            hInp.setAttribute("aria-label", `${s.id} scene heading`);
            hInp.style.cssText = "width:100%;box-sizing:border-box;padding:5px 8px;margin-bottom:6px;background:#020617;color:#38bdf8;font-family:var(--font-mono);font-size:var(--text-xs);font-weight:700;border:1px solid #334155;border-radius:4px;";
            const bArea = document.createElement("textarea");
            bArea.rows = 6;
            bArea.value = curBody;
            bArea.spellcheck = false;
            bArea.setAttribute("aria-label", `${s.id} scene script`);
            bArea.style.cssText = "width:100%;box-sizing:border-box;padding:8px;background:#020617;color:#e2e8f0;font-family:var(--font-mono);font-size:var(--text-xs);line-height:1.5;border:1px solid #334155;border-radius:4px;resize:vertical;";
            const syncAllDraft = () => {
              const origEls = (s.screenplay && Array.isArray(s.screenplay.elements)) ? s.screenplay.elements : [];
              spDraftEdits[s.id] = {
                heading: hInp.value,
                elements: _spMergeFilteredElements(origEls, bArea.value, spFilter),
              };
            };
            hInp.addEventListener("input", syncAllDraft);
            bArea.addEventListener("input", syncAllDraft);
            card.appendChild(hInp);
            card.appendChild(bArea);
          } else {
            const slugLine = document.createElement("div");
            slugLine.style.cssText = "font-family:var(--font-mono);font-size:var(--text-xs);color:#38bdf8;margin-bottom:6px;";
            slugLine.textContent = curHeading || "(No heading yet)";
            card.appendChild(slugLine);

            const pre = document.createElement("pre");
            pre.style.cssText = "margin:0;white-space:pre-wrap;font-family:var(--font-mono);font-size:var(--text-xs);color:#e2e8f0;line-height:1.5;max-height:180px;overflow:auto;";
            pre.textContent = curBody || "(Not written yet)";
            card.appendChild(pre);
          }
          allBox.appendChild(card);
        });
      }
    }
  }

  async function loadV2Screenplay() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const countEl = $("v2SpCount");
    if (!slug) {
      spScenesData = [];
      renderV2Screenplay();
      return;
    }
    if (countEl) countEl.textContent = "Loading scenes…";

    // 1. Try /api/screenplay (adaptation film plan scenes)
    try {
      const r = await callApi(`/api/screenplay?project=${encodeURIComponent(slug)}`);
      if (r && Array.isArray(r.scenes) && r.scenes.length > 0) {
        spScenesData = r.scenes;
        spFlagsData = r.flags || {};
        spSourceKind = "adaptation";
        renderV2Screenplay();
        return;
      }
    } catch (e) { /* fall through */ }

    // 2. Fallback: try /api/readin script
    try {
      const rd = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`);
      if (rd && rd.script && rd.script.trim()) {
        const blocks = rd.script.split(/\n(?=(?:INT\.|EXT\.|INT\/EXT\.|SCENE\s+\d+))/i).filter(b => b.trim());
        spScenesData = blocks.map((blk, i) => {
          const lines = blk.trim().split("\n");
          return {
            id: `S${String(i + 1).padStart(2, "0")}`,
            title: lines[0].slice(0, 60),
            heading: lines[0],
            text: lines.slice(1).join("\n").trim(),
            summary: ""
          };
        });
        spFlagsData = {};
        spSourceKind = "readin";
        renderV2Screenplay();
        return;
      }
    } catch (e) { /* fall through */ }

    // 3. Fallback: try /api/chapters so user can still browse every chapter/scene
    try {
      const ch = await callApi(`/api/chapters?project=${encodeURIComponent(slug)}`);
      if (ch && Array.isArray(ch.chapters) && ch.chapters.length > 0) {
        spScenesData = ch.chapters.map(c => ({
          id: `CH${String(c.n).padStart(2, "0")}`,
          title: c.title || `Chapter ${c.n}`,
          heading: `CHAPTER ${c.n}: ${c.title || ""}`,
          text: c.starts_with || "",
          summary: `${c.words || 0} words`
        }));
        spFlagsData = {};
        spSourceKind = "chapters";
        renderV2Screenplay();
        return;
      }
    } catch (e) { /* fall through */ }

    spScenesData = [];
    renderV2Screenplay();
  }

  function initV2Screenplay() {
    const prevBtn = $("v2SpPrev");
    const nextBtn = $("v2SpNext");
    const btnSingle = $("v2SpViewSingle");
    const btnAll = $("v2SpViewAll");
    const btnRefresh = $("v2SpRefresh");
    const btnSave = $("v2SpSave");
    const btnExport = $("spExport");
    const btnImportFile = $("spImportFile");
    const filesSpan = $("spFiles");
    const filterSelect = $("v2SpFilter");
    const btnRewrite = $("v2SpRewrite");
    const btnClearInstructions = $("v2SpClearInstructions");
    const instructionsArea = $("v2SpInstructions");

    if (prevBtn) prevBtn.addEventListener("click", () => { _spCaptureCurrentSingleDraft(); if (spActiveIdx > 0) { spActiveIdx--; spViewMode = "single"; renderV2Screenplay(); } });
    if (nextBtn) nextBtn.addEventListener("click", () => { _spCaptureCurrentSingleDraft(); if (spActiveIdx < spScenesData.length - 1) { spActiveIdx++; spViewMode = "single"; renderV2Screenplay(); } });
    if (btnSingle) btnSingle.addEventListener("click", () => { spViewMode = "single"; renderV2Screenplay(); });
    if (btnAll) btnAll.addEventListener("click", () => { _spCaptureCurrentSingleDraft(); spViewMode = "all"; renderV2Screenplay(); });
    if (btnRefresh) btnRefresh.addEventListener("click", () => { spDraftEdits = {}; loadV2Screenplay(); });

    const singleHeadingEl = $("v2SpHeading");
    const singleBodyEl = $("v2SpBody");
    if (singleHeadingEl) singleHeadingEl.addEventListener("input", () => _spCaptureCurrentSingleDraft());
    if (singleBodyEl) singleBodyEl.addEventListener("input", () => _spCaptureCurrentSingleDraft());

    // Filter dropdown: element type filter
    if (filterSelect) {
      filterSelect.addEventListener("change", () => {
        _spCaptureCurrentSingleDraft();
        spFilter = filterSelect.value;
        renderV2Screenplay();
      });
    }

    // Clear instructions button
    if (btnClearInstructions && instructionsArea) {
      btnClearInstructions.addEventListener("click", () => {
        instructionsArea.value = "";
        instructionsArea.focus();
      });
    }

    // Update Scene (AI Rewrite) button
    if (btnRewrite && instructionsArea) {
      btnRewrite.addEventListener("click", async () => {
        const instructions = instructionsArea.value.trim();
        if (!instructions) {
          alert("Please enter additional instructions for the AI rewrite.");
          return;
        }
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) {
          alert("Pick a book first.");
          return;
        }
        const s = spScenesData[spActiveIdx];
        if (!s) {
          alert("No scene selected.");
          return;
        }

        btnRewrite.disabled = true;
        btnRewrite.textContent = "✨ Rewriting…";
        const saveMsg = $("v2SpSaveMsg");
        if (saveMsg) saveMsg.textContent = "AI rewriting scene…";

        try {
          const o = typeof window.options === "function" ? window.options() : {};   // the writer chosen in "Choose the AI to Write Prompts"
          await callApi("/api/screenplay_edit", {
            project: slug,
            action: "rewrite_scene",
            scene: s.id,
            instructions: instructions,
            engine: o.engine || "claude",
            claude_model: o.claude_model || ""
          });
          if (saveMsg) saveMsg.textContent = `✓ Scene ${s.id} rewritten. Refreshing…`;
          instructionsArea.value = ""; // Clear instructions after successful rewrite
          await loadV2Screenplay();
          await checkStepStorylineDrift();
        } catch (err) {
          console.error("Rewrite failed:", err);
          if (saveMsg) saveMsg.textContent = "Error: " + err.message;
        } finally {
          btnRewrite.disabled = false;
          btnRewrite.textContent = "✨ Update Scene (AI)";
        }
      });
    }

    // Export screenplay (creates .fdx, .fountain, .docx, .pdf)
    if (btnExport) {
      btnExport.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) return;
        try {
          btnExport.disabled = true;
          btnExport.textContent = "Exporting…";
          const result = await callApi("/api/readin_export", { project: slug, formats: ["fdx", "fountain", "docx", "pdf"] });
          if (result && result.exports) {
            filesSpan.innerHTML = result.exports.map(f => `<a class="btn btn--ghost" href="${f.url}" download>${f.name}</a>`).join(" ");
          }
          btnExport.textContent = "Export downloads (.fdx, .fountain, .docx, .pdf)";
        } catch (err) {
          console.error("Export failed:", err);
          btnExport.textContent = "Export downloads (.fdx, .fountain, .docx, .pdf)";
        } finally {
          btnExport.disabled = false;
        }
      });
    }

    // Import screenplay (.fdx or .fountain) — list files in steps/06_screenplay/ first (matching Manual), with Browse fallback
    if (btnImportFile) {
      let bypassPicker = false;
      const importTrigger = btnImportFile.closest("label") || btnImportFile;
      importTrigger.addEventListener("click", async (ev) => {
        if (bypassPicker) { bypassPicker = false; return; }
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) return;
        ev.preventDefault();
        let files = [];
        try {
          const res = await callApi(`/api/readin_import_files?project=${encodeURIComponent(slug)}`);
          files = (res && Array.isArray(res.files)) ? res.files : [];
        } catch (_) {}
        if (!files.length) {
          bypassPicker = true;
          btnImportFile.click();
          return;
        }
        const backdrop = document.createElement("div");
        backdrop.style.cssText = "position:fixed;inset:0;background:rgba(2,6,23,0.82);backdrop-filter:blur(5px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px";
        const box = document.createElement("div");
        box.style.cssText = "background:#0f172a;border:1px solid #f59e0b;border-radius:12px;max-width:480px;width:100%;padding:18px;color:#f8fafc;box-shadow:0 20px 50px rgba(0,0,0,0.75)";
        box.innerHTML = `<h3 style="margin:0 0 8px;font-size:16px;color:#f59e0b">📥 Import Screenplay (.fdx / .fountain)</h3>
          <p style="margin:0 0 12px;font-size:12.5px;color:#cbd5e1">Pick a screenplay file from <code>steps/06_screenplay/</code> or <code>books/</code>, or browse your computer:</p>
          <div class="v2-import-list" style="display:flex;flex-direction:column;gap:6px;max-height:240px;overflow:auto;margin-bottom:14px"></div>
          <div style="display:flex;justify-content:space-between;gap:8px">
            <button type="button" class="btn btn--secondary v2-imp-browse">📂 Browse Computer…</button>
            <button type="button" class="btn btn--ghost v2-imp-cancel">Cancel</button>
          </div>`;
        const listEl = box.querySelector(".v2-import-list");
        files.forEach((f) => {
          const rowBtn = document.createElement("button");
          rowBtn.type = "button";
          rowBtn.className = "btn btn--ghost";
          rowBtn.style.cssText = "justify-content:space-between;text-align:left;padding:8px 10px;border:1px solid #334155;border-radius:6px;font-size:12.5px";
          rowBtn.innerHTML = `<span><strong>${f.name}</strong> <span style="color:#94a3b8;font-size:11px">(${f.location})</span></span><span style="color:#f59e0b;font-size:11px">Import →</span>`;
          rowBtn.addEventListener("click", async () => {
            backdrop.remove();
            if (!confirm(`Import "${f.name}"? This will replace the current screenplay.`)) return;
            const progressEl = $("riProgress") || $("v2SpSaveMsg");
            if (progressEl) progressEl.textContent = `Importing ${f.name}…`;
            try {
              const result = await callApi("/api/readin_import", { project: slug, local_path: f.rel_path });
              if (progressEl) progressEl.textContent = `Imported ${result.imported} of ${result.total_plan_scenes} scenes from ${f.name}. Refreshing…`;
              await loadV2Screenplay();
              await checkStepStorylineDrift();
            } catch (err) {
              if (progressEl) progressEl.textContent = err.message || "Import failed";
            }
          });
          listEl.appendChild(rowBtn);
        });
        box.querySelector(".v2-imp-browse").addEventListener("click", () => {
          backdrop.remove();
          bypassPicker = true;
          btnImportFile.click();
        });
        box.querySelector(".v2-imp-cancel").addEventListener("click", () => backdrop.remove());
        backdrop.addEventListener("click", (e) => { if (e.target === backdrop) backdrop.remove(); });
        backdrop.appendChild(box);
        document.body.appendChild(backdrop);
      });

      btnImportFile.addEventListener("change", async () => {
        const file = btnImportFile.files[0];
        if (!file) return;
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) {
          alert("Pick a book first.");
          btnImportFile.value = "";
          return;
        }
        if (!confirm("Import will replace the current screenplay. Continue?")) {
          btnImportFile.value = "";
          return;
        }
        try {
          btnImportFile.disabled = true;
          const progressEl = $("riProgress") || $("v2SpSaveMsg");
          if (progressEl) progressEl.textContent = `Importing ${file.name}…`;
          const base64 = await fileToBase64(file);
          const result = await callApi("/api/readin_import", {
            project: slug,
            file: { name: file.name, content_base64: base64 }
          });
          if (progressEl) progressEl.textContent = `Imported ${result.imported} of ${result.total_plan_scenes} scenes. Refreshing…`;
          btnImportFile.value = "";
          await loadV2Screenplay();
          await checkStepStorylineDrift();
        } catch (err) {
          console.error("Import failed:", err);
          const progressEl = $("riProgress") || $("v2SpSaveMsg");
          if (progressEl) progressEl.textContent = err.message || "Import failed";
          btnImportFile.value = "";
        } finally {
          btnImportFile.disabled = false;
        }
      });
    }

    // MCP Integration: Send to Premiere Pro
    const btnMcpPremiere = $("spMcpPremiere");
    const btnMcpBlender = $("spMcpBlender");
    const btnMcpFinalDraft = $("spMcpFinalDraft");
    const mcpStatus = $("spMcpStatus");

    // MCP Integration helper: render status message + clickable download/open links
    function setSpMcpResult(msg, links = [], isErr = false) {
      if (!mcpStatus) return;
      mcpStatus.style.color = isErr ? "#f87171" : "#34d399";
      mcpStatus.textContent = "";
      const span = document.createElement("span");
      span.textContent = msg;
      mcpStatus.appendChild(span);
      links.forEach(({ label, href, external }) => {
        if (!href) return;
        const a = document.createElement("a");
        a.href = href;
        a.textContent = label;
        a.style.cssText = "margin-left:8px;color:#38bdf8;text-decoration:underline;font-weight:600";
        if (external) {
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        } else {
          a.download = "";
        }
        mcpStatus.appendChild(a);
      });
    }

    if (btnMcpPremiere) {
      btnMcpPremiere.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick a book first."); return; }
        try {
          btnMcpPremiere.disabled = true;
          btnMcpPremiere.textContent = "🎬 Exporting for Premiere…";
          setSpMcpResult("Auto-exporting FDX & Premiere Pro XML…", [], false);
          const result = await callApi("/api/mcp/premiere/import_fdx", { project: slug });
          if (result.error) throw new Error(result.error);
          const links = [];
          if (result.xml_url) links.push({ label: "⬇ Download Premiere XML", href: result.xml_url });
          if (result.fdx_url) links.push({ label: "⬇ Download .fdx", href: result.fdx_url });
          setSpMcpResult(`✓ ${result.message || "Ready for Premiere Pro"}`, links, false);
        } catch (err) {
          console.error("Premiere MCP failed:", err);
          setSpMcpResult("Error: " + (err.message || err), [], true);
        } finally {
          btnMcpPremiere.disabled = false;
          btnMcpPremiere.textContent = "🎬 Send to Premiere Pro";
        }
      });
    }

    // MCP Integration: Generate Previs with Blender (standalone Blender 5.4 + Live MCP)
    if (btnMcpBlender) {
      btnMcpBlender.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick a book first."); return; }
        const s = spScenesData[spActiveIdx];
        if (!s) { alert("Select a scene first."); return; }
        try {
          btnMcpBlender.disabled = true;
          btnMcpBlender.textContent = "🎯 Rendering 3D Previs…";
          setSpMcpResult(`Rendering standalone Blender 3D previs for ${s.id}…`, [], false);
          const result = await callApi("/api/mcp/blender/generate_previs", { project: slug, scene_id: s.id });
          if (result.error) throw new Error(result.error);
          const links = [];
          if (result.overview_url) links.push({ label: "🖼 View 3D Previs", href: result.overview_url, external: true });
          if (result.blend_url) links.push({ label: "⬇ .blend", href: result.blend_url });
          if (result.glb_url) links.push({ label: "⬇ .glb", href: result.glb_url });
          if (result.script_url) links.push({ label: "⬇ .py", href: result.script_url });
          setSpMcpResult(`✓ ${result.message || "3D Previs rendered"}`, links, false);
        } catch (err) {
          console.error("Blender MCP failed:", err);
          setSpMcpResult("Error: " + (err.message || err), [], true);
        } finally {
          btnMcpBlender.disabled = false;
          btnMcpBlender.textContent = "🎯 Generate Previs (Blender)";
        }
      });
    }

    const btnMcpBlenderLive = $("spMcpBlenderLive");
    if (btnMcpBlenderLive) {
      btnMcpBlenderLive.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const s = spScenesData[spActiveIdx];
        try {
          btnMcpBlenderLive.disabled = true;
          setSpMcpResult("Launching standalone Blender GUI with Live MCP Bridge…", [], false);
          const res = await callApi("/api/mcp/blender/launch_live", { project: slug, scene_id: s ? s.id : "" });
          setSpMcpResult(`✓ ${res.message || "Blender Live launched"}`, [], false);
        } catch (err) {
          setSpMcpResult("Error: " + (err.message || err), [], true);
        } finally {
          btnMcpBlenderLive.disabled = false;
        }
      });
    }

    // Screenplay Integration: Open locally in Trelby (substituting for Final Draft)
    if (btnMcpFinalDraft) {
      btnMcpFinalDraft.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick a book first."); return; }
        try {
          btnMcpFinalDraft.disabled = true;
          btnMcpFinalDraft.textContent = "📝 Opening Trelby…";
          setSpMcpResult("Auto-exporting .fdx & .fountain for Trelby…", [], false);
          const result = await callApi("/api/mcp/trelby/open", { project: slug });
          if (result.error) throw new Error(result.error);
          const links = [];
          if (result.fountain_url) links.push({ label: "⬇ Download .fountain", href: result.fountain_url });
          if (result.fdx_url) links.push({ label: "⬇ Download .fdx", href: result.fdx_url });
          setSpMcpResult(`✓ ${result.message || "Ready in Trelby"}`, links, false);
        } catch (err) {
          console.error("Trelby open failed:", err);
          setSpMcpResult("Error: " + (err.message || err), [], true);
        } finally {
          btnMcpFinalDraft.disabled = false;
          btnMcpFinalDraft.textContent = "📝 Open in Trelby";
        }
      });
    }

    // Helper: convert File to base64
    function fileToBase64(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1] || "");
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    }

    if (btnSave) {
      btnSave.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const s = spScenesData[spActiveIdx];
        const msg = $("v2SpSaveMsg");
        if (!slug || !s || spSourceKind !== "adaptation") return;

        btnSave.disabled = true;
        if (msg) msg.textContent = "Saving scene…";
        try {
          const heading = ($("v2SpHeading") || {}).value || "";
          const origEls = (s.screenplay && Array.isArray(s.screenplay.elements)) ? s.screenplay.elements : [];
          const elements = _spMergeFilteredElements(origEls, ($("v2SpBody") || {}).value || "", spFilter);
          await callApi("/api/screenplay_edit", {
            project: slug,
            action: "save_scene",
            scene: s.id,
            heading,
            elements
          });
          delete spDraftEdits[s.id];
          if (msg) msg.textContent = `✓ Saved ${s.id}. Storyline drift updated.`;
          await loadV2Screenplay();
          await checkStepStorylineDrift();
        } catch (err) {
          if (msg) msg.textContent = "Error: " + err.message;
        } finally {
          btnSave.disabled = false;
        }
      });
    }

    const saveAllSpButtons = [ $("v2SpSaveAll"), ...Array.from(document.querySelectorAll(".v2-sp-save-all-btn")) ].filter(Boolean);
    saveAllSpButtons.forEach((btnAllSave) => {
      if (btnAllSave.dataset.spSaveAllBound) return;
      btnAllSave.dataset.spSaveAllBound = "1";
      btnAllSave.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const msg = $("v2SpSaveMsg") || $("v2SpHumanizeStatus");
        if (!slug || !spScenesData.length || spSourceKind !== "adaptation") return;

        _spCaptureCurrentSingleDraft();
        const scenesPayload = spScenesData.map((s) => {
          const draft = spDraftEdits[s.id];
          const heading = draft ? draft.heading : ((s.screenplay && s.screenplay.heading) || s.heading || "");
          const elements = draft
            ? draft.elements
            : ((s.screenplay && Array.isArray(s.screenplay.elements)) ? s.screenplay.elements : spTextToElements(s.text || ""));
          return { scene: s.id, heading, elements };
        });

        const origLabel = btnAllSave.textContent;
        saveAllSpButtons.forEach((b) => { b.disabled = true; });
        btnAllSave.textContent = "⏳ Saving All…";
        if (msg) {
          msg.style.color = "#fbbf24";
          msg.textContent = `Saving all ${scenesPayload.length} scene script(s)…`;
        }
        try {
          const res = await callApi("/api/screenplay_edit", {
            project: slug,
            action: "save_all_scenes",
            scenes: scenesPayload,
          });
          spDraftEdits = {};
          await loadV2Screenplay();
          await checkStepStorylineDrift();
          const savedN = (res && res.saved_count) || scenesPayload.length;
          if (msg) {
            msg.style.color = "#34d399";
            msg.textContent = `✓ Saved all ${savedN} scene script(s) & updated storyline sync.`;
          }
        } catch (err) {
          if (msg) {
            msg.style.color = "#f87171";
            msg.textContent = "Error saving all scenes: " + (err.message || err);
          }
        } finally {
          btnAllSave.textContent = origLabel;
          saveAllSpButtons.forEach((b) => { b.disabled = spSourceKind !== "adaptation" || !spScenesData.length; });
        }
      });
    });

    // Reload scenes whenever the selected book changes
    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        spActiveIdx = 0;
        spDraftEdits = {};
        if (currentStep === 6) loadV2Screenplay();
        checkStepStorylineDrift();
      });
    }
  }

  // ===== STORYLINE CHANGE DETECTION & SELECTIVE REDO =====
  async function checkStepStorylineDrift() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;

    try {
      const data = await callApi(`/api/storyline_changes?project=${encodeURIComponent(slug)}`);
      const badges = document.querySelectorAll(".storyline-drift-badge");
      const redoBanners = document.querySelectorAll(".storyline-redo-banner");

      if (data && data.changed && data.changed_scene_ids && data.changed_scene_ids.length > 0) {
        const scenesList = data.changed_scene_ids.join(", ");
        badges.forEach(b => {
          b.textContent = `⚠️ Storyline modified: Scene(s) ${scenesList} need re-sync`;
          b.className = "status-badge status-badge--drift";
        });
        redoBanners.forEach(banner => {
          banner.classList.remove("hidden");
          const msg = banner.querySelector(".drift-msg");
          if (msg) msg.textContent = `Scenes [${scenesList}] have changed in the screenplay.`;
        });
      } else {
        badges.forEach(b => {
          b.textContent = "✓ Storyline in sync";
          b.className = "status-badge status-badge--synced";
        });
        redoBanners.forEach(banner => banner.classList.add("hidden"));
      }
    } catch (e) {}
  }

  async function triggerSelectiveStorylineRedo() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;

    try {
      await callApi("/api/redo_storyline", { project: slug });
      alert(`Storyline re-sync initiated for ${slug}. Invalidation updated.`);
      await checkStepStorylineDrift();
    } catch (err) {
      alert("Error re-syncing storyline: " + err.message);
    }
  }

  // ===== DUAL-LEVEL AUDIO REDO =====
  function collectV2VoiceCast() {
    const out = {};
    document.querySelectorAll(".v2-voice-select").forEach(sel => {
      if (sel.dataset.speaker && sel.value) out[sel.dataset.speaker] = sel.value;
    });
    return out;
  }

  async function triggerAudioRedo(mode, dialect, narratorVoice, cast, rows) {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const statusEl = $("v2VoiceStatus");
    if (!slug) {
      alert("Please select a story project first.");
      return;
    }

    const activeCast = cast || collectV2VoiceCast();
    if (statusEl) {
      statusEl.style.color = "#94a3b8";
      statusEl.textContent = `Updating voices (${dialect || "custom"})…`;
    }

    try {
      const res = await callApi("/api/redo_audio", {
        project: slug,
        mode: mode || "dialogue",
        dialect: dialect || null,
        narrator_voice: narratorVoice || null,
        cast: Object.keys(activeCast).length ? activeCast : null,
        rows: rows || null,
      });
      const r = res.result || {};
      if (statusEl) {
        statusEl.style.color = "#34d399";
        statusEl.textContent = `✓ Saved (${r.dialect || dialect || "custom"} · ${r.mode || "dialogue"} mode)${r.note ? " — " + r.note : ""}`;
      }
      if (currentStep === 15) await loadV2VoiceCast();
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = "#f87171";
        statusEl.textContent = "Error updating audio: " + err.message;
      } else {
        alert("Error updating audio: " + err.message);
      }
    }
  }

  // ===== AUTOPILOT MODEL RECOMMENDATION =====
  async function loadStepAutopilot() {
    const stepMeta = V2_STEPS.find(s => s.num === currentStep);
    if (!stepMeta) return;

    const lookOpts = document.querySelector('input[name="look"]:checked');
    const look = (typeof v2SelectedLook === "string" && v2SelectedLook) || (lookOpts ? lookOpts.value : "live_action");
    const hw = (typeof v2SelectedHardware === "string" && v2SelectedHardware) ? v2SelectedHardware : "auto";

    try {
      const rec = await callApi(`/api/autopilot_recommend?look=${encodeURIComponent(look)}&step=${encodeURIComponent(stepMeta.id)}&hardware=${encodeURIComponent(hw)}`);
      const recBadges = document.querySelectorAll(`.step-panel[data-step="${currentStep}"] .autopilot-badge`);
      const isFluxFallback = rec && (rec.model === "flux1_dev" || /flux1?[\s._-]*dev/i.test(rec.label || "") || /FLUX\.1-dev: State-of-the-art cinematic lighting/i.test(rec.why || ""));
      recBadges.forEach(b => {
        if (isFluxFallback) {
          b.style.display = "none";
        } else {
          b.style.display = "";
          b.innerHTML = `✨ <strong>Autopilot Pick:</strong> ${rec.label} &mdash; <em>${rec.why}</em>`;
        }
      });
    } catch (e) {}
  }

  // ===== CREATIVE WORKBENCH TOGGLE =====
  function initWorkbenchToggle() {
    const btn = $("workbenchToggle");
    if (!btn) return;
    btn.addEventListener("click", () => {
      let targetWs = "apps";
      try { targetWs = localStorage.getItem("studio_last_workbench") || "apps"; } catch (e) {}
      if (typeof window.activateWorkspaceTab === "function") {
        window.activateWorkspaceTab(targetWs, true);
      }
    });
  }

  // ===== STEP 08: CONTINUITY & WORLD RULES =====
  let v2ContRulesRev = 0;

  async function loadV2Continuity() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const rulesEl = $("v2ContRules");
    const posEl = $("v2ContPositives");
    const negEl = $("v2ContNegatives");
    const badgeEl = $("v2ContBadge");
    const locksSum = $("v2ContLocksSummary");
    const locksList = $("v2ContLocksList");

    if (!rulesEl || !posEl || !negEl) return;

    // Clear previous book's continuity data immediately
    rulesEl.value = "";
    posEl.value = "";
    negEl.value = "";
    if (locksList) locksList.textContent = "";

    if (!slug) {
      if (badgeEl) {
        badgeEl.textContent = "No Book Selected";
        badgeEl.className = "status-badge status-badge--drift";
      }
      if (locksSum) locksSum.textContent = "Pick a book in Step 01 first.";
      return;
    }

    if (badgeEl) {
      badgeEl.textContent = "Loading…";
      badgeEl.className = "status-badge status-badge--working";
    }

    // 0. Load continuity book & approval gate
    const cbStatusEl = $("v2ContBookStatus");
    const cbViewEl = $("v2ContBookView");
    const btnApproveCb = $("bV2ContApprove");
    try {
      const cb = await callApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
      const book = cb && cb.book ? cb.book : null;
      const gate = (cb && cb.gate) || {};
      if (btnApproveCb) btnApproveCb.disabled = !book || Boolean(gate.approved);
      if (cbStatusEl) {
        if (!book) {
          cbStatusEl.textContent = `No continuity book written yet for "${slug}". Click ✨ Write Continuity Book to extract characters, locations, and props.`;
        } else {
          const nc = (book.characters || []).length, nl = (book.locations || []).length, np = (book.props || []).length;
          cbStatusEl.innerHTML = `<strong style="color:#f8fafc">${nc} characters, ${nl} locations, ${np} props</strong> · ` +
            (gate.approved ? `<span style="color:#34d399">✓ Approved ${gate.approved_at ? gate.approved_at.slice(0, 16).replace("T", " ") : ""}</span>` : `<span style="color:#fbbf24">Not approved yet — click ✓ Approve Continuity Book to unlock Shot List.</span>`);
        }
      }
      if (cbViewEl) {
        cbViewEl.textContent = "";
        if (book) {
          [["characters", "Characters"], ["locations", "Locations"], ["props", "Props"]].forEach(([kind, label]) => {
            const items = book[kind] || [];
            if (!items.length) return;
            const det = document.createElement("details");
            det.open = kind === "characters";
            det.style.cssText = "background:#0a0d14;border:1px solid #1e293b;border-radius:6px;padding:8px 10px;";
            const sum = document.createElement("summary");
            sum.style.cssText = "cursor:pointer;font-weight:700;color:#f59e0b;font-size:var(--text-xs);";
            sum.textContent = `${label} (${items.length})`;
            det.appendChild(sum);
            items.forEach(item => {
              const row = document.createElement("div");
              row.style.cssText = "display:flex;gap:8px;align-items:flex-start;margin-top:8px;flex-wrap:wrap;";
              const nm = document.createElement("strong");
              nm.style.cssText = "min-width:120px;padding-top:6px;font-size:var(--text-xs);color:#f8fafc;";
              nm.textContent = item.name || "";
              const val = item.token || item.description || "";
              const inp = document.createElement("textarea");
              inp.value = val;
              inp.setAttribute("aria-label", `Continuity book ${kind.replace(/s$/, "")} ${item.name || ""}`);
              inp.rows = Math.max(2, Math.min(6, Math.ceil(Math.max(val.length, 1) / 85)));
              inp.style.cssText = "flex:1;min-width:240px;padding:6px 8px;background:#141b27;color:#e2e8f0;border:1px solid #334155;border-radius:4px;font:inherit;font-size:var(--text-xs);line-height:1.45;resize:vertical;white-space:pre-wrap;";
              const sv = document.createElement("button");
              sv.type = "button";
              sv.className = "btn btn--ghost";
              sv.style.cssText = "padding:4px 10px;font-size:var(--text-xs);margin-top:2px;";
              sv.textContent = "Save";
              sv.addEventListener("click", async () => {
                sv.disabled = true;
                try {
                  await callApi("/api/continuity_edit", { project: slug, kind, name: item.name, fields: { token: inp.value } });
                  sv.textContent = "✓";
                  setTimeout(() => { sv.textContent = "Save"; sv.disabled = false; }, 1000);
                  await loadV2Continuity();
                } catch (err) {
                  alert(err.message);
                  sv.disabled = false;
                }
              });
              row.appendChild(nm);
              row.appendChild(inp);
              row.appendChild(sv);
              det.appendChild(row);
            });
            cbViewEl.appendChild(det);
          });
        }
      }
    } catch (e) {
      if (cbStatusEl) cbStatusEl.textContent = "Could not load continuity book: " + e.message;
    }

    // 1. Load project rules
    try {
      const r = await callApi(`/api/project_rules?project=${encodeURIComponent(slug)}`);
      rulesEl.value = (r && r.body) || "";
      v2ContRulesRev = (r && typeof r.rev === "number") ? r.rev : 0;
    } catch (e) {
      v2ContRulesRev = 0;
    }

    // 2. Load global visual/lighting parameters
    try {
      const gp = await callApi(`/api/global_params?project=${encodeURIComponent(slug)}`);
      posEl.value = (gp && gp.positives) || "";
      negEl.value = (gp && gp.negatives) || "";
    } catch (e) {}

    // 3. Load & render interactive scene-by-scene cast & location continuity locks
    const renderV2ContLocks = (lkData) => {
      const sm = (lkData && lkData.summary) || {};
      const scenes = (lkData && Array.isArray(lkData.scenes)) ? lkData.scenes : [];
      const allChars = (lkData && Array.isArray(lkData.all_characters)) ? lkData.all_characters : [];
      if (locksSum) {
        locksSum.textContent = scenes.length
          ? `${scenes.length} scene(s) · ${sm.characters || 0} costume lock(s), ${sm.locations || 0} location lock(s)`
          : "No planned scenes yet for per-scene locks.";
      }
      if (!locksList) return;
      const wasOpen = new Set([...locksList.querySelectorAll("details[open]")].map(d => d.dataset.sceneId));
      locksList.textContent = "";

      const refToPreviewUrl = (refPath) => {
        const clean = String(refPath || "").replace(/^\/+/, "");
        const prefix = `projects/books/${slug}/`;
        if (clean.startsWith(prefix)) return `/file/${slug}/${clean.slice(prefix.length)}`;
        return "";
      };

      scenes.forEach(s => {
        const det = document.createElement("details");
        det.dataset.sceneId = s.id;
        det.open = wasOpen.has(s.id);
        det.style.cssText = "background:#0a0d14;border:1px solid #1e293b;border-radius:8px;padding:8px 10px;";

        const charsTxt = (s.characters || []).map(c => c.name).join(", ") || "No characters listed";
        const placeName = s.location || (s.place && s.place.name) || "Unspecified set";
        const lockedCharCount = (s.characters || []).filter(c => c.locked && (c.locked.token || c.locked.reference)).length;
        const placeLocked = Boolean(s.place && s.place.locked && s.place.locked.reference);
        const anyLocked = lockedCharCount > 0 || placeLocked;

        const sum = document.createElement("summary");
        sum.style.cssText = "cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;list-style:none;";
        const sumLeft = document.createElement("div");
        sumLeft.innerHTML = `<strong style="color:#f59e0b">${s.id}</strong> <strong style="color:#f8fafc">${s.title || ""}</strong> &mdash; <span style="color:#cbd5e1">Cast: ${charsTxt}</span> · <span style="color:#94a3b8">Set: ${placeName}</span>`;
        const sumBadge = document.createElement("span");
        sumBadge.className = "status-badge " + (anyLocked ? "status-badge--synced" : "");
        sumBadge.style.fontSize = "0.7rem";
        sumBadge.textContent = anyLocked
          ? `🔒 Locked (${lockedCharCount + (placeLocked ? 1 : 0)})`
          : "Unlocked (click to edit)";
        sum.appendChild(sumLeft);
        sum.appendChild(sumBadge);
        det.appendChild(sum);

        const body = document.createElement("div");
        body.style.cssText = "margin-top:10px;padding-top:10px;border-top:1px solid #1e293b;display:flex;flex-direction:column;gap:10px;";
        const sceneMsg = document.createElement("div");
        sceneMsg.style.cssText = "font-size:11px;color:#34d399;min-height:14px;";

        const sendLock = async (payload, okMsg) => {
          sceneMsg.style.color = "#fbbf24";
          sceneMsg.textContent = "Saving lock…";
          try {
            const updated = await callApi("/api/cast_lock", { project: slug, scene: s.id, ...payload });
            renderV2ContLocks(updated);
            const reopened = locksList.querySelector(`details[data-scene-id="${s.id}"]`);
            if (reopened) {
              reopened.open = true;
              const m = reopened.querySelector(".v2-cont-lock-msg");
              if (m) { m.style.color = "#34d399"; m.textContent = okMsg; }
            }
          } catch (err) {
            sceneMsg.style.color = "#f87171";
            sceneMsg.textContent = "Could not save lock: " + (err.message || err);
          }
        };

        const addCharEditor = (c) => {
          const isLocked = Boolean(c.locked && (c.locked.token || c.locked.reference));
          const card = document.createElement("div");
          card.style.cssText = "padding:8px 10px;background:#111827;border:1px solid " + (isLocked ? "rgba(16,185,129,0.45)" : "#263248") + ";border-radius:6px;display:flex;flex-direction:column;gap:6px;";

          const hdr = document.createElement("div");
          hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;";
          const nm = document.createElement("strong");
          nm.style.color = "#f8fafc";
          nm.textContent = c.name;
          const pill = document.createElement("span");
          pill.style.cssText = isLocked
            ? "padding:1px 7px;border-radius:999px;background:rgba(16,185,129,0.16);border:1px solid rgba(16,185,129,0.4);color:#6ee7b7;font-size:10px;font-weight:600;"
            : "padding:1px 7px;border-radius:999px;background:rgba(148,163,184,0.12);color:#94a3b8;font-size:10px;";
          pill.textContent = isLocked ? "🔒 Scene Lock Active" : "Using Default Look";
          hdr.appendChild(nm);
          hdr.appendChild(pill);
          card.appendChild(hdr);

          const ta = document.createElement("textarea");
          ta.rows = 2;
          ta.maxLength = 400;
          ta.value = (c.locked && c.locked.token) || c.current || "";
          ta.placeholder = `Scene-specific costume, prop, or appearance for ${c.name} in ${s.id} (max 400 chars)…`;
          ta.setAttribute("aria-label", `${c.name} in ${s.id} continuity`);
          ta.style.cssText = "width:100%;padding:6px 8px;background:#070b12;color:#f8fafc;border:1px solid #334155;border-radius:5px;font:inherit;font-size:11px;";
          card.appendChild(ta);

          const ctrlRow = document.createElement("div");
          ctrlRow.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";

          const thumb = document.createElement("img");
          thumb.style.cssText = "width:34px;height:34px;border-radius:4px;object-fit:cover;border:1px solid #334155;display:none;";
          const sel = document.createElement("select");
          sel.style.cssText = "flex:1;min-width:180px;background:#070b12;color:#e2e8f0;border:1px solid #334155;border-radius:5px;padding:4px 6px;font-size:11px;";
          sel.appendChild(new Option("(Use default character picture)", ""));
          (c.references || []).forEach(ref => {
            sel.appendChild(new Option(ref.split("/").slice(-2).join("/"), ref));
          });
          sel.value = (c.locked && c.locked.reference) || "";
          const syncThumb = () => {
            const u = refToPreviewUrl(sel.value);
            if (u) { thumb.src = u; thumb.style.display = "block"; } else { thumb.style.display = "none"; }
          };
          syncThumb();
          sel.addEventListener("change", syncThumb);

          const btnLock = document.createElement("button");
          btnLock.type = "button";
          btnLock.className = "btn btn--primary";
          btnLock.style.cssText = "padding:4px 10px;font-size:11px;";
          btnLock.textContent = "🔒 Lock";
          btnLock.addEventListener("click", () => {
            const rawTok = ta.value.trim();
            const tok = (rawTok === (c.current || "").trim() && !(c.locked && c.locked.token) && sel.value) ? "" : rawTok;
            if (!tok && !sel.value) {
              sceneMsg.style.color = "#fbbf24";
              sceneMsg.textContent = `Edit ${c.name}'s costume description or pick a reference image to lock ${s.id}.`;
              return;
            }
            sendLock({ kind: "character", name: c.name, token: tok, reference: sel.value }, `✓ Locked ${c.name} for ${s.id}.`);
          });

          const btnUnlock = document.createElement("button");
          btnUnlock.type = "button";
          btnUnlock.className = "btn btn--ghost";
          btnUnlock.style.cssText = "padding:4px 10px;font-size:11px;color:#f87171;";
          btnUnlock.textContent = "🔓 Unlock";
          btnUnlock.disabled = !isLocked;
          btnUnlock.addEventListener("click", () => {
            sendLock({ kind: "character", name: c.name, token: "", reference: "" }, `✓ Unlocked ${c.name} in ${s.id}.`);
          });

          ctrlRow.appendChild(thumb);
          ctrlRow.appendChild(sel);
          ctrlRow.appendChild(btnLock);
          ctrlRow.appendChild(btnUnlock);
          card.appendChild(ctrlRow);
          body.appendChild(card);
        };

        if ((s.characters || []).length) {
          s.characters.forEach(addCharEditor);
        } else {
          const noneMsg = document.createElement("div");
          noneMsg.style.cssText = "color:#94a3b8;font-size:11px;";
          noneMsg.textContent = "No characters listed in this scene yet — use 'Add character lock' below to lock one.";
          body.appendChild(noneMsg);
        }

        // Allow locking another continuity-book character into this scene
        const presentSet = new Set((s.characters || []).map(c => String(c.name || "").toLowerCase()));
        const extraChars = allChars.filter(c => c.name && !presentSet.has(c.name.toLowerCase()));
        if (extraChars.length) {
          const addRow = document.createElement("div");
          addRow.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
          const addSel = document.createElement("select");
          addSel.style.cssText = "background:#070b12;color:#cbd5e1;border:1px solid #334155;border-radius:5px;padding:3px 6px;font-size:11px;";
          addSel.appendChild(new Option("➕ Add character lock to this scene…", ""));
          extraChars.forEach(ec => addSel.appendChild(new Option(ec.name, ec.name)));
          addSel.addEventListener("change", () => {
            const pick = extraChars.find(ec => ec.name === addSel.value);
            if (!pick) return;
            addCharEditor({ name: pick.name, current: pick.token || "", locked: {}, references: pick.references || [] });
            addSel.value = "";
          });
          addRow.appendChild(addSel);
          body.appendChild(addRow);
        }

        // Location / Set Reference Lock row
        const locCard = document.createElement("div");
        locCard.style.cssText = "padding:8px 10px;background:#111827;border:1px solid " + (placeLocked ? "rgba(16,185,129,0.45)" : "#263248") + ";border-radius:6px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;";
        const locLbl = document.createElement("strong");
        locLbl.style.color = "#f59e0b";
        locLbl.textContent = `🏛️ Set: ${placeName}`;
        const locSel = document.createElement("select");
        locSel.style.cssText = "flex:1;min-width:180px;background:#070b12;color:#e2e8f0;border:1px solid #334155;border-radius:5px;padding:4px 6px;font-size:11px;";
        locSel.appendChild(new Option("(Use default set look)", ""));
        ((s.place && s.place.references) || []).forEach(ref => {
          locSel.appendChild(new Option(ref.split("/").slice(-2).join("/"), ref));
        });
        locSel.value = (s.place && s.place.locked && s.place.locked.reference) || "";
        const btnLocLock = document.createElement("button");
        btnLocLock.type = "button";
        btnLocLock.className = "btn btn--secondary";
        btnLocLock.style.cssText = "padding:4px 10px;font-size:11px;";
        btnLocLock.textContent = locSel.value ? "🔒 Lock Set" : "🔓 Unlock Set";
        locSel.addEventListener("change", () => { btnLocLock.textContent = locSel.value ? "🔒 Lock Set" : "🔓 Unlock Set"; });
        btnLocLock.addEventListener("click", () => {
          sendLock({ kind: "location", reference: locSel.value }, locSel.value ? `✓ Locked set reference for ${s.id}.` : `✓ Unlocked set reference for ${s.id}.`);
        });
        locCard.appendChild(locLbl);
        locCard.appendChild(locSel);
        locCard.appendChild(btnLocLock);
        body.appendChild(locCard);

        sceneMsg.className = "v2-cont-lock-msg";
        body.appendChild(sceneMsg);
        det.appendChild(body);
        locksList.appendChild(det);
      });
    };

    try {
      const lk = await callApi(`/api/cast_lock?project=${encodeURIComponent(slug)}`);
      renderV2ContLocks(lk);
    } catch (e) {
      if (locksSum) locksSum.textContent = "Run Story Breakdown (Step 05) to populate per-scene locks.";
    }

    if (badgeEl) {
      badgeEl.textContent = `✓ Rules Loaded (${slug})`;
      badgeEl.className = "status-badge status-badge--synced";
    }
  }

  let v2PropsItems = [];
  let v2PropsFilter = "all";

  function _readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("Could not read selected image file."));
      reader.readAsDataURL(file);
    });
  }

  // The reference image / video prompt window (reference_prompts.js): what a vision model wrote from the imported reference
  function mountRefPrompt(container, step, name, textarea) {
    if (!window.studioRefPrompt || !container || !name) return null;
    return window.studioRefPrompt.mount(container, {
      step,
      name,
      onUse: textarea ? (txt) => { textarea.value = txt; textarea.dispatchEvent(new Event("input", { bubbles: true })); } : null,
    });
  }

  function attachPromptGenAndImportTools({ container, textarea, getProject, kind, getName, getContext, setStatus, compact }) {
    if (!container || !textarea) return;
    const pad = compact ? "padding:4px 8px;font-size:11px;" : "padding:5px 10px;font-size:var(--text-xs);";

    const btnGenPrompt = document.createElement("button");
    btnGenPrompt.type = "button";
    btnGenPrompt.className = "btn btn--secondary";
    btnGenPrompt.style.cssText = pad;
    btnGenPrompt.textContent = "✨ Generate Prompt";
    btnGenPrompt.title = "Generate a detailed local-GPU prompt (uses Ollama/local LLM first) into the editable box";
    btnGenPrompt.addEventListener("click", async () => {
      const slug = typeof getProject === "function" ? getProject() : "";
      const name = typeof getName === "function" ? getName() : "";
      const ctx = typeof getContext === "function" ? getContext() : "";
      btnGenPrompt.disabled = true;
      if (setStatus) setStatus("Generating detailed prompt (Ollama/local)…", false);
      try {
        const res = await callApi("/api/v2_generate_asset_prompt", {
          project: slug || "",
          kind: kind || "prop",
          name: name || "",
          current_prompt: name ? "" : textarea.value.trim(),
          context: ctx || "",
          engine: "local",
        });
        if (res && res.prompt) {
          textarea.value = res.prompt;
          textarea.dispatchEvent(new Event("input", { bubbles: true }));
          if (setStatus) setStatus(`✓ Detailed prompt loaded (${res.engine || "local"}) — edit or Save Prompt.`, false);
        }
      } catch (err) {
        if (setStatus) setStatus("Generate prompt failed: " + (err.message || err), true);
      } finally {
        btnGenPrompt.disabled = false;
      }
    });

    const impInp = document.createElement("input");
    impInp.type = "file";
    impInp.accept = ".txt,.md,.json,text/plain";
    impInp.style.display = "none";

    const btnImpPrompt = document.createElement("button");
    btnImpPrompt.type = "button";
    btnImpPrompt.className = "btn btn--ghost";
    btnImpPrompt.style.cssText = pad;
    btnImpPrompt.textContent = "📂 Import Prompt";
    btnImpPrompt.title = "Import an externally edited .txt/.md/.json prompt into this box";
    btnImpPrompt.addEventListener("click", () => {
      impInp.value = "";
      impInp.click();
    });
    impInp.addEventListener("change", () => {
      const f = impInp.files && impInp.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => {
        let txt = String(reader.result || "").trim();
        if (f.name.toLowerCase().endsWith(".json")) {
          try {
            const parsed = JSON.parse(txt);
            if (parsed && typeof parsed.prompt === "string") txt = parsed.prompt.trim();
          } catch (_) {}
        }
        if (txt) {
          textarea.value = txt;
          textarea.dispatchEvent(new Event("input", { bubbles: true }));
          if (setStatus) setStatus(`✓ Imported prompt from ${f.name} — click Save Prompt to persist.`, false);
        }
      };
      reader.readAsText(f);
    });

    container.appendChild(btnGenPrompt);
    container.appendChild(btnImpPrompt);
    container.appendChild(impInp);
  }

  function openV2ImageViewer(items, startIndex = 0) {
    const list = (Array.isArray(items) ? items : []).filter(x => x && x.url);
    if (!list.length) return;
    let idx = Math.max(0, Math.min(startIndex, list.length - 1));
    let modal = $("v2ImageViewerModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "v2ImageViewerModal";
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      modal.style.cssText = "position:fixed;inset:0;z-index:9999;background:rgba(2,6,23,0.9);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:20px;gap:12px;";
      modal.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;width:min(1100px,95vw);gap:10px;color:#f8fafc;font-size:13px;">
          <strong id="v2ImgViewerCap"></strong>
          <div style="display:flex;gap:8px;align-items:center;">
            <span id="v2ImgViewerCount" style="color:#94a3b8;font-size:12px;"></span>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerPrev" style="padding:4px 10px">◀ Prev</button>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerNext" style="padding:4px 10px">Next ▶</button>
            <a id="v2ImgViewerTab" href="#" target="_blank" rel="noopener" class="btn btn--secondary" style="padding:4px 10px;text-decoration:none">↗ Open Tab</a>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerClose" style="padding:4px 10px">✕ Close</button>
          </div>
        </div>
        <img id="v2ImgViewerImg" alt="" style="max-width:95vw;max-height:82vh;object-fit:contain;border-radius:8px;border:1px solid #334155;background:#070b12;">
      `;
      document.body.appendChild(modal);
      modal.addEventListener("click", (e) => { if (e.target === modal) modal.style.display = "none"; });
      $("v2ImgViewerClose").addEventListener("click", () => { modal.style.display = "none"; });
    }
    const renderAt = () => {
      const cur = list[idx];
      $("v2ImgViewerImg").src = cur.url;
      $("v2ImgViewerImg").alt = cur.caption || "Preview";
      $("v2ImgViewerCap").textContent = cur.caption || "Image Preview";
      $("v2ImgViewerCount").textContent = `${idx + 1} / ${list.length}`;
      $("v2ImgViewerTab").href = cur.url;
      $("v2ImgViewerPrev").disabled = list.length <= 1;
      $("v2ImgViewerNext").disabled = list.length <= 1;
    };
    $("v2ImgViewerPrev").onclick = () => { idx = (idx - 1 + list.length) % list.length; renderAt(); };
    $("v2ImgViewerNext").onclick = () => { idx = (idx + 1) % list.length; renderAt(); };
    modal.style.display = "flex";
    renderAt();
  }

  function renderV2PropsBackdrops(slug) {
    const grid = $("v2PropsGrid");
    const sumEl = $("v2PropsSummary");
    if (!grid) return;
    const allItems = Array.isArray(v2PropsItems) ? v2PropsItems : [];
    const propsCount = allItems.filter(it => it.kind !== "backdrop").length;
    const backdropsCount = allItems.filter(it => it.kind === "backdrop").length;
    const imgCount = allItems.filter(it => it.image_url || it.ref_url).length;
    if (sumEl) {
      sumEl.innerHTML = allItems.length
        ? `<strong style="color:#f8fafc">${allItems.length} item(s)</strong> (${propsCount} props · ${backdropsCount} backdrops · ${imgCount} with visuals)`
        : `No props or backdrops pulled yet for "${slug}". Click ⚡ Pull from Script or ➕ Add Prop / Backdrop.`;
    }

    const visible = allItems.filter(it => v2PropsFilter === "all" || it.kind === v2PropsFilter);
    grid.textContent = "";
    if (!visible.length) {
      const empty = document.createElement("div");
      empty.style.cssText = "padding:12px;background:#0a0d14;border:1px dashed #334155;border-radius:8px;color:#94a3b8;font-size:12px;";
      empty.textContent = allItems.length
        ? `No ${v2PropsFilter === "backdrop" ? "backdrops" : "props"} match this filter. Click All or ➕ Add Prop / Backdrop.`
        : "Click ⚡ Pull from Script to scan your screenplay, beats, and continuity book for props & dynamic backdrops.";
      grid.appendChild(empty);
      return;
    }

    const bust = `?t=${Date.now()}`;
    const propsGallery = [];
    visible.forEach((it) => {
      const kindLbl = it.kind === "backdrop" ? "Backdrop Image" : "Prop Image";
      if (it.ref_url) propsGallery.push({ url: it.ref_url + bust, caption: `${it.name} — Imported Ref` });
      if (it.image_url) propsGallery.push({ url: it.image_url + bust, caption: `${it.name} — ${kindLbl}` });
    });

    visible.forEach(it => {
      const isBackdrop = it.kind === "backdrop";
      const card = document.createElement("div");
      card.style.cssText = "background:#0a0d14;border:1px solid " + (isBackdrop ? "rgba(139,92,246,0.4)" : "rgba(56,189,248,0.3)") + ";border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:8px;";

      const hdr = document.createElement("div");
      hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;";
      const titleWrap = document.createElement("div");
      titleWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
      const nm = document.createElement("strong");
      nm.style.cssText = "color:#f8fafc;font-size:13px;";
      nm.textContent = it.name || "";
      const kindPill = document.createElement("span");
      kindPill.style.cssText = isBackdrop
        ? "padding:1px 7px;border-radius:999px;background:rgba(139,92,246,0.18);border:1px solid rgba(139,92,246,0.45);color:#c4b5fd;font-size:10px;font-weight:700;"
        : "padding:1px 7px;border-radius:999px;background:rgba(56,189,248,0.16);border:1px solid rgba(56,189,248,0.4);color:#7dd3fc;font-size:10px;font-weight:700;";
      kindPill.textContent = isBackdrop ? "🌌 BACKDROP" : "📦 PROP";
      titleWrap.appendChild(nm);
      titleWrap.appendChild(kindPill);

      if (it.state || it.home_room) {
        const stPill = document.createElement("span");
        stPill.style.cssText = "padding:1px 6px;border-radius:4px;background:#1e293b;color:#cbd5e1;font-size:10px;";
        stPill.textContent = [it.state, it.home_room].filter(Boolean).join(" · ");
        titleWrap.appendChild(stPill);
      }

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn--ghost";
      btnDel.style.cssText = "padding:2px 6px;font-size:11px;color:#f87171;";
      btnDel.textContent = "🗑️";
      btnDel.title = `Delete ${it.name}`;
      hdr.appendChild(titleWrap);
      hdr.appendChild(btnDel);
      card.appendChild(hdr);

      if (Array.isArray(it.scenes) && it.scenes.length) {
        const scRow = document.createElement("div");
        scRow.style.cssText = "font-size:10px;color:#94a3b8;";
        scRow.textContent = "Scenes: " + it.scenes.slice(0, 10).join(", ") + (it.scenes.length > 10 ? ` (+${it.scenes.length - 10})` : "");
        card.appendChild(scRow);
      }

      // Visual thumbnail preview (imported photo and/or stylized film plate)
      const mediaRow = document.createElement("div");
      mediaRow.style.cssText = "display:flex;gap:8px;align-items:stretch;";
      if (it.ref_url || it.image_url) {
        if (it.ref_url) {
          const refWrap = document.createElement("div");
          refWrap.style.cssText = "flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;";
          const refLbl = document.createElement("div");
          refLbl.style.cssText = "font-size:10px;color:#94a3b8;";
          refLbl.textContent = "📷 Imported Ref";
          const refImg = document.createElement("img");
          const refFullUrl = it.ref_url + bust;
          refImg.src = refFullUrl;
          refImg.alt = `${it.name} reference photo`;
          refImg.title = "Click to view full-size image";
          refImg.style.cssText = "width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid #334155;background:#070b12;cursor:zoom-in;";
          refImg.addEventListener("click", () => {
            const i = Math.max(0, propsGallery.findIndex(g => g.url === refFullUrl));
            openV2ImageViewer(propsGallery, i);
          });
          refWrap.appendChild(refLbl);
          refWrap.appendChild(refImg);
          mediaRow.appendChild(refWrap);
        }
        if (it.image_url) {
          const pltWrap = document.createElement("div");
          pltWrap.style.cssText = "flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;";
          const pltLbl = document.createElement("div");
          pltLbl.style.cssText = "font-size:10px;color:#34d399;font-weight:600;";
          pltLbl.textContent = isBackdrop ? "🎨 Backdrop Image" : "🎨 Prop Image";
          const pltImg = document.createElement("img");
          const pltFullUrl = it.image_url + bust;
          pltImg.src = pltFullUrl;
          pltImg.alt = `${it.name} ${isBackdrop ? "backdrop" : "prop"} image`;
          pltImg.title = "Click to view full-size image";
          pltImg.style.cssText = "width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid rgba(52,211,153,0.45);background:#070b12;cursor:zoom-in;";
          pltImg.addEventListener("click", () => {
            const i = Math.max(0, propsGallery.findIndex(g => g.url === pltFullUrl));
            openV2ImageViewer(propsGallery, i);
          });
          pltWrap.appendChild(pltLbl);
          pltWrap.appendChild(pltImg);
          mediaRow.appendChild(pltWrap);
        }
      } else {
        const ph = document.createElement("div");
        ph.style.cssText = "width:100%;height:74px;border-radius:6px;border:1px dashed #334155;background:#070b12;display:flex;align-items:center;justify-content:center;color:#64748b;font-size:11px;text-align:center;padding:8px;";
        ph.textContent = "Ready to generate from prompt or import a reference photo";
        mediaRow.appendChild(ph);
      }
      card.appendChild(mediaRow);
      const propRefSlot = document.createElement("div");       // filled once the prompt box below exists
      card.appendChild(propRefSlot);

      // Editable pre-populated prompt
      const promptTa = document.createElement("textarea");
      promptTa.rows = 3;
      promptTa.value = it.prompt || "";
      promptTa.setAttribute("aria-label", `Visual prompt for ${it.name}`);
      promptTa.placeholder = `Visual generation prompt for ${it.name}…`;
      promptTa.style.cssText = "width:100%;padding:6px 8px;background:#141b27;color:#f8fafc;border:1px solid #334155;border-radius:6px;font:inherit;font-size:11px;";
      card.appendChild(promptTa);
      mountRefPrompt(propRefSlot, 9, it.name, promptTa);

      // Action buttons
      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center;";

      const btnSave = document.createElement("button");
      btnSave.type = "button";
      btnSave.className = "btn btn--secondary";
      btnSave.style.cssText = "padding:4px 8px;font-size:11px;";
      btnSave.textContent = "💾 Save Prompt";

      const btnGen = document.createElement("button");
      btnGen.type = "button";
      btnGen.className = "btn btn--primary";
      btnGen.style.cssText = "padding:4px 8px;font-size:11px;";
      btnGen.textContent = "✨ Generate";

      const btnImportConv = document.createElement("button");
      btnImportConv.type = "button";
      btnImportConv.className = "btn btn--secondary";
      btnImportConv.style.cssText = "padding:4px 8px;font-size:11px;border-color:rgba(56,189,248,0.5);color:#bae6fd;";
      btnImportConv.textContent = "📷 Import & Convert";
      btnImportConv.title = "Import a photo, convert it AS-IS to the Step 07 style, run image-to-text to update prompts, and trigger bi-directional sync";

      const btnImportOnly = document.createElement("button");
      btnImportOnly.type = "button";
      btnImportOnly.className = "btn btn--ghost";
      btnImportOnly.style.cssText = "padding:4px 8px;font-size:11px;";
      btnImportOnly.textContent = "📥 Import Only";

      const fileInp = document.createElement("input");
      fileInp.type = "file";
      fileInp.accept = "image/png,image/jpeg,image/webp";
      fileInp.style.display = "none";
      let pendingConvertNow = true;

      const msg = document.createElement("div");
      msg.style.cssText = "font-size:11px;color:#94a3b8;min-height:14px;";
      if (it.vision_engine) {
        msg.textContent = `✓ Prompt synced from photo (${it.vision_engine})`;
        msg.style.color = "#34d399";
      }

      btnSave.addEventListener("click", async () => {
        btnSave.disabled = true;
        msg.style.color = "#fbbf24";
        msg.textContent = "Saving prompt & syncing…";
        try {
          const r = await callApi("/api/v2_prop_backdrop_save", {
            project: slug,
            id: it.id,
            name: it.name,
            kind: it.kind,
            prompt: promptTa.value.trim(),
            home_room: it.home_room || "",
            state: it.state || "",
            scenes: it.scenes || [],
          });
          if (r && Array.isArray(r.items)) v2PropsItems = r.items;
          const kfN = (r && r.sync && r.sync.keyframes_updated) || 0;
          msg.style.color = "#34d399";
          msg.textContent = kfN ? `✓ Saved & updated ${kfN} Step 18 prompt(s).` : "✓ Saved to Step 09 & Continuity Book.";
        } catch (err) {
          msg.style.color = "#f87171";
          msg.textContent = "Save failed: " + (err.message || err);
        } finally {
          btnSave.disabled = false;
        }
      });

      btnGen.addEventListener("click", async () => {
        btnGen.disabled = true;
        msg.style.color = "#fbbf24";
        msg.textContent = `Generating ${it.name} in film style…`;
        try {
          const r = await callApi("/api/v2_prop_backdrop_render", {
            project: slug,
            id: it.id,
            name: it.name,
            kind: it.kind,
            prompt: promptTa.value.trim(),
            use_ref: false,
            engine: _currentV2VisualEngine(),
          });
          msg.style.color = "#34d399";
          msg.textContent = `✓ Generated via ${(r && r.model) || "local renderer"}.`;
          await loadV2PropsBackdrops(slug);
        } catch (err) {
          msg.style.color = "#f87171";
          msg.textContent = "Generate failed: " + (err.message || err);
          btnGen.disabled = false;
        }
      });

      btnImportConv.addEventListener("click", () => {
        pendingConvertNow = true;
        fileInp.value = "";
        fileInp.click();
      });
      btnImportOnly.addEventListener("click", () => {
        pendingConvertNow = false;
        fileInp.value = "";
        fileInp.click();
      });

      fileInp.addEventListener("change", async () => {
        const f = fileInp.files && fileInp.files[0];
        if (!f) return;
        btnImportConv.disabled = true;
        btnImportOnly.disabled = true;
        msg.style.color = "#fbbf24";
        msg.textContent = pendingConvertNow
          ? "Importing photo, converting as-is, running image-to-text & bi-directional sync…"
          : "Importing photo, running image-to-text & bi-directional sync…";
        try {
          const dataUrl = await _readFileAsDataUrl(f);
          const r = await callApi("/api/v2_prop_backdrop_upload", {
            project: slug,
            id: it.id,
            name: it.name,
            kind: it.kind,
            image_base64: dataUrl,
            convert_now: pendingConvertNow,
            auto_describe: true,
          });
          await loadV2PropsBackdrops(slug);
          if (typeof loadV2WorkflowSync === "function") {
            await loadV2WorkflowSync(slug);
          }
          const earliest = r && r.earliest_inception_step ? `Step ${String(r.earliest_inception_step).padStart(2, "0")}` : "earlier step";
          if (r && r.reference_prompt && window.studioRefPrompt) window.studioRefPrompt.show(r.reference_prompt);
          const visOk = r && r.vision_sync && r.vision_sync.ok;
          const statusNote = visOk
            ? `✓ Imported, prompt updated via vision, bi-directional update queued from ${earliest}.`
            : `✓ Imported & bi-directional update queued from ${earliest}.`;
          const sEl = $("v2PropsSummary");
          if (sEl) sEl.innerHTML += ` · <span style="color:#34d399">${statusNote}</span>`;
        } catch (err) {
          msg.style.color = "#f87171";
          msg.textContent = "Import failed: " + (err.message || err);
          btnImportConv.disabled = false;
          btnImportOnly.disabled = false;
        }
      });

      btnDel.addEventListener("click", async () => {
        btnDel.disabled = true;
        try {
          const r = await callApi("/api/v2_prop_backdrop_save", {
            project: slug,
            id: it.id,
            name: it.name,
            delete: true,
          });
          v2PropsItems = (r && Array.isArray(r.items)) ? r.items : [];
          renderV2PropsBackdrops(slug);
        } catch (err) {
          msg.style.color = "#f87171";
          msg.textContent = "Delete failed: " + (err.message || err);
          btnDel.disabled = false;
        }
      });

      actions.appendChild(btnSave);
      attachPromptGenAndImportTools({
        container: actions,
        textarea: promptTa,
        getProject: () => slug,
        kind: it.kind || "prop",
        getName: () => it.name,
        getContext: () => [it.home_room ? `Home room: ${it.home_room}` : "", it.state ? `State: ${it.state}` : ""].filter(Boolean).join("; "),
        setStatus: (t, isErr) => { msg.style.color = isErr ? "#f87171" : "#34d399"; msg.textContent = t; },
        compact: true,
      });
      actions.appendChild(btnGen);
      if (it.ref_url) {
        const btnReconv = document.createElement("button");
        btnReconv.type = "button";
        btnReconv.className = "btn btn--ghost";
        btnReconv.style.cssText = "padding:4px 8px;font-size:11px;color:#34d399;";
        btnReconv.textContent = "🎨 Re-convert Ref";
        btnReconv.addEventListener("click", async () => {
          btnReconv.disabled = true;
          msg.style.color = "#fbbf24";
          msg.textContent = "Re-converting imported ref photo as-is…";
          try {
            await callApi("/api/v2_prop_backdrop_render", {
              project: slug,
              id: it.id,
              name: it.name,
              kind: it.kind,
              use_ref: true,
            });
            await loadV2PropsBackdrops(slug);
          } catch (err) {
            msg.style.color = "#f87171";
            msg.textContent = "Re-convert failed: " + (err.message || err);
            btnReconv.disabled = false;
          }
        });
        actions.appendChild(btnReconv);
      }
      actions.appendChild(btnImportConv);
      actions.appendChild(btnImportOnly);
      actions.appendChild(fileInp);
      card.appendChild(actions);
      card.appendChild(msg);
      attachInlineDebugPane({
        card,
        mediaUrl: "/api/v2_prop_backdrop_render",
        promptTextarea: promptTa,
        getBody: () => ({
          project: slug,
          id: it.id,
          name: it.name,
          kind: it.kind,
          prompt: promptTa.value.trim(),
          use_ref: false,
          engine: _currentV2VisualEngine(),
        }),
        onReload: () => loadV2PropsBackdrops(slug),
      });
      grid.appendChild(card);
    });
  }

  async function loadV2PropsBackdrops(slugArg) {
    const selProj = $("proj");
    const slug = slugArg || (selProj && selProj.value) || activeProject || "";
    const sumEl = $("v2PropsSummary");
    const badgeEl = $("v2PropsBadge");
    const grid = $("v2PropsGrid");
    if (!grid) return;
    if (!slug) {
      v2PropsItems = [];
      grid.textContent = "";
      if (sumEl) sumEl.textContent = "Pick a book in Step 01 first.";
      if (badgeEl) { badgeEl.textContent = "No Book Selected"; badgeEl.className = "status-badge status-badge--drift"; }
      return;
    }
    try {
      const data = await callApi(`/api/v2_props_backdrops?project=${encodeURIComponent(slug)}`);
      v2PropsItems = (data && Array.isArray(data.items)) ? data.items : [];
      renderV2PropsBackdrops(slug);
      if (badgeEl) {
        const n = v2PropsItems.length;
        badgeEl.textContent = n ? `✓ ${n} Prop${n === 1 ? "" : "s"} & Backdrop${n === 1 ? "" : "s"}` : "Nothing Pulled Yet";
        badgeEl.className = "status-badge " + (n ? "status-badge--synced" : "status-badge--drift");
      }
    } catch (err) {
      if (sumEl) sumEl.textContent = "Could not load props & backdrops: " + (err.message || err);
      if (badgeEl) { badgeEl.textContent = "Load Failed"; badgeEl.className = "status-badge status-badge--drift"; }
    }
  }

  function initV2PropsBackdrops() {
    const btnExtract = $("bV2PropsExtract");
    const btnAddToggle = $("bV2PropsAddToggle");
    const addForm = $("v2PropsAddForm");
    const btnAddSave = $("bV2PropsAddSave");
    const btnAddCancel = $("bV2PropsAddCancel");
    const addMsg = $("v2PropsAddMsg");

    document.querySelectorAll(".v2-pb-filter").forEach(btn => {
      btn.addEventListener("click", () => {
        v2PropsFilter = btn.dataset.pbFilter || "all";
        document.querySelectorAll(".v2-pb-filter").forEach(b => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.classList.toggle("btn--secondary", active);
          b.classList.toggle("btn--ghost", !active);
        });
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        renderV2PropsBackdrops(slug);
      });
    });

    if (btnExtract) {
      btnExtract.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnExtract.disabled = true;
        const sumEl = $("v2PropsSummary");
        if (sumEl) sumEl.textContent = `Scanning "${slug}" script, beats & continuity book for props & backdrops…`;
        try {
          const data = await callApi("/api/v2_props_backdrops_extract", { project: slug, merge_existing: true });
          v2PropsItems = (data && Array.isArray(data.items)) ? data.items : [];
          renderV2PropsBackdrops(slug);
        } catch (err) {
          if (sumEl) sumEl.textContent = "Pull failed: " + (err.message || err);
        } finally {
          btnExtract.disabled = false;
        }
      });
    }

    const setAddOpen = (open) => {
      if (!addForm) return;
      addForm.classList.toggle("hidden", !open);
      addForm.style.display = open ? "flex" : "none";
    };

    if (btnAddToggle) {
      btnAddToggle.addEventListener("click", () => {
        const open = addForm && addForm.classList.contains("hidden");
        setAddOpen(open);
      });
    }
    if (btnAddCancel) btnAddCancel.addEventListener("click", () => setAddOpen(false));

    if (btnAddSave) {
      btnAddSave.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        const nameEl = $("v2PropsAddName");
        const kindEl = $("v2PropsAddKind");
        const stateEl = $("v2PropsAddState");
        const promptEl = $("v2PropsAddPrompt");
        const nm = (nameEl && nameEl.value || "").trim();
        if (!nm) {
          if (addMsg) addMsg.textContent = "Enter a prop or backdrop name first.";
          return;
        }
        btnAddSave.disabled = true;
        if (addMsg) addMsg.textContent = "Saving…";
        try {
          const r = await callApi("/api/v2_prop_backdrop_save", {
            project: slug,
            name: nm,
            kind: (kindEl && kindEl.value) || "prop",
            state: (stateEl && stateEl.value || "").trim(),
            prompt: (promptEl && promptEl.value || "").trim(),
          });
          v2PropsItems = (r && Array.isArray(r.items)) ? r.items : [];
          renderV2PropsBackdrops(slug);
          if (nameEl) nameEl.value = "";
          if (stateEl) stateEl.value = "";
          if (promptEl) promptEl.value = "";
          if (addMsg) addMsg.textContent = "";
          setAddOpen(false);
        } catch (err) {
          if (addMsg) addMsg.textContent = "Error: " + (err.message || err);
        } finally {
          btnAddSave.disabled = false;
        }
      });
    }
  }

  let v2ContLogTimer = null;

  async function pollV2ContLog(sinceIdx) {
    const logEl = $("v2ContLog");
    const statusEl = $("v2ContBookStatus");
    clearTimeout(v2ContLogTimer);
    try {
      const r = await callApi(`/api/log?since=${sinceIdx || 0}`);
      if (logEl) {
        logEl.classList.remove("hidden");
        const lines = Array.isArray(r.lines) ? r.lines.join("\n") : (r.text || "");
        if (lines) {
          logEl.textContent = (sinceIdx ? logEl.textContent + "\n" : "") + lines;
          logEl.scrollTop = logEl.scrollHeight;
        }
      }
      if (r && r.running) {
        if (statusEl) statusEl.textContent = "⏳ Writing continuity book… (live log below)";
        v2ContLogTimer = setTimeout(() => pollV2ContLog(r.next || sinceIdx), 2000);
      } else {
        await loadV2Continuity();
      }
    } catch (e) {}
  }

  function initV2Continuity() {
    const btnReload = $("v2ContReload");
    const btnBootstrap = $("bV2ContBootstrap");
    const btnGenCb = $("bV2ContGenerate");
    const btnApproveCb = $("bV2ContApprove");
    const btnSaveRules = $("v2ContRulesSave");
    const btnSaveParams = $("v2ContParamsSave");
    const rulesEl = $("v2ContRules");
    const rulesMsg = $("v2ContRulesMsg");
    const posEl = $("v2ContPositives");
    const negEl = $("v2ContNegatives");
    const paramsMsg = $("v2ContParamsMsg");

    if (btnReload) btnReload.addEventListener("click", () => loadV2Continuity());

    if (btnBootstrap) {
      btnBootstrap.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnBootstrap.disabled = true;
        const statusEl = $("v2ContBookStatus");
        if (statusEl) statusEl.textContent = `Building continuity book instantly from "${slug}" script & coverage…`;
        try {
          await callApi("/api/continuity_bootstrap", { project: slug });
          await loadV2Continuity();
        } catch (err) {
          if (statusEl) statusEl.textContent = "Error: " + err.message;
        } finally {
          btnBootstrap.disabled = false;
        }
      });
    }

    if (btnGenCb) {
      btnGenCb.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnGenCb.disabled = true;
        const statusEl = $("v2ContBookStatus");
        const logEl = $("v2ContLog");
        const cfg = _v2JobConfigForStep(8);
        if (statusEl) statusEl.textContent = `Starting continuity book generation for "${slug}"…`;
        if (logEl) logEl.classList.add("hidden");
        try {
          const o = typeof window.options === "function" ? window.options() : {};
          await callApi("/api/continuity_book", {
            project: slug,
            engine: o.engine || "claude",
            claude_model: o.claude_model,
          });
          watchV2JobProgress({ ...cfg, fresh: true });
        } catch (err) {
          if (/already running/i.test(String(err.message || ""))) {
            watchV2JobProgress({ ...cfg, fresh: false });
          } else {
            if (statusEl) statusEl.textContent = "Error: " + err.message;
            btnGenCb.disabled = false;
          }
        }
      });
    }

    if (btnApproveCb) {
      btnApproveCb.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) return;
        btnApproveCb.disabled = true;
        try {
          await callApi("/api/continuity_approve", { project: slug });
          await loadV2Continuity();
        } catch (err) {
          alert("Could not approve continuity book: " + err.message);
          btnApproveCb.disabled = false;
        }
      });
    }

    // Quick-insert world rule chips
    document.querySelectorAll(".v2-cont-chip").forEach(chip => {
      chip.addEventListener("click", () => {
        if (!rulesEl) return;
        const snippet = chip.dataset.snippet || "";
        if (!snippet) return;
        if (!rulesEl.value.includes(snippet)) {
          rulesEl.value = (rulesEl.value.trim() ? rulesEl.value.trim() + "\n" : "") + snippet;
        }
        rulesEl.focus();
        if (rulesMsg) rulesMsg.textContent = "Added rule — click 💾 Save World Rules to persist.";
      });
    });

    // Quick lighting & palette preset buttons
    document.querySelectorAll(".v2-light-preset").forEach(btn => {
      btn.addEventListener("click", () => {
        if (!posEl) return;
        const preset = btn.dataset.pos || "";
        if (!preset) return;
        if (!posEl.value.toLowerCase().includes(preset.slice(0, 18).toLowerCase())) {
          posEl.value = (posEl.value.trim() ? posEl.value.trim().replace(/,\s*$/, "") + ", " : "") + preset;
        }
        posEl.focus();
        if (paramsMsg) paramsMsg.textContent = "Preset applied — click 💾 Save Lighting & Palette to persist.";
      });
    });

    if (btnSaveRules) {
      btnSaveRules.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnSaveRules.disabled = true;
        if (rulesMsg) rulesMsg.textContent = "Saving world rules…";
        try {
          const r = await callApi("/api/project_rules", {
            project: slug,
            body: rulesEl ? rulesEl.value : "",
            rev: v2ContRulesRev
          });
          if (r && typeof r.rev === "number") v2ContRulesRev = r.rev;
          if (rulesMsg) rulesMsg.textContent = "✓ World rules saved to project.";
        } catch (err) {
          if (rulesMsg) rulesMsg.textContent = "Error: " + err.message;
        } finally {
          btnSaveRules.disabled = false;
        }
      });
    }

    if (btnSaveParams) {
      btnSaveParams.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnSaveParams.disabled = true;
        if (paramsMsg) paramsMsg.textContent = "Saving lighting & palette…";
        try {
          await callApi("/api/global_params", {
            project: slug,
            positives: posEl ? posEl.value : "",
            negatives: negEl ? negEl.value : ""
          });
          if (paramsMsg) paramsMsg.textContent = "✓ Lighting & palette saved to project.";
        } catch (err) {
          if (paramsMsg) paramsMsg.textContent = "Error: " + err.message;
        } finally {
          btnSaveParams.disabled = false;
        }
      });
    }

    initV2PropsBackdrops();

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 8) loadV2Continuity();
      });
    }
  }

  // ===== STEP 14 & STEP 19: HARDWARE SELECTION & GEMINI OMNI 1.2 FLASH =====
  const V2_HW_LABELS = {
    gemini: "Google Gemini API (Omni 1.2 Flash)",
    huggingface: "Hugging Face Spaces (ZeroGPU)",
    cloud_api: "Direct Cloud API (Fal / Replicate)",
    kaggle: "Kaggle Dual T4 / Colab",
    computer: "Local Computer GPU",
  };
  let v2SelectedHardware = "computer";
  let v2GpuProfile = null;
  let v2OmniInteractions = {};

  function selectV2Hardware(hwKey) {
    const key = V2_HW_LABELS[hwKey] ? hwKey : "computer";
    v2SelectedHardware = key;

    document.querySelectorAll(".v2-hw-card").forEach(card => {
      const active = card.dataset.hw === key;
      card.style.borderColor = active ? "#f59e0b" : "#232d3f";
      card.style.background = active ? "rgba(245, 158, 11, 0.10)" : "#141b27";
      card.style.boxShadow = active ? "0 0 14px rgba(245, 158, 11, 0.25)" : "none";
      const btn = card.querySelector(".v2-hw-select");
      if (btn) {
        btn.className = "btn v2-hw-select " + (active ? "btn--primary" : "btn--secondary");
        btn.textContent = active ? "✓ Selected" : `Use ${V2_HW_LABELS[card.dataset.hw].split(" (")[0]}`;
      }
      if (active && card.dataset.svc) {
        const svcRadio = document.querySelector(`input[name="svc"][value="${card.dataset.svc}"]`);
        if (svcRadio && !svcRadio.checked) {
          svcRadio.checked = true;
          svcRadio.dispatchEvent(new Event("change"));
        }
      }
    });

    const badge = $("v2HwBadge");
    if (badge) badge.textContent = `✓ Active: ${V2_HW_LABELS[key]}`;
    const status = $("v2HwStatus");
    if (status) {
      status.innerHTML = `<strong style="color:#f59e0b">Active Backend:</strong> ${V2_HW_LABELS[key]} &mdash; Autopilot and video/image runners will target this backend.`;
    }
    try { localStorage.setItem("studio_v2_hardware", key); } catch (e) {}
    if (key === "computer") {
      // Sticky Local-First: keep LLM engine & Step 16 TTS local instead of drifting back to Claude / Gemini
      const engSel = $("engine");
      if (engSel && engSel.value === "claude" && [...engSel.options].some(o => o.value === "local")) {
        engSel.value = "local";
        engSel.dispatchEvent(new Event("change"));
      }
      if (!v2DialogueState.engine || v2DialogueState.engine === "gemini-tts") {
        if ((v2DialogueState.engines || {}).kokoro) {
          v2DialogueState.engine = "kokoro";
          renderV2DialogueEngineUI();
        }
      }
    }
    loadStepAutopilot();
  }

  function initKaggleHardwareSync() {
    const v2K = $("v2KaggleUserInput");
    const mK = $("kuser");
    try {
      const savedK = localStorage.getItem("kaggle_user") || (mK ? mK.value : "") || "";
      if (v2K && !v2K.value && savedK) v2K.value = savedK;
    } catch (e) {}
    if (v2K) {
      v2K.addEventListener("click", (e) => e.stopPropagation());
      v2K.addEventListener("input", () => {
        if (mK && mK.value !== v2K.value) {
          mK.value = v2K.value;
          mK.dispatchEvent(new Event("change"));
        }
        try { localStorage.setItem("kaggle_user", v2K.value); } catch (e) {}
      });
    }
    if (mK) {
      mK.addEventListener("change", () => {
        if (v2K && v2K.value !== mK.value) v2K.value = mK.value;
      });
    }
    const setupBtn = $("bV2KaggleSetup");
    if (setupBtn) {
      setupBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if ($("setupBtn")) $("setupBtn").click();
      });
    }
    document.querySelectorAll('input[name="svc"]').forEach((rad) => {
      rad.addEventListener("change", () => {
        if (!rad.checked) return;
        const svcMap = { computer: "computer", kaggle: "kaggle", huggingface: "huggingface", cloud_api: "cloud_api" };
        const mapped = svcMap[rad.value];
        if (mapped && mapped !== v2SelectedHardware) {
          selectV2Hardware(mapped);
        }
      });
    });
  }

  async function loadV2GeminiStatus() {
    const badge = $("v2GeminiKeyBadge");
    const omniBadge = $("v2OmniBadge");
    const localGpuBadge = $("v2LocalGpuBadge");
    const localVideoBadge = $("v2LocalVideoBadge");
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";

    try {
      const prof = await callApi("/api/gpu_profile");
      if (prof && typeof prof === "object") {
        v2GpuProfile = prof;
        const legacyOn = Boolean(prof.legacy_cloud);
        document.querySelectorAll('.v2-hw-card[data-legacy-cloud="1"]').forEach(card => {
          card.style.display = legacyOn ? "" : "none";
        });
        if (localGpuBadge) {
          const npu = prof.npu || {};
          const npuText = !npu.present ? "" : npu.speech_ready ? ` · NPU: speech recognition` : ` · NPU idle`;
          localGpuBadge.textContent = `✓ ${prof.name || "Local GPU"} (${prof.vram_gb || 0} GB · ${prof.tier || "local"})${npuText}`;
          localGpuBadge.title = npu.present ? `${npu.name}: ${npu.speech_ready ? "used for Whisper speech recognition" : "not used - " + (npu.missing || []).join("; ")}` : "";
          localGpuBadge.className = "status-badge status-badge--synced";
        }
        if (localVideoBadge) {
          if (prof.tier === "mac_8g_lite" || prof.supports_local_video === false) {
            localVideoBadge.textContent = `${prof.vram_gb || 8} GB Mac · Motion Animatic Active (Heavy Wan 14B Gated)`;
            localVideoBadge.className = "status-badge status-badge--working";
          } else {
            localVideoBadge.textContent = `✓ ${prof.name || "GPU"} (${prof.vram_gb || 48} GB · Wan 2.2 + ComfyUI Ready)`;
            localVideoBadge.className = "status-badge status-badge--synced";
          }
        }
      }
    } catch (e) {}

    try {
      const st = await callApi(`/api/gemini_omni_status?project=${encodeURIComponent(slug)}`);
      v2OmniInteractions = (st && st.interactions) || {};
      const ready = Boolean(st && st.configured && st.sdk_installed);
      if (badge) {
        if (ready) {
          badge.textContent = "✓ Gemini API Connected";
          badge.className = "status-badge status-badge--synced";
        } else if (st && st.configured && !st.sdk_installed) {
          badge.textContent = "⬇ Key saved — Click to Install Gemini SDK";
          badge.className = "status-badge status-badge--drift";
          badge.style.cursor = "pointer";
          badge.onclick = async (e) => {
            e.stopPropagation();
            badge.textContent = "⏳ Installing google-genai…";
            try {
              const ok = await requestInstallWithApproval("gemini-sdk", "Google Gemini SDK", "google-genai");
              if (ok) {
                await loadV2GeminiStatus();
              } else {
                badge.textContent = "⬇ Key saved — Click to Install Gemini SDK";
              }
            } catch (err) {
              badge.textContent = "Install failed: " + (err.message || err);
            }
          };
        } else {
          badge.textContent = "API Key Not Set";
          badge.className = "status-badge status-badge--drift";
        }
      }
      if (omniBadge) {
        omniBadge.textContent = ready ? "✓ Omni 1.2 Flash Ready" : "Configure GEMINI_API_KEY in Step 14";
        omniBadge.className = "status-badge " + (ready ? "status-badge--synced" : "status-badge--drift");
      }
      syncV2OmniInteractionId();
    } catch (e) {}
  }

  function syncV2OmniInteractionId() {
    const shotEl = $("v2OmniShot");
    const prevEl = $("v2OmniPrevId");
    if (!shotEl || !prevEl) return;
    const n = Math.max(1, parseInt(shotEl.value || "1", 10) || 1);
    const key = `shot-${String(n).padStart(3, "0")}`;
    const saved = v2OmniInteractions[key];
    if (saved && saved.interaction_id) {
      prevEl.value = saved.interaction_id;
    } else if (!prevEl.dataset.userTyped) {
      prevEl.value = "";
    }
  }

  function initV2GeminiOmni() {
    // Bind all 5 hardware backend cards and their Select buttons in Step 14
    document.querySelectorAll(".v2-hw-card").forEach(card => {
      card.addEventListener("click", (e) => {
        if (e.target && (e.target.tagName === "INPUT" || e.target.id === "bSaveGeminiKey")) return;
        selectV2Hardware(card.dataset.hw);
      });
    });
    document.querySelectorAll(".v2-hw-select").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        selectV2Hardware(btn.dataset.hw);
      });
    });
    let savedHw = "computer";
    try { savedHw = localStorage.getItem("studio_v2_hardware") || "computer"; } catch (e) {}
    selectV2Hardware(savedHw);

    const btnLocalVid = $("bV2RunLocalVideo");
    const btnLocalVidBatch = $("bV2RunLocalVideoBatch");
    const btnReloadVid = $("bV2ReloadVideos");
    if (btnReloadVid) btnReloadVid.addEventListener("click", () => loadV2VideoClips());
    if (btnLocalVid) {
      const localVidCard = $("v2LocalVideoCard");
      if (localVidCard && !localVidCard.dataset.debugAttached) {
        localVidCard.dataset.debugAttached = "1";
        attachInlineDebugPane({
          card: localVidCard,
          mediaUrl: "/api/v2_video_render",
          getBody: () => ({
            project: ($("proj")?.value || activeProject || "").trim(),
            id: $("v2LocalVideoShotSelect")?.value || "S001-01",
            engine: $("v2LocalVideoEngine")?.value || "auto",
            duration: parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4,
          }),
          onReload: () => loadV2VideoClips(),
        });
      }
      btnLocalVid.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) return;
        const shotId = $("v2LocalVideoShotSelect")?.value || "S001-01";
        const eng = $("v2LocalVideoEngine")?.value || "auto";
        const dur = parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4;
        const cardTa = document.querySelector(`#v2VideoClipsGrid .deliverable-card[data-shot-id="${shotId}"] .v2-vid-motion-prompt`);
        const cardNegTa = document.querySelector(`#v2VideoClipsGrid .deliverable-card[data-shot-id="${shotId}"] .v2-vid-neg-motion-prompt`);
        const motionPrompt = cardTa ? cardTa.value.trim() : "";
        const negMotionPrompt = cardNegTa ? cardNegTa.value.trim() : "";
        const st = $("v2LocalVideoStatus");
        const stopBusy = startBusyFeedback(btnLocalVid, $("v2LocalVideoCard"), `Synthesizing ${shotId} video locally…`);
        if (st) { st.style.color = "#34d399"; st.textContent = `Synthesizing ${shotId} (${dur}s) via ${eng}…`; }
        try {
          const payload = { project: slug, id: shotId, engine: eng, duration: dur };
          if (motionPrompt) payload.prompt = motionPrompt;
          if (negMotionPrompt) payload.negative_prompt = negMotionPrompt;
          const res = await runV2ClipWithProgress(payload, st, shotId);
          if (st) st.textContent = `✓ Rendered ${shotId} (${res.engine}) -> ${res.video_url}`
            + (res.prompt_audit && res.prompt_audit.summary ? `\n${res.prompt_audit.summary}` : "")
            + ((res.prompt_audit?.findings || []).filter(f => !f.fixed).map(f => `\n⚠ ${f.message}${f.words ? ` (“${f.words}”)` : ""}`).join(""));
          await loadV2VideoClips();
        } catch (err) {
          if (err && err.name === "RenderCancelled") { if (st) { st.style.color = "#fbbf24"; st.textContent = `⏹ Cancelled ${shotId}; its earlier clip (if any) is kept.`; } return; }
          if (st) { st.style.color = "#f87171"; st.textContent = "Local video synthesis failed: " + (err.message || err); }
        } finally {
          stopBusy();
        }
      });
    }
    if (btnLocalVidBatch) {
      btnLocalVidBatch.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) return;
        const eng = $("v2LocalVideoEngine")?.value || "auto";
        const dur = parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4;
        const st = $("v2LocalVideoStatus");
        const stopBusy = startBusyFeedback(btnLocalVidBatch, $("v2LocalVideoCard"), "Synthesizing remaining keyframed shots…");
        try {
          const kf = await callApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
          const allKf = (kf.scenes || []).flatMap(sc => sc.shots || []).filter(s => s.has_image);
          if (!allKf.length) {
            if (st) { st.style.color = "#f87171"; st.textContent = "No rendered keyframes found yet. Generate keyframes in Step 18 first."; }
            return;
          }
          // Resumable batch queue: skip shots that already have a valid rendered video clip
          const pending = allKf.filter(s => !s.has_video);
          const skipped = allKf.length - pending.length;
          if (!pending.length) {
            if (st) { st.style.color = "#34d399"; st.textContent = `✓ All ${allKf.length} keyframed shot(s) already have rendered video clips (nothing to resume).`; }
            return;
          }
          const failed = [];
          let doneCount = 0;
          for (let i = 0; i < pending.length; i++) {
            const s = pending[i];
            const cardTa = document.querySelector(`#v2VideoClipsGrid .deliverable-card[data-shot-id="${s.id}"] .v2-vid-motion-prompt`);
            const cardNegTa = document.querySelector(`#v2VideoClipsGrid .deliverable-card[data-shot-id="${s.id}"] .v2-vid-neg-motion-prompt`);
            const motionPrompt = cardTa ? cardTa.value.trim() : "";
            const negMotionPrompt = cardNegTa ? cardNegTa.value.trim() : "";
            const shotDur = Number(s.seconds) || dur;
            if (st) {
              st.style.color = "#34d399";
              st.textContent = `Synthesizing ${s.id} (${i + 1}/${pending.length}` + (skipped ? `, ${skipped} already done` : "") + ")…";
            }
            const payload = { project: slug, id: s.id, engine: eng, duration: shotDur };
            if (motionPrompt) payload.prompt = motionPrompt;
            if (negMotionPrompt) payload.negative_prompt = negMotionPrompt;
            try {
              await runV2ClipWithProgress(payload, st, `${s.id} (${i + 1}/${pending.length})`);
              doneCount++;
            } catch (shotErr) {
              if (shotErr && shotErr.name === "RenderCancelled") throw shotErr;
              failed.push({ id: s.id, error: String(shotErr?.message || shotErr) });
              if (st) { st.style.color = "#fbbf24"; st.textContent = `⚠ ${s.id} failed (${shotErr?.message || shotErr}) — continuing queue…`; }
            }
          }
          if (st) {
            st.style.color = failed.length ? "#fbbf24" : "#34d399";
            st.textContent = `✓ Batch complete: ${doneCount} rendered` +
              (skipped ? `, ${skipped} skipped (already done)` : "") +
              (failed.length ? `, ${failed.length} failed (${failed.map(f => f.id).join(", ")}) — click Batch again to retry failed.` : "!");
          }
          await loadV2VideoClips();
        } catch (err) {
          if (err && err.name === "RenderCancelled") {
            if (st) { st.style.color = "#fbbf24"; st.textContent = "⏹ Cancelled: completed clips are saved; click Batch again to resume."; }
            await loadV2VideoClips();
            return;
          }
          if (st) { st.style.color = "#f87171"; st.textContent = "Batch video synthesis stopped: " + (err.message || err); }
        } finally {
          stopBusy();
        }
      });
    }

    const btnKey = $("bSaveGeminiKey");
    const keyInput = $("v2GeminiKeyInput");
    const btnRun = $("bRunGeminiOmni");
    const shotEl = $("v2OmniShot");
    const prevEl = $("v2OmniPrevId");

    if (btnKey && keyInput) {
      btnKey.addEventListener("click", async () => {
        const apiKey = keyInput.value.trim();
        if (!apiKey) { alert("Paste your GEMINI_API_KEY from Google AI Studio first."); return; }
        btnKey.disabled = true;
        try {
          await callApi("/api/gemini_omni_key", { api_key: apiKey });
          keyInput.value = "";
          await loadV2GeminiStatus();
          loadStepAutopilot();
        } catch (err) {
          alert("Could not save Gemini API key: " + err.message);
        } finally {
          btnKey.disabled = false;
        }
      });
    }

    if (shotEl) shotEl.addEventListener("change", syncV2OmniInteractionId);
    if (prevEl) prevEl.addEventListener("input", () => { prevEl.dataset.userTyped = prevEl.value ? "1" : ""; });

    if (btnRun) {
      btnRun.addEventListener("click", async () => {
        const prompt = ($("v2OmniPrompt") || {}).value ? $("v2OmniPrompt").value.trim() : "";
        const statusEl = $("v2OmniStatus");
        if (!prompt) { alert("Enter a shot prompt or conversational edit instruction first."); return; }
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const shot = parseInt(($("v2OmniShot") || {}).value || "1", 10) || 1;
        const duration = parseInt(($("v2OmniDuration") || {}).value || "10", 10) || 10;
        const resolution = ($("v2OmniResolution") || {}).value || "720p";
        const aspect_ratio = ($("v2OmniAspect") || {}).value || "16:9";
        const previous_interaction_id = (($("v2OmniPrevId") || {}).value || "").trim() || null;

        btnRun.disabled = true;
        if (statusEl) statusEl.textContent = `Generating Shot ${shot} (${duration}s @ ${resolution}) via Gemini Omni 1.2 Flash…`;
        try {
          const res = await callApi("/api/gemini_omni_generate", {
            project: slug,
            shot,
            prompt,
            duration,
            resolution,
            aspect_ratio,
            previous_interaction_id
          });
          if (res.interaction_id && prevEl) prevEl.value = res.interaction_id;
          if (statusEl) {
            statusEl.textContent = `✓ Saved ${res.output} (${Math.round((res.bytes || 0) / 1024)} KB) · Interaction ID: ${res.interaction_id || "none"}`;
          }
          await loadV2GeminiStatus();
        } catch (err) {
          if (statusEl) statusEl.textContent = "Error: " + err.message;
        } finally {
          btnRun.disabled = false;
        }
      });
    }
  }

  // ===== SHARED CHARACTER TYPES & VISUAL STYLES REGISTRY =====
  let v2CharTypesCache = null;

  async function loadV2CharacterTypes(force = false) {
    if (v2CharTypesCache && !force) return v2CharTypesCache;
    try {
      const data = await callApi("/api/character_types");
      if (data && Array.isArray(data.styles) && Array.isArray(data.archetypes)) {
        v2CharTypesCache = data;
        // Sync V2_STYLE_RECIPES map with full registry
        data.styles.forEach(s => {
          V2_STYLE_RECIPES[s.id] = {
            id: s.id,
            label: s.name || s.label || s.id,
            icon: s.icon || "🎨",
            category: s.category || "Custom",
            summary: s.summary || "",
            positives: s.positives || "",
            negatives: s.negatives || "",
            motion_cadence: s.motion_cadence || "",
            sample_url: s.sample_url || "",
            custom: Boolean(s.custom),
          };
        });
        return v2CharTypesCache;
      }
    } catch (e) {}
    return v2CharTypesCache || { styles: [], archetypes: [], style_categories: [], archetype_categories: [] };
  }
  window.loadV2CharacterTypes = loadV2CharacterTypes;
  window.populateV2StyleSelect = populateStyleSelect;
  window.getV2StyleRecipe = (id) => V2_STYLE_RECIPES[id] || null;
  window.reloadV2ProjectBaseline = () => {
    try { loadV2Scope(); } catch (_) {}
    try { loadV2Style(); } catch (_) {}
  };

  function populateArchetypeSelect(selEl, selectedVal = "") {
    if (!selEl) return;
    const reg = v2CharTypesCache || { archetypes: [], archetype_categories: [] };
    selEl.textContent = "";
    const optAuto = document.createElement("option");
    optAuto.value = "";
    optAuto.textContent = "Auto-detect from description";
    selEl.appendChild(optAuto);

    const byCat = new Map();
    (reg.archetypes || []).forEach(a => {
      const cat = a.category || "Other";
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(a);
    });
    const cats = (reg.archetype_categories && reg.archetype_categories.length)
      ? reg.archetype_categories.filter(c => byCat.has(c)).concat([...byCat.keys()].filter(c => !reg.archetype_categories.includes(c)))
      : [...byCat.keys()];
    cats.forEach(cat => {
      const grp = document.createElement("optgroup");
      grp.label = cat;
      (byCat.get(cat) || []).forEach(a => {
        const opt = document.createElement("option");
        opt.value = a.id;
        opt.textContent = `${a.icon ? a.icon + " " : ""}${a.name || a.label || a.id}${a.custom ? " ★" : ""}`;
        grp.appendChild(opt);
      });
      selEl.appendChild(grp);
    });
    if (selectedVal) selEl.value = selectedVal;
  }

  function populateStyleSelect(selEl, selectedVal = "", emptyLabel = "Book Default (Step 07)") {
    if (!selEl) return;
    const reg = v2CharTypesCache || { styles: [], style_categories: [] };
    selEl.textContent = "";
    if (emptyLabel !== null) {
      const optDef = document.createElement("option");
      optDef.value = "";
      optDef.textContent = emptyLabel;
      selEl.appendChild(optDef);
    }
    const byCat = new Map();
    (reg.styles || []).forEach(s => {
      const cat = s.category || "Other";
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(s);
    });
    const cats = (reg.style_categories && reg.style_categories.length)
      ? reg.style_categories.filter(c => byCat.has(c)).concat([...byCat.keys()].filter(c => !reg.style_categories.includes(c)))
      : [...byCat.keys()];
    cats.forEach(cat => {
      const grp = document.createElement("optgroup");
      grp.label = cat;
      (byCat.get(cat) || []).forEach(s => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.icon ? s.icon + " " : ""}${s.name || s.label || s.id}${s.custom ? " ★" : ""}`;
        grp.appendChild(opt);
      });
      selEl.appendChild(grp);
    });
    if (selectedVal) selEl.value = selectedVal;
  }

  // ===== STEP 10: CAST & CHARACTERS =====
  // Force-refresh a cast character's Step 11 turnaround images after its dossier/wardrobe changed.
  // Re-renders Front first (fresh seed), then any existing 3/4 and Profile views (they are conditioned on Front).
  async function refreshCastTurnarounds(slug, charName, { desc = "", onStatus = null } = {}) {
    const say = (t) => { if (typeof onStatus === "function") onStatus(t); };
    let data = null;
    try {
      data = await rawCallApi(`/api/v2_turnarounds?project=${encodeURIComponent(slug)}`);
    } catch (_) { data = null; }
    const chars = (data && Array.isArray(data.characters)) ? data.characters : [];
    const key = String(charName || "").trim().toLowerCase();
    const tc = chars.find(x => String(x.name || "").trim().toLowerCase() === key) || null;
    const outfits = tc && Array.isArray(tc.outfits) && tc.outfits.length ? tc.outfits : [{ id: "default", views: {} }];
    let rendered = 0;
    for (const of of outfits) {
      const views = of.views || {};
      const plan = ["front"];
      if ((views.three_quarter || {}).has_image) plan.push("three_quarter");
      if ((views.profile || {}).has_image) plan.push("profile");
      for (const vk of plan) {
        say(`Updating ${charName} turnaround (${vk.replace("_", " ")})…`);
        await rawCallApi("/api/v2_turnaround_render", {
          project: slug,
          character: charName,
          outfit_id: of.id || "default",
          view: vk,
          desc: desc || (tc && (tc.desc || tc.description)) || "",
          wardrobe: of.wardrobe || "",
          fresh_seed: true,
          engine: _currentV2VisualEngine(),
        });
        rendered += 1;
      }
    }
    if (window.loadPCastRefs) window.loadPCastRefs();
    if (typeof loadV2Turnarounds === "function") { try { await loadV2Turnarounds(); } catch (_) {} }
    return rendered;
  }

  async function loadV2Cast() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const grid = $("v2CastGrid");
    const summaryEl = $("v2CastSummary");
    const badgeEl = $("v2CastBadge");

    if (!grid) return;

    await loadV2CharacterTypes();
    populateArchetypeSelect($("v2CastNewArchetype"), "");
    populateStyleSelect($("v2CastNewStyle"), "", "Book Default (Step 07)");
    populateStyleSelect($("v2CastImportStyle"), "", "Book Default (Step 07)");

    if (!slug) {
      grid.textContent = "";
      if (summaryEl) summaryEl.textContent = "Pick or save a book in Step 01 first.";
      if (badgeEl) {
        badgeEl.textContent = "No Book Selected";
        badgeEl.className = "status-badge status-badge--drift";
      }
      return;
    }

    if (summaryEl) summaryEl.textContent = `Loading all characters for "${slug}"…`;
    if (badgeEl) {
      badgeEl.textContent = "Loading…";
      badgeEl.className = "status-badge status-badge--working";
    }

    // Gather characters from ALL sources for this book so none are ever missed:
    // 1. Saved character dossiers (/api/characters?action=list&series=<slug>)
    // 2. Story analyst coverage (/api/readin -> coverage.characters)
    // 3. Per-scene cast lock (/api/cast_lock -> scenes[].characters)
    // 4. Screenplay speaking characters (/api/screenplay -> scenes[].screenplay.elements)
    const merged = new Map(); // lowerName -> { name, role, description, visual_token, saved, rawChar, sources: Set }
    const removedSet = new Set();

    const upsert = (name, info, sourceLabel) => {
      const clean = String(name || "").trim();
      if (!clean) return;
      const key = clean.toLowerCase();
      if (removedSet.has(key)) return;
      const existing = merged.get(key) || {
        name: clean,
        role: "",
        description: "",
        visual_token: "",
        saved: false,
        rawChar: null,
        sources: new Set(),
      };
      existing.sources.add(sourceLabel);
      if (info.saved) {
        existing.saved = true;
        existing.name = clean;
      }
      if (info.role && !existing.role) existing.role = info.role;
      if (info.description && (!existing.description || info.saved)) existing.description = info.description;
      if (info.visual_token && (!existing.visual_token || info.saved)) existing.visual_token = info.visual_token;
      if (info.rawChar) existing.rawChar = info.rawChar;
      merged.set(key, existing);
    };

    // 1. Saved character dossiers (and any Step 08 removed-cast exclusions)
    try {
      const chList = await callApi(`/api/characters?action=list&series=${encodeURIComponent(slug)}`);
      const removed = (chList && Array.isArray(chList.removed)) ? chList.removed : [];
      removed.forEach(rn => {
        const k = String(rn || "").trim().toLowerCase();
        if (k) removedSet.add(k);
      });
      const names = (chList && Array.isArray(chList.characters)) ? chList.characters : [];
      await Promise.all(names.map(async entry => {
        const name = typeof entry === "string" ? entry : (entry && entry.name);
        if (!name) return;
        let full = null;
        try {
          const got = await callApi(`/api/characters?action=get&series=${encodeURIComponent(slug)}&name=${encodeURIComponent(name)}`);
          full = got && got.character ? got.character : null;
        } catch (e) {}
        upsert(name, {
          saved: true,
          role: (full && (full.role || full.archetype)) || "",
          description: (full && (full.description || full.appearance || full.notes || full.visual_token || full.token)) || "",
          visual_token: (full && (full.visual_token || full.token)) || "",
          rawChar: full,
        }, "Dossier");
      }));
    } catch (e) {}

    // 1b. Step 08 Continuity Book (authoritative script-synced descriptions take priority over stale Coverage)
    try {
      const cb = await callApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
      const cbChars = (cb && cb.book && Array.isArray(cb.book.characters)) ? cb.book.characters : [];
      cbChars.forEach(c => {
        if (!c || !c.name) return;
        const tok = String(c.token || c.description || "").trim();
        upsert(c.name, {
          description: tok,
          visual_token: tok,
        }, "Continuity");
      });
    } catch (e) {}

    // 2. Coverage characters (from Read It In)
    try {
      const rd = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`);
      const covChars = (rd && rd.coverage && Array.isArray(rd.coverage.characters)) ? rd.coverage.characters : [];
      covChars.forEach(c => {
        if (!c) return;
        upsert(c.name || c, {
          role: c.role || "",
          description: c.description || "",
        }, "Coverage");
      });
    } catch (e) {}

    // 3. Per-scene cast lock characters
    try {
      const lk = await callApi(`/api/cast_lock?project=${encodeURIComponent(slug)}`);
      const scenes = (lk && Array.isArray(lk.scenes)) ? lk.scenes : [];
      scenes.forEach(s => {
        (s.characters || []).forEach(c => {
          upsert(c.name, {
            visual_token: (c.locked && c.locked.token) || "",
          }, "Scenes");
        });
      });
    } catch (e) {}

    // 4. Screenplay speaking characters
    try {
      const sp = await callApi(`/api/screenplay?project=${encodeURIComponent(slug)}`);
      const scenes = (sp && Array.isArray(sp.scenes)) ? sp.scenes : [];
      scenes.forEach(s => {
        const els = (s.screenplay && Array.isArray(s.screenplay.elements)) ? s.screenplay.elements : [];
        els.forEach(el => {
          if (el && el.type === "dialogue" && el.character) {
            upsert(el.character, {}, "Screenplay");
          }
        });
      });
    } catch (e) {}

    // 4b. One tile per character: "Panther", "The Panther" and "PANTHER (ANTAGONIST)" are the same character. The server
    // groups the spellings by the same identity rule the rest of Studio uses (and the manual identity links); each group
    // keeps one name and lists the others as "also called". Without an answer the tiles stay as gathered.
    try {
      const all = [...merged.values()];
      const res = all.length > 1 ? await rawCallApi("/api/v2_cast_groups", {
        project: slug,
        names: all.map(c => c.name),
        saved: all.filter(c => c.saved).map(c => c.name),
      }) : null;
      if (res && Array.isArray(res.groups)) {
        const byLower = new Map(all.map(c => [c.name.toLowerCase(), c]));
        merged.clear();
        res.groups.forEach(g => {
          const members = [g.name, ...(g.aliases || [])].map(n => byLower.get(String(n).toLowerCase())).filter(Boolean);
          if (!members.length) return;
          // the shown name's own entry first, then saved dossiers, so their text wins
          members.sort((a, b) => (b.name.toLowerCase() === g.name.toLowerCase()) - (a.name.toLowerCase() === g.name.toLowerCase()) || (b.saved - a.saved));
          const one = { name: g.name, role: "", description: "", visual_token: "", saved: false, rawChar: null, sources: new Set(), aliases: [] };
          members.forEach(m => {
            m.sources.forEach(s => one.sources.add(s));
            if (m.saved && !one.saved) {
              one.saved = true;
              one.rawChar = m.rawChar;
              one.dossierName = m.name;               // the name its dossier is saved under
            }
            if (!one.rawChar && m.rawChar) one.rawChar = m.rawChar;
            if (!one.role && m.role) one.role = m.role;
            if (!one.description && m.description) one.description = m.description;
            if (!one.visual_token && m.visual_token) one.visual_token = m.visual_token;
          });
          if (one.saved) one.name = one.dossierName;   // keep the saved dossier's name, so its pictures and edits match
          one.aliases = [g.name, ...(g.aliases || [])].filter(n => String(n).toLowerCase() !== one.name.toLowerCase());
          merged.set(one.name.toLowerCase(), one);
        });
      }
    } catch (e) {}

    // 5. Load per-character scene/location wardrobe states & cast reference pictures
    let wardrobeStatesMap = {};
    let castRefsList = [];
    await Promise.all([
      (async () => {
        try {
          const ws = await callApi(`/api/v2_wardrobe_states?project=${encodeURIComponent(slug)}`);
          wardrobeStatesMap = (ws && ws.states) || {};
        } catch (e) {}
      })(),
      (async () => {
        try {
          const rr = await callApi(`/api/v2_cast_references?project=${encodeURIComponent(slug)}`);
          castRefsList = (rr && Array.isArray(rr.references)) ? rr.references : [];
        } catch (e) {}
      })(),
    ]);

    const _normSlug = s => String(s || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    const findCharRefs = (charName) => {
      const target = _normSlug(charName);
      const castPhoto = castRefsList.find(r => r.source === "Step 10 Reference" && (_normSlug(r.character) === target || r.slug === target));
      const frontView = castRefsList.find(r => r.source === "Step 11 Front View" && (_normSlug(r.character) === target || r.slug === target));
      return { castPhoto, frontView, primary: castPhoto || frontView || null };
    };
    const archById = new Map(((v2CharTypesCache && v2CharTypesCache.archetypes) || []).map(a => [a.id, a]));

    const allChars = [...merged.values()].sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" })
    );
    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:#f59e0b">${allChars.length} character(s)</strong> found for <strong>${slug}</strong>` +
        (allChars.length ? " — upload reference pictures, pick character types or mixed-media styles, edit dossiers, or add characters." : " — click <strong>➕ Add Character</strong> or <strong>🔄 Sync from Book</strong> to populate your cast.");
    }
    if (badgeEl) {
      badgeEl.textContent = allChars.length ? `✓ ${allChars.length} Characters` : "No Characters Yet";
      badgeEl.className = "status-badge " + (allChars.length ? "status-badge--synced" : "status-badge--drift");
    }

    // Populate Step 10 top Import Photo character dropdown (just like Step 12 Sets)
    const impCharSel = $("v2CastImportChar");
    if (impCharSel) {
      const prevChar = impCharSel.value;
      impCharSel.textContent = "";
      allChars.forEach(ch => {
        const opt = document.createElement("option");
        opt.value = ch.name;
        opt.textContent = ch.name;
        impCharSel.appendChild(opt);
      });
      if (prevChar && allChars.some(ch => ch.name === prevChar)) impCharSel.value = prevChar;
    }

    const castScrollY = window.scrollY || 0;
    const castPrevH = grid.offsetHeight;
    if (castPrevH > 0) grid.style.minHeight = castPrevH + "px";
    grid.textContent = "";
    requestAnimationFrame(() => {
      window.scrollTo({ top: castScrollY, behavior: "instant" });
      grid.style.minHeight = "";
    });

    if (!allChars.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:#94a3b8;font-size:var(--text-sm);";
      empty.textContent = "No characters extracted yet for this book. Click '🔄 Sync from Book' if you have a continuity book, or click '➕ Add Character' to add your cast manually.";
      grid.appendChild(empty);
      return;
    }

    allChars.forEach(c => {
      const card = document.createElement("div");
      card.className = "direct-story-card";

      const head = document.createElement("div");
      head.className = "card-head";
      const titleWrap = document.createElement("div");
      titleWrap.className = "card-head__title";
      const title = document.createElement("strong");
      title.style.cssText = "font-size:var(--text-base);color:#f8fafc;";
      title.textContent = c.name + (c.role ? ` (${c.role})` : "");
      titleWrap.appendChild(title);
      if (c.aliases && c.aliases.length) {          // the other spellings merged into this one character
        const aka = document.createElement("div");
        aka.className = "v2-cast-aliases";
        aka.style.cssText = "font-size:11px;color:#94a3b8;margin-top:2px;display:flex;flex-wrap:wrap;align-items:center;gap:4px;";
        aka.appendChild(document.createTextNode("Also called: " + c.aliases.join(", ")));
        c.aliases.forEach(al => {                    // a different character after all: give it its own tile
          const split = document.createElement("button");
          split.type = "button";
          split.className = "btn btn--ghost";
          split.style.cssText = "padding:1px 6px;font-size:10px;";
          split.textContent = `✂ ${al}`;
          split.title = `${al} is a different character: give it its own tile (Identity: Keep Independent)`;
          split.setAttribute("aria-label", `Keep ${al} as a separate character`);
          split.addEventListener("click", async () => {
            split.disabled = true;
            try {
              await callApi("/api/v2_character_identity_link", { project: slug, character: al, target_base: "__self__" });
              await loadV2Cast();
            } catch (err) {
              split.disabled = false;
              split.title = "Error: " + (err.message || err);
            }
          });
          aka.appendChild(split);
        });
        titleWrap.appendChild(aka);
      }
      const srcBadge = document.createElement("span");
      srcBadge.className = "status-badge card-head__end " + (c.saved ? "status-badge--synced" : "status-badge--working");
      srcBadge.style.fontSize = "0.7rem";
      srcBadge.textContent = c.saved ? "✓ Saved Dossier" : `From ${[...c.sources].join(" / ")}`;
      head.appendChild(titleWrap);
      head.appendChild(srcBadge);
      card.appendChild(head);

      // Reference Picture Upload / Preview (Original Photo -> Converted Film-Style Front View, mirroring Step 12 Sets)
      const refInfo = [c.name, ...(c.aliases || [])].map(findCharRefs).find(r => r.primary) || findCharRefs(c.name);
      const refBox = document.createElement("div");
      refBox.style.cssText = "display:flex;align-items:center;gap:10px;margin:8px 0;padding:8px;background:#0a0d14;border:1px solid #232d3f;border-radius:6px;flex-wrap:wrap;";
      const thumbsWrap = document.createElement("div");
      thumbsWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-shrink:0;";
      const makeThumb = (url, labelTxt, borderCol) => {
        const box = document.createElement("div");
        box.style.cssText = `position:relative;width:64px;height:64px;flex-shrink:0;border-radius:6px;overflow:hidden;background:#020617;border:1px solid ${borderCol};display:flex;align-items:center;justify-content:center;color:#64748b;font-size:10px;text-align:center;`;
        if (url) {
          const im = document.createElement("img");
          im.src = url + "?t=" + Date.now();
          im.alt = `${c.name} ${labelTxt}`;
          im.style.cssText = "width:100%;height:100%;object-fit:cover;cursor:zoom-in;";
          im.addEventListener("click", () => window.open(url, "_blank"));
          box.appendChild(im);
          if (labelTxt) {
            const tag = document.createElement("span");
            tag.textContent = labelTxt;
            tag.style.cssText = "position:absolute;bottom:0;left:0;right:0;background:rgba(2,6,23,.78);color:#e2e8f0;font-size:9px;text-align:center;padding:1px 2px;";
            box.appendChild(tag);
          }
        } else {
          box.textContent = labelTxt || "No Ref";
        }
        return box;
      };
      if (refInfo.castPhoto && refInfo.frontView) {
        thumbsWrap.appendChild(makeThumb(refInfo.castPhoto.url, "Photo", "#f59e0b"));
        const arr = document.createElement("span");
        arr.textContent = "→";
        arr.style.cssText = "color:#94a3b8;font-weight:700;font-size:12px;";
        thumbsWrap.appendChild(arr);
        thumbsWrap.appendChild(makeThumb(refInfo.frontView.url, "Film Style", "#34d399"));
      } else if (refInfo.primary && refInfo.primary.url) {
        thumbsWrap.appendChild(makeThumb(refInfo.primary.url, refInfo.castPhoto ? "Photo" : "Front", refInfo.castPhoto ? "#f59e0b" : "#334155"));
      } else {
        thumbsWrap.appendChild(makeThumb("", "No Ref", "#334155"));
      }
      refBox.appendChild(thumbsWrap);

      const refMeta = document.createElement("div");
      refMeta.style.cssText = "flex:1;min-width:160px;display:flex;flex-direction:column;gap:4px;";
      const refLbl = document.createElement("div");
      refLbl.style.cssText = "font-size:11px;color:#e2e8f0;font-weight:600;";
      refLbl.textContent = refInfo.castPhoto
        ? (refInfo.frontView ? "📷 Photo Imported & Styled (Step 10 → Step 11)" : "📷 Reference Photo Uploaded (ready to convert to film style)")
        : (refInfo.frontView ? "📷 Using Step 11 Front View (import a photo to override)" : "📷 Cast Reference Picture (optional)");
      refMeta.appendChild(refLbl);

      const refBtns = document.createElement("div");
      refBtns.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center;";
      const btnGenerateRef = document.createElement("button");
      btnGenerateRef.type = "button";
      btnGenerateRef.className = "btn btn--primary";
      btnGenerateRef.style.cssText = "padding:3px 9px;font-size:11px;";
      btnGenerateRef.textContent = refInfo.frontView ? "↻ Regenerate" : "✨ Generate";
      btnGenerateRef.title = "Generate this cast character's Front View image from its Appearance & Wardrobe description";
      btnGenerateRef.addEventListener("click", async () => {
        const curDesc = (typeof descTa !== "undefined" && descTa ? descTa.value : (c.description || "")).trim();
        const stopBusy = startBusyFeedback(btnGenerateRef, refBox, `Generating ${c.name}…`);
        try {
          await callApi("/api/v2_turnaround_render", {
            project: slug,
            character: c.name,
            view: "front",
            outfit_id: "default",
            desc: curDesc,
            style_override: c.style_override || "",
            engine: _currentV2VisualEngine(),
          });
          if (window.loadPCastRefs) window.loadPCastRefs();
          await loadV2Cast();
        } catch (err) {
          alert("Character generation failed: " + (err.message || err));
        } finally {
          stopBusy();
        }
      });
      refBtns.appendChild(btnGenerateRef);

      const refFileIn = document.createElement("input");
      refFileIn.type = "file";
      refFileIn.accept = "image/*";
      refFileIn.style.display = "none";
      const btnUploadRef = document.createElement("button");
      btnUploadRef.type = "button";
      btnUploadRef.className = "btn btn--secondary";
      btnUploadRef.style.cssText = "padding:3px 9px;font-size:11px;";
      btnUploadRef.textContent = refInfo.castPhoto ? "📷 Replace Photo & Convert" : "📷 Import Photo & Convert";
      btnUploadRef.title = "Import a reference photo and immediately convert it into your film's visual style";
      btnUploadRef.addEventListener("click", () => refFileIn.click());
      refFileIn.addEventListener("change", () => {
        const f = refFileIn.files && refFileIn.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const stopBusy = startBusyFeedback(btnUploadRef, refBox, `Importing & converting ${c.name}…`);
          try {
            await callApi("/api/v2_character_ref_upload", {
              project: slug,
              character: c.name,
              image_base64: reader.result,
              convert_now: true,
              style_id: c.style_override || "",
              style_strength: 0.75,
              engine: _currentV2VisualEngine(),
            });
            if (window.loadPCastRefs) window.loadPCastRefs();
            await loadV2Cast();
          } catch (err) {
            alert("Reference import & convert failed: " + (err.message || err));
          } finally {
            stopBusy();
          }
        };
        reader.readAsDataURL(f);
      });
      refBtns.appendChild(btnUploadRef);
      refBtns.appendChild(refFileIn);

      if (refInfo.castPhoto) {
        const btnConvertRef = document.createElement("button");
        btnConvertRef.type = "button";
        btnConvertRef.className = "btn btn--primary";
        btnConvertRef.style.cssText = "padding:3px 9px;font-size:11px;";
        btnConvertRef.textContent = refInfo.frontView ? "↺ Re-convert to Film Style" : "🎨 Convert to Film Style";
        btnConvertRef.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnConvertRef, refBox, `Converting ${c.name} to film style…`);
          try {
            await callApi("/api/v2_turnaround_restyle", {
              project: slug,
              character: c.name,
              style_id: c.style_override || "",
              use_cast_ref: true,
              engine: _currentV2VisualEngine(),
            });
            if (window.loadPCastRefs) window.loadPCastRefs();
            await loadV2Cast();
          } catch (err) {
            alert("Conversion failed: " + (err.message || err));
          } finally {
            stopBusy();
          }
        });
        refBtns.appendChild(btnConvertRef);

        const btnDelRef = document.createElement("button");
        btnDelRef.type = "button";
        btnDelRef.className = "btn btn--ghost";
        btnDelRef.style.cssText = "padding:3px 8px;font-size:11px;color:#f87171;";
        btnDelRef.textContent = "🗑️ Remove Ref";
        btnDelRef.addEventListener("click", async () => {
          if (!confirm(`Remove uploaded reference photo for ${c.name}?`)) return;
          btnDelRef.disabled = true;
          try {
            await callApi("/api/v2_character_ref_delete", { project: slug, character: c.name });
            if (window.loadPCastRefs) window.loadPCastRefs();
            await loadV2Cast();
          } catch (err) {
            alert("Could not remove reference: " + (err.message || err));
            btnDelRef.disabled = false;
          }
        });
        refBtns.appendChild(btnDelRef);
      }
      refMeta.appendChild(refBtns);
      refBox.appendChild(refMeta);
      card.appendChild(refBox);
      const castRefSlot = document.createElement("div");       // the reference prompt window, filled below once descTa exists
      card.appendChild(castRefSlot);

      // Character Type (42+ archetypes + custom) & Visual Style Override (30+ styles for mixed-media films)
      const typeRow = document.createElement("div");
      typeRow.style.cssText = "display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:4px;";
      const archWrap = document.createElement("div");
      const archLbl = document.createElement("label");
      archLbl.className = "f";
      archLbl.textContent = "Character Type";
      const archSel = document.createElement("select");
      archSel.style.cssText = "width:100%;padding:5px 7px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font-size:11px;";
      const savedArch = (c.rawChar && c.rawChar.archetype) || "";
      populateArchetypeSelect(archSel, savedArch);
      archWrap.appendChild(archLbl);
      archWrap.appendChild(archSel);

      const styleWrap = document.createElement("div");
      const styleLbl = document.createElement("label");
      styleLbl.className = "f";
      styleLbl.textContent = "Style Override (Mixed-Media)";
      const styleSel = document.createElement("select");
      styleSel.style.cssText = "width:100%;padding:5px 7px;background:#0a0d14;color:#bae6fd;border:1px solid #334155;border-radius:6px;font-size:11px;";
      const savedStyleOv = (c.rawChar && c.rawChar.style_override) || "";
      populateStyleSelect(styleSel, savedStyleOv, "Book Default (Step 07)");
      styleWrap.appendChild(styleLbl);
      styleWrap.appendChild(styleSel);

      typeRow.appendChild(archWrap);
      typeRow.appendChild(styleWrap);
      card.appendChild(typeRow);

      const archHint = document.createElement("div");
      archHint.style.cssText = "font-size:10px;color:#94a3b8;margin-bottom:4px;min-height:13px;";
      const updateArchHint = () => {
        const a = archById.get(archSel.value);
        archHint.textContent = a && a.hint ? `💡 ${a.hint}` : "";
      };
      updateArchHint();
      archSel.addEventListener("change", updateArchHint);
      card.appendChild(archHint);

      const tokLabel = document.createElement("label");
      tokLabel.className = "f";
      tokLabel.textContent = "Visual Consistency Token";
      const tokInput = document.createElement("input");
      tokInput.type = "text";
      tokInput.value = c.visual_token || c.name.toLowerCase().replace(/[^a-z0-9]+/g, "_");
      tokInput.style.cssText = "width:100%;padding:6px 8px;background:#0a0d14;color:#f59e0b;border:1px solid #334155;border-radius:6px;font-family:var(--font-mono);font-size:var(--text-xs);";
      card.appendChild(tokLabel);
      card.appendChild(tokInput);

      const descLabel = document.createElement("label");
      descLabel.className = "f";
      descLabel.textContent = "Appearance, Wardrobe & Role";
      const descTa = document.createElement("textarea");
      descTa.rows = 3;
      descTa.value = c.description || "";
      descTa.placeholder = "Describe age, face, hair, clothing, and key visual traits…";
      descTa.setAttribute("aria-label", `Description of ${c.name}`);
      descTa.style.cssText = "width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font:inherit;font-size:var(--text-xs);";
      card.appendChild(descLabel);
      card.appendChild(descTa);
      mountRefPrompt(castRefSlot, 10, c.name, descTa);

      // Scene / Location Wardrobe States (separate descriptions when character changes clothes or location)
      const wsKey = Object.keys(wardrobeStatesMap).find(k => k.toLowerCase() === c.name.toLowerCase());
      const charStates = Array.isArray(wsKey ? wardrobeStatesMap[wsKey] : null) ? wardrobeStatesMap[wsKey] : [];

      const combinedDesc = ((c.visual_token || "") + " " + (c.description || "")).trim();
      const hasSpecificState = charStates.some(st => st && String(st.wardrobe || "").trim().length >= 12);
      if (!hasSpecificState && (!combinedDesc || combinedDesc.length < 25 || /\bstriped\b/i.test(combinedDesc))) {
        const why = !combinedDesc || combinedDesc.length < 25
          ? "Add a specific visual & singular wardrobe description (exact solid colors for top, bottoms, shoes)"
          : "Vague pattern ('striped') may drift between shots — specify exact solid wardrobe colors or add a Scene Wardrobe State below";
        flagNeedsAttention(card, why);
      }

      const wsBox = document.createElement("div");
      wsBox.style.cssText = "margin-top:8px;padding:8px;background:#0a0d14;border:1px solid #232d3f;border-radius:6px;";
      const wsHdr = document.createElement("div");
      wsHdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:6px;flex-wrap:wrap;";
      const wsLbl = document.createElement("span");
      wsLbl.style.cssText = "font-size:11px;font-weight:700;color:#fde68a;";
      wsLbl.textContent = "👗 Wardrobe & Location Changes (by Scene)";
      const btnAddState = document.createElement("button");
      btnAddState.type = "button";
      btnAddState.className = "btn btn--ghost";
      btnAddState.style.cssText = "padding:2px 8px;font-size:11px;";
      btnAddState.textContent = "+ Add Outfit / Location";
      wsHdr.appendChild(wsLbl);
      wsHdr.appendChild(btnAddState);
      wsBox.appendChild(wsHdr);

      const wsRows = document.createElement("div");
      wsRows.style.cssText = "display:flex;flex-direction:column;gap:8px;";
      const appendStateRow = (st = { scenes: "", location: "", wardrobe: "" }) => {
        const r = document.createElement("div");
        r.className = "v2-ws-row";
        r.style.cssText = "display:flex;flex-direction:column;gap:5px;padding:6px;background:#0f172a;border:1px solid #1e293b;border-radius:6px;box-sizing:border-box;width:100%;min-width:0;";

        const topLine = document.createElement("div");
        topLine.style.cssText = "display:flex;gap:5px;align-items:center;width:100%;min-width:0;";
        const inSc = document.createElement("input");
        inSc.type = "text"; inSc.className = "v2-ws-scenes"; inSc.placeholder = "S001-S003"; inSc.value = st.scenes || "";
        inSc.style.cssText = "width:96px;min-width:0;padding:5px 6px;background:#0a0d14;color:#f59e0b;border:1px solid #334155;border-radius:4px;font-size:11px;box-sizing:border-box;";
        const inLoc = document.createElement("input");
        inLoc.type = "text"; inLoc.className = "v2-ws-loc"; inLoc.placeholder = "Location (e.g. Living Room)"; inLoc.value = st.location || "";
        inLoc.style.cssText = "flex:1;min-width:0;padding:5px 6px;background:#0a0d14;color:#cbd5e1;border:1px solid #334155;border-radius:4px;font-size:11px;box-sizing:border-box;";
        const bRm = document.createElement("button");
        bRm.type = "button"; bRm.className = "btn btn--ghost"; bRm.style.cssText = "padding:3px 7px;font-size:11px;color:#f87171;flex-shrink:0;"; bRm.textContent = "✕";
        bRm.title = "Remove this outfit state";
        bRm.addEventListener("click", () => r.remove());
        topLine.appendChild(inSc); topLine.appendChild(inLoc); topLine.appendChild(bRm);

        const inW = document.createElement("input");
        inW.type = "text"; inW.className = "v2-ws-wardrobe"; inW.placeholder = "Exact outfit (e.g. solid brown t-shirt, blue jeans, white socks)"; inW.value = st.wardrobe || "";
        inW.style.cssText = "width:100%;min-width:0;padding:6px 8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:4px;font-size:12px;box-sizing:border-box;";

        r.appendChild(topLine);
        r.appendChild(inW);
        wsRows.appendChild(r);
      };
      charStates.forEach(st => appendStateRow(st));
      btnAddState.addEventListener("click", () => appendStateRow({ scenes: "S001-S003", location: "", wardrobe: "" }));
      wsBox.appendChild(wsRows);

      const wsFoot = document.createElement("div");
      wsFoot.style.cssText = "display:flex;justify-content:flex-end;margin-top:6px;";
      const btnSaveWs = document.createElement("button");
      btnSaveWs.type = "button";
      btnSaveWs.className = "btn btn--secondary";
      btnSaveWs.style.cssText = "padding:3px 10px;font-size:11px;";
      btnSaveWs.textContent = "💾 Save Wardrobe States";
      btnSaveWs.addEventListener("click", async () => {
        const states = [];
        wsRows.querySelectorAll(".v2-ws-row").forEach(r => {
          const scenes = (r.querySelector(".v2-ws-scenes")?.value || "").trim();
          const location = (r.querySelector(".v2-ws-loc")?.value || "").trim();
          const wardrobe = (r.querySelector(".v2-ws-wardrobe")?.value || "").trim();
          if (scenes || location || wardrobe) states.push({ scenes, location, wardrobe });
        });
        msg.textContent = "Saving wardrobe states…";
        try {
          await callApi("/api/v2_wardrobe_states_save", { project: slug, character: c.name, states });
          if (states.some(s => s.wardrobe.length >= 12)) clearNeedsAttention(card);
          msg.textContent = `✓ Saved ${states.length} wardrobe state(s)`;
          // BiDir Helper off: Step 11 (a later step) is redrawn there, after Step 10's Approve & Next flags it
          if (!isV2BiDirHelperEnabled()) {
            msg.textContent = `✓ Saved ${states.length} wardrobe state(s) — Step 11 turnarounds follow when you click Approve & Next`;
          } else try {
            const n = await refreshCastTurnarounds(slug, c.name, {
              desc: (descTa.value || "").trim(),
              onStatus: (t) => { msg.style.color = "#34d399"; msg.textContent = t; },
            });
            msg.style.color = "#34d399";
            msg.textContent = `✓ Saved ${states.length} wardrobe state(s) & updated ${n} turnaround image${n === 1 ? "" : "s"}`;
          } catch (terr) {
            msg.style.color = "#f87171";
            msg.textContent = `✓ Saved wardrobe, but turnaround update failed: ${terr.message || terr}`;
          }
          if (states.length && states[0].wardrobe) {
            proposeUpstreamSync({
              project: slug,
              kind: "character_to_continuity",
              affectedStepNums: [8],
              title: `🔄 Sync ${c.name}'s Wardrobe Back to Step 07?`,
              message: `You updated ${c.name}'s wardrobe in Step 10 ("${states[0].wardrobe.slice(0, 80)}").\n\nWould you like to update Step 08 (Continuity Book) so earlier steps match?`,
              payload: { name: c.name, token: `${c.name}: ${(descTa.value || "").trim().slice(0, 90)} | ${states[0].wardrobe}`.trim() },
            });
          }
        } catch (err) {
          msg.textContent = "Error: " + (err.message || err);
        }
      });
      wsFoot.appendChild(btnSaveWs);
      wsBox.appendChild(wsFoot);
      card.appendChild(wsBox);

      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:4px;";
      const leftBtns = document.createElement("div");
      leftBtns.style.cssText = "display:flex;gap:6px;align-items:center;";
      const msg = document.createElement("span");
      msg.style.cssText = "font-size:var(--text-xs);color:#94a3b8;";

      const btnSave = document.createElement("button");
      btnSave.type = "button";
      btnSave.className = "btn btn--primary";
      btnSave.style.cssText = "padding:5px 12px;font-size:var(--text-xs);";
      btnSave.textContent = c.saved ? "💾 Save Changes" : "💾 Save Dossier";
      btnSave.addEventListener("click", async () => {
        btnSave.disabled = true;
        msg.textContent = "Saving…";
        try {
          const newDesc = descTa.value.trim();
          const newTok = tokInput.value.trim();
          const newStyle = styleSel.value || "";
          const newArch = archSel.value || (c.rawChar && c.rawChar.archetype) || "";
          const prev = c.rawChar || {};
          const changed = !c.saved
            || newDesc !== String(prev.description || "").trim()
            || newTok !== String(prev.visual_token || "").trim()
            || newStyle !== String(prev.style_override || "")
            || newArch !== String(prev.archetype || "");
          if (c.saved && c.rawChar) {
            const updated = {
              ...c.rawChar,
              series: c.rawChar.series || slug,
              name: c.name,
              description: newDesc,
              visual_token: newTok,
              archetype: newArch,
              style_override: newStyle,
            };
            await callApi("/api/characters", { action: "save", character: updated });
          } else {
            await callApi("/api/characters", {
              action: "create",
              series: slug,
              name: c.name,
              description: newDesc,
              visual_token: newTok,
              archetype: archSel.value || "",
              style_override: newStyle,
            });
          }
          msg.textContent = "✓ Saved";
          if (changed && !isV2BiDirHelperEnabled()) {
            // BiDir Helper off: Step 11 (a later step) is redrawn there, after Step 10's Approve & Next flags it
            msg.textContent = "✓ Saved — Step 11 turnarounds follow when you click Approve & Next";
          } else if (changed) {
            try {
              const n = await refreshCastTurnarounds(slug, c.name, {
                desc: newDesc,
                onStatus: (t) => { msg.style.color = "#34d399"; msg.textContent = t; },
              });
              msg.style.color = "#34d399";
              msg.textContent = `✓ Saved & updated ${n} turnaround image${n === 1 ? "" : "s"}`;
            } catch (terr) {
              msg.style.color = "#f87171";
              msg.textContent = "✓ Saved, but turnaround update failed: " + (terr.message || terr);
            }
          }
          await loadV2Cast();
        } catch (err) {
          msg.textContent = "Error: " + err.message;
        } finally {
          btnSave.disabled = false;
        }
      });
      leftBtns.appendChild(btnSave);
      attachPromptGenAndImportTools({
        container: leftBtns,
        textarea: descTa,
        getProject: () => slug,
        kind: "cast",
        getName: () => c.name,
        getContext: () => tokInput ? tokInput.value.trim() : "",
        setStatus: (t, isErr) => { msg.style.color = isErr ? "#f87171" : "#34d399"; msg.textContent = t; },
      });

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn--ghost";
      btnDel.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:#f87171;border:1px solid rgba(248,113,113,0.35);";
      btnDel.textContent = "🗑️ Delete";
      btnDel.title = `Remove ${c.name} from Step 10 Cast`;
      btnDel.addEventListener("click", async () => {
        const also = (c.aliases && c.aliases.length) ? ` (also called ${c.aliases.join(", ")})` : "";
        if (!confirm(`Delete character "${c.name}"${also} from Step 10 Cast for ${slug}?`)) return;
        btnDel.disabled = true;
        msg.textContent = "Deleting…";
        try {
          // every spelling of the character, so none of them brings it back
          for (const nm of [c.name, ...(c.aliases || [])]) await callApi("/api/v2_cast_delete", { project: slug, name: nm });
          if (window.loadPCastRefs) window.loadPCastRefs();
          await loadV2Cast();
        } catch (err) {
          msg.textContent = "Error: " + (err.message || err);
          btnDel.disabled = false;
        }
      });
      leftBtns.appendChild(btnDel);

      actions.appendChild(leftBtns);
      actions.appendChild(msg);
      card.appendChild(actions);
      attachInlineDebugPane({
        card,
        mediaUrl: "/api/v2_turnaround_render",
        promptTextarea: descTa,
        getBody: () => ({
          project: slug,
          character: c.name,
          view: "front",
          outfit_id: "default",
          desc: descTa.value.trim(),
          style_override: c.style_override || "",
          engine: _currentV2VisualEngine(),
        }),
        onReload: () => loadV2Cast(),
      });
      grid.appendChild(card);
    });
  }

  function initV2Cast() {
    const btnToggle = $("bV2CastAddToggle");
    const btnCancel = $("bV2CastAddCancel");
    const form = $("v2CastAddForm");
    const btnCreate = $("bV2CastCreate");
    const btnSync = $("bV2CastSync");
    const btnReload = $("bV2CastReload");

    if (btnToggle && form) {
      btnToggle.addEventListener("click", () => {
        const show = form.classList.contains("hidden");
        form.classList.toggle("hidden", !show);
        form.style.display = show ? "flex" : "none";
        if (show && $("v2CastNewName")) $("v2CastNewName").focus();
      });
    }
    if (btnCancel && form) {
      btnCancel.addEventListener("click", () => {
        form.classList.add("hidden");
        form.style.display = "none";
      });
    }
    if (btnReload) btnReload.addEventListener("click", () => loadV2Cast());

    // Step 10 Top Import Photo & Convert to Film Style panel (mirrors Step 12 Sets Import)
    const btnCastImpToggle = $("bV2CastImportToggle");
    const castImpForm = $("v2CastImportForm");
    const btnCastImpCancel = $("bV2CastImportCancel");
    const castImpFile = $("v2CastImportFile");
    const castImpPrev = $("v2CastImportPreview");
    const castImpStr = $("v2CastImportStrength");
    const castImpStrVal = $("v2CastImportStrengthVal");
    const btnCastImpConv = $("bV2CastImportConvert");
    const btnCastImpOnly = $("bV2CastImportOnly");
    const castImpMsg = $("v2CastImportMsg");
    let pendingCastImpDataUrl = "";
    let pendingCastImpFilename = "";

    if (castImpStr && castImpStrVal) {
      castImpStr.addEventListener("input", () => { castImpStrVal.textContent = Number(castImpStr.value).toFixed(2); });
    }
    if (btnCastImpToggle && castImpForm) {
      btnCastImpToggle.addEventListener("click", () => {
        const show = castImpForm.classList.contains("hidden") || castImpForm.style.display === "none";
        castImpForm.classList.toggle("hidden", !show);
        castImpForm.style.display = show ? "flex" : "none";
      });
    }
    if (btnCastImpCancel && castImpForm) {
      btnCastImpCancel.addEventListener("click", () => {
        castImpForm.classList.add("hidden");
        castImpForm.style.display = "none";
      });
    }
    if (castImpFile) {
      castImpFile.addEventListener("change", () => {
        const f = castImpFile.files && castImpFile.files[0];
        if (!f) return;
        pendingCastImpFilename = f.name;
        const reader = new FileReader();
        reader.onload = () => {
          pendingCastImpDataUrl = String(reader.result || "");
          if (castImpPrev) {
            castImpPrev.src = pendingCastImpDataUrl;
            castImpPrev.style.display = "block";
          }
          if (castImpMsg) castImpMsg.textContent = `Ready to import "${f.name}"`;
        };
        reader.readAsDataURL(f);
      });
    }
    async function runTopCastImport(convertNow) {
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      const charName = ($("v2CastImportChar") && $("v2CastImportChar").value) ? $("v2CastImportChar").value.trim() : "";
      const styleId = ($("v2CastImportStyle") && $("v2CastImportStyle").value) ? $("v2CastImportStyle").value.trim() : "";
      const styleNotes = ($("v2CastImportNotes") && $("v2CastImportNotes").value) ? $("v2CastImportNotes").value.trim() : "";
      if (!slug) { if (castImpMsg) castImpMsg.textContent = "Pick a book in Step 01 first."; return; }
      if (!charName) { if (castImpMsg) castImpMsg.textContent = "Select a character first."; return; }
      if (!pendingCastImpDataUrl) { if (castImpMsg) castImpMsg.textContent = "Choose a reference photo file first."; return; }
      const trigBtn = convertNow ? btnCastImpConv : btnCastImpOnly;
      const stopBusy = startBusyFeedback(trigBtn, castImpForm, convertNow ? `Converting photo for ${charName}…` : `Importing photo for ${charName}…`);
      if (castImpMsg) castImpMsg.textContent = convertNow ? `Importing & converting photo for "${charName}"…` : `Importing photo for "${charName}"…`;
      try {
        const res = await callApi("/api/v2_character_ref_upload", {
          project: slug,
          character: charName,
          filename: pendingCastImpFilename || "reference.png",
          image_base64: pendingCastImpDataUrl,
          convert_now: convertNow,
          set_as_front: !convertNow,
          style_id: styleId,
          style_notes: styleNotes,
          style_strength: castImpStr ? parseFloat(castImpStr.value) : 0.75,
          engine: _currentV2VisualEngine(),
        });
        pendingCastImpDataUrl = "";
        pendingCastImpFilename = "";
        if (castImpFile) castImpFile.value = "";
        if (castImpPrev) { castImpPrev.src = ""; castImpPrev.style.display = "none"; }
        if (castImpMsg) {
          const vSyncNote = (res && res.vision_sync && res.vision_sync.ok) ? " & updated prompt from image" : "";
          const incNote = (res && res.earliest_inception_step) ? ` (bi-directional sync queued from Step ${String(res.earliest_inception_step).padStart(2, "0")})` : "";
          castImpMsg.textContent = convertNow
            ? `✓ Imported & converted "${charName}" as-is into ${res.style_name || "film style"}${vSyncNote}${incNote}!`
            : `✓ Imported reference photo for "${charName}"${vSyncNote}${incNote}!`;
        }
        if (window.loadPCastRefs) window.loadPCastRefs();
        await loadV2Cast();
        if (typeof loadV2WorkflowSync === "function") await loadV2WorkflowSync(slug);
      } catch (err) {
        if (castImpMsg) castImpMsg.textContent = "Import failed: " + (err.message || err);
      } finally {
        stopBusy();
      }
    }
    if (btnCastImpConv) btnCastImpConv.addEventListener("click", () => runTopCastImport(true));
    if (btnCastImpOnly) btnCastImpOnly.addEventListener("click", () => runTopCastImport(false));

    const btnCustomToggle = $("bV2CastCustomTypeToggle");
    const customForm = $("v2CastCustomTypeForm");
    const btnCustomCancel = $("bV2CastCustomTypeCancel");
    const btnCustomSave = $("bV2CastCustomTypeSave");
    if (btnCustomToggle && customForm) {
      btnCustomToggle.addEventListener("click", () => {
        const show = customForm.classList.contains("hidden");
        customForm.classList.toggle("hidden", !show);
        customForm.style.display = show ? "flex" : "none";
        if (show && $("v2CastCustomTypeName")) $("v2CastCustomTypeName").focus();
      });
    }
    if (btnCustomCancel && customForm) {
      btnCustomCancel.addEventListener("click", () => {
        customForm.classList.add("hidden");
        customForm.style.display = "none";
      });
    }
    if (btnCustomSave) {
      btnCustomSave.addEventListener("click", async () => {
        const label = ($("v2CastCustomTypeName")?.value || "").trim();
        const category = ($("v2CastCustomTypeCat")?.value || "Custom").trim();
        const hint = ($("v2CastCustomTypeHint")?.value || "").trim();
        const cMsg = $("v2CastCustomTypeMsg");
        if (!label) { if (cMsg) cMsg.textContent = "Enter a character type name first."; return; }
        btnCustomSave.disabled = true;
        if (cMsg) cMsg.textContent = "Saving custom character type…";
        try {
          await callApi("/api/character_types_custom", { kind: "archetype", name: label, category, hint, icon: "✨" });
          await loadV2CharacterTypes(true);
          if ($("v2CastCustomTypeName")) $("v2CastCustomTypeName").value = "";
          if ($("v2CastCustomTypeHint")) $("v2CastCustomTypeHint").value = "";
          if (customForm) { customForm.classList.add("hidden"); customForm.style.display = "none"; }
          if (cMsg) cMsg.textContent = "";
          await loadV2Cast();
        } catch (err) {
          if (cMsg) cMsg.textContent = "Error: " + (err.message || err);
        } finally {
          btnCustomSave.disabled = false;
        }
      });
    }

    if (btnCreate) {
      btnCreate.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const name = ($("v2CastNewName") || {}).value ? $("v2CastNewName").value.trim() : "";
        const token = ($("v2CastNewToken") || {}).value ? $("v2CastNewToken").value.trim() : "";
        const desc = ($("v2CastNewDesc") || {}).value ? $("v2CastNewDesc").value.trim() : "";
        const archetype = ($("v2CastNewArchetype") || {}).value || "";
        const style_override = ($("v2CastNewStyle") || {}).value || "";
        const msg = $("v2CastAddMsg");
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        if (!name) { alert("Enter a character name first."); return; }

        btnCreate.disabled = true;
        if (msg) msg.textContent = "Creating character…";
        try {
          await callApi("/api/characters", {
            action: "create",
            series: slug,
            name,
            description: desc,
            visual_token: token,
            archetype,
            style_override,
          });
          if ($("v2CastNewName")) $("v2CastNewName").value = "";
          if ($("v2CastNewToken")) $("v2CastNewToken").value = "";
          if ($("v2CastNewDesc")) $("v2CastNewDesc").value = "";
          if ($("v2CastNewArchetype")) $("v2CastNewArchetype").value = "";
          if ($("v2CastNewStyle")) $("v2CastNewStyle").value = "";
          if (form) { form.classList.add("hidden"); form.style.display = "none"; }
          if (msg) msg.textContent = "";
          await loadV2Cast();
        } catch (err) {
          if (msg) msg.textContent = "Error: " + err.message;
        } finally {
          btnCreate.disabled = false;
        }
      });
    }

    if (btnSync) {
      btnSync.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnSync.disabled = true;
        const summaryEl = $("v2CastSummary");
        if (summaryEl) summaryEl.textContent = `Syncing characters from "${slug}" continuity book…`;
        try {
          const res = await callApi("/api/characters", { action: "sync", project: slug, series: slug, overwrite: true });
          if (window.loadPCastRefs) window.loadPCastRefs();
          await loadV2Cast();
          const added = Number(res?.added || 0);
          const updated = Number(res?.updated || 0);
          const parts = [];
          if (updated) parts.push(`updated ${updated}`);
          if (added) parts.push(`added ${added}`);
          const detail = parts.length ? parts.join(", ") : `checked ${Number(res?.total || 0)}`;
          if (summaryEl) summaryEl.innerHTML += ` <span style="color:#34d399">(Synced from Step 07: ${detail})</span>`;
        } catch (err) {
          alert(err.message);
          await loadV2Cast();
        } finally {
          btnSync.disabled = false;
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 10) loadV2Cast();
      });
    }
  }

  // ===== STEP 07: ART DIRECTION & STYLE RECIPE =====
  const V2_STYLE_RECIPES = {
    live_action: {
      label: "Realistic Live Action",
      positives: "cinematic live-action film still, shot on a cinema camera, 35mm anamorphic lens, natural film grain, realistic skin texture, practical lighting, shallow depth of field",
      negatives: "cartoon, animated, 3d render, cgi, claymation, plasticine, illustration, anime, painting, drawing, doll-like, plastic skin",
    },
    claymation: {
      label: "Claymation",
      positives: "claymation stop-motion film, handcrafted plasticine figures, visible fingerprints and tool marks in the clay, miniature handmade sets, soft studio lighting, tactile textures",
      negatives: "photorealistic, live action, photograph, real people, smooth cgi, anime, 2d drawing, glossy plastic",
    },
    pixar_3d: {
      label: "3D Pixar",
      positives: "3d animated feature film style, stylised characters with large expressive eyes, soft rounded shapes, subsurface scattering, warm global illumination, rich saturated colour",
      negatives: "photorealistic, live action, photograph, real people, claymation, anime, flat 2d drawing, uncanny realistic skin",
    },
    pixar_disney: {
      label: "Pixar-Disney Hybrid",
      positives: "3d animated feature with a classic hand-drawn fairy-tale feel, painterly textures, storybook lighting, expressive faces, graceful character animation, lush colour",
      negatives: "photorealistic, live action, photograph, real people, claymation, anime, gritty, uncanny realistic skin",
    },
    travel_poster: {
      label: "Vintage Travel Poster",
      positives: "vintage travel poster style, 1930s art deco lithograph, flat bold shapes, limited colour palette, screen-print grain, strong silhouettes, sweeping perspective, sunlit sky gradients",
      negatives: "photorealistic, photograph, live action, 3d render, cgi, glossy, anime, cluttered detail, garbled lettering, watermark",
    },
    cyberpunk_3d: {
      label: "Cyberpunk Neon 3D",
      positives: "cyberpunk neon 3d render, night city, glowing magenta and cyan neon signs, rain-slick reflective streets, volumetric fog, holographic displays, rim lighting, high contrast",
      negatives: "daylight, pastoral, vintage, flat 2d drawing, watercolor, claymation, washed-out colours, low contrast",
    },
  };

  let v2SelectedLook = "live_action";
  let v2StyleActiveCat = "All";

  function renderV2StyleCatalog() {
    const catsEl = $("v2StyleCats");
    const gridEl = $("v2StyleGrid");
    if (!gridEl) return;
    const allStyles = (v2CharTypesCache && Array.isArray(v2CharTypesCache.styles) && v2CharTypesCache.styles.length)
      ? v2CharTypesCache.styles
      : Object.entries(V2_STYLE_RECIPES).map(([id, r]) => ({ id, ...r }));

    const catCounts = new Map();
    allStyles.forEach(s => {
      const c = s.category || "Custom";
      catCounts.set(c, (catCounts.get(c) || 0) + 1);
    });
    const catList = ["All", ...((v2CharTypesCache && v2CharTypesCache.style_categories) || []).filter(c => catCounts.has(c)), ...[...catCounts.keys()].filter(c => !((v2CharTypesCache && v2CharTypesCache.style_categories) || []).includes(c))];

    if (catsEl) {
      catsEl.textContent = "";
      catList.forEach(cat => {
        const b = document.createElement("button");
        b.type = "button";
        const active = v2StyleActiveCat === cat;
        b.className = "btn " + (active ? "btn--primary" : "btn--ghost");
        b.style.cssText = "padding:3px 10px;font-size:11px;border-radius:999px;";
        const cnt = cat === "All" ? allStyles.length : (catCounts.get(cat) || 0);
        b.textContent = `${cat} (${cnt})`;
        b.addEventListener("click", () => {
          v2StyleActiveCat = cat;
          renderV2StyleCatalog();
        });
        catsEl.appendChild(b);
      });
    }

    const filtered = v2StyleActiveCat === "All"
      ? allStyles
      : allStyles.filter(s => (s.category || "Custom") === v2StyleActiveCat);

    gridEl.textContent = "";
    filtered.forEach(s => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "deliverable-card v2-style-card";
      btn.dataset.look = s.id;
      btn.setAttribute("role", "radio");
      btn.setAttribute("aria-checked", String(s.id === v2SelectedLook));
      btn.style.cssText = "text-align:left;cursor:pointer;display:flex;flex-direction:column;gap:4px;";
      if (s.sample_url) {
        const thumb = document.createElement("img");
        thumb.src = s.sample_url;
        thumb.alt = `${s.name || s.label || s.id} style preview`;
        thumb.loading = "lazy";
        thumb.className = "v2-style-thumb";
        btn.appendChild(thumb);
      }
      const t = document.createElement("span");
      t.className = "deliverable-title";
      t.textContent = `${s.icon ? s.icon + " " : ""}${s.name || s.label || s.id}${s.custom ? " ★" : ""}`;
      const p = document.createElement("p");
      p.className = "deliverable-desc";
      p.textContent = s.summary || s.positives || "";
      btn.appendChild(t);
      btn.appendChild(p);
      btn.addEventListener("click", () => selectV2Style(s.id));
      gridEl.appendChild(btn);
    });
    selectV2Style(v2SelectedLook, true);
    const liveSel = $("v2HybridLiveStyle");
    const cartSel = $("v2HybridCartoonStyle");
    if (liveSel) populateStyleSelect(liveSel, liveSel.value || "live_action", null);
    if (cartSel) populateStyleSelect(cartSel, cartSel.value || "vintage_1940s_2d", null);
  }

  function selectV2Style(lookKey, silent = false) {
    const key = V2_STYLE_RECIPES[lookKey] ? lookKey : "live_action";
    v2SelectedLook = key;
    const recipe = V2_STYLE_RECIPES[key];

    if (key === "hybrid_2d_live_action" && !silent && $("v2HybridEnabled")) {
      $("v2HybridEnabled").checked = true;
    }

    document.querySelectorAll(".v2-style-card").forEach(card => {
      const isSelected = card.dataset.look === key;
      card.setAttribute("aria-checked", String(isSelected));
      card.style.borderColor = isSelected ? "#f59e0b" : "#232d3f";
      card.style.background = isSelected ? "rgba(245, 158, 11, 0.12)" : "#141b27";
      card.style.boxShadow = isSelected ? "0 0 14px rgba(245, 158, 11, 0.25)" : "none";
    });

    const badge = $("v2StyleBadge");
    if (badge) badge.textContent = `✓ ${recipe.label}`;
    const prevBox = $("v2StylePreviewBox");
    const prevImg = $("v2StylePreviewImg");
    const prevTitle = $("v2StylePreviewTitle");
    const prevCat = $("v2StylePreviewCat");
    const prevDesc = $("v2StylePreviewDesc");
    if (prevBox && prevImg) {
      if (recipe.sample_url) {
        prevBox.style.display = "flex";
        prevImg.src = recipe.sample_url;
        prevImg.alt = `${recipe.label} canned preview`;
        prevImg.onclick = () => window.open(recipe.sample_url, "_blank");
        if (prevTitle) prevTitle.textContent = `${recipe.icon ? recipe.icon + " " : ""}${recipe.label}`;
        if (prevCat) prevCat.textContent = recipe.category || "Style";
        if (prevDesc) prevDesc.textContent = recipe.summary || recipe.positives || "";
      } else {
        prevBox.style.display = "none";
      }
    }
    const pos = $("v2StylePos");
    const neg = $("v2StyleNeg");
    const mot = $("v2StyleMotion");
    if (pos) pos.value = recipe.positives || "";
    if (neg) neg.value = recipe.negatives || "";
    if (mot) mot.value = recipe.motion_cadence || "";
    const msg = $("v2StyleMsg");
    if (msg && !silent) msg.textContent = `Selected "${recipe.label}" — click 💾 Apply Style to Book to save to your project.`;

    // Sync with hidden legacy look radio if present and persist in localStorage
    const legacyRadio = document.querySelector(`input[name="look"][value="${key}"]`);
    if (legacyRadio) {
      legacyRadio.checked = true;
      legacyRadio.dispatchEvent(new Event("change"));
    }
    try { localStorage.setItem("studio_v2_look", key); } catch (e) {}
    if (!silent) {
      loadStepAutopilot();
      if (typeof window._persistV2StyleSettings === "function") {
        window._persistV2StyleSettings(false);
      }
    }
  }

  async function loadV2Style() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;
    try {
      await loadV2CharacterTypes();
      const gp = await callApi(`/api/global_params?project=${encodeURIComponent(slug)}`);
      if (gp && gp.look && V2_STYLE_RECIPES[gp.look]) {
        selectV2Style(gp.look, true);
      }
      if (gp) {
        if ($("v2StylePos") && typeof gp.positives === "string" && gp.positives) $("v2StylePos").value = gp.positives;
        if ($("v2StyleNeg") && typeof gp.negatives === "string" && gp.negatives) $("v2StyleNeg").value = gp.negatives;
        if ($("v2StyleMotion") && typeof gp.motion_cadence === "string" && gp.motion_cadence) $("v2StyleMotion").value = gp.motion_cadence;
        if (gp.hybrid_mode && typeof gp.hybrid_mode === "object") {
          if ($("v2HybridEnabled")) $("v2HybridEnabled").checked = Boolean(gp.hybrid_mode.enabled);
          if ($("v2HybridLiveStyle") && gp.hybrid_mode.live_style) $("v2HybridLiveStyle").value = gp.hybrid_mode.live_style;
          if ($("v2HybridCartoonStyle") && gp.hybrid_mode.cartoon_style) $("v2HybridCartoonStyle").value = gp.hybrid_mode.cartoon_style;
          if ($("v2HybridTwos") && gp.hybrid_mode.animate_on_twos !== undefined) $("v2HybridTwos").checked = Boolean(gp.hybrid_mode.animate_on_twos);
        }
      }
    } catch (_) {}
  }

  function initV2Styles() {
    const persistStyleSettings = async (showFeedback = false) => {
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      const msg = $("v2StyleMsg");
      if (!slug) {
        if (showFeedback) alert("Pick or save a book in Step 01 first.");
        return;
      }
      const btnApply = $("bV2StyleApply");
      if (showFeedback && btnApply) btnApply.disabled = true;
      if (showFeedback && msg) msg.textContent = "Applying style to project…";
      try {
        const hybEnabled = Boolean($("v2HybridEnabled") && $("v2HybridEnabled").checked);
        const hybrid_mode = {
          enabled: hybEnabled,
          world_style: ($("v2HybridLiveStyle") || {}).value || "live_action",
          live_style: ($("v2HybridLiveStyle") || {}).value || "live_action",
          cartoon_style: ($("v2HybridCartoonStyle") || {}).value || "vintage_1940s_2d",
          animate_on_twos: Boolean(!$("v2HybridTwos") || $("v2HybridTwos").checked),
        };
        await callApi("/api/global_params", {
          project: slug,
          look: v2SelectedLook,
          positives: ($("v2StylePos") || {}).value || "",
          negatives: ($("v2StyleNeg") || {}).value || "",
          motion_cadence: ($("v2StyleMotion") || {}).value || "",
          hybrid_mode,
        });
        const lbl = (V2_STYLE_RECIPES[v2SelectedLook] || {}).label || v2SelectedLook;
        if (msg) msg.textContent = `✓ Applied "${lbl}"${hybEnabled ? " + 🎭 Hybrid 2D-Meets-Realism Mode" : ""} to "${slug}".`;
      } catch (err) {
        if (showFeedback && msg) msg.textContent = "Error: " + err.message;
      } finally {
        if (showFeedback && btnApply) btnApply.disabled = false;
      }
    };
    window._persistV2StyleSettings = persistStyleSettings;

    const btnApply = $("bV2StyleApply");
    if (btnApply) {
      btnApply.addEventListener("click", () => persistStyleSettings(true));
    }
    ["v2StylePos", "v2StyleNeg", "v2StyleMotion", "v2HybridEnabled", "v2HybridLiveStyle", "v2HybridCartoonStyle", "v2HybridTwos"].forEach(id => {
      const el = $(id);
      if (el) el.addEventListener("change", () => persistStyleSettings(false));
    });

    const btnCustomToggle = $("bV2StyleCustomToggle");
    const customForm = $("v2StyleCustomForm");
    const btnCustomCancel = $("bV2StyleCustomCancel");
    const btnCustomSave = $("bV2StyleCustomSave");
    if (btnCustomToggle && customForm) {
      btnCustomToggle.addEventListener("click", () => {
        const show = customForm.classList.contains("hidden");
        customForm.classList.toggle("hidden", !show);
        customForm.style.display = show ? "flex" : "none";
        if (show && $("v2StyleCustomLabel")) $("v2StyleCustomLabel").focus();
      });
    }
    if (btnCustomCancel && customForm) {
      btnCustomCancel.addEventListener("click", () => {
        customForm.classList.add("hidden");
        customForm.style.display = "none";
      });
    }
    if (btnCustomSave) {
      btnCustomSave.addEventListener("click", async () => {
        const label = ($("v2StyleCustomLabel")?.value || "").trim();
        const category = ($("v2StyleCustomCat")?.value || "Custom").trim();
        const summary = ($("v2StyleCustomSummary")?.value || "").trim();
        const positives = ($("v2StyleCustomPos")?.value || "").trim();
        const negatives = ($("v2StyleCustomNeg")?.value || "").trim();
        const motion_cadence = ($("v2StyleCustomMotion")?.value || "").trim();
        const cMsg = $("v2StyleCustomMsg");
        if (!label || !positives) {
          if (cMsg) cMsg.textContent = "Enter both a Style Name and Image Prompt Keywords.";
          return;
        }
        btnCustomSave.disabled = true;
        if (cMsg) cMsg.textContent = "Saving custom style…";
        try {
          const res = await callApi("/api/character_types_custom", {
            kind: "style",
            name: label,
            category,
            summary,
            positives,
            negatives,
            motion_cadence,
            icon: "🎨",
          });
          await loadV2CharacterTypes(true);
          const savedObj = res && (res.saved || res.item);
          if (savedObj && savedObj.id) v2SelectedLook = savedObj.id;
          v2StyleActiveCat = "All";
          renderV2StyleCatalog();
          if (window.loadPStyles) window.loadPStyles();
          ["v2StyleCustomLabel", "v2StyleCustomSummary", "v2StyleCustomPos", "v2StyleCustomNeg", "v2StyleCustomMotion"].forEach(id => {
            if ($(id)) $(id).value = "";
          });
          if (customForm) { customForm.classList.add("hidden"); customForm.style.display = "none"; }
          if (cMsg) cMsg.textContent = "";
        } catch (err) {
          if (cMsg) cMsg.textContent = "Error: " + (err.message || err);
        } finally {
          btnCustomSave.disabled = false;
        }
      });
    }

    let savedLook = "live_action";
    try { savedLook = localStorage.getItem("studio_v2_look") || "live_action"; } catch (e) {}
    v2SelectedLook = savedLook;
    loadV2CharacterTypes().then(() => {
      renderV2StyleCatalog();
      loadV2Style();
    });
  }

  // ===== STEP 12: LOCATIONS & SETS =====
  let v2LocCurrentList = [];

  function getCustomSets(slug) {
    try {
      const raw = localStorage.getItem(`studio_v2_sets_${slug}`);
      return raw ? JSON.parse(raw) : [];
    } catch (e) { return []; }
  }

  function saveCustomSet(slug, setObj) {
    try {
      const list = getCustomSets(slug).filter(x => x.name.toLowerCase() !== setObj.name.toLowerCase());
      list.push(setObj);
      localStorage.setItem(`studio_v2_sets_${slug}`, JSON.stringify(list));
    } catch (e) {}
  }

  function deleteCustomSet(slug, setName) {
    try {
      const key = String(setName || "").trim().toLowerCase();
      const list = getCustomSets(slug).filter(x => String(x.name || "").trim().toLowerCase() !== key);
      localStorage.setItem(`studio_v2_sets_${slug}`, JSON.stringify(list));
    } catch (e) {}
  }

  function updateV2LocInsertHint() {
    const numIn = $("v2LocNewNumber");
    const hint = $("v2LocInsertHint");
    if (!numIn || !hint) return;
    const total = v2LocCurrentList.length;
    const maxPos = total + 1;
    numIn.min = "1";
    numIn.max = String(maxPos);
    let pos = parseInt(numIn.value, 10);
    if (!Number.isFinite(pos) || pos < 1) pos = maxPos;
    if (pos > maxPos) pos = maxPos;
    if (total === 0) {
      hint.textContent = "Will be added as Set 1.";
    } else if (pos === 1) {
      hint.textContent = `Will insert as Set 1 (before "${v2LocCurrentList[0].name}") — existing sets will automatically renumber to Set 2–${maxPos}.`;
    } else if (pos > total) {
      hint.textContent = `Will append at the end as Set ${maxPos}.`;
    } else {
      const prev = v2LocCurrentList[pos - 2].name;
      const next = v2LocCurrentList[pos - 1].name;
      hint.textContent = `Will insert as Set ${pos} (between Set ${pos - 1}: "${prev}" and Set ${pos}: "${next}") — sets from Set ${pos} onward will automatically renumber.`;
    }
  }

  function openV2LocAddFormAt(position) {
    const form = $("v2LocAddForm");
    const numIn = $("v2LocNewNumber");
    if (!form) return;
    form.classList.remove("hidden");
    form.style.display = "flex";
    const maxPos = v2LocCurrentList.length + 1;
    const pos = Math.max(1, Math.min(maxPos, parseInt(position, 10) || maxPos));
    if (numIn) {
      numIn.min = "1";
      numIn.max = String(maxPos);
      numIn.value = String(pos);
    }
    updateV2LocInsertHint();
    form.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if ($("v2LocNewName")) $("v2LocNewName").focus();
  }

  async function loadV2Locations() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const grid = $("v2LocGrid");
    const summaryEl = $("v2LocSummary");
    const badgeEl = $("v2LocBadge");

    if (!grid) return;

    if (!slug) {
      v2LocCurrentList = [];
      grid.textContent = "";
      if (summaryEl) summaryEl.textContent = "Pick or save a book in Step 01 first.";
      if (badgeEl) {
        badgeEl.textContent = "No Book Selected";
        badgeEl.className = "status-badge status-badge--drift";
      }
      return;
    }

    if (summaryEl) summaryEl.textContent = `Loading all static sets for "${slug}"…`;
    if (badgeEl) {
      badgeEl.textContent = "Loading…";
      badgeEl.className = "status-badge status-badge--working";
    }

    // Merge locations from ALL sources so every set in the story appears:
    // 1. Continuity book (/api/continuity_book -> book.locations)
    // 2. Scene cast_lock (/api/cast_lock -> scenes[].place)
    // 3. Screenplay sluglines (/api/screenplay -> INT./EXT. LOCATION - TIME)
    // 4. Custom sets saved locally for this book
    const merged = new Map();
    let hasContinuityBook = false;

    // 0. Load deleted/hidden sets, custom set order, and disk-saved set edits
    const deletedSets = new Set();
    let savedOrder = [];
    let diskCustomSets = [];
    let diskSetImages = {};
    let diskSetViews = {};
    let filmStyleLabel = "Film Style";
    try {
      const hid = await callApi(`/api/v2_sets_hidden?project=${encodeURIComponent(slug)}`);
      ((hid && Array.isArray(hid.deleted)) ? hid.deleted : []).forEach(n => {
        const k = String(n || "").trim().toLowerCase();
        if (k) deletedSets.add(k);
      });
      if (hid && Array.isArray(hid.order)) {
        savedOrder = hid.order.map(n => String(n || "").trim().toLowerCase()).filter(Boolean);
      }
      if (hid && Array.isArray(hid.custom)) {
        diskCustomSets = hid.custom;
      }
      if (hid && hid.set_images && typeof hid.set_images === "object") {
        diskSetImages = hid.set_images;
      }
      if (hid && hid.set_views && typeof hid.set_views === "object") {
        diskSetViews = hid.set_views;
      }
      if (hid && hid.film_style_label) {
        filmStyleLabel = String(hid.film_style_label);
      }
    } catch (e) {}

    const _normSetName = (s) => String(s || "")
      .toLowerCase()
      .replace(/^(?:int\.?\/ext\.?|ext\.?\/int\.?|int\.?|ext\.?)\s+/i, "")
      .replace(/\s*-\s*(?:day|night|morning|evening|afternoon|dusk|dawn|continuous|later)\s*$/i, "")
      .replace(/[^a-z0-9]+/g, " ")
      .replace(/^(?:the|a|an)\s+/i, "")
      .trim();

    const _setWordTokens = (s) => {
      const stop = new Set(["the", "a", "an", "and", "or", "in", "on", "at", "with", "of", "to", "from", "by", "into", "is", "are"]);
      return new Set(
        String(s || "")
          .toLowerCase()
          .replace(/[^a-z0-9\s]+/g, " ")
          .split(/\s+/)
          .filter(w => w.length > 2 && !stop.has(w))
      );
    };

    const _isSimilarSetDesc = (a, b) => {
      const na = String(a || "").trim().toLowerCase().replace(/\s+/g, " ");
      const nb = String(b || "").trim().toLowerCase().replace(/\s+/g, " ");
      if (!na || !nb) return false;
      if (na === nb) return true;
      if (na.length >= 25 && nb.length >= 25 && (na.includes(nb) || nb.includes(na))) return true;
      const ta = _setWordTokens(na);
      const tb = _setWordTokens(nb);
      if (ta.size < 4 || tb.size < 4) return false;
      let inter = 0;
      ta.forEach(w => { if (tb.has(w)) inter += 1; });
      const jaccard = inter / (ta.size + tb.size - inter);
      const overlap = inter / Math.min(ta.size, tb.size);
      return jaccard >= 0.62 || (overlap >= 0.80 && Math.min(ta.size, tb.size) >= 6);
    };

    const upsert = (name, info, sourceLabel) => {
      const clean = String(name || "").trim();
      if (!clean) return null;
      const key = clean.toLowerCase();
      const normKey = _normSetName(clean);
      if (deletedSets.has(key) || (normKey && deletedSets.has(normKey))) return null;

      let matchKey = merged.has(key) ? key : "";
      if (!matchKey && normKey) {
        for (const [mk, mv] of merged.entries()) {
          if (_normSetName(mv.name) === normKey) {
            matchKey = mk;
            break;
          }
        }
      }
      if (!matchKey && info && info.description) {
        for (const [mk, mv] of merged.entries()) {
          if (_isSimilarSetDesc(mv.description, info.description)) {
            matchKey = mk;
            break;
          }
        }
      }

      const targetKey = matchKey || key;
      const existing = merged.get(targetKey) || {
        name: clean,
        description: "",
        lighting: "",
        inContinuity: false,
        sources: new Set(),
      };
      existing.sources.add(sourceLabel);
      if (info.inContinuity) {
        existing.inContinuity = true;
        existing.name = clean;
      } else if (info.prefer && existing.name.toLowerCase().startsWith("the ") && !clean.toLowerCase().startsWith("the ")) {
        existing.name = clean;
      }
      if (info.description && (!existing.description || info.inContinuity || info.prefer)) existing.description = info.description;
      if (info.lighting && (!existing.lighting || info.inContinuity || info.prefer)) existing.lighting = info.lighting;
      merged.set(targetKey, existing);
      return existing;
    };

    // 1. Continuity book locations
    try {
      const cb = await callApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
      const locs = (cb && cb.book && Array.isArray(cb.book.locations)) ? cb.book.locations : [];
      if (cb && cb.book) hasContinuityBook = true;
      locs.forEach(loc => {
        if (!loc) return;
        const name = typeof loc === "string" ? loc : (loc.name || loc.location || "");
        const desc = typeof loc === "object" ? (loc.description || loc.details || loc.visual_description || loc.token || "") : "";
        const light = typeof loc === "object" ? (loc.lighting || loc.atmosphere || loc.time_of_day || "") : "";
        upsert(name, { inContinuity: true, description: desc, lighting: light }, "Continuity Book");
      });
    } catch (e) {}

    // 2 & 3. Fallback to cast_lock places & screenplay sluglines ONLY when the Continuity Book
    // has not yet extracted canonical locations (avoids re-introducing raw slugline duplicates
    // or standalone props like "stone" on top of the deduplicated Continuity Book).
    if (!hasContinuityBook || merged.size === 0) {
      try {
        const lk = await callApi(`/api/cast_lock?project=${encodeURIComponent(slug)}`);
        const scenes = (lk && Array.isArray(lk.scenes)) ? lk.scenes : [];
        scenes.forEach(s => {
          const pname = s.location || (s.place && s.place.name) || "";
          if (pname) {
            upsert(pname, { description: s.summary || "" }, "Scenes");
          }
        });
      } catch (e) {}

      try {
        const sp = await callApi(`/api/screenplay?project=${encodeURIComponent(slug)}`);
        const scenes = (sp && Array.isArray(sp.scenes)) ? sp.scenes : [];
        scenes.forEach(s => {
          const heading = (s.screenplay && s.screenplay.heading) || "";
          if (!heading) return;
          const m = heading.match(/^(?:INT\.\/EXT\.|EXT\.\/INT\.|INT\.|EXT\.)\s*(.+?)(?:\s*-\s*(.+))?$/i);
          const locName = m ? m[1].trim() : heading.trim();
          const tod = m && m[2] ? m[2].trim() : "";
          upsert(locName, { lighting: tod, description: s.summary || "" }, "Screenplay");
        });
      } catch (e) {}
    }

    // 4. Persisted custom sets (disk + localStorage)
    getCustomSets(slug).forEach(cs => {
      upsert(cs.name, { description: cs.description || "", lighting: cs.lighting || "" }, "Custom");
    });
    diskCustomSets.forEach(cs => {
      const entry = upsert(cs.name, { description: cs.description || "", lighting: cs.lighting || "", prefer: true }, "Saved Set");
      if (entry) {
        entry.reserve_2d_gaps = Boolean(cs.reserve_2d_gaps);
        entry.gap_notes = String(cs.gap_notes || "");
      }
    });

    // Apply persisted set order and automatically assign contiguous Set 1..N numbering
    const rawLocs = [...merged.values()];
    let allLocs = rawLocs;
    if (savedOrder.length) {
      const rank = new Map(savedOrder.map((k, i) => [k, i]));
      const fallbackBase = savedOrder.length;
      allLocs = rawLocs
        .map((loc, origIdx) => ({ loc, origIdx, key: loc.name.toLowerCase() }))
        .sort((a, b) => {
          const ra = rank.has(a.key) ? rank.get(a.key) : (fallbackBase + a.origIdx);
          const rb = rank.has(b.key) ? rank.get(b.key) : (fallbackBase + b.origIdx);
          return ra - rb || a.origIdx - b.origIdx;
        })
        .map(x => x.loc);
    }
    v2LocCurrentList = allLocs.map(l => ({ name: l.name, key: l.name.toLowerCase() }));
    const numIn = $("v2LocNewNumber");
    if (numIn && $("v2LocAddForm") && $("v2LocAddForm").classList.contains("hidden")) {
      numIn.value = String(allLocs.length + 1);
    }
    updateV2LocInsertHint();

    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:#f59e0b">${allLocs.length} location(s) / set(s)</strong> found for <strong>${slug}</strong>` +
        (allLocs.length ? " — drag cards to reorder, reassign set numbers, insert between sets, or delete (sets auto-renumber)." : " — click <strong>➕ Add Set</strong> or <strong>✨ Extract Sets from Script</strong> to populate your locations.");
    }
    if (badgeEl) {
      badgeEl.textContent = allLocs.length ? `✓ ${allLocs.length} Sets` : "No Sets Yet";
      badgeEl.className = "status-badge " + (allLocs.length ? "status-badge--synced" : "status-badge--drift");
    }

    const locScrollY = window.scrollY || 0;
    const locPrevH = grid.offsetHeight;
    if (locPrevH > 0) grid.style.minHeight = locPrevH + "px";
    grid.textContent = "";
    requestAnimationFrame(() => {
      window.scrollTo({ top: locScrollY, behavior: "instant" });
      grid.style.minHeight = "";
    });

    if (!allLocs.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:#94a3b8;font-size:var(--text-sm);";
      empty.textContent = "No locations found yet for this book. Click '✨ Extract Sets from Script' to generate a continuity book, or click '➕ Add Set' to define sets manually.";
      grid.appendChild(empty);
      return;
    }

    const currentOrderKeys = allLocs.map(l => l.name.toLowerCase());
    // Sync top "Import Reference Photo -> Associate with Location" selector
    const impSetSel = $("v2LocImportSet");
    if (impSetSel) {
      const prevImp = impSetSel.value;
      impSetSel.textContent = "";
      allLocs.forEach((l, i) => {
        const opt = document.createElement("option");
        opt.value = l.name;
        opt.textContent = `Set ${i + 1}: ${l.name}`;
        impSetSel.appendChild(opt);
      });
      if (prevImp && allLocs.some(l => l.name === prevImp)) impSetSel.value = prevImp;
    }
    let draggedLocKey = "";

    const clearDropHighlights = () => {
      grid.querySelectorAll(".v2-loc-drop-target").forEach(el => {
        el.classList.remove("v2-loc-drop-target");
        el.style.outline = "";
        el.style.outlineOffset = "";
      });
    };

    allLocs.forEach((loc, idx) => {
      const setNum = idx + 1;
      const locKey = loc.name.toLowerCase();
      const card = document.createElement("div");
      card.className = "direct-story-card";
      card.dataset.locKey = locKey;
      card.draggable = true;
      card.addEventListener("pointerdown", e => {
        const interactive = e.target && e.target.closest("input, textarea, select, button");
        card.draggable = !interactive;
      });
      card.addEventListener("pointerup", () => { card.draggable = true; });
      card.addEventListener("dragstart", e => {
        if (e.target && e.target.closest("input, textarea, select, button")) {
          e.preventDefault();
          return;
        }
        draggedLocKey = locKey;
        card.style.opacity = "0.45";
        if (e.dataTransfer) {
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", locKey);
        }
      });
      card.addEventListener("dragend", () => {
        draggedLocKey = "";
        card.style.opacity = "";
        card.draggable = true;
        clearDropHighlights();
      });
      card.addEventListener("dragover", e => {
        const srcKey = draggedLocKey || (e.dataTransfer && e.dataTransfer.getData("text/plain")) || "";
        if (!srcKey || srcKey === locKey) return;
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
        if (!card.classList.contains("v2-loc-drop-target")) {
          clearDropHighlights();
          card.classList.add("v2-loc-drop-target");
          card.style.outline = "2px dashed #f59e0b";
          card.style.outlineOffset = "2px";
        }
      });
      card.addEventListener("dragleave", e => {
        if (!card.contains(e.relatedTarget)) {
          card.classList.remove("v2-loc-drop-target");
          card.style.outline = "";
          card.style.outlineOffset = "";
        }
      });
      card.addEventListener("drop", async e => {
        e.preventDefault();
        const srcKey = draggedLocKey || (e.dataTransfer && e.dataTransfer.getData("text/plain")) || "";
        clearDropHighlights();
        draggedLocKey = "";
        if (!srcKey || srcKey === locKey) return;
        const targetIdx = currentOrderKeys.indexOf(locKey);
        if (targetIdx < 0) return;
        const reordered = currentOrderKeys.filter(k => k !== srcKey);
        reordered.splice(targetIdx, 0, srcKey);
        try {
          await callApi("/api/v2_set_order", { project: slug, order: reordered });
          await loadV2Locations();
        } catch (err) {
          if (summaryEl) summaryEl.textContent = "Could not reorder sets: " + (err.message || err);
        }
      });
      if (!loc.description || loc.description.trim().length < 15) {
        flagNeedsAttention(card, "Add specific set details, colors & layout so shots stay consistent in this location");
      }

      const head = document.createElement("div");
      head.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;";
      const titleGroup = document.createElement("div");
      titleGroup.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";

      const dragHandle = document.createElement("span");
      dragHandle.textContent = "⋮⋮";
      dragHandle.title = `Drag to reorder Set ${setNum} ("${loc.name}") — sets auto-renumber`;
      dragHandle.style.cssText = "cursor:grab;color:#64748b;font-weight:700;font-size:14px;letter-spacing:-1px;user-select:none;padding:0 2px;";
      titleGroup.appendChild(dragHandle);

      const numSel = document.createElement("select");
      numSel.title = `Assign set number for "${loc.name}" (all other sets automatically renumber)`;
      numSel.style.cssText = "background:#0f172a;color:#f59e0b;font-weight:700;border:1px solid #334155;border-radius:6px;padding:2px 6px;font-size:12px;";
      for (let n = 1; n <= allLocs.length; n++) {
        const opt = document.createElement("option");
        opt.value = String(n);
        opt.textContent = `Set ${n}`;
        if (n === setNum) opt.selected = true;
        numSel.appendChild(opt);
      }
      numSel.addEventListener("change", async () => {
        const targetPos = Math.max(1, Math.min(allLocs.length, parseInt(numSel.value, 10) || setNum));
        if (targetPos === setNum) return;
        const reordered = currentOrderKeys.filter(k => k !== loc.name.toLowerCase());
        reordered.splice(targetPos - 1, 0, loc.name.toLowerCase());
        numSel.disabled = true;
        try {
          await callApi("/api/v2_set_order", { project: slug, order: reordered });
          await loadV2Locations();
        } catch (err) {
          numSel.disabled = false;
          numSel.value = String(setNum);
        }
      });

      const title = document.createElement("strong");
      title.style.cssText = "font-size:var(--text-base);color:#f8fafc;";
      title.textContent = loc.name;
      titleGroup.appendChild(numSel);
      titleGroup.appendChild(title);

      const srcBadge = document.createElement("span");
      srcBadge.className = "status-badge " + (loc.inContinuity ? "status-badge--synced" : "status-badge--working");
      srcBadge.style.fontSize = "0.7rem";
      srcBadge.textContent = loc.inContinuity ? "✓ Continuity Book" : `From ${[...loc.sources].join(" / ")}`;
      head.appendChild(titleGroup);
      head.appendChild(srcBadge);
      card.appendChild(head);

      const lightLabel = document.createElement("label");
      lightLabel.className = "f";
      lightLabel.textContent = "Lighting / Time / Atmosphere";
      const lightInput = document.createElement("input");
      lightInput.type = "text";
      lightInput.value = loc.lighting || "";
      lightInput.placeholder = "e.g. Warm golden hour, foggy twilight, soft interior glow…";
      lightInput.style.cssText = "width:100%;padding:6px 8px;background:#0a0d14;color:#f59e0b;border:1px solid #334155;border-radius:6px;font-size:var(--text-xs);";
      card.appendChild(lightLabel);
      card.appendChild(lightInput);

      const descLabel = document.createElement("label");
      descLabel.className = "f";
      descLabel.textContent = "Set Architecture, Landmarks & Visual Details";
      const descTa = document.createElement("textarea");
      descTa.rows = 3;
      descTa.value = loc.description || "";
      descTa.placeholder = "Describe terrain, architecture, key props, and colors to keep consistent…";
      descTa.setAttribute("aria-label", `Description of ${loc.name}`);
      descTa.style.cssText = "width:100%;padding:8px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:6px;font:inherit;font-size:var(--text-xs);";
      card.appendChild(descLabel);
      card.appendChild(descTa);

      // Step 12 Multi-View Reference Photo Import, Side-by-Side Film Style Conversion & Baseline Locking
      const safeSetSlug = loc.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "set";
      const legacyImgUrl = diskSetImages[safeSetSlug] || "";
      const svData = diskSetViews[locKey] || { baseline_view_id: "", baseline_url: "", views: [] };
      const viewsList = (Array.isArray(svData.views) && svData.views.length)
        ? svData.views.slice()
        : [{
            id: "main",
            label: "Establishing View",
            notes: "",
            has_ref: false,
            ref_url: "",
            has_converted: Boolean(legacyImgUrl),
            converted_url: legacyImgUrl,
            is_baseline: false,
          }];
      // Ensure main view picks up legacy plate URL if sets_views.json hadn't recorded it yet
      viewsList.forEach(vw => {
        if (vw.id === "main" && !vw.has_converted && legacyImgUrl) {
          vw.has_converted = true;
          vw.converted_url = legacyImgUrl;
        }
      });

      const setPlateWrap = document.createElement("div");
      setPlateWrap.style.cssText = "margin-top:6px;padding:8px;background:#0a0d14;border:1px solid #232d3f;border-radius:6px;display:flex;flex-direction:column;gap:6px;";
      const gapLbl = document.createElement("label");
      gapLbl.style.cssText = "display:inline-flex;align-items:center;gap:6px;font-size:11px;color:#fde68a;font-weight:600;cursor:pointer;";
      const gapChk = document.createElement("input");
      gapChk.type = "checkbox";
      gapChk.checked = Boolean(loc.reserve_2d_gaps);
      gapLbl.appendChild(gapChk);
      gapLbl.appendChild(document.createTextNode("🎭 Plan the Gaps: Reserve empty spaces for 2D cartoon cast (no people)"));
      setPlateWrap.appendChild(gapLbl);

      const gapInput = document.createElement("input");
      gapInput.type = "text";
      gapInput.value = loc.gap_notes || "";
      gapInput.placeholder = "Where cartoons will live (e.g. empty chair on right, open tabletop foreground, open sky above)…";
      gapInput.style.cssText = "width:100%;padding:5px 8px;background:#0f172a;color:#cbd5e1;border:1px solid #334155;border-radius:4px;font-size:11px;";
      setPlateWrap.appendChild(gapInput);

      // Show active Baseline banner if pinned on this location
      if (svData.baseline_view_id) {
        const bView = viewsList.find(v => v.id === svData.baseline_view_id);
        const bBar = document.createElement("div");
        bBar.className = "v2-set-baseline-bar";
        const bTxt = document.createElement("span");
        bTxt.textContent = `📌 Active Baseline: "${(bView && bView.label) || svData.baseline_view_id}" — re-runs & other views of ${loc.name} will use this baselined image`;
        const bClr = document.createElement("button");
        bClr.type = "button";
        bClr.className = "btn btn--ghost";
        bClr.style.cssText = "padding:2px 7px;font-size:10.5px;color:#fca5a5";
        bClr.textContent = "✕ Clear Baseline";
        bClr.addEventListener("click", async () => {
          try {
            await callApi("/api/v2_set_baseline", { project: slug, name: loc.name, view_id: "" });
            await loadV2Locations();
          } catch (err) {
            msg.textContent = "Could not clear baseline: " + (err.message || err);
          }
        });
        bBar.appendChild(bTxt);
        bBar.appendChild(bClr);
        setPlateWrap.appendChild(bBar);
      }

      // Views Header + Inline "+ Add View" for multi-view locations (e.g. Living Room, Kitchen)
      const viewsHdr = document.createElement("div");
      viewsHdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-top:2px;";
      const vCountLbl = document.createElement("span");
      vCountLbl.style.cssText = "font-size:11px;font-weight:700;color:#93c5fd;";
      vCountLbl.textContent = `🏛 Set Views (${viewsList.length}) · Target Style: ${filmStyleLabel}`;
      const btnAddView = document.createElement("button");
      btnAddView.type = "button";
      btnAddView.className = "btn btn--ghost";
      btnAddView.style.cssText = "padding:3px 8px;font-size:11px;color:#93c5fd;";
      btnAddView.textContent = "➕ Add View";
      viewsHdr.appendChild(vCountLbl);
      viewsHdr.appendChild(btnAddView);
      setPlateWrap.appendChild(viewsHdr);

      const addViewForm = document.createElement("div");
      addViewForm.style.cssText = "display:none;gap:6px;flex-wrap:wrap;padding:6px;background:#0f172a;border:1px solid #334155;border-radius:6px;";
      const avName = document.createElement("input");
      avName.type = "text";
      avName.placeholder = "View name (e.g. Kitchen Doorway, Window & Sofa)…";
      avName.style.cssText = "flex:1;min-width:140px;padding:4px 7px;background:#020617;color:#f8fafc;border:1px solid #334155;border-radius:4px;font-size:11px;";
      const avNotes = document.createElement("input");
      avNotes.type = "text";
      avNotes.placeholder = "Camera angle / view details (optional)…";
      avNotes.style.cssText = "flex:1;min-width:140px;padding:4px 7px;background:#020617;color:#cbd5e1;border:1px solid #334155;border-radius:4px;font-size:11px;";
      const avSave = document.createElement("button");
      avSave.type = "button";
      avSave.className = "btn btn--primary";
      avSave.style.cssText = "padding:4px 9px;font-size:11px;";
      avSave.textContent = "Save View";
      avSave.addEventListener("click", async () => {
        const lbl = avName.value.trim();
        if (!lbl) { avName.focus(); return; }
        avSave.disabled = true;
        try {
          await callApi("/api/v2_set_view_save", {
            project: slug,
            name: loc.name,
            label: lbl,
            notes: avNotes.value.trim(),
          });
          await loadV2Locations();
        } catch (err) {
          msg.textContent = "Add view failed: " + (err.message || err);
          avSave.disabled = false;
        }
      });
      addViewForm.appendChild(avName);
      addViewForm.appendChild(avNotes);
      addViewForm.appendChild(avSave);
      setPlateWrap.appendChild(addViewForm);
      btnAddView.addEventListener("click", () => {
        addViewForm.style.display = addViewForm.style.display === "none" ? "flex" : "none";
        if (addViewForm.style.display === "flex") avName.focus();
      });

      // Render each view with Side-by-Side Imported Photo <-> Converted Film-Style Plate
      const viewsContainer = document.createElement("div");
      viewsContainer.className = "v2-set-views";
      viewsList.forEach(vw => {
        const vItem = document.createElement("div");
        vItem.className = "v2-set-view-item" + (vw.is_baseline ? " is-baseline" : "");

        const vHdr = document.createElement("div");
        vHdr.className = "v2-set-view-hdr";
        const vTitle = document.createElement("span");
        vTitle.className = "v2-set-view-title";
        vTitle.textContent = `${vw.is_baseline ? "📌 " : ""}${vw.label || vw.id}`;
        const vTag = document.createElement("span");
        vTag.style.cssText = "font-size:10px;color:#94a3b8;";
        if (vw.has_ref && vw.has_converted) vTag.textContent = "📷 Ref Photo → 🎨 Converted";
        else if (vw.has_ref) vTag.textContent = "📷 Ref Photo Ready (Click Convert)";
        else if (vw.has_converted) vTag.textContent = "🎨 Generated Set Plate (No Ref Photo)";
        else vTag.textContent = "Optional Ref Photo · Ready to Generate";
        vHdr.appendChild(vTitle);
        vHdr.appendChild(vTag);
        vItem.appendChild(vHdr);

        if (vw.notes) {
          const vNoteEl = document.createElement("div");
          vNoteEl.style.cssText = "font-size:10.5px;color:#94a3b8;";
          vNoteEl.textContent = vw.notes;
          vItem.appendChild(vNoteEl);
        }

        // Side-by-side comparison grid: Imported Reference Photo | Converted Film-Style Plate
        const cmp = document.createElement("div");
        cmp.className = "v2-set-compare";

        // Left slot: Imported Reference Photo
        const refSlot = document.createElement("div");
        refSlot.className = "v2-set-img-slot";
        const refLbl = document.createElement("div");
        refLbl.className = "v2-set-img-slot__lbl";
        refLbl.textContent = "📷 Imported Reference Photo";
        const refBox = document.createElement("div");
        refBox.className = "v2-set-img-slot__box";
        if (vw.has_ref && vw.ref_url) {
          const rImg = document.createElement("img");
          rImg.src = vw.ref_url + "?t=" + Date.now();
          rImg.alt = `${loc.name} ${vw.label} imported photo`;
          rImg.title = "Click to view full imported reference photo";
          rImg.addEventListener("click", () => window.open(vw.ref_url, "_blank"));
          refBox.appendChild(rImg);
        } else {
          refBox.textContent = "No photo imported for this view (optional)";
        }
        refSlot.appendChild(refLbl);
        refSlot.appendChild(refBox);

        // Right slot: Converted Film-Style Image
        const convSlot = document.createElement("div");
        convSlot.className = "v2-set-img-slot";
        const convLbl = document.createElement("div");
        convLbl.className = "v2-set-img-slot__lbl";
        convLbl.textContent = `🎨 Converted (${filmStyleLabel})`;
        const convBox = document.createElement("div");
        convBox.className = "v2-set-img-slot__box";
        if (vw.has_converted && vw.converted_url) {
          const cImg = document.createElement("img");
          cImg.src = vw.converted_url + "?t=" + Date.now();
          cImg.alt = `${loc.name} ${vw.label} converted set plate`;
          cImg.title = "Click to view full converted set plate";
          cImg.addEventListener("click", () => window.open(vw.converted_url, "_blank"));
          convBox.appendChild(cImg);
          if (vw.is_baseline) {
            const bb = document.createElement("span");
            bb.className = "v2-set-img-slot__badge";
            bb.textContent = "📌 Baseline";
            convBox.appendChild(bb);
          }
        } else {
          convBox.textContent = vw.has_ref ? "Click Convert to Film Style →" : "Not generated yet";
        }
        convSlot.appendChild(convLbl);
        convSlot.appendChild(convBox);

        cmp.appendChild(refSlot);
        cmp.appendChild(convSlot);
        vItem.appendChild(cmp);

        // Per-view action bar: Import Ref, Convert/Re-run, Set as Baseline, Remove Ref/View
        const vAct = document.createElement("div");
        vAct.className = "v2-set-view-actions";

        const refIn = document.createElement("input");
        refIn.type = "file";
        refIn.accept = "image/*";
        refIn.style.display = "none";
        refIn.addEventListener("change", () => {
          const f = refIn.files && refIn.files[0];
          if (!f) return;
          const reader = new FileReader();
          reader.onload = async () => {
            const stopBusy = startBusyFeedback(btnImpView, vItem, `Importing ${f.name} & converting to ${filmStyleLabel}…`);
            msg.textContent = `Importing "${f.name}" for ${loc.name} (${vw.label})…`;
            try {
              await callApi("/api/v2_set_ref_upload", {
                project: slug,
                name: loc.name,
                view_id: vw.id,
                view_label: vw.label,
                view_notes: vw.notes || "",
                filename: f.name,
                image_base64: reader.result,
                description: descTa.value.trim(),
                lighting: lightInput.value.trim(),
                reserve_2d_gaps: gapChk.checked,
                gap_notes: gapInput.value.trim(),
                convert_now: true,
                engine: _currentV2VisualEngine(),
              });
              if (window.loadPCastRefs) window.loadPCastRefs();
              await loadV2Locations();
            } catch (err) {
              msg.textContent = "Import & convert failed: " + (err.message || err);
            } finally {
              stopBusy();
            }
          };
          reader.readAsDataURL(f);
        });

        const btnImpView = document.createElement("button");
        btnImpView.type = "button";
        btnImpView.className = "btn btn--ghost";
        btnImpView.textContent = vw.has_ref ? "📷 Replace Photo" : "📷 Import Photo";
        btnImpView.title = "Import a real reference photo for this view and convert it into your film's visual style";
        btnImpView.addEventListener("click", () => refIn.click());
        vAct.appendChild(btnImpView);
        vAct.appendChild(refIn);

        const btnConvView = document.createElement("button");
        btnConvView.type = "button";
        btnConvView.className = "btn " + (vw.has_converted ? "btn--secondary" : "btn--primary");
        const hasBaseForRun = Boolean(svData.baseline_view_id);
        if (vw.has_ref) {
          btnConvView.textContent = vw.has_converted
            ? (hasBaseForRun ? "↺ Re-convert (w/ Baseline)" : "↺ Re-convert Photo")
            : (hasBaseForRun ? "🎨 Convert Photo (w/ Baseline)" : "🎨 Convert to Film Style");
        } else {
          btnConvView.textContent = vw.has_converted
            ? (hasBaseForRun ? "↺ Re-run (w/ Baseline)" : "↺ Re-render Plate")
            : (hasBaseForRun ? "✨ Generate (w/ Baseline)" : "🎨 Generate Set Plate");
        }
        btnConvView.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnConvView, vItem, `Rendering ${loc.name} (${vw.label})…`);
          msg.textContent = `Rendering ${loc.name} — ${vw.label}…`;
          try {
            await callApi("/api/v2_set_render", {
              project: slug,
              name: loc.name,
              view_id: vw.id,
              view_label: vw.label,
              view_notes: vw.notes || "",
              description: descTa.value.trim(),
              lighting: lightInput.value.trim(),
              reserve_2d_gaps: gapChk.checked,
              gap_notes: gapInput.value.trim(),
              use_ref: vw.has_ref,
              use_baseline: true,
              engine: _currentV2VisualEngine(),
            });
            if (window.loadPCastRefs) window.loadPCastRefs();
            await loadV2Locations();
          } catch (err) {
            msg.textContent = "Render failed: " + (err.message || err);
          } finally {
            stopBusy();
          }
        });
        vAct.appendChild(btnConvView);

        if (vw.has_converted || vw.has_ref) {
          const btnBase = document.createElement("button");
          btnBase.type = "button";
          btnBase.className = "btn " + (vw.is_baseline ? "btn--primary" : "btn--ghost");
          btnBase.style.cssText = vw.is_baseline ? "background:#059669;border-color:#10b981;" : "color:#6ee7b7;";
          btnBase.textContent = vw.is_baseline ? "📌 Baseline ✓ (Update & Sync)" : "📌 Use as Baseline";
          btnBase.title = vw.is_baseline
            ? "Update the locked Baseline snapshot, analyze the set image to text, and sync Steps 08, 12, 13 & 18"
            : `Set "${vw.label}" as ${loc.name}'s Baseline, analyze its visual layout to text, and sync Steps 08, 12, 13 & 18`;
          btnBase.addEventListener("click", async () => {
            const stopBusy = startBusyFeedback(btnBase, vItem, `Pinning baseline & reading set layout → syncing Steps 08/13/18…`);
            msg.textContent = `Pinning "${vw.label}" as Baseline & translating set image to text for Steps 08, 13 & 18…`;
            try {
              const res = await callApi("/api/v2_set_baseline", { project: slug, name: loc.name, view_id: vw.id });
              const vs = (res && res.vision_sync) || {};
              await loadV2Locations();
              if (vs.ok) {
                msg.textContent = `✓ Baseline pinned & synced from image (${vs.engine}): ${(vs.updated_steps || []).join(" · ")}`;
              }
            } catch (err) {
              msg.textContent = "Baseline failed: " + (err.message || err);
            } finally {
              stopBusy();
            }
          });
          vAct.appendChild(btnBase);

          if (vw.is_baseline) {
            const btnVisionSync = document.createElement("button");
            btnVisionSync.type = "button";
            btnVisionSync.className = "btn btn--secondary";
            btnVisionSync.style.cssText = "font-size:11px;";
            btnVisionSync.textContent = "🔍 Sync Text from Baseline";
            btnVisionSync.title = "Analyze this baselined set image to text and align Step 08 Continuity, Step 13 Shot List, and Step 18 Keyframe Prompts";
            btnVisionSync.addEventListener("click", async () => {
              const stopBusy = startBusyFeedback(btnVisionSync, vItem, `Analyzing ${loc.name} baseline image → syncing Steps 08/13/18…`);
              msg.textContent = `Translating "${loc.name}" baselined image into set description & aligning Steps 08, 13 & 18…`;
              try {
                const res = await callApi("/api/v2_set_analyze_sync", { project: slug, name: loc.name });
                await loadV2Locations();
                msg.textContent = `✓ Synced from ${res.image_analyzed} (${res.engine}): ${(res.updated_steps || []).join(" · ")}`;
              } catch (err) {
                msg.textContent = "Image-to-text sync failed: " + (err.message || err);
              } finally {
                stopBusy();
              }
            });
            vAct.appendChild(btnVisionSync);
          }
        }

        if (vw.has_converted) {
          const btnDelImg = document.createElement("button");
          btnDelImg.type = "button";
          btnDelImg.className = "btn btn--ghost";
          btnDelImg.style.color = "#f87171";
          btnDelImg.textContent = "🗑️ Delete Image";
          btnDelImg.title = `Delete ONLY the generated image for "${vw.label}" (keeps the set, view, and any imported reference photo)`;
          btnDelImg.addEventListener("click", async () => {
            btnDelImg.disabled = true;
            try {
              await callApi("/api/v2_set_image_delete", { project: slug, name: loc.name, view_id: vw.id });
              if (window.loadPCastRefs) window.loadPCastRefs();
              await loadV2Locations();
            } catch (err) {
              msg.textContent = "Delete image failed: " + (err.message || err);
              btnDelImg.disabled = false;
            }
          });
          vAct.appendChild(btnDelImg);
        }

        if (vw.has_ref) {
          const btnRmRef = document.createElement("button");
          btnRmRef.type = "button";
          btnRmRef.className = "btn btn--ghost";
          btnRmRef.style.color = "#fca5a5";
          btnRmRef.textContent = "✕ Remove Photo";
          btnRmRef.addEventListener("click", async () => {
            try {
              await callApi("/api/v2_set_ref_delete", { project: slug, name: loc.name, view_id: vw.id });
              await loadV2Locations();
            } catch (err) {
              msg.textContent = "Remove photo failed: " + (err.message || err);
            }
          });
          vAct.appendChild(btnRmRef);
        }

        if (vw.id !== "main") {
          const btnRmView = document.createElement("button");
          btnRmView.type = "button";
          btnRmView.className = "btn btn--ghost";
          btnRmView.style.cssText = "color:#f87171;margin-left:auto;";
          btnRmView.textContent = "🗑️ Remove View";
          btnRmView.addEventListener("click", async () => {
            try {
              await callApi("/api/v2_set_view_save", { project: slug, name: loc.name, view_id: vw.id, delete: true });
              await loadV2Locations();
            } catch (err) {
              msg.textContent = "Remove view failed: " + (err.message || err);
            }
          });
          vAct.appendChild(btnRmView);
        }

        vItem.appendChild(vAct);
        if (vw.has_ref) mountRefPrompt(vItem, 12, (!vw.id || vw.id === "main") ? loc.name : `${loc.name} (${vw.label || String(vw.id).replace(/_/g, " ")})`, descTa);
        attachInlineDebugPane({
          card: vItem,
          mediaUrl: "/api/v2_set_render",
          promptTextarea: descTa,
          getBody: () => ({
            project: slug,
            name: loc.name,
            view_id: vw.id,
            view_label: vw.label,
            view_notes: vw.notes || "",
            description: descTa.value.trim(),
            lighting: lightInput.value.trim(),
            reserve_2d_gaps: gapChk.checked,
            gap_notes: gapInput.value.trim(),
            use_ref: vw.has_ref,
            use_baseline: true,
            engine: _currentV2VisualEngine(),
          }),
          onReload: () => loadV2Locations(),
        });
        viewsContainer.appendChild(vItem);
      });
      setPlateWrap.appendChild(viewsContainer);
      card.appendChild(setPlateWrap);

      const foot = document.createElement("div");
      foot.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:4px;";
      const btnSave = document.createElement("button");
      btnSave.type = "button";
      btnSave.className = "btn btn--primary";
      btnSave.style.cssText = "padding:5px 12px;font-size:var(--text-xs);";
      btnSave.textContent = "💾 Save Set";

      const btnInsertAfter = document.createElement("button");
      btnInsertAfter.type = "button";
      btnInsertAfter.className = "btn btn--ghost";
      btnInsertAfter.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:#93c5fd;";
      btnInsertAfter.textContent = `➕ Insert After Set ${setNum}`;
      btnInsertAfter.title = `Insert a new set as Set ${setNum + 1} right after "${loc.name}" (subsequent sets auto-renumber)`;
      btnInsertAfter.addEventListener("click", () => openV2LocAddFormAt(setNum + 1));

      const msg = document.createElement("span");
      msg.style.cssText = "font-size:var(--text-xs);color:#94a3b8;";

      btnSave.addEventListener("click", async () => {
        btnSave.disabled = true;
        msg.textContent = "Saving & syncing…";
        const fields = {
          description: descTa.value.trim(),
          lighting: lightInput.value.trim(),
          reserve_2d_gaps: gapChk.checked,
          gap_notes: gapInput.value.trim(),
        };
        saveCustomSet(slug, { name: loc.name, ...fields });
        try {
          const res = await callApi("/api/v2_set_save", {
            project: slug,
            name: loc.name,
            description: fields.description,
            lighting: fields.lighting,
            reserve_2d_gaps: fields.reserve_2d_gaps,
            gap_notes: fields.gap_notes,
          });
          const synced = (res && res.sync_report && res.sync_report.updated_steps) || [];
          msg.textContent = synced.length ? `✓ Saved & synced (${synced.length} step(s))` : "✓ Saved to project sets";
        } catch (err) {
          msg.textContent = "✓ Saved locally (" + err.message + ")";
        } finally {
          btnSave.disabled = false;
        }
      });

      const btnDelete = document.createElement("button");
      btnDelete.type = "button";
      btnDelete.className = "btn btn--ghost";
      btnDelete.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:#f87171;margin-left:auto;";
      btnDelete.textContent = "🗑️ Delete Set";
      btnDelete.title = `Delete Set ${setNum} ("${loc.name}") and automatically renumber remaining sets`;
      btnDelete.addEventListener("click", async () => {
        const ok = await showInstallApprovalModal(
          `Delete Set ${setNum}: "${loc.name}"?`,
          `This removes Set ${setNum} ("${loc.name}") from Step 12 (Static Sets)` +
            (loc.inContinuity ? " and from the Continuity Book (Step 07)" : "") +
            `, and automatically renumbers the remaining sets.\n\nClick OK to delete, or Cancel to keep it.`
        );
        if (!ok) return;
        btnDelete.disabled = true;
        msg.textContent = "Deleting…";
        deleteCustomSet(slug, loc.name);
        try {
          await callApi("/api/v2_set_delete", { project: slug, name: loc.name, order: currentOrderKeys });
          await loadV2Locations();
        } catch (err) {
          msg.textContent = "Delete failed: " + (err.message || err);
          btnDelete.disabled = false;
        }
      });

      foot.appendChild(btnSave);
      attachPromptGenAndImportTools({
        container: foot,
        textarea: descTa,
        getProject: () => slug,
        kind: "set",
        getName: () => loc.name,
        getContext: () => lightInput ? `Lighting: ${lightInput.value.trim()}` : "",
        setStatus: (t, isErr) => { msg.style.color = isErr ? "#f87171" : "#34d399"; msg.textContent = t; },
      });
      foot.appendChild(btnInsertAfter);
      foot.appendChild(msg);
      foot.appendChild(btnDelete);
      card.appendChild(foot);
      grid.appendChild(card);
    });
  }

  function initV2Locations() {
    const btnToggle = $("bV2LocAddToggle");
    const btnCancel = $("bV2LocAddCancel");
    const form = $("v2LocAddForm");
    const btnCreate = $("bV2LocCreate");
    const btnBuild = $("bV2LocBuild");
    const btnReload = $("bV2LocReload");
    const numIn = $("v2LocNewNumber");

    // Top-level "Import Reference Photo & Associate with Location / View" drawer
    const btnImpToggle = $("bV2LocImportToggle");
    const impForm = $("v2LocImportForm");
    const btnImpCancel = $("bV2LocImportCancel");
    const impFile = $("v2LocImportFile");
    const impPrev = $("v2LocImportPreview");
    const impStr = $("v2LocImportStrength");
    const impStrVal = $("v2LocImportStrengthVal");
    const btnImpConv = $("bV2LocImportConvert");
    const btnImpOnly = $("bV2LocImportOnly");
    const impMsg = $("v2LocImportMsg");
    let pendingImpDataUrl = "";
    let pendingImpFilename = "";

    if (impStr && impStrVal) {
      impStr.addEventListener("input", () => { impStrVal.textContent = Number(impStr.value).toFixed(2); });
    }
    if (btnImpToggle && impForm) {
      btnImpToggle.addEventListener("click", () => {
        const show = impForm.classList.contains("hidden") || impForm.style.display === "none";
        impForm.classList.toggle("hidden", !show);
        impForm.style.display = show ? "flex" : "none";
      });
    }
    if (btnImpCancel && impForm) {
      btnImpCancel.addEventListener("click", () => {
        impForm.classList.add("hidden");
        impForm.style.display = "none";
      });
    }
    if (impFile) {
      impFile.addEventListener("change", () => {
        const f = impFile.files && impFile.files[0];
        if (!f) return;
        pendingImpFilename = f.name;
        const reader = new FileReader();
        reader.onload = () => {
          pendingImpDataUrl = String(reader.result || "");
          if (impPrev) {
            impPrev.src = pendingImpDataUrl;
            impPrev.style.display = "block";
          }
          if (impMsg) impMsg.textContent = `Ready to import "${f.name}"`;
        };
        reader.readAsDataURL(f);
      });
    }
    async function runTopLocImport(convertNow) {
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      const setName = ($("v2LocImportSet") && $("v2LocImportSet").value) ? $("v2LocImportSet").value.trim() : "";
      const viewLabel = ($("v2LocImportView") && $("v2LocImportView").value) ? $("v2LocImportView").value.trim() : "Establishing View";
      const viewNotes = ($("v2LocImportNotes") && $("v2LocImportNotes").value) ? $("v2LocImportNotes").value.trim() : "";
      const viewId = /^establishing\s+view$/i.test(viewLabel) ? "main" : viewLabel;
      if (!slug) { if (impMsg) impMsg.textContent = "Pick a book in Step 01 first."; return; }
      if (!setName) { if (impMsg) impMsg.textContent = "Select a location / set first."; return; }
      if (!pendingImpDataUrl) { if (impMsg) impMsg.textContent = "Choose a reference picture file first."; return; }
      const trigBtn = convertNow ? btnImpConv : btnImpOnly;
      const stopBusy = startBusyFeedback(trigBtn, impForm, convertNow ? `Converting photo for ${setName}…` : `Importing photo for ${setName}…`);
      if (impMsg) impMsg.textContent = convertNow ? `Importing & converting photo for "${setName}" (${viewLabel})…` : `Importing photo for "${setName}" (${viewLabel})…`;
      try {
        const res = await callApi("/api/v2_set_ref_upload", {
          project: slug,
          name: setName,
          view_id: viewId,
          view_label: viewLabel,
          view_notes: viewNotes,
          filename: pendingImpFilename || "reference.png",
          image_base64: pendingImpDataUrl,
          convert_now: convertNow,
          style_strength: impStr ? parseFloat(impStr.value) : 0.68,
          engine: _currentV2VisualEngine(),
        });
        pendingImpDataUrl = "";
        pendingImpFilename = "";
        if (impFile) impFile.value = "";
        if (impPrev) { impPrev.src = ""; impPrev.style.display = "none"; }
        if (impMsg) {
          const vSyncNote = (res && res.vision_sync && res.vision_sync.ok) ? " & updated prompt from image" : "";
          const incNote = (res && res.earliest_inception_step) ? ` (bi-directional sync queued from Step ${String(res.earliest_inception_step).padStart(2, "0")})` : "";
          impMsg.textContent = convertNow
            ? `✓ Imported & converted "${setName}" (${viewLabel}) as-is${vSyncNote}${incNote}!`
            : `✓ Imported photo for "${setName}" (${viewLabel})${vSyncNote}${incNote}!`;
        }
        if (window.loadPCastRefs) window.loadPCastRefs();
        await loadV2Locations();
        if (typeof loadV2WorkflowSync === "function") await loadV2WorkflowSync(slug);
      } catch (err) {
        if (impMsg) impMsg.textContent = "Import failed: " + (err.message || err);
      } finally {
        stopBusy();
      }
    }
    if (btnImpConv) btnImpConv.addEventListener("click", () => runTopLocImport(true));
    if (btnImpOnly) btnImpOnly.addEventListener("click", () => runTopLocImport(false));

    if (numIn) {
      numIn.addEventListener("input", updateV2LocInsertHint);
      numIn.addEventListener("change", updateV2LocInsertHint);
    }

    if (btnToggle && form) {
      btnToggle.addEventListener("click", () => {
        const show = form.classList.contains("hidden");
        if (show) {
          openV2LocAddFormAt(v2LocCurrentList.length + 1);
        } else {
          form.classList.add("hidden");
          form.style.display = "none";
        }
      });
    }
    if (btnCancel && form) {
      btnCancel.addEventListener("click", () => {
        form.classList.add("hidden");
        form.style.display = "none";
      });
    }
    if (btnReload) btnReload.addEventListener("click", () => loadV2Locations());

    if (btnCreate) {
      btnCreate.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        const name = ($("v2LocNewName") || {}).value ? $("v2LocNewName").value.trim() : "";
        const lighting = ($("v2LocNewLight") || {}).value ? $("v2LocNewLight").value.trim() : "";
        const description = ($("v2LocNewDesc") || {}).value ? $("v2LocNewDesc").value.trim() : "";
        const maxPos = v2LocCurrentList.length + 1;
        const rawPos = parseInt(($("v2LocNewNumber") || {}).value, 10);
        const position = Math.max(1, Math.min(maxPos, Number.isFinite(rawPos) ? rawPos : maxPos));
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        if (!name) { alert("Enter a location / set name first."); return; }
        saveCustomSet(slug, { name, lighting, description });
        try {
          await callApi("/api/v2_set_save", { project: slug, name, description, lighting });
          await callApi("/api/v2_set_order", {
            project: slug,
            order: v2LocCurrentList.map(x => x.key),
            insert_name: name,
            position,
          });
        } catch (e) {}
        if ($("v2LocNewName")) $("v2LocNewName").value = "";
        if ($("v2LocNewLight")) $("v2LocNewLight").value = "";
        if ($("v2LocNewDesc")) $("v2LocNewDesc").value = "";
        if (form) { form.classList.add("hidden"); form.style.display = "none"; }
        await loadV2Locations();
      });
    }

    if (btnBuild) {
      btnBuild.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        btnBuild.disabled = true;
        const summaryEl = $("v2LocSummary");
        const cfg = _v2JobConfigForStep(12);
        if (summaryEl) summaryEl.textContent = `Starting continuity book & set extraction for "${slug}"…`;
        try {
          const o = typeof window.options === "function" ? window.options() : {};
          await callApi("/api/continuity_book", { project: slug, engine: o.engine || "claude", claude_model: o.claude_model });
          watchV2JobProgress({ ...cfg, fresh: true });
        } catch (err) {
          if (/already running/i.test(String(err.message || ""))) {
            watchV2JobProgress({ ...cfg, fresh: false });
          } else {
            if (summaryEl) summaryEl.textContent = "Could not start extraction: " + err.message;
            btnBuild.disabled = false;
          }
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 12) loadV2Locations();
      });
    }
  }

  // ===== STEP 13: SHOT LIST & CINEMATOGRAPHY =====
  let v2ShotScenes = [];
  let v2ShotActiveSceneIdx = 0;
  let v2ShotSourceKind = "shot_list"; // "shot_list" | "storyboard"

  async function v2ShotEdit(sceneId, n, body) {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;
    try {
      await callApi("/api/shot_edit", { project: slug, scene: sceneId, n, ...body });
      await loadV2ShotList();
    } catch (err) {
      alert("Could not edit shot: " + err.message);
    }
  }

  function renderV2ShotList() {
    const pills = $("v2ShotsPills");
    const noteEl = $("v2ShotsSceneNote");
    const tbody = $("v2ShotsBody");
    if (!pills || !tbody) return;

    preserveScroll(tbody.parentElement, () => {
      tbody.textContent = "";
    });

    if (!v2ShotScenes.length) {
      preserveHorizontalScroll(pills, () => {
        pills.textContent = "";
      });
      if (noteEl) noteEl.textContent = "No shots found yet. Click '✨ Generate Shot List' above (after approving continuity), or build shots from your screenplay.";
      return;
    }

    v2ShotActiveSceneIdx = Math.max(0, Math.min(v2ShotScenes.length - 1, v2ShotActiveSceneIdx));
    preserveHorizontalScroll(pills, () => {
      pills.textContent = "";
      v2ShotScenes.forEach((sc, idx) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "step-pill scene-pill" + (idx === v2ShotActiveSceneIdx ? " active" : "");
        b.textContent = `${sc.id}: ${sc.heading || sc.title || ""} (${(sc.shots || []).length})`;
        b.title = sc.heading || sc.title || sc.id;
        b.addEventListener("click", () => {
          v2ShotActiveSceneIdx = idx;
          renderV2ShotList();
        });
        pills.appendChild(b);
      });
    });

    const sc = v2ShotScenes[v2ShotActiveSceneIdx];
    const shots = sc.shots || [];
    if (noteEl) {
      const bd = sc.breakdown || {};
      const bits = [];
      if (sc.heading) bits.push(`<strong style="color:#f59e0b">${sc.id}</strong> ${sc.heading}`);
      if (bd.intent) bits.push(`<strong>Intent:</strong> ${bd.intent}`);
      if (bd.emotional_beat) bits.push(`<strong>Beat:</strong> ${bd.emotional_beat}`);
      if (bd.blocking) bits.push(`<strong>Blocking:</strong> ${bd.blocking}`);
      noteEl.innerHTML = bits.join(" &middot; ") || `${sc.id} — ${shots.length} shot(s)`;
    }

    const shotTaStyle = "width:100%;min-height:86px;padding:6px 8px;background:#0a0d14;color:#e2e8f0;border:1px solid #334155;border-radius:4px;font-size:11px;line-height:1.45;resize:vertical;font-family:inherit;box-sizing:border-box;";

    shots.forEach((s, idx) => {
      const tr = document.createElement("tr");
      tr.style.borderBottom = "1px solid #1e293b";

      const tdN = document.createElement("td");
      tdN.style.cssText = "padding:8px;font-weight:700;color:#f59e0b;white-space:nowrap;vertical-align:top;";
      tdN.textContent = `Shot ${s.n || idx + 1}`;

      const tdFrame = document.createElement("td");
      tdFrame.style.cssText = "padding:8px;white-space:nowrap;vertical-align:top;";
      tdFrame.textContent = [s.type || "Shot", s.lens_mm ? `${s.lens_mm}mm` : ""].filter(Boolean).join(" · ");

      const tdCam = document.createElement("td");
      tdCam.style.cssText = "padding:8px;width:36%;min-width:260px;vertical-align:top;";
      const camText = (s.camera_notes && String(s.camera_notes).trim())
        ? String(s.camera_notes).trim()
        : ([s.height, s.movement, s.lighting].filter(Boolean).join(", ") || "Standard");
      if (v2ShotSourceKind === "shot_list") {
        const camTa = document.createElement("textarea");
        camTa.className = "v2-shot-camera-input";
        camTa.rows = 4;
        camTa.value = camText;
        camTa.placeholder = "Camera height, movement, lighting & motion notes...";
        camTa.setAttribute("aria-label", `${sc.id} shot ${s.n || idx + 1} camera and motion`);
        camTa.style.cssText = shotTaStyle;
        camTa.addEventListener("change", () => v2ShotEdit(sc.id, s.n, { action: "edit", fields: { camera_motion: camTa.value } }));
        tdCam.appendChild(camTa);
      } else {
        tdCam.style.fontSize = "var(--text-xs)";
        tdCam.style.color = "#94a3b8";
        tdCam.textContent = camText;
      }

      const tdAct = document.createElement("td");
      tdAct.style.cssText = "padding:8px;width:36%;min-width:260px;vertical-align:top;";
      const subjActText = s.composition
        ? `Subject: ${s.composition}\nAction: ${s.action || ""}`
        : (s.action || s.prompt || "");
      if (v2ShotSourceKind === "shot_list") {
        const actTa = document.createElement("textarea");
        actTa.className = "v2-shot-action-input";
        actTa.rows = 4;
        actTa.value = subjActText;
        actTa.placeholder = "Subject: framing & visual placement\nAction: what happens in the shot...";
        actTa.setAttribute("aria-label", `${sc.id} shot ${s.n || idx + 1} subject and action`);
        actTa.style.cssText = shotTaStyle;
        actTa.addEventListener("change", () => v2ShotEdit(sc.id, s.n, { action: "edit", fields: { subject_action: actTa.value } }));
        tdAct.appendChild(actTa);
      } else {
        tdAct.textContent = subjActText;
      }

      const tdSec = document.createElement("td");
      tdSec.style.cssText = "padding:8px;vertical-align:top;";
      if (v2ShotSourceKind === "shot_list") {
        const secInp = document.createElement("input");
        secInp.type = "number";
        secInp.min = 1.5;
        secInp.max = 60;
        secInp.step = 0.5;
        secInp.value = s.seconds || 5;
        secInp.style.cssText = "width:60px;padding:4px;background:#0a0d14;color:#f8fafc;border:1px solid #334155;border-radius:4px;";
        secInp.addEventListener("change", () => v2ShotEdit(sc.id, s.n, { action: "edit", fields: { seconds: Number(secInp.value) } }));
        tdSec.appendChild(secInp);
      } else {
        tdSec.textContent = `${s.seconds || 5}s`;
      }

      const tdBtns = document.createElement("td");
      tdBtns.style.cssText = "padding:8px;white-space:nowrap;vertical-align:top;";
      const btnWrap = document.createElement("div");
      btnWrap.style.cssText = "display:flex;gap:4px;flex-wrap:wrap;";
      if (v2ShotSourceKind === "shot_list") {
        const mk = (lbl, fn, disabled = false) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn--ghost";
          b.style.cssText = "padding:2px 7px;font-size:var(--text-xs);";
          b.textContent = lbl;
          b.disabled = disabled;
          b.addEventListener("click", fn);
          return b;
        };
        btnWrap.appendChild(mk("↑", () => v2ShotEdit(sc.id, s.n, { action: "move", to: s.n - 1 }), s.n <= 1));
        btnWrap.appendChild(mk("↓", () => v2ShotEdit(sc.id, s.n, { action: "move", to: s.n + 1 }), s.n >= shots.length));
        btnWrap.appendChild(mk("+", () => v2ShotEdit(sc.id, s.n, { action: "add" })));
        btnWrap.appendChild(mk("×", () => { if (confirm(`Delete shot ${s.n}?`)) v2ShotEdit(sc.id, s.n, { action: "delete" }); }, shots.length <= 1));
      } else {
        btnWrap.innerHTML = `<span style="font-size:var(--text-xs);color:#64748b">CSV shot</span>`;
      }
      tdBtns.appendChild(btnWrap);

      [tdN, tdFrame, tdCam, tdAct, tdSec, tdBtns].forEach(td => tr.appendChild(td));
      tbody.appendChild(tr);
    });
  }

  async function loadV2ShotList() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const summaryEl = $("v2ShotsSummary");
    const badgeEl = $("v2ShotsBadge");
    const btnApprove = $("bV2ShotsApprove");

    if (!summaryEl) return;
    v2ShotScenes = [];

    if (!slug) {
      summaryEl.textContent = "Pick or save a book in Step 01 first.";
      if (badgeEl) { badgeEl.textContent = "No Book Selected"; badgeEl.className = "status-badge status-badge--drift"; }
      renderV2ShotList();
      return;
    }

    summaryEl.textContent = `Loading shot list for "${slug}"…`;
    if (badgeEl) { badgeEl.textContent = "Loading…"; badgeEl.className = "status-badge status-badge--working"; }

    // 1. Primary: /api/shot_list
    try {
      const r = await callApi(`/api/shot_list?project=${encodeURIComponent(slug)}`);
      const L = r && r.list ? r.list : null;
      if (L && Array.isArray(L.scenes) && L.scenes.length > 0) {
        v2ShotScenes = L.scenes;
        v2ShotSourceKind = "shot_list";
        const totalShots = L.scenes.reduce((a, sc) => a + (sc.shots ? sc.shots.length : 0), 0);
        const mins = s => `${Math.floor((s || 0) / 60)}:${String(Math.round((s || 0) % 60)).padStart(2, "0")}`;
        summaryEl.innerHTML = `<strong style="color:#f59e0b">${totalShots} shot(s)</strong> across <strong>${L.scenes.length} scene(s)</strong> · Runtime ${mins(L.runtime_seconds)} / ${mins(L.target_seconds)}`;
        if (badgeEl) {
          const ok = r.gate && r.gate.approved;
          badgeEl.textContent = ok ? `✓ ${totalShots} Shots Approved` : `${totalShots} Shots (Review)`;
          badgeEl.className = "status-badge " + (ok ? "status-badge--synced" : "status-badge--working");
        }
        if (btnApprove) btnApprove.disabled = Boolean(r.gate && r.gate.approved);
        renderV2ShotList();
        return;
      }
    } catch (e) {}

    // 2. Fallback: /api/storyboard (shots built in all_shots.csv)
    try {
      const sb = await callApi(`/api/storyboard?project=${encodeURIComponent(slug)}`);
      const shots = (sb && Array.isArray(sb.shots)) ? sb.shots : [];
      if (shots.length > 0) {
        const byCh = new Map();
        shots.forEach((s, i) => {
          const key = s.chapter ? `Ch ${s.chapter}` : "All Shots";
          if (!byCh.has(key)) byCh.set(key, []);
          byCh.get(key).push({
            n: s.n || i + 1,
            type: s.shot_type || "Shot",
            movement: s.camera || "",
            action: s.prompt || s.action || s.narration || "",
            seconds: s.seconds || 5,
          });
        });
        v2ShotScenes = [...byCh.entries()].map(([id, list]) => ({ id, heading: id, shots: list }));
        v2ShotSourceKind = "storyboard";
        summaryEl.innerHTML = `<strong style="color:#f59e0b">${shots.length} shot(s)</strong> loaded from project storyboard for <strong>${slug}</strong>.`;
        if (badgeEl) { badgeEl.textContent = `✓ ${shots.length} Shots`; badgeEl.className = "status-badge status-badge--synced"; }
        if (btnApprove) btnApprove.disabled = true;
        renderV2ShotList();
        return;
      }
    } catch (e) {}

    summaryEl.textContent = `No shot list generated yet for "${slug}". Click ✨ Generate Shot List to break scenes into camera shots.`;
    if (badgeEl) { badgeEl.textContent = "Not Generated Yet"; badgeEl.className = "status-badge status-badge--drift"; }
    if (btnApprove) btnApprove.disabled = true;
    renderV2ShotList();
  }

  function initV2ShotList() {
    const btnReload = $("bV2ShotsReload");
    const btnBuild = $("bV2ShotsBuild");
    const btnSync = $("bV2ShotsSync");
    const btnApprove = $("bV2ShotsApprove");
    if (btnReload) btnReload.addEventListener("click", () => loadV2ShotList());

    const startShotListBuild = async (force) => {
      const selProj = $("proj");
      const slug = (selProj && selProj.value) || activeProject || "";
      if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
      if (btnBuild) btnBuild.disabled = true;
      if (btnSync) btnSync.disabled = true;
      const summaryEl = $("v2ShotsSummary");
      const cfg = _v2JobConfigForStep(13);
      if (summaryEl) {
        summaryEl.textContent = force
          ? `Syncing upstream Steps 04–12 & rebuilding shot list for "${slug}"…`
          : `Starting director's shot list generation for "${slug}"…`;
      }
      try {
        const o = typeof window.options === "function" ? window.options() : {};
        await callApi("/api/shot_list", {
          project: slug,
          engine: o.engine || "claude",
          claude_model: o.claude_model,
          force: !!force,
        });
        watchV2JobProgress({ ...cfg, fresh: true });
      } catch (err) {
        if (/already running/i.test(String(err.message || ""))) {
          watchV2JobProgress({ ...cfg, fresh: false });
        } else {
          if (summaryEl) summaryEl.textContent = "Could not start shot list: " + err.message;
          if (btnBuild) btnBuild.disabled = false;
          if (btnSync) btnSync.disabled = false;
        }
      }
    };

    if (btnBuild) btnBuild.addEventListener("click", () => startShotListBuild(false));
    if (btnSync) btnSync.addEventListener("click", () => startShotListBuild(true));

    if (btnApprove) {
      btnApprove.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) return;
        try {
          await callApi("/api/shot_list_approve", { project: slug });
          await loadV2ShotList();
        } catch (err) {
          alert(err.message);
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        v2ShotActiveSceneIdx = 0;
        if (currentStep === 13) loadV2ShotList();
      });
    }

    initV2EarlyPromptAudit();
    initV2BlenderIntegrations();
  }

  function initV2BlenderIntegrations() {
    const _slug = () => (($("proj") && $("proj").value) || activeProject || "").trim();

    // 1. Step 13: Render 3D Previs PNGs & 3D Camera-Move MP4 Animatic
    const runShotsBlender = async (renderAnimatic, btn) => {
      const slug = _slug();
      if (!slug) { alert("Pick a book in Step 01 first."); return; }
      const sc = v2ShotScenes[v2ShotActiveSceneIdx];
      const sid = (sc && sc.id) || "S001";
      const out = $("v2ShotsBlenderOut");
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = renderAnimatic ? "⏳ Rendering Animatic…" : "⏳ Rendering Previs…";
      if (out) {
        out.classList.remove("hidden");
        out.textContent = `Running standalone Blender 5.4 for ${sid}${renderAnimatic ? " (camera-move MP4 animatic)" : " (3D previs stills)"}…`;
      }
      try {
        const res = await callApi("/api/v2_blender_previs", { project: slug, scene_id: sid, render_animatic: renderAnimatic });
        if (out) {
          out.textContent = "";
          const hdr = document.createElement("div");
          hdr.style.cssText = "font-weight:700;color:#34d399;margin-bottom:6px;display:flex;flex-wrap:wrap;gap:10px;align-items:center";
          hdr.textContent = `✓ Blender rendered ${res.shots_rendered || 0} 3D previs frame(s) for ${sid}`;
          if (res.blend_url) { const a = document.createElement("a"); a.href = res.blend_url; a.download = ""; a.textContent = "⬇ .blend"; a.style.color = "#38bdf8"; hdr.appendChild(a); }
          if (res.glb_url) { const a = document.createElement("a"); a.href = res.glb_url; a.download = ""; a.textContent = "⬇ .glb"; a.style.color = "#38bdf8"; hdr.appendChild(a); }
          if (res.animatic_url) { const a = document.createElement("a"); a.href = res.animatic_url; a.download = ""; a.textContent = "⬇ Animatic MP4"; a.style.color = "#f59e0b"; hdr.appendChild(a); }
          out.appendChild(hdr);
          if (res.animatic_file_url) {
            const vid = document.createElement("video");
            vid.controls = true;
            vid.src = res.animatic_file_url + "?t=" + Date.now();
            vid.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid #334155;margin-bottom:6px;display:block";
            out.appendChild(vid);
          }
          const strip = document.createElement("div");
          strip.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill, minmax(160px, 1fr));gap:8px";
          (res.shots || []).forEach(sh => {
            const box = document.createElement("div");
            box.style.cssText = "background:#020617;border:1px solid #1e293b;border-radius:6px;padding:4px";
            const img = document.createElement("img");
            img.src = sh.image_url + "?t=" + Date.now();
            img.alt = sh.shot_id || "Previs";
            img.style.cssText = "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;display:block";
            const cap = document.createElement("div");
            cap.style.cssText = "font-size:10px;color:#94a3b8;margin-top:3px;text-align:center";
            cap.textContent = sh.shot_id || `Shot ${sh.n}`;
            box.appendChild(img);
            box.appendChild(cap);
            strip.appendChild(box);
          });
          out.appendChild(strip);
        }
      } catch (err) {
        if (out) { out.classList.remove("hidden"); out.style.color = "#f87171"; out.textContent = `Blender previs failed: ${err.message || err}`; }
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    };
    const bPrevis = $("bV2ShotsBlenderPrevis");
    if (bPrevis && !bPrevis.dataset.blBound) { bPrevis.dataset.blBound = "1"; bPrevis.addEventListener("click", () => runShotsBlender(false, bPrevis)); }
    const bAnim = $("bV2ShotsBlenderAnimatic");
    if (bAnim && !bAnim.dataset.blBound) { bAnim.dataset.blBound = "1"; bAnim.addEventListener("click", () => runShotsBlender(true, bAnim)); }

    // 2. Step 12: Multi-Angle Consistent 3D Set Plates
    const bSetAng = $("bV2LocBlenderAngles");
    if (bSetAng && !bSetAng.dataset.blBound) {
      bSetAng.dataset.blBound = "1";
      bSetAng.addEventListener("click", async () => {
        const slug = _slug();
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        const selSet = $("v2LocImportSet");
        const defaultName = (selSet && selSet.value) || "Living Room";
        const setName = prompt("Which Set / Location should Blender render 5 consistent 3D angles for?", defaultName);
        if (!setName || !setName.trim()) return;
        const out = $("v2LocBlenderOut");
        const orig = bSetAng.textContent;
        bSetAng.disabled = true;
        bSetAng.textContent = "⏳ Rendering 5 Angles…";
        if (out) { out.classList.remove("hidden"); out.textContent = `Rendering Wide, Reverse, Corner, OTS & Top-Down 3D plates for "${setName}"…`; }
        try {
          const res = await callApi("/api/v2_blender_set_angles", { project: slug, set_name: setName.trim() });
          if (out) {
            out.textContent = "";
            const hdr = document.createElement("div");
            hdr.style.cssText = "font-weight:700;color:#34d399;margin-bottom:6px;display:flex;gap:10px;flex-wrap:wrap";
            hdr.textContent = `✓ Rendered ${res.views_rendered || 0} consistent 3D set angles for "${res.set_name}" (registered in Step 12 views)`;
            if (res.glb_url) { const a = document.createElement("a"); a.href = res.glb_url; a.download = ""; a.textContent = "⬇ Download 3D Set .glb"; a.style.color = "#38bdf8"; hdr.appendChild(a); }
            out.appendChild(hdr);
            const grid = document.createElement("div");
            grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill, minmax(160px, 1fr));gap:8px";
            (res.views || []).forEach(v => {
              const box = document.createElement("div");
              box.style.cssText = "background:#020617;border:1px solid #1e293b;border-radius:6px;padding:4px";
              const img = document.createElement("img");
              img.src = v.image_url + "?t=" + Date.now();
              img.alt = v.label || v.angle;
              img.style.cssText = "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;display:block";
              const cap = document.createElement("div");
              cap.style.cssText = "font-size:10px;color:#94a3b8;margin-top:3px;text-align:center";
              cap.textContent = v.label || v.angle;
              box.appendChild(img);
              box.appendChild(cap);
              grid.appendChild(box);
            });
            out.appendChild(grid);
          }
          if (typeof loadV2Locations === "function") await loadV2Locations();
        } catch (err) {
          if (out) { out.classList.remove("hidden"); out.style.color = "#f87171"; out.textContent = `3D set render failed: ${err.message || err}`; }
        } finally {
          bSetAng.disabled = false;
          bSetAng.textContent = orig;
        }
      });
    }

    // 3. Step 18: True-Scale 3D Blocking & Depth Guides
    const bKfGuide = $("bV2KfBlenderGuide");
    if (bKfGuide && !bKfGuide.dataset.blBound) {
      bKfGuide.dataset.blBound = "1";
      bKfGuide.addEventListener("click", async () => {
        const slug = _slug();
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        const sid = (typeof v2KfState !== "undefined" && v2KfState.activeScene && v2KfState.activeScene !== "ALL") ? v2KfState.activeScene : "S001";
        const orig = bKfGuide.textContent;
        bKfGuide.disabled = true;
        bKfGuide.textContent = "⏳ Rendering 3D Guides…";
        const statusEl = $("v2KfStatus");
        if (statusEl) statusEl.textContent = `Rendering true-scale Blender 3D blocking & depth guides for ${sid}…`;
        try {
          const res = await callApi("/api/v2_blender_depth_guide", { project: slug, scene: sid });
          const count = res.count || (res.blocking_url ? 1 : 0);
          if (statusEl) statusEl.textContent = `✓ Rendered ${count} true-scale 3D blocking & depth guide(s) for ${sid}. Next keyframe renders automatically lock proportions to these guides!`;
        } catch (err) {
          if (statusEl) statusEl.textContent = `3D depth guide failed: ${err.message || err}`;
        } finally {
          bKfGuide.disabled = false;
          bKfGuide.textContent = orig;
        }
      });
    }

    // 4. Step 19/21: 3D Animated Extruded Title Card (Blender)
    const bCd3d = $("bV2CdBlender3D");
    if (bCd3d && !bCd3d.dataset.blBound) {
      bCd3d.dataset.blBound = "1";
      bCd3d.addEventListener("click", async () => {
        const slug = _slug();
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        const title = (($("v2CdTitle") && $("v2CdTitle").value) || slug.replace(/_/g, " ")).trim();
        const subtitle = (($("v2CdSubtitle") && $("v2CdSubtitle").value) || "").trim();
        const statusEl = $("v2CdStatus");
        const prevEl = $("v2CdPreview");
        const orig = bCd3d.textContent;
        bCd3d.disabled = true;
        bCd3d.textContent = "⏳ Rendering 3D Title…";
        if (statusEl) statusEl.textContent = `Rendering 3D extruded title card "${title}" in standalone Blender 5.4…`;
        try {
          const res = await callApi("/api/v2_blender_title_card", { project: slug, title, subtitle, style: "space_orbit", duration_s: 3.0, render_video: true });
          if (statusEl) statusEl.textContent = `✓ Rendered 3D title card${res.video_url ? " + animated MP4" : ""}.`;
          if (prevEl) {
            prevEl.textContent = "";
            if (res.video_url) {
              const v = document.createElement("video");
              v.controls = true;
              v.src = res.video_url + "?t=" + Date.now();
              v.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid #334155";
              prevEl.appendChild(v);
            } else if (res.still_url) {
              const img = document.createElement("img");
              img.src = res.still_url + "?t=" + Date.now();
              img.alt = title;
              img.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid #334155";
              prevEl.appendChild(img);
            }
          }
        } catch (err) {
          if (statusEl) statusEl.textContent = `3D title card failed: ${err.message || err}`;
        } finally {
          bCd3d.disabled = false;
          bCd3d.textContent = orig;
        }
      });
    }

    // 5. Step 10 & Step 11: True-Scale 3D Cast Height Lineup & 4-Angle Character Turnaround Guides
    const runCastBlenderGuides = async (includeTurnarounds, btn, outEl) => {
      const slug = _slug();
      if (!slug) { alert("Pick a book in Step 01 first."); return; }
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = includeTurnarounds ? "⏳ Rendering Turnarounds…" : "⏳ Rendering Lineup…";
      if (outEl) {
        outEl.classList.remove("hidden");
        outEl.style.color = "#cbd5e1";
        outEl.textContent = includeTurnarounds
          ? "Rendering true-scale Cast Height Lineup + 4-angle (Front, 3/4, Profile, Back) 3D Turnaround guides in standalone Blender 5.4…"
          : "Rendering true-scale 3D Cast Height Lineup (adult vs child vs dog vs toy) in standalone Blender 5.4…";
      }
      try {
        const res = await callApi("/api/v2_blender_cast_guides", { project: slug, include_turnarounds: !!includeTurnarounds });
        if (outEl) {
          outEl.textContent = "";
          const hdr = document.createElement("div");
          hdr.style.cssText = "font-weight:700;color:#34d399;margin-bottom:8px;display:flex;gap:12px;flex-wrap:wrap;align-items:center";
          const charCount = res.characters_count || 0;
          const turnCount = Array.isArray(res.turnarounds) ? res.turnarounds.length : 0;
          hdr.textContent = includeTurnarounds
            ? `✓ Rendered true-scale lineup (${charCount} cast) + ${turnCount} 4-angle 3D turnaround guide(s)`
            : `✓ Rendered true-scale Cast Height Lineup for ${charCount} character(s)`;
          if (res.blend_url) {
            const a = document.createElement("a");
            a.href = res.blend_url;
            a.download = "";
            a.textContent = "⬇ .blend";
            a.style.color = "#38bdf8";
            hdr.appendChild(a);
          }
          if (res.glb_url) {
            const a = document.createElement("a");
            a.href = res.glb_url;
            a.download = "";
            a.textContent = "⬇ .glb";
            a.style.color = "#38bdf8";
            hdr.appendChild(a);
          }
          outEl.appendChild(hdr);
          if (res.lineup_url) {
            const img = document.createElement("img");
            img.src = res.lineup_url + "?t=" + Date.now();
            img.alt = "True-scale 3D Cast Height Lineup";
            img.style.cssText = "width:100%;max-width:720px;border-radius:6px;border:1px solid #334155;display:block;margin-bottom:8px";
            outEl.appendChild(img);
          }
          if (Array.isArray(res.turnarounds) && res.turnarounds.length) {
            const grid = document.createElement("div");
            grid.style.cssText = "display:flex;flex-direction:column;gap:8px";
            res.turnarounds.forEach((t) => {
              const card = document.createElement("div");
              card.style.cssText = "background:#020617;border:1px solid #1e293b;border-radius:6px;padding:6px";
              const cap = document.createElement("div");
              cap.style.cssText = "font-size:11px;font-weight:700;color:#fde68a;margin-bottom:4px";
              cap.textContent = `${t.name} (${t.kind} · ~${t.height_ft} ft / ${t.height_m}m) — Front · 3/4 · Profile · Back`;
              const im = document.createElement("img");
              im.src = t.image_url + "?t=" + Date.now();
              im.alt = `${t.name} 4-angle 3D turnaround guide`;
              im.style.cssText = "width:100%;border-radius:4px;display:block";
              card.appendChild(cap);
              card.appendChild(im);
              grid.appendChild(card);
            });
            outEl.appendChild(grid);
          }
        }
      } catch (err) {
        if (outEl) {
          outEl.classList.remove("hidden");
          outEl.style.color = "#f87171";
          outEl.textContent = `3D Cast guide render failed: ${err.message || err}`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    };
    const bCastLineup = $("bV2CastBlenderLineup");
    if (bCastLineup && !bCastLineup.dataset.blBound) {
      bCastLineup.dataset.blBound = "1";
      bCastLineup.addEventListener("click", () => runCastBlenderGuides(false, bCastLineup, $("v2CastBlenderOut")));
    }
    const bTurnGuides = $("bV2TurnBlenderGuides");
    if (bTurnGuides && !bTurnGuides.dataset.blBound) {
      bTurnGuides.dataset.blBound = "1";
      bTurnGuides.addEventListener("click", () => runCastBlenderGuides(true, bTurnGuides, $("v2TurnBlenderOut")));
    }

    // 6. Launch Standalone Blender 5.4 Live MCP Bridge (Steps 11 Cast/Turnarounds, 11 Sets, 17 Keyframes)
    document.querySelectorAll(".v2-blender-live-btn").forEach((liveBtn) => {
      if (liveBtn.dataset.blBound) return;
      liveBtn.dataset.blBound = "1";
      liveBtn.addEventListener("click", async () => {
        const slug = _slug();
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        const ctxKind = liveBtn.getAttribute("data-blender-context") || "set";
        const orig = liveBtn.textContent;
        liveBtn.disabled = true;
        liveBtn.textContent = "⏳ Launching Blender…";
        try {
          const payload = { project: slug };
          if (ctxKind === "keyframe" && typeof v2KfState !== "undefined" && v2KfState.activeScene && v2KfState.activeScene !== "ALL") {
            payload.scene = v2KfState.activeScene;
          }
          const res = await callApi("/api/v2_blender_live_launch", payload);
          const msg = `✓ Launched standalone Blender 5.4 (PID ${res.pid || "?"}) with Live MCP Bridge on port ${res.port || 9876}.`;
          if (ctxKind === "cast" && $("v2TurnStatus")) $("v2TurnStatus").textContent = msg;
          else if (ctxKind === "keyframe" && $("v2KfStatus")) $("v2KfStatus").textContent = msg;
          else if ($("v2LocBlenderOut")) {
            $("v2LocBlenderOut").classList.remove("hidden");
            $("v2LocBlenderOut").style.color = "#34d399";
            $("v2LocBlenderOut").textContent = msg;
          }
        } catch (err) {
          alert(`Could not launch Blender Live: ${err.message || err}`);
        } finally {
          liveBtn.disabled = false;
          liveBtn.textContent = orig;
        }
      });
    });
  }

  function _v2GetPendingDecisions(rep) {
    const issues = rep && Array.isArray(rep.issues) ? rep.issues : [];
    return issues.filter((it) => it && (it.ambiguous || it.needs_user_decision));
  }

  const _V2_AUDIT_STEP_TITLES = {
    3: "Step 03: Coverage & Logline",
    4: "Step 04: Format & Runtime Scope",
    5: "Step 05: Story Structure & Beats",
    6: "Step 06: Screenplay Continuity",
    8: "Step 08: Continuity Book & Scale",
    11: "Step 11: Character Appearance & Turnarounds",
    13: "Step 13: Shot List Continuity",
    18: "Step 18: Keyframes & Shot Continuity",
  };

  function _v2AuditReportStep(stepNum) {
    return Number(stepNum) === 18 ? 13 : Number(stepNum || 6);
  }

  function updateResolveBtnCount(stepNum, rep) {
    const norm = _v2AuditReportStep(stepNum);
    const stepsToUpdate = norm === 13 ? [13, 18] : [norm];
    const pending = _v2GetPendingDecisions(rep).length;
    stepsToUpdate.forEach((st) => {
      document.querySelectorAll(`.v2-resolve-decisions-btn[data-resolve-step="${st}"]`).forEach((btn) => {
        if (pending > 0) {
          btn.textContent = `⚖️ Resolve Decisions (${pending})`;
          btn.style.borderColor = "#f59e0b";
          btn.style.color = "#fcd34d";
        } else {
          btn.textContent = "⚖️ Resolve Decisions";
          btn.style.borderColor = "#f59e0b";
          btn.style.color = "#fde68a";
        }
      });
    });
  }

  function updateSpResolveBtnCount(rep) {
    updateResolveBtnCount(6, rep);
  }

  function _v2RenderHighlightedLine(container, fullText, highlight) {
    container.textContent = "";
    const txt = String(fullText || "");
    const hl = String(highlight || "").trim();
    if (!txt) {
      const empty = document.createElement("span");
      empty.style.cssText = "color:#94a3b8;font-style:italic;";
      empty.textContent = "(Original line text unavailable — review the finding description above and edit below.)";
      container.appendChild(empty);
      return;
    }
    if (!hl) {
      container.textContent = txt;
      return;
    }
    const idx = txt.toLowerCase().indexOf(hl.toLowerCase());
    if (idx < 0) {
      container.textContent = txt;
      return;
    }
    if (idx > 0) {
      container.appendChild(document.createTextNode(txt.slice(0, idx)));
    }
    const mark = document.createElement("mark");
    mark.style.cssText = "background:rgba(245,158,11,0.34);color:#fef08a;border-bottom:2px solid #f59e0b;padding:1px 4px;border-radius:4px;font-weight:600;";
    mark.textContent = txt.slice(idx, idx + hl.length);
    container.appendChild(mark);
    if (idx + hl.length < txt.length) {
      container.appendChild(document.createTextNode(txt.slice(idx + hl.length)));
    }
  }

  let _v2DecisionState = {
    stepNum: 6,
    report: null,
    pending: [],
    activeIdx: 0,
    selectedOptIdx: 0,
    bound: false,
  };

  function _closeV2AuditDecisionModal() {
    const modal = $("v2AuditDecisionModal");
    if (modal) modal.classList.remove("open");
  }

  function _renderV2AuditDecisionModalItem() {
    const st = _v2DecisionState;
    const progressEl = $("v2DecisionProgress");
    const sevEl = $("v2DecisionSeverity");
    const targetEl = $("v2DecisionTarget");
    const charEl = $("v2DecisionChar");
    const issueEl = $("v2DecisionIssue");
    const riskEl = $("v2DecisionRisk");
    const lineEl = $("v2DecisionOffendingLine");
    const optsEl = $("v2DecisionOptions");
    const customEl = $("v2DecisionCustomText");
    const statusEl = $("v2DecisionStatus");
    const prevBtn = $("bV2DecisionPrev");
    const nextBtn = $("bV2DecisionNext");
    const applyBtn = $("bV2DecisionApply");
    const keepBtn = $("bV2DecisionKeep");

    const total = st.pending.length;
    if (!total) {
      if (progressEl) progressEl.textContent = "All resolved";
      if (issueEl) issueEl.textContent = "All [Needs Decision] findings for this step have been resolved!";
      if (riskEl) riskEl.textContent = "";
      if (lineEl) lineEl.textContent = "No remaining conflicts.";
      if (optsEl) optsEl.textContent = "";
      if (customEl) customEl.value = "";
      if (statusEl) {
        statusEl.style.color = "#22c55e";
        statusEl.textContent = "✓ Screenplay and continuity audit report updated.";
      }
      if (prevBtn) prevBtn.disabled = true;
      if (nextBtn) nextBtn.disabled = true;
      if (applyBtn) applyBtn.disabled = true;
      if (keepBtn) keepBtn.disabled = true;
      return;
    }

    if (st.activeIdx < 0) st.activeIdx = 0;
    if (st.activeIdx >= total) st.activeIdx = total - 1;
    const item = st.pending[st.activeIdx];

    if (progressEl) progressEl.textContent = `${st.activeIdx + 1} of ${total} remaining`;
    if (prevBtn) prevBtn.disabled = st.activeIdx <= 0;
    if (nextBtn) nextBtn.disabled = st.activeIdx >= total - 1;
    if (applyBtn) applyBtn.disabled = false;
    if (keepBtn) keepBtn.disabled = false;
    if (statusEl) statusEl.textContent = "";

    const sev = String(item.severity || "major").toLowerCase();
    const sevStyles = {
      critical: "background:rgba(239,68,68,0.2);color:#fca5a5;border:1px solid rgba(239,68,68,0.45);",
      major: "background:rgba(245,158,11,0.2);color:#fcd34d;border:1px solid rgba(245,158,11,0.45);",
      minor: "background:rgba(148,163,184,0.2);color:#cbd5e1;border:1px solid rgba(148,163,184,0.4);",
    };
    if (sevEl) {
      sevEl.textContent = sev.toUpperCase();
      sevEl.style.cssText = `font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;text-transform:uppercase;${sevStyles[sev] || sevStyles.major}`;
    }
    if (targetEl) {
      const elType = item.element_type || item.field || "";
      targetEl.textContent = elType ? `${item.target || item.scene_id || "Line"} · ${elType}` : (item.target || item.scene_id || "Finding");
    }
    if (charEl) {
      const ch = String(item.character || "").trim();
      if (ch) {
        charEl.textContent = ch;
        charEl.classList.remove("hidden");
      } else {
        charEl.classList.add("hidden");
      }
    }
    if (issueEl) issueEl.textContent = String(item.issue || "Continuity conflict requires your decision.");
    if (riskEl) {
      riskEl.textContent = item.risk ? `Downstream risk: ${item.risk}` : "";
      riskEl.style.display = item.risk ? "block" : "none";
    }
    if (lineEl) {
      _v2RenderHighlightedLine(lineEl, item.current_text || "", item.highlight || "");
    }

    const opts = Array.isArray(item.options) && item.options.length
      ? item.options
      : [
          {
            label: "Revise line to resolve conflict",
            summary: "Edit the line below to clarify the visual or prop continuity before saving.",
            replacement_text: item.current_text || "",
          },
          {
            label: "Keep current line as written",
            summary: "Accept the line as intentional and dismiss this audit warning.",
            replacement_text: item.current_text || "",
          },
        ];

    st.selectedOptIdx = 0;
    if (optsEl) {
      optsEl.textContent = "";
      const selectOpt = (optIdx) => {
        st.selectedOptIdx = optIdx;
        const chosen = opts[optIdx] || opts[0];
        if (customEl && chosen && typeof chosen.replacement_text === "string") {
          customEl.value = chosen.replacement_text;
        }
        Array.from(optsEl.children).forEach((card, idx) => {
          const isSel = idx === optIdx;
          card.setAttribute("aria-checked", isSel ? "true" : "false");
          card.style.borderColor = isSel ? "#38bdf8" : "rgba(148,163,184,0.28)";
          card.style.background = isSel ? "rgba(56,189,248,0.12)" : "rgba(15,23,42,0.45)";
          const dot = card.querySelector(".v2-opt-dot");
          if (dot) {
            dot.style.borderColor = isSel ? "#38bdf8" : "#64748b";
            dot.style.background = isSel ? "#38bdf8" : "transparent";
          }
        });
      };

      opts.forEach((opt, idx) => {
        const card = document.createElement("button");
        card.type = "button";
        card.setAttribute("role", "radio");
        card.setAttribute("aria-checked", idx === 0 ? "true" : "false");
        card.style.cssText = "width:100%;text-align:left;padding:10px 12px;border-radius:8px;border:1px solid rgba(148,163,184,0.28);background:rgba(15,23,42,0.45);color:#f8fafc;cursor:pointer;display:flex;align-items:flex-start;gap:10px;transition:border-color 0.15s,background 0.15s;";

        const dot = document.createElement("span");
        dot.className = "v2-opt-dot";
        dot.style.cssText = "width:14px;height:14px;min-width:14px;border-radius:999px;border:2px solid #64748b;margin-top:3px;box-sizing:border-box;";

        const body = document.createElement("div");
        body.style.cssText = "flex:1;min-width:0;";

        const lbl = document.createElement("div");
        lbl.style.cssText = "font-size:13px;font-weight:700;color:#f8fafc;";
        lbl.textContent = String(opt.label || `Option ${idx + 1}`);
        body.appendChild(lbl);

        if (opt.summary) {
          const sum = document.createElement("div");
          sum.style.cssText = "font-size:12px;color:#cbd5e1;margin-top:2px;line-height:1.4;";
          sum.textContent = String(opt.summary);
          body.appendChild(sum);
        }
        if (opt.replacement_text) {
          const prev = document.createElement("div");
          prev.style.cssText = "font-size:11.5px;color:#93c5fd;margin-top:5px;padding:5px 8px;border-radius:5px;background:rgba(15,23,42,0.65);font-family:var(--font-mono, ui-monospace, Consolas, monospace);white-space:pre-wrap;word-break:break-word;";
          prev.textContent = String(opt.replacement_text);
          body.appendChild(prev);
        }

        card.appendChild(dot);
        card.appendChild(body);
        card.addEventListener("click", () => selectOpt(idx));
        optsEl.appendChild(card);
      });
      selectOpt(0);
    }
  }

  async function _submitV2AuditDecision(keepOriginal) {
    const st = _v2DecisionState;
    const item = st.pending[st.activeIdx];
    if (!item) return;
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    if (!slug) return;

    const customEl = $("v2DecisionCustomText");
    const statusEl = $("v2DecisionStatus");
    const applyBtn = $("bV2DecisionApply");
    const keepBtn = $("bV2DecisionKeep");
    const opts = Array.isArray(item.options) ? item.options : [];
    const chosenOpt = opts[st.selectedOptIdx] || {};
    const replacementText = customEl ? customEl.value.trim() : "";

    if (!keepOriginal && !replacementText) {
      if (statusEl) {
        statusEl.style.color = "#ef4444";
        statusEl.textContent = "Please select an option or enter the replacement line (or click Keep Current Line).";
      }
      return;
    }

    if (applyBtn) applyBtn.disabled = true;
    if (keepBtn) keepBtn.disabled = true;
    if (statusEl) {
      statusEl.style.color = "#fbbf24";
      statusEl.textContent = keepOriginal ? "Dismissing finding…" : "Saving resolution to screenplay & syncing…";
    }

    try {
      const reportStep = _v2AuditReportStep(st.stepNum);
      const res = await callApi("/api/v2_early_audit_resolve", {
        project: slug,
        step: reportStep,
        target: item.target || "",
        scene_id: item.scene_id || "",
        line_index: typeof item.line_index === "number" ? item.line_index : -1,
        field: item.field || item.element_type || "",
        issue: item.issue || "",
        replacement_text: replacementText,
        option_label: keepOriginal ? "Kept original line" : (chosenOpt.label || "Custom resolution"),
        keep_original: !!keepOriginal,
        record_bidirectional: true,
      });

      const updatedRep = res && res.report && Object.keys(res.report).length ? res.report : st.report;
      window._v2EarlyAuditCache = window._v2EarlyAuditCache || {};
      if (updatedRep) {
        window._v2EarlyAuditCache[`${slug}:${reportStep}`] = updatedRep;
        st.report = updatedRep;
        st.pending = _v2GetPendingDecisions(updatedRep);
      } else {
        st.pending.splice(st.activeIdx, 1);
      }
      if (st.activeIdx >= st.pending.length) st.activeIdx = Math.max(0, st.pending.length - 1);

      updateResolveBtnCount(st.stepNum, st.report);
      const stepsToRender = reportStep === 13 ? [13, 18] : [reportStep];
      stepsToRender.forEach((sNum) => {
        const outEl = $(`v2EarlyAuditOut${sNum}`);
        if (outEl && st.report && (!outEl.classList.contains("hidden") || sNum === st.stepNum)) {
          renderV2EarlyAuditPanel(sNum, outEl, st.report);
        }
      });

      if (reportStep === 3 && typeof loadV2Coverage === "function") await loadV2Coverage();
      else if (reportStep === 4 && typeof loadV2Scope === "function") await loadV2Scope();
      else if (reportStep === 5 && typeof loadV2StoryBreakdown === "function") await loadV2StoryBreakdown();
      else if (reportStep === 6 && typeof loadV2Screenplay === "function") await loadV2Screenplay();
      else if (reportStep === 8 && typeof loadV2Continuity === "function") await loadV2Continuity();
      else if (reportStep === 11) {
        if (typeof loadV2Turnarounds === "function") await loadV2Turnarounds({ skipAutoAudit: true });
      }
      else if (reportStep === 13) {
        if (typeof loadV2ShotList === "function") await loadV2ShotList();
        if (typeof loadV2Keyframes === "function") await loadV2Keyframes();
      }

      _renderV2AuditDecisionModalItem();
      if (!st.pending.length) {
        setTimeout(() => _closeV2AuditDecisionModal(), 900);
      }
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = "#ef4444";
        statusEl.textContent = `Could not apply resolution: ${err.message || err}`;
      }
      if (applyBtn) applyBtn.disabled = false;
      if (keepBtn) keepBtn.disabled = false;
    }
  }

  function _bindV2AuditDecisionModal() {
    if (_v2DecisionState.bound) return;
    _v2DecisionState.bound = true;
    const modal = $("v2AuditDecisionModal");
    const closeBtn = $("bV2DecisionClose");
    const prevBtn = $("bV2DecisionPrev");
    const nextBtn = $("bV2DecisionNext");
    const applyBtn = $("bV2DecisionApply");
    const keepBtn = $("bV2DecisionKeep");

    if (closeBtn) closeBtn.addEventListener("click", _closeV2AuditDecisionModal);
    if (modal) {
      modal.addEventListener("click", (e) => {
        if (e.target === modal) _closeV2AuditDecisionModal();
      });
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && modal && modal.classList.contains("open")) {
        _closeV2AuditDecisionModal();
      }
    });
    if (prevBtn) {
      prevBtn.addEventListener("click", () => {
        if (_v2DecisionState.activeIdx > 0) {
          _v2DecisionState.activeIdx--;
          _renderV2AuditDecisionModalItem();
        }
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", () => {
        if (_v2DecisionState.activeIdx < _v2DecisionState.pending.length - 1) {
          _v2DecisionState.activeIdx++;
          _renderV2AuditDecisionModalItem();
        }
      });
    }
    if (applyBtn) applyBtn.addEventListener("click", () => _submitV2AuditDecision(false));
    if (keepBtn) keepBtn.addEventListener("click", () => _submitV2AuditDecision(true));
  }

  function openV2AuditDecisionModal(stepNum, reportData, initialIdx = 0) {
    _bindV2AuditDecisionModal();
    const pending = _v2GetPendingDecisions(reportData);
    if (!pending.length) return false;
    const sNum = Number(stepNum || 6);
    _v2DecisionState.stepNum = sNum;
    _v2DecisionState.report = reportData;
    _v2DecisionState.pending = pending;
    _v2DecisionState.activeIdx = Math.max(0, Math.min(Number(initialIdx) || 0, pending.length - 1));
    const titleEl = $("v2DecisionModalTitle");
    if (titleEl) {
      const stepLbl = _V2_AUDIT_STEP_TITLES[sNum] || (reportData && reportData.label) || `Step ${String(sNum).padStart(2, "0")}`;
      titleEl.textContent = `⚖️ Resolve Decisions — ${stepLbl}`;
    }
    _renderV2AuditDecisionModalItem();
    const modal = $("v2AuditDecisionModal");
    if (modal) modal.classList.add("open");
    return true;
  }

  function renderV2EarlyAuditPanel(stepNum, outEl, res) {
    if (!outEl || !res) return;
    outEl.classList.remove("hidden");
    const issues = Array.isArray(res.issues) ? res.issues : [];
    const scorecard = Array.isArray(res.scorecard) ? res.scorecard : [];
    const blindSpots = Array.isArray(res.blind_spots) ? res.blind_spots : [];
    const pendingDecisions = _v2GetPendingDecisions(res);
    const ambCount = pendingDecisions.length;
    outEl.style.borderColor = ambCount > 0 ? "#f59e0b" : (issues.length ? "#38bdf8" : "#22c55e");
    outEl.textContent = "";

    const headRow = document.createElement("div");
    headRow.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;";
    const head = document.createElement("div");
    head.style.fontWeight = "600";
    head.textContent = res.message || `Step ${stepNum} audited.`;
    headRow.appendChild(head);

    if (ambCount > 0) {
      const resolveInlineBtn = document.createElement("button");
      resolveInlineBtn.type = "button";
      resolveInlineBtn.className = "btn btn--primary";
      resolveInlineBtn.style.cssText = "font-size:12px;padding:4px 10px;";
      resolveInlineBtn.textContent = `⚖️ Resolve ${ambCount} Decision${ambCount === 1 ? "" : "s"}…`;
      resolveInlineBtn.addEventListener("click", () => openV2AuditDecisionModal(stepNum, res, 0));
      headRow.appendChild(resolveInlineBtn);
    }
    outEl.appendChild(headRow);

    if (scorecard.length) {
      const bar = document.createElement("div");
      bar.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;";
      scorecard.forEach((sc) => {
        const pill = document.createElement("span");
        const rating = String(sc.rating || "Pass");
        const col = rating === "Fail" ? "#ef4444" : (rating === "Needs Work" ? "#f59e0b" : "#22c55e");
        const icon = rating === "Fail" ? "✗" : (rating === "Needs Work" ? "⚠" : "✓");
        pill.style.cssText = `font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid ${col};color:${col};background:rgba(15,23,42,0.45);`;
        pill.title = sc.notes || "";
        pill.textContent = `${icon} ${sc.criterion}: ${rating}`;
        bar.appendChild(pill);
      });
      outEl.appendChild(bar);
    }

    if (issues.length) {
      const ul = document.createElement("ul");
      ul.style.cssText = "margin:6px 0 0 18px;padding:0;line-height:1.5;";
      issues.slice(0, 14).forEach((it) => {
        const li = document.createElement("li");
        const sev = String(it.severity || "major").toUpperCase();
        const isAmb = !!(it.ambiguous || it.needs_user_decision);
        const tag = isAmb
          ? "[Needs Decision]"
          : (it.resolved_by === "user"
            ? `[Resolved: ${it.resolution_label || "User"}]`
            : (it.fixed ? "[Auto-fixed]" : "[Flagged]"));
        const riskTxt = it.risk ? ` — Risk: ${it.risk}` : "";
        const span = document.createElement("span");
        span.textContent = `[${sev}] ${tag} ${it.target ? it.target + ": " : ""}${it.issue || ""}${riskTxt}`;
        if (sev === "CRITICAL" && !it.fixed) span.style.color = "#f87171";
        else if (isAmb) span.style.color = "#fbbf24";
        else if (it.resolved_by === "user") span.style.color = "#4ade80";
        li.appendChild(span);

        if (isAmb) {
          const pIdx = pendingDecisions.indexOf(it);
          const pickBtn = document.createElement("button");
          pickBtn.type = "button";
          pickBtn.className = "btn btn--ghost";
          pickBtn.style.cssText = "font-size:11px;padding:1px 7px;margin-left:8px;border:1px solid rgba(245,158,11,0.5);color:#fcd34d;";
          pickBtn.textContent = "Resolve →";
          pickBtn.addEventListener("click", () => openV2AuditDecisionModal(stepNum, res, pIdx >= 0 ? pIdx : 0));
          li.appendChild(pickBtn);
        }
        ul.appendChild(li);
      });
      outEl.appendChild(ul);
    }

    if (blindSpots.length) {
      const bsBox = document.createElement("div");
      bsBox.style.cssText = "margin-top:6px;padding-top:6px;border-top:1px dashed rgba(148,163,184,0.35);font-size:11.5px;color:#94a3b8;";
      bsBox.textContent = `Audit Blind Spots (not verified): ${blindSpots.slice(0, 3).join(" · ")}`;
      outEl.appendChild(bsBox);
    }
  }

  function initV2EarlyPromptAudit() {
    document.querySelectorAll(".v2-resolve-decisions-btn").forEach((resolveBtn) => {
      if (resolveBtn.dataset.resolveBound) return;
      resolveBtn.dataset.resolveBound = "1";
      resolveBtn.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) {
          alert("Pick or save a book in Step 01 first.");
          return;
        }
        const uiStep = Number(resolveBtn.getAttribute("data-resolve-step") || 6);
        const reportStep = _v2AuditReportStep(uiStep);
        const outEl = $(`v2EarlyAuditOut${uiStep}`) || $(`v2EarlyAuditOut${reportStep}`);
        window._v2EarlyAuditCache = window._v2EarlyAuditCache || {};
        const cacheKey = `${slug}:${reportStep}`;
        let rep = window._v2EarlyAuditCache[cacheKey];
        if (!rep) {
          const origLbl = resolveBtn.textContent;
          resolveBtn.disabled = true;
          resolveBtn.textContent = "⏳ Loading Audit…";
          try {
            const saved = await callApi(`/api/v2_early_prompt_audit?project=${encodeURIComponent(slug)}`);
            const stepsMap = (saved && saved.steps) || {};
            Object.entries(stepsMap).forEach(([k, v]) => {
              if (v && typeof v === "object") {
                window._v2EarlyAuditCache[`${slug}:${k}`] = v;
                updateResolveBtnCount(Number(k), v);
              }
            });
            rep = stepsMap[String(reportStep)] || null;
            if (rep && outEl) renderV2EarlyAuditPanel(uiStep, outEl, rep);
          } catch (err) {
            if (outEl) {
              outEl.classList.remove("hidden");
              outEl.style.borderColor = "#ef4444";
              outEl.textContent = `Could not load audit results: ${err.message || err}`;
            }
            resolveBtn.disabled = false;
            resolveBtn.textContent = origLbl;
            return;
          }
          resolveBtn.disabled = false;
          updateResolveBtnCount(uiStep, rep);
        }

        if (!rep) {
          if (outEl) {
            outEl.classList.remove("hidden");
            outEl.style.borderColor = "#38bdf8";
            outEl.textContent = `No Step ${String(uiStep).padStart(2, "0")} audit results found yet — run the Audit button first.`;
          }
          return;
        }
        const opened = openV2AuditDecisionModal(uiStep, rep, 0);
        if (!opened && outEl) {
          renderV2EarlyAuditPanel(uiStep, outEl, rep);
          const note = document.createElement("div");
          note.style.cssText = "margin-top:6px;color:#22c55e;font-weight:600;";
          note.textContent = `✓ No [Needs Decision] findings remain in Step ${String(uiStep).padStart(2, "0")}.`;
          outEl.appendChild(note);
        }
      });
    });

    document.querySelectorAll(".v2-early-audit-btn").forEach((btn) => {
      if (btn.dataset.auditBound) return;
      btn.dataset.auditBound = "1";
      btn.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) {
          alert("Pick or save a book in Step 01 first.");
          return;
        }
        const stepNum = Number(btn.getAttribute("data-audit-step") || 0);
        const outEl = $(`v2EarlyAuditOut${stepNum}`);
        const origLabel = btn.textContent;
        btn.disabled = true;
        btn.textContent = "⏳ Auditing…";
        if (outEl) {
          outEl.classList.remove("hidden");
          outEl.style.borderColor = "#f59e0b";
          outEl.textContent = `Running AI prompt continuity audit for Step ${String(stepNum).padStart(2, "0")}…`;
        }
        try {
          const payload = { project: slug, step: stepNum, use_llm: true, auto_apply: true, record_bidirectional: true };
          if (stepNum === 13 && v2ShotScenes[v2ShotActiveSceneIdx]) {
            payload.scene = v2ShotScenes[v2ShotActiveSceneIdx].id || "";
          }
          const res = await _v2AuditWithLog(outEl || btn.closest(".step-panel"),
            `Step ${String(stepNum).padStart(2, "0")} audit`,
            (runId) => callApi("/api/v2_early_prompt_audit", { ...payload, audit_run: runId }));
          window._v2EarlyAuditCache = window._v2EarlyAuditCache || {};
          window._v2EarlyAuditCache[`${slug}:${stepNum}`] = res;
          updateResolveBtnCount(stepNum, res);
          if (outEl) {
            renderV2EarlyAuditPanel(stepNum, outEl, res);
          }
          if (stepNum === 13) {
            await loadV2ShotList();
            if (typeof loadV2Keyframes === "function") await loadV2Keyframes();
          }
          else if (stepNum === 11) {
            if (typeof loadV2Turnarounds === "function") await loadV2Turnarounds({ skipAutoAudit: true });
            if (_v2GetPendingDecisions(res).length > 0) openV2AuditDecisionModal(11, res, 0);
          }
          else if (stepNum === 8 && typeof loadV2Continuity === "function") await loadV2Continuity();
          else if (stepNum === 6 && typeof loadV2Screenplay === "function") await loadV2Screenplay();
          else if (stepNum === 5 && typeof loadV2StoryBreakdown === "function") await loadV2StoryBreakdown();
          else if (stepNum === 4 && typeof loadV2Scope === "function") await loadV2Scope();
          else if (stepNum === 3 && typeof loadV2Coverage === "function") await loadV2Coverage();
        } catch (err) {
          if (outEl) {
            outEl.classList.remove("hidden");
            outEl.style.borderColor = "#ef4444";
            outEl.textContent = `Audit failed: ${err.message || err}`;
          }
        } finally {
          btn.disabled = false;
          btn.textContent = origLabel;
        }
      });
    });
  }

  // ===== STEP 15: VOICE CASTING & DIALECTS =====
  const KOKORO_VOICES = [
    ["am_puck", "am_puck (US Male · Youthful / Energetic)"],
    ["am_michael", "am_michael (US Male · Calm)"],
    ["am_adam", "am_adam (US Male · Warm)"],
    ["am_echo", "am_echo (US Male · Clear)"],
    ["am_eric", "am_eric (US Male · Resonant)"],
    ["am_fenrir", "am_fenrir (US Male · Bold)"],
    ["am_liam", "am_liam (US Male · Natural)"],
    ["am_onyx", "am_onyx (US Male · Deep)"],
    ["am_santa", "am_santa (US Male · Storytelling / Jolly)"],
    ["af_heart", "af_heart (US Female · Expressive)"],
    ["af_bella", "af_bella (US Female · Warm)"],
    ["af_alloy", "af_alloy (US Female · Crisp)"],
    ["af_aoede", "af_aoede (US Female · Melodic)"],
    ["af_jessica", "af_jessica (US Female · Friendly)"],
    ["af_kore", "af_kore (US Female · Firm)"],
    ["af_nicole", "af_nicole (US Female · Gentle / Soft)"],
    ["af_nova", "af_nova (US Female · Bright)"],
    ["af_river", "af_river (US Female · Calm)"],
    ["af_sarah", "af_sarah (US Female · Clear)"],
    ["af_sky", "af_sky (US Female · Light / Young)"],
    ["bm_fable", "bm_fable (UK Male · Expressive / Storytelling)"],
    ["bm_george", "bm_george (UK Male · Classic RP)"],
    ["bm_lewis", "bm_lewis (UK Male · Warm)"],
    ["bm_daniel", "bm_daniel (UK Male · Soft)"],
    ["bf_emma", "bf_emma (UK Female · Warm RP)"],
    ["bf_alice", "bf_alice (UK Female · Clear)"],
    ["bf_isabella", "bf_isabella (UK Female · Gentle)"],
    ["bf_lily", "bf_lily (UK Female · Bright)"],
  ];

  const GEMINI_VOICES = [
    ["Puck", "Puck — Upbeat, youthful & lively"],
    ["Zephyr", "Zephyr — Bright, airy & friendly"],
    ["Leda", "Leda — Youthful, light & clear"],
    ["Fenrir", "Fenrir — Excitable & energetic"],
    ["Aoede", "Aoede — Breezy & expressive"],
    ["Kore", "Kore — Firm, warm & steady"],
    ["Charon", "Charon — Deep & informative"],
    ["Orus", "Orus — Firm & grounded"],
    ["Callirrhoe", "Callirrhoe — Easy-going & relaxed"],
    ["Autonoe", "Autonoe — Bright & optimistic"],
    ["Enceladus", "Enceladus — Breathy & gentle"],
    ["Iapetus", "Iapetus — Clear & articulate"],
    ["Umbriel", "Umbriel — Easy-going & smooth"],
    ["Algieba", "Algieba — Smooth & warm"],
    ["Despina", "Despina — Smooth & poised"],
    ["Erinome", "Erinome — Clear & expressive"],
    ["Algenib", "Algenib — Gravelly & characterful"],
    ["Rasalgethi", "Rasalgethi — Informative & calm"],
    ["Laomedeia", "Laomedeia — Upbeat & cheerful"],
    ["Achernar", "Achernar — Soft & gentle"],
    ["Alnilam", "Alnilam — Firm & resonant"],
    ["Schedar", "Schedar — Even & steady"],
    ["Gacrux", "Gacrux — Mature & seasoned"],
    ["Pulcherrima", "Pulcherrima — Forward & lively"],
    ["Achird", "Achird — Friendly & approachable"],
    ["Zubenelgenubi", "Zubenelgenubi — Casual & conversational"],
    ["Vindemiatrix", "Vindemiatrix — Gentle & soothing"],
    ["Sadachbia", "Sadachbia — Lively & animated"],
    ["Sadaltager", "Sadaltager — Knowledgeable & warm"],
    ["Sulafat", "Sulafat — Warm & comforting"],
  ];

  async function loadV2VoiceCast() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const grid = $("v2VoiceGrid");
    const summaryEl = $("v2VoiceSummary");
    const badgeEl = $("v2VoiceBadge");

    if (!grid) return;

    if (!slug) {
      grid.textContent = "";
      if (summaryEl) summaryEl.textContent = "Pick or save a book in Step 01 first.";
      return;
    }

    if (summaryEl) summaryEl.textContent = `Loading all characters for "${slug}"…`;

    // 1. Load saved voice_cast.json
    let savedCast = {}, savedDialect = "american", savedMode = "dialogue";
    try {
      const vc = await callApi(`/api/v2_voice_cast?project=${encodeURIComponent(slug)}`);
      savedCast = (vc && vc.cast) || {};
      savedDialect = (vc && vc.dialect) || "american";
      savedMode = (vc && vc.mode) || "dialogue";
    } catch (e) {}

    // 2. Discover ALL characters from continuity_book, readin/coverage, screenplay, and savedCast
    const chars = new Map(); // lower -> { name, hint, defaultVoice }
    const addChar = (name, hint) => {
      const clean = String(name || "").trim();
      if (!clean) return;
      const key = clean.toLowerCase();
      if (!chars.has(key)) {
        const low = (clean + " " + (hint || "")).toLowerCase();
        const isFemale = /\b(mom|mother|woman|girl|she|her|female|queen|princess|aunt|sister)\b/.test(low);
        const isYoung = /\b(boy|kid|child|5-year|young|doll|toy|puck)\b/.test(low);
        let def = isFemale ? (savedDialect === "british" ? "bf_emma" : "af_bella")
          : isYoung ? (savedDialect === "british" ? "bm_fable" : "am_puck")
          : (savedDialect === "british" ? "bm_george" : "am_michael");
        chars.set(key, { name: clean, hint: hint || "", defaultVoice: def });
      }
    };

    try {
      const cb = await callApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
      ((cb && cb.book && cb.book.characters) || []).forEach(c => addChar(c.name, `${c.voice || ""} ${c.token || ""}`));
    } catch (e) {}
    try {
      const rd = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`);
      ((rd && rd.coverage && rd.coverage.characters) || []).forEach(c => addChar(c.name || c, `${c.role || ""} ${c.description || ""}`));
    } catch (e) {}
    try {
      const sp = await callApi(`/api/screenplay?project=${encodeURIComponent(slug)}`);
      ((sp && sp.scenes) || []).forEach(s => {
        ((s.screenplay && s.screenplay.elements) || []).forEach(el => {
          if (el && el.type === "dialogue" && el.character) addChar(el.character, "");
        });
      });
    } catch (e) {}
    Object.keys(savedCast).forEach(name => addChar(name, ""));

    const list = [...chars.values()].sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" })
    );
    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:#f59e0b">${list.length} character(s)</strong> · Active dialect: <strong style="color:#f8fafc">${savedDialect}</strong> (${savedMode} mode)`;
    }
    if (badgeEl) {
      badgeEl.textContent = `✓ ${list.length} Voices · ${savedDialect === "british" ? "British RP" : "American"}`;
    }

    const vcScrollY = window.scrollY || 0;
    const vcPrevH = grid.offsetHeight;
    if (vcPrevH > 0) grid.style.minHeight = vcPrevH + "px";
    grid.textContent = "";
    requestAnimationFrame(() => {
      window.scrollTo({ top: vcScrollY, behavior: "instant" });
      grid.style.minHeight = "";
    });

    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:#94a3b8;font-size:var(--text-sm);";
      empty.textContent = "No characters found yet. Run Step 08 (Continuity Book) or Step 10 (Cast) first.";
      grid.appendChild(empty);
      return;
    }

    // Rotate varied male/female defaults so characters sound distinct out of the box
    const malePool = savedDialect === "british" ? ["bm_fable", "bm_george", "bm_lewis", "bm_daniel"] : ["am_puck", "am_michael", "am_adam", "am_eric", "am_onyx"];
    const femPool = savedDialect === "british" ? ["bf_emma", "bf_alice", "bf_isabella", "bf_lily"] : ["af_bella", "af_sarah", "af_nicole", "af_heart"];
    let mIdx = 0, fIdx = 0;

    list.forEach(c => {
      // Find saved voice case-insensitively
      const savedKey = Object.keys(savedCast).find(k => k.toLowerCase() === c.name.toLowerCase());
      let assigned = savedKey ? savedCast[savedKey] : "";
      if (!assigned) {
        const isFem = c.defaultVoice.startsWith("af_") || c.defaultVoice.startsWith("bf_");
        assigned = isFem ? femPool[fIdx++ % femPool.length] : malePool[mIdx++ % malePool.length];
      }

      const card = document.createElement("div");
      card.className = "deliverable-card";

      const title = document.createElement("span");
      title.className = "deliverable-title";
      title.textContent = c.name.toUpperCase();
      card.appendChild(title);

      const desc = document.createElement("p");
      desc.className = "deliverable-desc";
      desc.textContent = c.hint || "Spoken dialogue voice assignment";
      card.appendChild(desc);

      const row = document.createElement("div");
      row.style.cssText = "display:flex;gap:8px;margin-top:6px;";
      const sel = document.createElement("select");
      sel.className = "v2-voice-select";
      sel.dataset.speaker = c.name;
      sel.style.cssText = "padding:6px;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:4px;flex:1;font-size:var(--text-xs);";
      KOKORO_VOICES.forEach(([vid, vlabel]) => {
        const opt = document.createElement("option");
        opt.value = vid;
        opt.textContent = vlabel;
        if (vid === assigned) opt.selected = true;
        sel.appendChild(opt);
      });
      row.appendChild(sel);
      card.appendChild(row);
      grid.appendChild(card);
    });
  }

  function initV2VoiceCast() {
    const btnSave = $("bV2VoiceSave");
    const btnReload = $("bV2VoiceReload");
    if (btnReload) btnReload.addEventListener("click", () => loadV2VoiceCast());
    if (btnSave) {
      btnSave.addEventListener("click", () => {
        triggerAudioRedo("dialogue", null, null, collectV2VoiceCast());
      });
    }
    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 15) loadV2VoiceCast();
      });
    }
  }

  // ===== STEP 16: SPOKEN DIALOGUE DELIVERY =====
  let v2DialogueState = { project: "", lines: [], scenes: [], dialect: "american", activeScene: "ALL", engine: "gemini-tts", engines: {}, baselines: {}, profiles: {} };

  function normVoiceChar(name) {
    return String(name || "").replace(/\s*\([^)]*\)\s*/g, " ").trim().toLowerCase();
  }

  function sameVoiceCharacter(a, b) {
    const la = String(a || "").trim().toLowerCase();
    const lb = String(b || "").trim().toLowerCase();
    return Boolean(la && lb && (la === lb || normVoiceChar(la) === normVoiceChar(lb)));
  }

  function applyVoiceProfileInMemory(character, prof) {
    if (!character || !prof) return 0;
    let count = 0;
    v2DialogueState.profiles = v2DialogueState.profiles || {};
    v2DialogueState.profiles[character] = { ...(v2DialogueState.profiles[character] || {}), ...prof };
    (v2DialogueState.lines || []).forEach(l => {
      if (!sameVoiceCharacter(l.character, character)) return;
      if (prof.gemini_voice !== undefined && prof.gemini_voice !== null) l.gemini_voice = prof.gemini_voice;
      if (prof.kokoro_voice !== undefined && prof.kokoro_voice !== null) {
        l.kokoro_voice = prof.kokoro_voice;
        if (prof.kokoro_voice) l.voice = prof.kokoro_voice;
      }
      if (prof.kokoro_blend !== undefined && prof.kokoro_blend !== null) l.kokoro_blend = prof.kokoro_blend;
      if (prof.macos_voice !== undefined && prof.macos_voice !== null) l.macos_voice = prof.macos_voice;
      if (prof.persona !== undefined && prof.persona !== null) l.persona = prof.persona;
      if (prof.speed !== undefined && prof.speed !== null && Number.isFinite(Number(prof.speed))) {
        l.speed = Number(prof.speed);
      }
      count += 1;
    });
    return count;
  }

  function getCharacterBaseline(character) {
    const b = v2DialogueState.baselines || {};
    const k = Object.keys(b).find(x => sameVoiceCharacter(x, character));
    return k ? b[k] : null;
  }

  function renderV2DialogueBaselines() {
    const bar = $("v2DialogueBaselines");
    if (!bar) return;
    bar.innerHTML = "";

    const chars = [...new Set((v2DialogueState.lines || []).map(l => l.character).filter(Boolean))];
    if (!chars.length) return;

    const lbl = document.createElement("span");
    lbl.style.cssText = "font-size:var(--text-xs);color:#94a3b8;font-weight:600";
    lbl.textContent = "🎯 Character Voice Baselines:";
    bar.appendChild(lbl);

    chars.forEach(ch => {
      const base = getCharacterBaseline(ch);
      const pill = document.createElement("div");
      pill.style.cssText = "display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border-radius:6px;font-size:var(--text-xs);border:1px solid " + (base ? "#f59e0b" : "#334155") + ";background:" + (base ? "rgba(245,158,11,0.12)" : "#0f172a");

      const nameEl = document.createElement("span");
      nameEl.style.color = base ? "#fde68a" : "#cbd5e1";
      const libTag = (base && base.saved_to_library) ? " · 📚 Saved for Future Films" : "";
      nameEl.textContent = base ? `${ch.toUpperCase()} (${base.source}${libTag})` : `${ch.toUpperCase()}: none`;
      pill.appendChild(nameEl);

      if (base && base.audio_url) {
        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "btn btn--ghost";
        playBtn.style.cssText = "padding:1px 6px;font-size:11px";
        playBtn.textContent = "▶";
        playBtn.title = "Play baseline reference clip";
        playBtn.addEventListener("click", () => {
          const a = new Audio(base.audio_url + (base.audio_url.includes("?") ? "&" : "?") + "t=" + Date.now());
          a.play().catch(() => {});
        });
        pill.appendChild(playBtn);

        const clearBtn = document.createElement("button");
        clearBtn.type = "button";
        clearBtn.className = "btn btn--ghost";
        clearBtn.style.cssText = "padding:1px 5px;font-size:11px;color:#f87171";
        clearBtn.textContent = "✕";
        clearBtn.title = "Clear baseline for " + ch;
        clearBtn.addEventListener("click", async () => {
          try {
            await callApi("/api/v2_voice_baseline_set", { project: v2DialogueState.project, character: ch, clear: true });
            Object.keys(v2DialogueState.baselines).forEach(k => {
              if (k.toLowerCase() === ch.toLowerCase()) delete v2DialogueState.baselines[k];
            });
            renderV2DialogueBaselines();
            renderV2DialogueList();
            setV2DialogueStatus(`Cleared voice baseline for ${ch}.`);
          } catch (err) {
            setV2DialogueStatus("Could not clear baseline: " + (err.message || err), true);
          }
        });
        pill.appendChild(clearBtn);
      }

      const upIn = document.createElement("input");
      upIn.type = "file";
      upIn.accept = "audio/*";
      upIn.style.display = "none";
      upIn.addEventListener("change", () => {
        const f = upIn.files && upIn.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          setV2DialogueStatus(`Uploading baseline clip for ${ch}…`);
          try {
            const res = await callApi("/api/v2_voice_baseline_set", {
              project: v2DialogueState.project,
              character: ch,
              filename: f.name,
              audio_base64: reader.result,
            });
            v2DialogueState.baselines[ch] = res.baseline;
            if (res.profile) applyVoiceProfileInMemory(ch, res.profile);
            renderV2DialogueBaselines();
            renderV2DialogueList();
            setV2DialogueStatus(`✓ Locked "${f.name}" as ${ch}'s voice baseline and synced profile across ${res.updated_lines || 0} line(s).`);
          } catch (err) {
            setV2DialogueStatus("Upload failed: " + (err.message || err), true);
          }
        };
        reader.readAsDataURL(f);
      });

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "btn btn--ghost";
      upBtn.style.cssText = "padding:1px 6px;font-size:11px";
      upBtn.textContent = base ? "⬆ Replace" : "⬆ Upload Clip";
      upBtn.title = "Upload a 5-15s voice sample clip as baseline for " + ch;
      upBtn.addEventListener("click", () => upIn.click());
      pill.appendChild(upBtn);
      pill.appendChild(upIn);
      bar.appendChild(pill);
    });
  }

  function renderV2DialogueEngineUI() {
    const active = v2DialogueState.engine || (v2SelectedHardware === "computer" ? "kokoro" : "gemini-tts");
    const eng = v2DialogueState.engines || {};
    const bGem = $("v2DlgEngBadgeGemini");
    const bKok = $("v2DlgEngBadgeKokoro");
    const bMac = $("v2DlgEngBadgeMacos");
    if (bGem) {
      bGem.textContent = eng.gemini_tts ? "✓ Ready (Studio Final)" : "Needs API Key";
      bGem.className = "status-badge " + (eng.gemini_tts ? "status-badge--synced" : "");
    }
    if (bKok) {
      bKok.textContent = eng.kokoro ? "✓ Installed" : "Not Installed";
      bKok.className = "status-badge " + (eng.kokoro ? "status-badge--synced" : "");
    }
    const btnInstKok = $("bV2InstallKokoro");
    if (btnInstKok) {
      btnInstKok.style.display = eng.kokoro ? "none" : "block";
    }
    if (bMac) {
      bMac.textContent = eng.macos_say ? "✓ Ready (Scratch)" : "Unavailable";
      bMac.className = "status-badge " + (eng.macos_say ? "status-badge--synced" : "");
    }
    const bIdx = $("v2DlgEngBadgeIndexTts");
    if (bIdx) {
      bIdx.textContent = eng.indextts2 ? "✓ Found (Local Clone)" : "Not Found";
      bIdx.className = "status-badge " + (eng.indextts2 ? "status-badge--synced" : "");
    }
    document.querySelectorAll("#v2DialogueEngineBar .v2-dlg-engine-card").forEach(card => {
      const isSel = card.dataset.engine === active;
      card.setAttribute("aria-pressed", isSel ? "true" : "false");
      card.style.borderColor = isSel ? "#f59e0b" : "";
      card.style.boxShadow = isSel ? "0 0 0 1px rgba(245,158,11,0.5)" : "";
      card.style.background = isSel ? "rgba(245,158,11,0.08)" : "";
    });
  }

  async function selectV2DialogueEngine(engine, persist = true) {
    v2DialogueState.engine = engine;
    renderV2DialogueEngineUI();
    renderV2DialogueList();
    const labels = {
      "gemini-tts": "✨ Gemini Neural TTS (30 Studio Voices + Persona)",
      "kokoro": "🎙️ Kokoro-82M Local Neural (28 Voices + Blending)",
      "macos-say": "⚡ Fast Scratch Preview (All Installed macOS Voices)",
      "indextts2": "🎭 IndexTTS 2 Local Clone (each character's baseline WAV + line emotion)",
    };
    setV2DialogueStatus(`Selected engine: ${labels[engine] || engine}. Voice menus updated below.`);
    if (persist && v2DialogueState.project) {
      try {
        await callApi("/api/v2_dialogue_save", { project: v2DialogueState.project, engine });
      } catch (e) {}
    }
  }

  function setV2DialogueStatus(msg, isErr) {
    const st = $("v2DialogueStatus");
    if (!st) return;
    st.textContent = msg || "";
    st.style.color = isErr ? "#f87171" : "#34d399";
  }

  function defaultGeminiForKokoro(kVoice) {
    const v = String(kVoice || "").toLowerCase();
    const map = {
      am_puck: "Puck", am_michael: "Charon", am_adam: "Fenrir", am_eric: "Orus", am_onyx: "Charon",
      bm_fable: "Puck", bm_george: "Charon", bm_lewis: "Orus", bm_daniel: "Fenrir",
      af_bella: "Aoede", af_sarah: "Kore", af_nicole: "Leda", af_heart: "Zephyr",
      bf_emma: "Aoede", bf_alice: "Kore", bf_isabella: "Leda", bf_lily: "Zephyr",
    };
    if (map[v]) return map[v];
    return (v.startsWith("af_") || v.startsWith("bf_")) ? "Aoede" : "Puck";
  }

  function extractCardPayload(card, line) {
    const eng = v2DialogueState.engine || "gemini-tts";
    const text = (card.querySelector(".v2-dlg-text")?.value || "").trim();
    const pickedVoice = card.querySelector(".v2-dlg-voice")?.value || "";
    const blend = card.querySelector(".v2-dlg-blend")?.value || "";
    const persona = (card.querySelector(".v2-dlg-persona")?.value || "").trim();
    const emotion = card.querySelector(".v2-dlg-emotion")?.value || "natural";
    const speed = parseFloat(card.querySelector(".v2-dlg-speed")?.value || "1.0") || 1.0;
    const note = (card.querySelector(".v2-dlg-note")?.value || "").trim();

    const payload = {
      id: line.id,
      character: line.character || "",
      text,
      voice: eng === "kokoro" ? pickedVoice : (line.kokoro_voice || line.voice || "am_puck"),
      gemini_voice: eng === "gemini-tts" ? pickedVoice : (line.gemini_voice || defaultGeminiForKokoro(line.voice)),
      kokoro_voice: eng === "kokoro" ? pickedVoice : (line.kokoro_voice || line.voice || "am_puck"),
      kokoro_blend: eng === "kokoro" ? blend : (line.kokoro_blend || ""),
      macos_voice: eng === "macos-say" ? pickedVoice : (line.macos_voice || ""),
      persona,
      emotion,
      speed,
      note,
    };
    return payload;
  }

  function collectVisibleDialogueEdits() {
    const out = [];
    document.querySelectorAll("#v2DialogueList .v2-dlg-card").forEach(card => {
      const id = card.dataset.lineId;
      const line = v2DialogueState.lines.find(l => l.id === id);
      if (!id || !line) return;
      out.push(extractCardPayload(card, line));
    });
    return out;
  }

  async function renderV2DialogueLines(linesToRender, autoPlayId, triggerBtn) {
    const proj = v2DialogueState.project;
    if (!proj || !linesToRender.length) return;
    const engine = v2DialogueState.engine || "gemini-tts";
    const activeCards = linesToRender
      .map(l => document.querySelector(`#v2DialogueList .v2-dlg-card[data-line-id="${l.id}"]`))
      .filter(Boolean);
    const label = linesToRender.length === 1
      ? `Rendering ${linesToRender[0].id} via ${engine}…`
      : `Rendering ${linesToRender.length} dialogue lines via ${engine}…`;
    const stopBusy = startBusyFeedback(triggerBtn || null, activeCards, label);
    setV2DialogueStatus(label);
    try {
      await callApi("/api/v2_dialogue_save", { project: proj, engine, lines: linesToRender });
      const res = await callApi("/api/v2_dialogue_render", {
        project: proj,
        dialect: v2DialogueState.dialect || "american",
        engine,
        lines: linesToRender,
      });
      const rendered = res.rendered || [];
      const ts = Date.now();
      rendered.forEach(r => {
        const entry = v2DialogueState.lines.find(l => l.id === r.id);
        if (entry) {
          entry.has_audio = true;
          entry.audio_url = r.audio_url + "?t=" + ts;
        }
        const edited = linesToRender.find(x => x.id === r.id);
        if (entry && edited) {
          Object.assign(entry, edited);
        }
      });
      renderV2DialogueList();
      const failed = res.failed || [];
      if (failed.length) {
        setV2DialogueStatus(`Rendered ${rendered.length} line${rendered.length === 1 ? "" : "s"}; ${failed.length} failed (${failed.map(f => f.id).join(", ")}): ${failed[0].error}`, true);
      } else {
        setV2DialogueStatus(`✓ Rendered ${rendered.length} line${rendered.length === 1 ? "" : "s"} (${res.engine || engine})`);
      }
      if (autoPlayId) {
        const audioEl = document.querySelector(`#v2DialogueList .v2-dlg-card[data-line-id="${autoPlayId}"] audio`);
        if (audioEl) {
          audioEl.currentTime = 0;
          audioEl.play().catch(() => {});
        }
      }
    } catch (e) {
      setV2DialogueStatus("Render failed: " + (e.message || e), true);
    } finally {
      stopBusy();
    }
  }

  function renderV2DialogueScenes() {
    const bar = $("v2DialogueScenes");
    if (!bar) return;
    preserveHorizontalScroll(bar, () => {
      bar.innerHTML = "";
      const scenes = v2DialogueState.scenes || [];
      const allBtn = document.createElement("button");
      allBtn.type = "button";
      allBtn.className = "btn " + (v2DialogueState.activeScene === "ALL" ? "btn--primary" : "btn--ghost");
      allBtn.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
      allBtn.textContent = `All Scenes (${v2DialogueState.lines.length} lines)`;
      allBtn.addEventListener("click", () => {
        v2DialogueState.activeScene = "ALL";
        renderV2DialogueScenes();
        renderV2DialogueList();
      });
      bar.appendChild(allBtn);

      scenes.forEach(sc => {
        const count = v2DialogueState.lines.filter(l => l.scene === sc).length;
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn " + (v2DialogueState.activeScene === sc ? "btn--primary" : "btn--ghost");
        b.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
        b.textContent = `${sc} (${count})`;
        b.addEventListener("click", () => {
          v2DialogueState.activeScene = sc;
          renderV2DialogueScenes();
          renderV2DialogueList();
        });
        bar.appendChild(b);
      });
    });
  }

  function renderV2DialogueList() {
    const list = $("v2DialogueList");
    const summary = $("v2DialogueSummary");
    const badge = $("v2DialogueBadge");
    if (!list) return;
    const savedX = window.scrollX || 0;
    const savedY = window.scrollY || 0;
    const prevH = list.offsetHeight;
    if (prevH > 0) list.style.minHeight = prevH + "px";
    list.innerHTML = "";

    const eng = v2DialogueState.engine || "gemini-tts";
    const filtered = v2DialogueState.activeScene === "ALL"
      ? v2DialogueState.lines
      : v2DialogueState.lines.filter(l => l.scene === v2DialogueState.activeScene);

    const renderedCount = v2DialogueState.lines.filter(l => l.has_audio).length;
    if (summary) {
      summary.textContent = v2DialogueState.lines.length
        ? `${v2DialogueState.lines.length} spoken dialogue lines across ${v2DialogueState.scenes.length} scenes · ${renderedCount} rendered`
        : "No spoken dialogue lines found in screenplay yet. Complete Step 06 (Screenplay) first.";
    }
    if (badge) {
      badge.textContent = renderedCount > 0 ? `✓ ${renderedCount}/${v2DialogueState.lines.length} Rendered` : `${v2DialogueState.lines.length} Lines Ready`;
    }

    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "color:#94a3b8;grid-column:1 / -1";
      empty.textContent = "No dialogue lines in this selection.";
      list.appendChild(empty);
      return;
    }

    const macVoices = (v2DialogueState.macos_voices && v2DialogueState.macos_voices.length)
      ? v2DialogueState.macos_voices.map(v => [v.id, v.label])
      : [["Samantha", "Samantha (en_US)"], ["Alex", "Alex (en_US)"], ["Daniel", "Daniel (en_GB)"], ["Serena", "Serena (en_GB)"], ["Fred", "Fred (en_US)"]];

    filtered.forEach(line => {
      const card = document.createElement("div");
      card.className = "direct-story-card v2-dlg-card";
      card.dataset.lineId = line.id;
      card.style.cssText = "display:flex;flex-direction:column;gap:8px;height:100%;min-width:0;box-sizing:border-box;padding:12px";

      // Header row
      const hdr = document.createElement("div");
      hdr.style.cssText = "display:flex;flex-direction:column;gap:6px";
      const left = document.createElement("div");
      left.style.cssText = "display:flex;align-items:center;flex-wrap:wrap;gap:6px";
      const strong = document.createElement("strong");
      strong.style.color = "#f59e0b";
      strong.textContent = `${line.id} · ${line.character.toUpperCase()}`;
      left.appendChild(strong);
      if (line.heading) {
        const sub = document.createElement("span");
        sub.style.cssText = "color:#94a3b8;font-size:var(--text-xs)";
        sub.textContent = line.heading;
        left.appendChild(sub);
      }
      const charBase = getCharacterBaseline(line.character);
      if (charBase && charBase.audio_url) {
        const baseWrap = document.createElement("span");
        baseWrap.style.cssText = "display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;background:rgba(245,158,11,0.14);border:1px solid rgba(245,158,11,0.55);color:#fde68a;font-size:11px;font-weight:600";
        const baseTxt = document.createElement("span");
        baseTxt.textContent = `🎯 Baseline: ${charBase.source}${charBase.saved_to_library ? " · 📚 Library" : ""}`;
        baseWrap.appendChild(baseTxt);

        const btnPlayBase = document.createElement("button");
        btnPlayBase.type = "button";
        btnPlayBase.className = "btn btn--ghost";
        btnPlayBase.style.cssText = "padding:1px 6px;font-size:11px;color:#fde68a;border-color:rgba(245,158,11,0.4)";
        btnPlayBase.textContent = "▶ Play Baseline";
        btnPlayBase.title = `Play ${line.character}'s locked voice baseline (${charBase.source})`;
        btnPlayBase.addEventListener("click", () => {
          const url = charBase.audio_url + (charBase.audio_url.includes("?") ? "&" : "?") + "t=" + Date.now();
          const a = new Audio(url);
          a.play().catch(() => {});
        });
        baseWrap.appendChild(btnPlayBase);
        left.appendChild(baseWrap);
      }
      hdr.appendChild(left);

      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center";

      const btnPlay = document.createElement("button");
      btnPlay.type = "button";
      btnPlay.className = "btn btn--primary";
      btnPlay.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
      btnPlay.textContent = line.has_audio ? "▶ Play Line" : "▶ Render & Play";
      btnPlay.addEventListener("click", async () => {
        const existingAudio = card.querySelector("audio");
        const p = extractCardPayload(card, line);
        const curVoiceForEng = eng === "gemini-tts" ? (line.gemini_voice || defaultGeminiForKokoro(line.voice))
          : eng === "kokoro" ? (line.kokoro_voice || line.voice)
          : eng === "indextts2" ? "baseline" : (line.macos_voice || "");
        const picked = card.querySelector(".v2-dlg-voice")?.value || "";
        const changed = p.text !== line.text || picked !== curVoiceForEng || p.persona !== (line.persona || "") || p.kokoro_blend !== (line.kokoro_blend || "") || Math.abs(p.speed - (line.speed || 1.0)) > 0.01;
        if (existingAudio && line.has_audio && !changed) {
          existingAudio.currentTime = 0;
          existingAudio.play().catch(() => {});
          return;
        }
        await renderV2DialogueLines([p], line.id);
      });

      const btnRedo = document.createElement("button");
      btnRedo.type = "button";
      btnRedo.className = "btn btn--ghost";
      btnRedo.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
      btnRedo.textContent = "↺ Redo Line";
      btnRedo.addEventListener("click", async () => {
        await renderV2DialogueLines([extractCardPayload(card, line)], line.id);
      });

      // Save voice profile for this character across ALL scenes (leaving per-scene tone alone!)
      const btnApplyAll = document.createElement("button");
      btnApplyAll.type = "button";
      btnApplyAll.className = "btn btn--secondary";
      btnApplyAll.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
      btnApplyAll.title = "Save this voice & persona for every scene spoken by " + line.character + " (leaves each scene's Tone untouched)";
      btnApplyAll.textContent = `📌 Save Voice for All ${line.character.toUpperCase()} Scenes`;
      btnApplyAll.addEventListener("click", async () => {
        const p = extractCardPayload(card, line);
        setV2DialogueStatus(`Applying ${line.character}'s voice profile across all scenes (preserving per-scene tones)…`);
        try {
          const res = await callApi("/api/v2_voice_profile_apply", {
            project: v2DialogueState.project,
            character: line.character,
            gemini_voice: p.gemini_voice,
... [truncated for diff preview]