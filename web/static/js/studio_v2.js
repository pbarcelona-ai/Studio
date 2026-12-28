// studio_v2.js - Studio v2 Architecture: 23-Step Guided Pipeline + Creative Workbench,
// Strict Top-to-Bottom Flow (Zero Cards Below Approve), Direct Story Input Saving,
// Audio Redo, Storyline Drift Sync, Chapter Editing in Flow, and Autopilot Model Recommendations.

(function () {
  "use strict";

  // ===== COMPLETE 23-STEP GUIDED FLOW (same list as scripts/studio_app/step_numbers.py) =====
  const V2_STEPS = [
    // Phase 1: Setup
    { num: 1, id: "ingest", name: "01 Ingest", title: "Story Ingest & Source", phase: 1, phaseName: "Setup" },
    { num: 2, id: "look", name: "02 Style", title: "Art Direction & Style Recipe", phase: 1, phaseName: "Setup" },
    { num: 3, id: "hardware", name: "03 Hardware", title: "Hardware & Where to Run", phase: 1, phaseName: "Setup" },

    // Phase 2: Story & Script
    { num: 4, id: "chapters", name: "04 Chapters", title: "Check & Split Chapters", phase: 2, phaseName: "Story & Script" },
    { num: 5, id: "coverage", name: "05 Coverage", title: "Coverage & Logline", phase: 2, phaseName: "Story & Script" },
    { num: 6, id: "format", name: "06 Scope", title: "Format & Runtime Scope", phase: 2, phaseName: "Story & Script" },
    { num: 7, id: "structure", name: "07 Outline", title: "Story Outline & Beat Sheet", phase: 2, phaseName: "Story & Script" },
    { num: 8, id: "screenplay", name: "08 Script", title: "Screenplay Editor", phase: 2, phaseName: "Story & Script" },

    // Phase 3: Cast & World
    { num: 9, id: "continuity", name: "09 Continuity", title: "Continuity & World Rules", phase: 3, phaseName: "Cast & World" },
    { num: 10, id: "props", name: "10 Props", title: "Visual Props & Dynamic Backdrops", phase: 3, phaseName: "Cast & World" },
    { num: 11, id: "cast", name: "11 Cast", title: "Cast & Characters", phase: 3, phaseName: "Cast & World" },
    { num: 12, id: "lookdev", name: "12 Turnaround", title: "Look Development & Turnarounds", phase: 3, phaseName: "Cast & World" },
    { num: 13, id: "locations", name: "13 Static Sets", title: "Static Sets", phase: 3, phaseName: "Cast & World" },

    // Phase 4: Camera
    { num: 14, id: "shots", name: "14 Shots", title: "Shot List & Cinematography", phase: 4, phaseName: "Camera" },

    // Phase 5: Audio & Voices
    { num: 15, id: "voices", name: "15 Voices", title: "Voice Casting & Dialects", phase: 5, phaseName: "Audio & Voices" },
    { num: 16, id: "dialogue", name: "16 Dialogue", title: "Spoken Dialogue Delivery", phase: 5, phaseName: "Audio & Voices" },
    { num: 17, id: "score", name: "17 Score & Foley", title: "Score & Foley Sound Design", phase: 5, phaseName: "Audio & Voices" },

    // Phase 6: Visuals & Motion
    { num: 18, id: "keyframes", name: "18 Keyframes", title: "Storyboard Keyframes", phase: 6, phaseName: "Visuals & Motion" },
    { num: 19, id: "video", name: "19 Video", title: "Motion & Video Synthesis", phase: 6, phaseName: "Visuals & Motion" },
    { num: 20, id: "polish", name: "20 Polish", title: "Lip-Sync & Polish", phase: 6, phaseName: "Visuals & Motion" },

    // Phase 7: Post & Premiere
    { num: 21, id: "timeline", name: "21 Timeline", title: "Sequence Timeline Assembly", phase: 7, phaseName: "Post & Premiere" },
    { num: 22, id: "mix", name: "22 Audio Mix", title: "Stem Audio Mix", phase: 7, phaseName: "Post & Premiere" },
    { num: 23, id: "premiere", name: "23 Premiere", title: "Premiere & Export", phase: 7, phaseName: "Post & Premiere" },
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
      backdrop.style.cssText = "position:fixed;inset:0;background:color-mix(in srgb, var(--c-sunk) 78%, transparent);backdrop-filter:blur(4px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";

      const box = document.createElement("div");
      box.style.cssText = "background:var(--c-field);border:1px solid var(--c-line);border-radius:12px;max-width:460px;width:100%;padding:20px;box-shadow:0 20px 50px rgba(0,0,0,0.6);color:var(--c-strong);";

      const h = document.createElement("h3");
      h.style.cssText = "margin:0 0 8px;font-size:16px;color:var(--c-tungsten);";
      h.textContent = title;

      const p = document.createElement("p");
      p.style.cssText = "margin:0 0 18px;font-size:13px;line-height:1.5;color:var(--c-text);white-space:pre-line;";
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

  // ===== LIVE INLINE AI JOB PROGRESS WIDGET (REUSABLE ACROSS STEPS 05, 07, 02, 13, 14) =====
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
          <button type="button" class="btn btn--ghost v2-job-stop" style="padding:2px 8px;font-size:11px;color:var(--c-red)">⏹ Stop</button>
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
    if (stepNum === 5) {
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
    if (stepNum === 7) {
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
    if (stepNum === 9) {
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
    if (stepNum === 13) {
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
    if (stepNum === 14) {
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

  // ===== WORKFLOW SYNC QUEUE (later steps waiting for a look after an earlier step changed) =====
  let v2WorkflowState = { project: "", queue: { active: false, items: [] } };
  let v2FurthestStep = 1;

  // Map every Studio tool/edit endpoint to its owning step so running tools or making edits
  // updates the sync queue and the step bar.
  const V2_API_WORKFLOW_MAP = [
    [/\/api\/save_story|\/api\/v2_ingest_book/, { step: 1, label: "Updated story source", isEdit: true }],
    [/\/api\/chapters_save|\/api\/chapter_shots/, { step: 4, label: "Updated chapters", isEdit: true }],
    [/\/api\/readin|\/api\/read_it_in|\/api\/v2_coverage_save/, { step: 5, label: "Updated coverage", isEdit: true }],
    [/\/api\/v2_scope_save/, { step: 6, label: "Updated format & runtime scope", isEdit: true }],
    [/\/api\/v2_beats_save|\/api\/v2_story_breakdown|\/api\/adaptation/, { step: 7, label: "Updated story structure & beats", isEdit: true }],
    [/\/api\/v2_screenplay_save|\/api\/screenplay|\/api\/v2_humanize_script/, { step: 8, label: "Updated screenplay", isEdit: true }],
    [/\/api\/v2_continuity_save|\/api\/continuity_book|\/api\/continuity_bootstrap|\/api\/continuity_edit|\/api\/continuity_approve|\/api\/project_rules/, { step: 9, label: "Updated continuity book", isEdit: true }],
    [/\/api\/characters(?:\?|$)|\/api\/cast_lock|\/api\/v2_cast_save|\/api\/v2_cast_delete|\/api\/v2_character_ref_upload|\/api\/v2_character_identity_link|\/api\/character_links|\/api\/v2_wardrobe_states_save|\/api\/v2_wardrobe_save|\/api\/character_token/, { step: 11, label: "Updated cast / wardrobe", isEdit: true }],
    [/\/api\/global_params|\/api\/v2_style_apply/, { step: 2, label: "Updated visual style recipe", isEdit: true }],
    [/\/api\/v2_turnaround_render|\/api\/v2_turnaround_sheet|\/api\/v2_turnaround_restyle/, { step: 12, label: "Updated character turnaround", isEdit: true }],
    [/\/api\/v2_set_render|\/api\/v2_set_ref_upload|\/api\/v2_set_baseline|\/api\/v2_set_analyze_sync|\/api\/v2_set_save|\/api\/v2_set_view_save|\/api\/v2_set_angle|\/api\/v2_set_order/, { step: 13, label: "Updated location / set plate", isEdit: true }],
    [/\/api\/shot_list|\/api\/shot_list_approve|\/api\/shot_edit|\/api\/v2_shots_save|\/api\/v2_shot_continuity_audit/, { step: 14, label: "Updated shot list", isEdit: true }],
    [/\/api\/v2_voice_cast_save|\/api\/redo_audio|\/api\/v2_voice_profile_apply/, { step: 15, label: "Updated voice casting", isEdit: true }],
    [/\/api\/v2_dialogue_render|\/api\/v2_dialogue_upload|\/api\/v2_dialogue_save|\/api\/v2_voice_baseline_set/, { step: 16, label: "Updated spoken dialogue", isEdit: true }],
    [/\/api\/v2_sound_design_render|\/api\/v2_sound_design_save|\/api\/v2_sound_preset_save|\/api\/v2_sound_sfx_propagate/, { step: 17, label: "Updated score / foley SFX", isEdit: true }],
    [/\/api\/v2_keyframe_render|\/api\/v2_keyframe_sync_prompts|\/api\/v2_keyframe_clone_edit|\/api\/v2_keyframe_mask_inpaint|\/api\/v2_keyframe_angle_shift|\/api\/v2_keyframe_hybrid_pass|\/api\/v2_keyframe_edit/, { step: 18, label: "Updated storyboard keyframe", isEdit: true }],
    [/\/api\/v2_video_render|\/api\/v2_local_video_render|\/api\/gemini_omni_generate/, { step: 19, label: "Updated video clip", isEdit: true }],
    [/\/api\/v2_postprod_save|\/api\/v2_editing_style_analyze|\/api\/v2_code_drawn_render/, { step: 21, label: "Updated timeline sequence", isEdit: false }],
    [/\/api\/v2_audio_mix_render|\/api\/v2_lufs_normalize/, { step: 22, label: "Updated audio stem mix", isEdit: true }],
    [/\/api\/v2_export_make/, { step: 23, label: "Exported premiere video", isEdit: false }],
  ];

  function _activeBookSlug() {
    const selProj = $("proj");
    return (selProj && selProj.value) ? selProj.value.trim() : (activeProject || "");
  }

  // Later steps still waiting in the sync queue light up in the step bar (never a step behind the current one).
  function renderV2SyncPills() {
    document.querySelectorAll(".step-pill.v2-needs-attention").forEach(p => p.classList.remove("v2-needs-attention"));
    const q = (v2WorkflowState && v2WorkflowState.queue) || { active: false, items: [] };
    if (!q.active) return;
    (Array.isArray(q.items) ? q.items : []).forEach(it => {
      if (!it || it.status === "done" || Number(it.step) < currentStep) return;
      const pill = document.querySelector(`.step-pill[data-step="${it.step}"]`);
      if (pill) pill.classList.add("v2-needs-attention");
    });
  }

  async function loadV2WorkflowSync(slugOverride = "") {
    const slug = slugOverride || _activeBookSlug();
    if (!slug) {
      v2WorkflowState = { project: "", queue: { active: false, items: [] } };
      renderV2SyncPills();
      return;
    }
    try {
      const res = await rawCallApi(`/api/v2_workflow_sync?project=${encodeURIComponent(slug)}&current_step=${currentStep}`);
      v2WorkflowState = {
        project: slug,
        queue: (res && res.queue) || { active: false, items: [] },
      };
      renderV2SyncPills();
    } catch (e) {}
  }

  async function v2WorkflowRecordModification(slug, stepNum, summary, { originStep = null } = {}) {
    if (!slug || !stepNum) return null;
    try {
      const payload = {
        project: slug,
        action: "modify",
        step: stepNum,
        current_step: currentStep,
        summary: summary || `Modified Step ${String(stepNum).padStart(2, "0")}`,
        origin_step: originStep || Math.max(v2FurthestStep, currentStep, stepNum),
      };
      const res = await rawCallApi("/api/v2_workflow_sync_event", payload);
      if (res && res.queue) {
        v2WorkflowState = { project: slug, queue: res.queue };
        renderV2SyncPills();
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
        v2WorkflowState = { project: slug, queue: res.queue };
        renderV2SyncPills();
      }
    } catch (e) {}
  }

  // Approve & Next is when this step's changes reach the later steps that use them (and this step
  // and every earlier step are done in the queue). Server: POST /api/v2_step_approved (upstream_policy_routes.py).
  async function approveV2StepForward(slug, stepNum) {
    try {
      const res = await rawCallApi("/api/v2_step_approved", { project: slug, step: stepNum });
      if (res && res.queue) v2WorkflowState = { project: slug, queue: res.queue };
      _showV2SyncToast({ updated_steps: (res && res.updated_steps) || [], preserved: (res && res.preserved) || [],
                         held_back: (res && res.held_back) || [] });
      if (window.V2StepLock) window.V2StepLock.refresh();
      if (res && res.note) alert(`Step ${String(stepNum).padStart(2, "0")} is locked, but it is not ready for the shots yet: ${res.note}`);
      return res;
    } catch (e) {
      alert(`Step ${String(stepNum).padStart(2, "0")} could not be approved: ${e.message || e}`);
      return null;
    }
  }

  window.v2ApproveStep = (stepNum) => approveV2StepForward(_activeBookSlug(), stepNum);     // step_lock.js

  async function handleV2ApproveNextClick() {
    const slug = _activeBookSlug();
    const approvedStep = currentStep;
    if (slug && !(await approveV2StepForward(slug, approvedStep))) return;
    activateStep(approvedStep + 1);
    renderV2SyncPills();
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
  // Earlier steps a later step did not change (a later step never rewrites an earlier one; upstream_policy.py)
  function _heldBackOf(res) {
    const out = [];
    [res, res && res.sync_report, res && res.vision_sync, res && res.sync, res && res.import_sync].forEach((o) => {
      (o && Array.isArray(o.held_back) ? o.held_back : []).forEach((t) => { if (t && !out.includes(t)) out.push(String(t)); });
    });
    return out;
  }

  // Changes to later steps that wait until this step is approved (upstream_policy.py "deferred")
  function _deferredOf(res) {
    const out = [];
    [res, res && res.sync_report, res && res.vision_sync, res && res.sync, res && res.import_sync].forEach((o) => {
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
      el.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:9999;max-width:440px;padding:10px 14px;border-radius:10px;background:var(--c-field);border:1px solid color-mix(in srgb, var(--c-ok) 55%, transparent);box-shadow:0 10px 28px rgba(0,0,0,0.45);color:var(--c-text);font-size:12px;line-height:1.45;transition:opacity 0.25s ease;";
      document.body.appendChild(el);
    }
    const parts = [];
    if (steps.length) parts.push(`<strong style="color:var(--c-ok)">🔄 Synced real-time:</strong> ${steps.join(" · ")}`);
    if (preserved.length) parts.push(`<span style="color:var(--c-muted);font-size:11px">🔒 Preserved untouched: ${preserved.slice(0, 3).join(", ")}${preserved.length > 3 ? ` (+${preserved.length - 3} more)` : ""}</span>`);
    el.innerHTML = parts.join("<br>");
    if (held.length) {                       // text only: the notes name characters, sets and props
      if (parts.length) el.appendChild(document.createElement("br"));
      const h = document.createElement("span");
      h.style.cssText = "color:var(--c-tungsten);font-size:11px";
      h.textContent = `⏸ Left as they were: ${held.slice(0, 3).join(" · ")}${held.length > 3 ? ` (+${held.length - 3} more)` : ""}`;
      el.appendChild(h);
    }
    if (waiting.length) {                    // text only, like the notes above
      if (el.childNodes.length) el.appendChild(document.createElement("br"));
      const w = document.createElement("span");
      w.style.cssText = "color:var(--c-blue);font-size:11px";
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
        <strong style="font-size:11px;color:var(--c-blue)">🐛 Debug Payload</strong>
        <span class="v2-dbg-st status-badge" style="font-size:10px">Ready</span>
      </div>
      <div class="v2-dbg-ep" style="font-size:10px;color:var(--c-muted);font-family:monospace;word-break:break-all"></div>
      <textarea class="v2-dbg-ta" rows="8" spellcheck="false" data-no-field-memory aria-label="Exact generation payload JSON" style="width:100%;padding:6px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:5px;font-family:monospace;font-size:10.5px;line-height:1.35"></textarea>
      <div style="display:flex;gap:5px;flex-wrap:wrap">
        <button type="button" class="btn btn--primary v2-dbg-run" style="padding:3px 8px;font-size:10.5px">▶ Re-Generate from Edit</button>
        <button type="button" class="btn btn--secondary v2-dbg-srv" style="padding:3px 8px;font-size:10.5px" title="Show exact server-resolved prompt/negative/seed">🔄 Server Dispatch</button>
        <button type="button" class="btn btn--ghost v2-dbg-copy" style="padding:3px 8px;font-size:10.5px">📋</button>
      </div>
      <pre class="v2-dbg-srvbox" style="display:none;margin:0;padding:6px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:5px;font-size:10px;color:var(--c-muted);max-height:140px;overflow:auto;white-space:pre-wrap"></pre>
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
          // Cascade the edit to the later steps that use it (they follow on Approve & Next)
          rawCallApi("/api/v2_step_sync", {
            project: slugForWf,
            step: meta.step,
            force: false,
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
            v2WorkflowRecordModification(slugForWf, meta.step, meta.label);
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
          const o = await v2WriterForStep(1);
          const res = await callApi("/api/build_story_prompt", {
            format: ($("spbFormat")?.value || "Short Film"),
            genre: ($("spbGenre")?.value || "Drama"),
            tone: ($("spbTone")?.value || "Cinematic & Grounded"),
            length: ($("spbLength")?.selectedOptions?.[0]?.textContent || $("spbLength")?.value || "Short Film (5 min)"),
            topic: ($("spbTopic")?.value || "").trim(),
            engine: o.engine || "local",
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

    // Step 01: a book or script (.pdf, .epub, .docx, .txt, .fdx, .fountain, .trelby) chosen or dropped here is uploaded
    // and read when Import is pressed (the drop zone says "Ready: press Import").
    const fileInput = $("file");
    const btnImport = $("bStep1Import");
    const importNote = $("step1ImportStatus");
    const setImportNote = (text, cls) => {
      if (importNote) { importNote.textContent = text; importNote.className = cls || "warn"; }
      if (statusMsg) {
        statusMsg.textContent = text;
        statusMsg.className = cls === "ok" ? "status-badge status-badge--synced"
          : cls === "err" ? "status-badge status-badge--drift" : "status-badge status-badge--working";
      }
    };
    if (fileInput && btnImport) {
      fileInput.addEventListener("change", () => {
        const f = fileInput.files && fileInput.files[0];
        btnImport.disabled = !f;
        if (f && importNote) {                                // emptied (after an import): keep the result message
          importNote.textContent = `Ready: ${f.name}. Press Import.`;
          importNote.className = "warn";
        }
      });
      btnImport.addEventListener("click", async () => {
        const f = fileInput.files && fileInput.files[0];
        if (!f) { setImportNote("Choose or drop a file above first.", "err"); return; }
        btnImport.disabled = true;
        const stopBusy = startBusyFeedback(btnImport, fileInput.closest(".card"), `Uploading & reading ${f.name}…`);
        setImportNote(`Uploading & reading ${f.name}…`);
        let imported = false;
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
          setImportNote(ing.kind === "script"
            ? `✓ Imported script "${uploadedName}" into Step 08 & backfilled Steps 01–07 (${ing.scenes || 0} scene(s))`
            : `✓ Imported "${uploadedName}" (${ing.chapters || 1} chapter(s) ready)`, "ok");
          imported = true;
        } catch (err) {
          setImportNote("Import failed: " + (err.message || err) + ". Fix it and press Import again.", "err");
        } finally {
          stopBusy();
          if (imported) {                                     // the same file can be chosen again for a re-import
            fileInput.value = "";
            fileInput.dispatchEvent(new Event("change"));     // resets the drop zone; keeps this result message (below)
          }
          btnImport.disabled = !(fileInput.files && fileInput.files[0]);
        }
      });
    }

    // Step 04: Manual "Read Book & Split Chapters" button for any unread book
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
            await v2WorkflowMarkToolDone(slug, 4, "Read & split chapters");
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
          <div style="margin-bottom:12px;padding:10px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px">
            <div style="font-weight:600;color:var(--c-tungsten);margin-bottom:4px">${escapeHtml(item.title || item.url || "Result")}</div>
            <div style="font-size:var(--text-xs);color:var(--c-muted);margin-bottom:4px">${escapeHtml(item.url || "")}</div>
            <div style="color:var(--c-text);font-size:var(--text-sm)">${escapeHtml(item.description || item.content || item.markdown || JSON.stringify(item))}</div>
          </div>
        `).join("");
      }
      if (result.results && Array.isArray(result.results)) {
        return result.results.map(item => `
          <div style="margin-bottom:12px;padding:10px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px">
            <div style="font-weight:600;color:var(--c-tungsten);margin-bottom:4px">${escapeHtml(item.title || item.url || "Result")}</div>
            <div style="font-size:var(--text-xs);color:var(--c-muted);margin-bottom:4px">${escapeHtml(item.url || "")}</div>
            <div style="color:var(--c-text);font-size:var(--text-sm)">${escapeHtml(item.description || item.content || item.snippet || JSON.stringify(item))}</div>
          </div>
        `).join("");
      }
      return `<pre style="color:var(--c-text);font-size:var(--text-xs);white-space:pre-wrap">${escapeHtml(JSON.stringify(result, null, 2))}</pre>`;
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
      backdrop.style.cssText = "position:fixed;inset:0;background:color-mix(in srgb, var(--c-sunk) 82%, transparent);backdrop-filter:blur(5px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";

      const box = document.createElement("div");
      box.style.cssText = "background:var(--c-field);border:1px solid var(--c-tungsten);border-radius:14px;max-width:520px;width:100%;padding:22px;box-shadow:0 24px 60px rgba(0,0,0,0.7);color:var(--c-strong);";
      box.innerHTML = `
        <h3 style="margin:0 0 6px;font-size:18px;color:var(--c-tungsten)">🚀 One-Click Full Film Autopilot</h3>
        <p style="margin:0 0 14px;font-size:13px;color:var(--c-text);line-height:1.45">
          Automatically runs <strong>${bookSlug}</strong> from book ingest through chapters, screenplay, continuity, shot list, spoken dialogue, score &amp; foley, keyframes, audio mix, and final MP4 premiere.
        </p>
        <p id="v2AutoProgress" role="status" style="display:none;margin:0 0 14px;font-size:13px;color:var(--c-tungsten-soft);line-height:1.45"></p>
        <div style="display:flex;flex-direction:column;gap:10px;margin-bottom:18px">
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoLook">Film Visual Style / Type</label>
              <select id="v2AutoLook" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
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
              <select id="v2AutoLength" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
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
          <div>
            <label class="f" for="v2AutoRating">Rating</label>
            <select id="v2AutoRating" title="Who the film is for. The writers keep every scene within it." style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
              <option value="keep" selected>As set in Step 05 (else the story's audience)</option>
              <option value="all">All ages</option>
              <option value="8">8+</option>
              <option value="13">13+</option>
              <option value="adult">Adult</option>
            </select>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoVoiceEng">Voice Engine</label>
              <select id="v2AutoVoiceEng" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
                <option value="kokoro" selected>🎙️ Kokoro-82M Local Neural (Default)</option>
                <option value="gemini-tts">✨ Gemini Neural TTS (Cloud)</option>
                <option value="macos-say">⚡ Fast Scratch Preview (macOS)</option>
              </select>
            </div>
            <div>
              <label class="f" for="v2AutoVisualEng">Visual &amp; Keyframe Engine</label>
              <select id="v2AutoVisualEng" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
                <option value="local" selected>💻 Local GPU (ComfyUI / sd-cli)</option>
                <option value="gemini">✨ Google Gemini API</option>
              </select>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
            <div>
              <label class="f" for="v2AutoDialect">Voice Dialect</label>
              <select id="v2AutoDialect" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
                <option value="american" selected>🇺🇸 American English</option>
                <option value="british">🇬🇧 British RP</option>
              </select>
            </div>
            <div>
              <label class="f" for="v2AutoScoreMood">Musical Score Mood</label>
              <select id="v2AutoScoreMood" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
                <option value="none" selected>No background music</option>
                <option value="drama">Drama — Emotional Strings &amp; Piano</option>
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
              </select>
            </div>
          </div>
          <div>
            <label class="f" for="v2AutoKfLimit">Keyframes to Generate</label>
            <select id="v2AutoKfLimit" style="width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:13px">
              <option value="12" selected>First 12 Shots (Fast Film Cut)</option>
              <option value="30">First 30 Shots (Extended Cut)</option>
              <option value="9999">All Shots in Film</option>
            </select>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:10px">
          <button type="button" class="btn btn--ghost" id="bV2AutoCancel">Cancel</button>
          <button type="button" class="btn btn--ghost" id="bV2AutoRestart" hidden title="Run every step again, from Step 04">↻ Force restart</button>
          <button type="button" class="btn btn--primary" id="bV2AutoStart">🚀 OK — Make Full Film</button>
        </div>
      `;
      backdrop.appendChild(box);
      document.body.appendChild(backdrop);

      const lookSel = box.querySelector("#v2AutoLook");
      const defaultLook = (typeof v2SelectedLook === "string" && v2SelectedLook) ? v2SelectedLook : "pixar_3d";
      // The project keeps the window's last choices (autopilot_run.py, <project>/autopilot_settings.json): the window opens
      // with them, and each change is saved at once (Cancel keeps it too).
      const FIELDS = { look: "#v2AutoLook", lengthMin: "#v2AutoLength", voiceEngine: "#v2AutoVoiceEng", visualEngine: "#v2AutoVisualEng",
                       dialect: "#v2AutoDialect", scoreMood: "#v2AutoScoreMood", kfLimit: "#v2AutoKfLimit", rating: "#v2AutoRating" };
      let savedLook = "";
      const touched = new Set();                        // changed before the saved choices came back: the user's choice wins
      const choose = (sel, v) => {                      // the option of that value (5 and 5.0 are the same length)
        if (!sel || v === undefined || v === null || v === "") return false;
        let o = [...sel.options].find((x) => x.value === String(v) || (x.value !== "" && !isNaN(x.value) && Number(x.value) === Number(v)));
        if (!o && (sel.id === "v2AutoLength" || sel.id === "v2AutoKfLimit") && Number(v) > 0) {   // a value set elsewhere (8 min) used to show as Auto
          o = new Option(sel.id === "v2AutoLength" ? `${Number(v)} min (as set for this film)` : `First ${Number(v)} shots`, String(v));
          sel.add(o);
        }
        if (o) sel.value = o.value;
        return !!o;
      };
      if (v2CharTypesCache && Array.isArray(v2CharTypesCache.styles) && v2CharTypesCache.styles.length) {
        populateStyleSelect(lookSel, defaultLook, null);
      } else {
        loadV2CharacterTypes().then((reg) => {
          if (reg && Array.isArray(reg.styles) && reg.styles.length && lookSel && lookSel.isConnected) {
            populateStyleSelect(lookSel, savedLook || lookSel.value || defaultLook, null);
            choose(lookSel, savedLook);
          }
        }).catch(() => {});
      }
      rawCallApi(`/api/v2_autopilot_settings?project=${encodeURIComponent(bookSlug)}`).then((res) => {
        const saved = (res && res.settings) || {};
        // where the last run left off (autopilot_progress.json): the main button resumes there, Force restart runs every step
        const prog = (res && res.progress) || {};
        if (prog.started) {
          const note = box.querySelector("#v2AutoProgress");
          const start = box.querySelector("#bV2AutoStart");
          note.style.display = "";
          note.textContent = prog.next
            ? `An earlier run finished ${prog.done.length} step(s). Resume starts at ${prog.next} and does not redo the steps before it.`
            : "An earlier run finished every step. Choose Force restart to make the film again.";
          start.textContent = prog.next ? `▶ Resume from ${prog.next}` : "▶ Resume (nothing left to do)";
          box.querySelector("#bV2AutoRestart").hidden = false;
        }
        if (!touched.has("look")) savedLook = saved.look || "";
        for (const [k, q] of Object.entries(FIELDS)) if (!touched.has(k)) choose(box.querySelector(q), saved[k]);
      }).catch(() => {});
      box.addEventListener("change", (e) => {
        const k = Object.keys(FIELDS).find((f) => e.target && e.target.matches && e.target.matches(FIELDS[f]));
        if (!k) return;
        touched.add(k);
        if (k === "look") savedLook = e.target.value;
        rawCallApi("/api/v2_autopilot_settings", { project: bookSlug, cfg: { [k]: e.target.value } }).catch(() => {});
      });

      const finish = (val) => { backdrop.remove(); resolve(val); };
      box.querySelector("#bV2AutoCancel").addEventListener("click", () => finish(null));
      backdrop.addEventListener("click", (e) => { if (e.target === backdrop) finish(null); });
      const choices = (restart) => ({
        look: box.querySelector("#v2AutoLook").value,
        lengthMin: parseFloat(box.querySelector("#v2AutoLength").value) || 0,
        voiceEngine: box.querySelector("#v2AutoVoiceEng").value,
        visualEngine: box.querySelector("#v2AutoVisualEng")?.value || "local",
        dialect: box.querySelector("#v2AutoDialect").value,
        scoreMood: box.querySelector("#v2AutoScoreMood").value,
        kfLimit: parseInt(box.querySelector("#v2AutoKfLimit").value, 10) || 12,
        rating: box.querySelector("#v2AutoRating")?.value || "keep",
        restart,
      });
      box.querySelector("#bV2AutoStart").addEventListener("click", () => finish(choices(false)));
      box.querySelector("#bV2AutoRestart").addEventListener("click", () => {
        if (!confirm("Force restart runs every step again, from Step 04: the score, sound effects, lip-sync, edit, mix and film are made again. "
                     + "Pictures and clips that exist are kept (delete one in its step to have it made again). Restart?")) return;
        finish(choices(true));
      });
    });
  }

  // Steps 18 and 19: the shots that failed their checks (or could not be checked or made) after the autopilot's own
  // retries, each with Accept, and Continue autopilot when the run paused here. The user decides what is good enough.
  async function refreshV2AutopilotReview(step) {
    const panel = document.getElementById(`panel-step-${step}`);
    const slug = ($("proj")?.value || "").trim();
    if (!panel || !slug) return;
    let box = panel.querySelector(".v2-autopilot-review");
    if (!box) {
      box = document.createElement("section");
      box.className = "v2-autopilot-review";
      box.setAttribute("aria-label", `Shots to check in Step ${step}`);
      box.style.cssText = "border:1px solid var(--c-tungsten);border-radius:10px;padding:12px 14px;margin:10px 0;background:var(--c-field)";
      panel.querySelector(".step-zone-header")?.after(box);
    }
    const kind = step === 18 ? "keyframes" : "clips";
    const [att, st] = await Promise.all([
      rawCallApi(`/api/v2_attention?project=${encodeURIComponent(slug)}`).catch(() => ({})),
      rawCallApi(`/api/v2_autopilot_settings?project=${encodeURIComponent(slug)}`).catch(() => ({})),
    ]);
    const bad = (att && att[kind]) || [];
    const prog = (st && st.progress) || {};
    const pausedHere = !!prog.started && prog.next_key === String(step);
    if (!bad.length && !pausedHere) { box.hidden = true; return; }
    box.hidden = false;
    box.replaceChildren();
    const h = document.createElement("h3");
    h.style.cssText = "margin:0 0 6px;font-size:15px;color:var(--c-tungsten)";
    h.textContent = bad.length
      ? `${bad.length} ${step === 18 ? "keyframe" : "clip"}${bad.length > 1 ? "s" : ""} to check`
      : "Nothing left to check";
    const p = document.createElement("p");
    p.style.cssText = "margin:0 0 8px;font-size:12px;color:var(--c-text)";
    p.textContent = bad.length
      ? `Make each again below, or accept it if it is good enough.${pausedHere ? " Then continue the autopilot." : ""}`
      : "The autopilot paused here. Continue it when you are happy with this step.";
    box.append(h, p);
    if (bad.length) {
      const ul = document.createElement("ul");
      ul.style.cssText = "list-style:none;margin:0 0 10px;padding:0;display:grid;gap:6px";
      for (const b of bad) {
        const li = document.createElement("li");
        li.style.cssText = "display:flex;gap:10px;align-items:center;font-size:12px";
        const what = document.createElement("span");
        what.style.flex = "1";
        what.textContent = `${b.id}: ${(b.problems || []).join("; ") || "failed its check"}`;
        const acc = document.createElement("button");
        acc.type = "button";
        acc.className = "btn btn--ghost";
        acc.style.cssText = "padding:4px 12px;min-height:32px";
        acc.textContent = "Accept";
        acc.setAttribute("aria-label", `Accept ${b.id} as it is`);
        acc.addEventListener("click", async () => {
          acc.disabled = true;
          await rawCallApi("/api/v2_attention_accept", { project: slug, id: step === 18 ? b.id : `clip:${b.id}` }).catch(() => {});
          refreshV2AutopilotReview(step);
        });
        li.append(what, acc);
        ul.append(li);
      }
      box.append(ul);
    }
    if (pausedHere) {
      const go = document.createElement("button");
      go.type = "button";
      go.className = "btn btn--primary";
      go.textContent = "▶ Continue autopilot";
      go.title = bad.length
        ? "Shots still listed stop it here again: make them again or accept them first"
        : `Run Step ${step} again (only what is missing is made) and go on`;
      go.addEventListener("click", () => launchV2AutopilotFilm({ continueRun: true }));
      box.append(go);
    }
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

  let _v2AutopilotRunning = false;

  async function launchV2AutopilotFilm(opts = {}) {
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

    // A run of this project going on already (the page was reloaded, or Make Full Film pressed again): show it, ask nothing.
    const going = await rawCallApi(`/api/v2_autopilot_run?project=${encodeURIComponent(slug)}`).catch(() => ({}));
    // Continue autopilot (Steps 18 and 19, after the user looked at what failed): the last run's choices, no window.
    const cfg = going && going.running ? null
      : opts.continueRun
        ? { ...(((await rawCallApi(`/api/v2_autopilot_settings?project=${encodeURIComponent(slug)}`).catch(() => ({}))) || {}).settings || {}), restart: false }
        : await showAutopilotFilmModal(slug);
    if (!cfg && !(going && going.running)) return;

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
    let autoJobId = "";                    // the Studio's run: Stop cancels it
    const overlay = document.createElement("div");
    overlay.id = "v2AutopilotProgressOverlay";
    overlay.style.cssText = "position:fixed;inset:0;background:color-mix(in srgb, var(--c-sunk) 86%, transparent);backdrop-filter:blur(6px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px;";
    overlay.innerHTML = `
      <div style="background:var(--c-field);border:1px solid var(--c-tungsten);border-radius:14px;max-width:560px;width:100%;padding:22px;color:var(--c-strong);box-shadow:0 24px 60px rgba(0,0,0,0.75)">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px">
          <h3 style="margin:0;color:var(--c-tungsten);font-size:17px">🎬 Making Full Film: ${slug}</h3>
          <button type="button" class="btn btn--ghost" id="bV2AutoStop" style="color:var(--c-red);padding:4px 10px;font-size:12px">⏹ Stop</button>
        </div>
        <div id="v2AutoStageText" style="font-size:13px;color:var(--c-tungsten-soft);font-weight:600;margin-bottom:8px">Starting Autopilot…</div>
        <div style="background:var(--c-line-soft);height:8px;border-radius:999px;overflow:hidden;margin-bottom:12px">
          <div id="v2AutoBar" style="height:100%;width:5%;background:linear-gradient(90deg,var(--c-tungsten),var(--c-ok));transition:width 0.35s"></div>
        </div>
        <pre id="v2AutoLog" style="background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:8px;padding:10px;max-height:220px;overflow:auto;font-size:11px;color:var(--c-text);white-space:pre-wrap;margin:0"></pre>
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
      btnStop.style.color = "var(--c-text)";
      btnStop.onclick = closeOverlay;
    };

    btnStop.onclick = () => {
      if (cancelled) return;
      cancelled = true;
      btnStop.disabled = true;
      btnStop.textContent = "Stopping safely…";
      if (stageEl) stageEl.textContent = "⏹ Stopping safely — halting active job…";
      if (barEl) barEl.style.background = "var(--c-faint)";
      log("⏹ Stop requested — halting current task safely…");
      // Tell backend to gracefully stop any running job and clear queued steps
      rawCallApi("/api/stop", {}).catch(() => {});
      // and the clip render running now (a background render job: /api/stop does not reach it)
      if (autoJobId) rawCallApi("/api/v2_render_job_cancel", { id: autoJobId }).catch(() => {});
      // The run ends at its next check and says so in its log; abort the start request if it is still on its way.
      if (!autoJobId) { try { ac.abort(); } catch (e) {} }
    };

    try {
      // The Studio makes the film (autopilot_run.py): every step from 02 to 23 runs as one background job of its own, so it
      // goes on when this tab is in the background and Edge slows it down or puts it to sleep. This page only shows the job:
      // its stage, its log and the progress of the picture or clip being made now.
      let job = going && going.running ? going : null;
      if (job) {
        log("↻ Make Full Film is already running for this project: showing it.");
      } else {
        const autoWo = typeof window.options === "function" ? (window.options() || {}) : {};
        job = await autoApi("/api/v2_autopilot_run", {
          project: slug,
          cfg,
          look_recipe: V2_STYLE_RECIPES[cfg.look] || {},
          writer: autoWo.engine ? { engine: autoWo.engine, ...(autoWo.claude_model ? { claude_model: autoWo.claude_model } : {}) } : {},
          text_model: $("v2TextVideoModel")?.value || "",
        });
        if (job && job.already_running) log("↻ Make Full Film is already running for this project: showing it.");
      }
      autoJobId = job.job_id || "";
      let shown = 0;
      let rec = {};
      for (;;) {
        await _sleepAbortable(3000);
        try {
          rec = ((await rawCallApi(job.poll_url)) || {}).job || {};
        } catch (e) {
          continue;                                 // the Studio is busy or restarting: ask again
        }
        const lines = rec.log || [];
        for (; shown < lines.length; shown++) {
          if (logEl) logEl.textContent += lines[shown] + "\n";
        }
        if (logEl) logEl.scrollTop = logEl.scrollHeight;
        const st = rec.stage || {};
        if (barEl && st.pct >= 0) barEl.style.width = `${st.pct}%`;
        if (stageEl && st.text) {
          const p = rec.progress || {};
          const now = p.phase && p.phase !== "clip" && typeof window.renderProgressText === "function" ? ` · ${window.renderProgressText(p)}` : "";
          stageEl.textContent = st.text + now;
        }
        if (["done", "error", "cancelled"].includes(rec.status)) break;
      }
      autoJobId = "";
      if (rec.status === "done") {
        await new Promise(r => setTimeout(r, 900));
        document.removeEventListener("keydown", handleKeyDown);
        overlay.remove();
        activateStep(23);
        return;
      }
      if (rec.status === "cancelled" || cancelled) {
        if (stageEl) stageEl.textContent = "⏹ Autopilot stopped cleanly — completed work saved";
      } else {
        if (!(rec.log || []).some(l => l.startsWith("❌"))) log("❌ Autopilot paused on error: " + (rec.error || "unknown error"));
        if (stageEl) stageEl.textContent = "⚠️ Autopilot paused — see log below";
        // Paused for the user after the keyframes or the clips: a button to that step, where each is listed with
        // Accept, and Continue autopilot goes on.
        const review = /need you in Step (18|19)/.exec(rec.error || "");
        if (review) {
          if (stageEl) stageEl.textContent = `⏸ Paused for you in Step ${review[1]}: check the shots listed, then press Continue autopilot there`;
          const go = document.createElement("button");
          go.type = "button";
          go.className = "btn btn--primary";
          go.style.cssText = "margin-top:12px;width:100%";
          go.textContent = `Open Step ${review[1]} to check the shots`;
          go.addEventListener("click", () => { closeOverlay(); activateStep(Number(review[1])); });
          logEl.after(go);
          go.focus();
        }
      }
      enableCloseButton();
    } catch (err) {
      if (cancelled || err?.name === "AutopilotCancelled" || err?.name === "AbortError") {
        log("✓ Stopped cleanly. All completed steps were saved — you can edit or resume from any step.");
        if (stageEl) stageEl.textContent = "⏹ Autopilot stopped cleanly — completed work saved";
      } else {
        log("❌ Autopilot could not start: " + (err.message || err));
        if (stageEl) stageEl.textContent = "⚠️ Autopilot paused — see log below";
      }
      enableCloseButton();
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
    if (n === 4 && typeof window.loadChapters === "function") {
      try { window.loadChapters(); } catch (e) {}
    } else if (n === 5) {
      loadV2Coverage();
      resumeV2JobIfRunning(_v2JobConfigForStep(5));
    } else if (n === 6) {
      loadV2Scope();
    } else if (n === 7) {
      loadV2StoryBreakdown();
      resumeV2JobIfRunning(_v2JobConfigForStep(7));
    } else if (n === 8) {
      loadV2Screenplay();
    } else if (n === 2) {
      loadV2Style();
    } else if (n === 9) {
      loadV2Continuity();
      resumeV2JobIfRunning(_v2JobConfigForStep(9));
    } else if (n === 10) {
      loadV2PropsBackdrops();
    } else if (n === 11) {
      loadV2Cast();
    } else if (n === 12) {
      loadV2Turnarounds();
    } else if (n === 13) {
      loadV2Locations();
      resumeV2JobIfRunning(_v2JobConfigForStep(13));
    } else if (n === 14) {
      loadV2ShotList();
      resumeV2JobIfRunning(_v2JobConfigForStep(14));
    } else if (n === 3 || n === 19) {
      loadV2GeminiStatus();
      if (n === 19) { loadV2VideoClips(); showV2VideoQueueResume(($("proj")?.value || activeProject || "").trim()); }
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
  const V2_MEDIA_STEPS = new Set([10, 11, 12, 13, 18, 19, 20, 21, 22, 23]);
  let v2MediaReloadAt = 0, v2MediaReloadTimer = null;

  function v2UserIsEditing() {
    const el = document.activeElement;
    if (!el || el === document.body) return false;
    const panel = document.querySelector(".step-panel.active");
    if (!panel || !panel.contains(el)) return false;
    if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
    if (el.tagName === "INPUT") {
      const t = String(el.type || "text").toLowerCase();
      return !["checkbox", "radio", "button", "submit", "reset", "file"].includes(t);
    }
    return false;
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
    if (d.project !== _activeBookSlug()) return;
    // Step 18: immediately refresh completed keyframe cards in-place (no 4s delay, no grid rebuild, works even while editing)
    if (currentStep === 18 && typeof refreshV2KeyframeCardImage === "function") {
      const allChanged = [...(d.changed || []), ...(d.unseen || [])];
      let handledAny = false;
      const seenIds = new Set();
      allChanged.forEach(item => {
        const rel = String((item && item.path) || "").replace(/\\/g, "/");
        const m = rel.match(/^keyframes\/([A-Za-z0-9_-]+)\.png$/i);
        if (!m) return;
        const shotId = m[1];
        if (seenIds.has(shotId)) return;
        seenIds.add(shotId);
        const ver = (item && item.v) ? item.v : Date.now();
        if (refreshV2KeyframeCardImage(shotId, `/file/${encodeURIComponent(d.project)}/${rel}`, ver)) {
          handledAny = true;
        }
      });
      if (handledAny) {
        // Still allow a lightweight reload only if non-keyframe unseen files arrived
        const nonKfUnseen = (d.unseen || []).filter(item => !/^keyframes\/[A-Za-z0-9_-]+\.png$/i.test(String((item && item.path) || "").replace(/\\/g, "/")));
        if (!nonKfUnseen.length) return;
      }
    }
    if (!d.unseen || !d.unseen.length || v2MediaReloadTimer) return;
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
      });
      reloadV2Step(stepNum);
      checkStepStorylineDrift();
      renderV2SyncPills();
      if (res) applyAiSyncStatusBadges(res.ai_sync_required || {});
      if (res && typeof _showV2SyncToast === "function") {
        const dn = (res.downstream_steps || []).map(s => `Step ${String(s).padStart(2, "0")}`);
        const updatedSteps = [...dn];
        if (res.keyframes_updated) updatedSteps.push(`Step 18 Keyframes (${res.keyframes_updated} prompts)`);
        if (Array.isArray(res.ai_steps_needed) && res.ai_steps_needed.length) {
          res.ai_steps_needed.forEach(x => updatedSteps.push(`⚠️ Uses AI: ${x.reason}`));
        }
        _showV2SyncToast({
          title: (res.ai_steps_needed && res.ai_steps_needed.length)
            ? `Step ${String(stepNum).padStart(2, "0")} Synced — AI Rebuild Required`
            : `Step ${String(stepNum).padStart(2, "0")} Sync Complete`,
          updated_steps: updatedSteps.length ? updatedSteps : ["The later steps are up to date"],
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
      btn.title = "Sync this step and update the later steps that use it";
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

  // The writer a step's own model pull-down shows (its pick, or Studio's automatic choice when nothing is picked), as
  // {engine, claude_model}. The step's Run button sends this, not the shared writer box (#engine / #cmodel), which still
  // holds whatever another step last set: Step 05 showed Qwen3.8-27B but ran qwen4:latest.
  async function v2WriterForStep(stepNum) {
    const fallback = typeof window.options === "function" ? (window.options() || {}) : {};
    const slug = ($("proj")?.value || activeProject || "").trim();
    try {
      if (!_v2StepHwCache.data || _v2StepHwCache.slug !== slug || (Date.now() - _v2StepHwCache.ts) > 20000) {
        const qs = slug ? `?project=${encodeURIComponent(slug)}` : "";
        _v2StepHwCache = { slug, ts: Date.now(), data: await callApi(`/api/v2_step_hardware${qs}`) };
      }
    } catch (_) {
      return fallback;
    }
    const info = _v2StepHwCache.data && _v2StepHwCache.data.steps && _v2StepHwCache.data.steps[String(stepNum)];
    if (!info || info.category !== "llm" || !info.effective) return fallback;
    const [engine, model] = String(info.effective).split("|");
    return { ...fallback, engine: engine || fallback.engine, claude_model: model || "" };
  }

  function _syncNativeStepEngineControl(stepNum, effectiveId) {
    if (!effectiveId) return;
    if (stepNum === 19 && $("v2LocalVideoEngine")) {
      const sel = $("v2LocalVideoEngine");
      if ([...sel.options].some(o => o.value === effectiveId)) sel.value = effectiveId;
    } else if (stepNum === 20 && $("v2PolishLipMode")) {
      const sel = $("v2PolishLipMode");
      if ([...sel.options].some(o => o.value === effectiveId)) sel.value = effectiveId;
    } else if ((stepNum === 15 || stepNum === 16) && typeof selectV2DialogueEngine === "function") {
      // Sticky local-first: a cloud default never replaces Kokoro on "This Computer" hardware.
      const cloudOnLocal = effectiveId === "gemini-tts" && v2SelectedHardware === "computer" && (v2DialogueState.engines || {}).kokoro;
      if (!cloudOnLocal && ["kokoro", "indextts2", "chatterbox_turbo", "qwen3_tts", "gemini-tts", "macos-say"].includes(effectiveId) && v2DialogueState.engine !== effectiveId) {
        selectV2DialogueEngine(effectiveId, false);
      }
    } else if (stepNum === 17) {                       // an effects engine goes to the effects list, a music engine to the music list, the local synth to both
      ["v2FoleyEngine", "v2ScoreEngine"].forEach((id) => {
        const sel = $(id);
        if (sel && [...sel.options].some(o => o.value === effectiveId) && window.studioEngines) window.studioEngines.pick(sel, effectiveId);
      });
    } else if ([1, 4, 5, 6, 7, 8, 2, 9, 14, 3].includes(stepNum) && $("engine")) {
      // "<engine>|<model>" (a named writer model) or a bare engine
      const [eng, model] = String(effectiveId).split("|");
      const sel = $("engine");
      if ([...sel.options].some(o => o.value === eng)) {
        if (sel.value !== eng) {
          sel.value = eng;
          sel.dispatchEvent(new Event("change"));
        }
        if (model && $("cmodel") && $("cmodel").value !== model) {
          $("cmodel").value = model;
          $("cmodel").dispatchEvent(new Event("change"));
        }
      }
    }
  }

  // Step 18's "Edit model" list: the model that changes a drawn keyframe (pass 2 of a crowded shot, the fix of a fault
  // the check found). Kept in the project's step models under "18edit".
  function fillV2KfEditModel(slug, choices) {
    const sel = $("v2KfEditModel");
    if (!sel || !choices) return;
    const def = (choices.edit || []).find(o => o.id === choices.edit_default) || {};
    sel.replaceChildren(new Option(`Auto (${def.label || "none installed"})`, "auto"), ...(choices.edit || []).map((o) => {
      const opt = new Option(o.ready === false ? `${o.label} (not ready: start ComfyUI with it)` : o.label, o.id);
      return opt;
    }));
    sel.value = choices.edit_step || "auto";
    if (!sel.dataset.wired) {
      sel.dataset.wired = "1";
      sel.addEventListener("change", async () => {
        const proj = v2KfState.project || slug;
        await rawCallApi("/api/v2_step_models", { project: proj, step: "18edit", model_id: sel.value }).catch(() => {});
        setV2KfStatus(`✓ Edit model for every shot: ${sel.selectedOptions[0]?.textContent || sel.value}`);
        loadV2Keyframes();
      });
    }
  }

  // A shot's own models and what Step 18 does with it (crowded_passes.drawing_plan): on its card, with the pictures
  // each pass used (the pass-1 picture and the line-ups), so they can be opened and checked.
  function buildV2KfModelsBox(shot) {
    const choices = v2KfState.model_choices;
    const plan = shot.drawing_plan || {};
    if (!choices && !(plan.steps || []).length) return null;
    const box = document.createElement("section");
    box.className = "v2-kf-models";
    box.setAttribute("aria-label", `Models and plan of ${shot.id}`);
    if (choices) {
      const grid = document.createElement("div");
      grid.className = "v2-kf-models__pick";
      const pick = (kind, label, list, stepLabel) => {
        const id = `v2KfShot${kind}-${shot.id}`;
        const lab = document.createElement("label");
        lab.htmlFor = id;
        lab.textContent = label;
        const sel = document.createElement("select");
        sel.id = id;
        sel.append(new Option(stepLabel, "step"), ...list.map(o => {
          const opt = new Option(o.ready === false ? `${o.label} (not ready)` : o.label, o.id);
          opt.disabled = o.ready === false && (shot.models || {})[kind] !== o.id;
          return opt;
        }));
        sel.value = (shot.models || {})[kind] || "step";
        sel.addEventListener("change", async () => {
          sel.disabled = true;
          try {
            await callApi("/api/v2_keyframe_shot_model", { project: v2KfState.project, id: shot.id, kind, model: sel.value });
            setV2KfStatus(`✓ ${shot.id}: ${label.toLowerCase()} ${sel.value === "step" ? "follows Step 18" : sel.selectedOptions[0].textContent}. Generate the shot to use it.`);
            loadV2Keyframes();
          } catch (e) {
            setV2KfStatus(`Could not set the model of ${shot.id}: ${e.message || e}`, true);
          } finally {
            sel.disabled = false;
          }
        });
        grid.append(lab, sel);
      };
      pick("draw", "Draw with", choices.draw || [], "Step 18's keyframe model");
      pick("edit", "Edit with", choices.edit || [], "Step 18's edit model");
      box.append(grid);
    }
    if ((plan.steps || []).length) {
      const ol = document.createElement("ol");
      for (const s of plan.steps) {
        const li = document.createElement("li");
        li.textContent = s;
        ol.append(li);
      }
      box.append(ol);
    }
    if (shot.last_model) {
      const m = document.createElement("div");
      m.style.marginTop = "4px";
      m.textContent = `Last drawn with: ${shot.last_model}`;
      box.append(m);
    }
    for (const [key, title] of [["pass2_instruction", "Pass 2 instruction to the edit model"], ["fix_instruction", "Fix instruction to the edit model"]]) {
      if (!plan[key]) continue;
      const d = document.createElement("details");
      const sm = document.createElement("summary");
      sm.textContent = title;
      const p = document.createElement("p");
      p.textContent = plan[key];
      d.append(sm, p);
      box.append(d);
    }
    if ((plan.pictures || []).length) {
      const pics = document.createElement("div");
      pics.className = "v2-kf-models__pics";
      for (const pic of plan.pictures) {
        const a = document.createElement("a");
        a.href = pic.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        const img = document.createElement("img");
        img.src = pic.url;
        img.alt = `${shot.id} ${pic.what}`;
        img.loading = "lazy";
        img.width = 96;
        img.height = 54;
        const cap = document.createElement("span");
        cap.textContent = pic.what;
        a.append(img, cap);
        pics.append(a);
      }
      box.append(pics);
    }
    return box;
  }

  // Step 18's "Keyframe model" list: the same pick as the small list in the step's header, next to the Generate button.
  function fillV2KfModel(info) {
    const sel = $("v2KfModel"), note = $("v2KfModelNote");
    if (!sel) return;
    const opts = info.options || [];
    sel.replaceChildren(new Option(`Auto (${info.auto_label})`, "auto"), ...opts.map((o) => {
      const opt = new Option(o.ready === false ? `${o.label} (not installed${o.missing_gb ? `, ${o.missing_gb} GB` : ""})` : o.label, o.id);
      opt.disabled = o.ready === false && o.id !== info.override;
      return opt;
    }));
    sel.value = info.override || "auto";
    const now = opts.find(o => o.id === info.effective) || {};
    const cloud = info.effective === "gemini" ? "Sends the prompt and your character and set pictures to Google, and may cost money. " : "";
    const gone = info.override && now.ready === false ? "This model is not installed, so another installed one draws the keyframes. " : "";
    const more = opts.some(o => o.ready === false) ? "Install the others with the Free Local Engines button above." : "";
    if (note) note.textContent = `${gone}${cloud}${!gone && !cloud && now.note ? now.note + " " : ""}${more}`.trim();
    if (!sel.dataset.wired) {
      sel.dataset.wired = "1";
      sel.addEventListener("change", () => {
        const head = document.querySelector('.step-panel[data-step="18"] .v2-step-hw-select');
        if (!head) return;
        head.value = sel.value;
        head.dispatchEvent(new Event("change"));          // it saves the pick
      });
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
      wrap.style.cssText = "display:inline-flex;align-items:center;gap:6px;background:var(--c-sunk);border:1px solid var(--c-line);border-radius:8px;padding:3px 8px;font-size:11.5px;flex-shrink:0";
      const badge = document.createElement("span");
      badge.className = "v2-step-hw-badge";
      badge.style.cssText = "font-weight:700;font-size:10.5px;white-space:nowrap";
      const sel = document.createElement("select");
      sel.className = "v2-step-hw-select";
      sel.setAttribute("aria-label", `Step ${step} hardware engine override`);
      sel.style.cssText = "background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:5px;padding:2px 6px;font-size:11px;cursor:pointer;max-width:210px";
      sel.addEventListener("change", async () => {
        const chosen = sel.value || "auto";
        const curSlug = ($("proj")?.value || activeProject || "").trim();
        try {
          await callApi("/api/v2_step_models", { project: curSlug, step: String(step), model_id: chosen });
        } catch (_) {}
        _v2StepHwCache.ts = 0;
        await refreshV2StepHardwareBar(step, true);
        loadStepAutopilot();                                   // the Autopilot Pick shows the model now in use
        const updated = _v2StepHwCache.data && _v2StepHwCache.data.steps && _v2StepHwCache.data.steps[String(step)];
        if (updated) {
          _syncNativeStepEngineControl(step, chosen === "auto" ? updated.auto_engine : chosen);
        }
      });
      wrap.append(badge, sel);
      header.appendChild(wrap);
      if (window.studioAuditModels) window.studioAuditModels.place();   // the step's audit model goes under it (audit_models.js)
    }

    const badge = wrap.querySelector(".v2-step-hw-badge");
    const sel = wrap.querySelector(".v2-step-hw-select");
    const isOverride = Boolean(info.override);
    if (badge) {
      badge.textContent = isOverride ? "📌 Sticky" : "⚡ Auto";
      badge.style.color = isOverride ? "var(--c-tungsten)" : "var(--c-ok)";
    }
    wrap.style.borderColor = isOverride ? "var(--c-tungsten)" : "var(--c-line)";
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
        const inUse = o.id === info.effective;                  // the model this step runs with, picked or by Auto
        opt.textContent = `${inUse ? "● " : ""}${o.label}${inUse ? " (in use)" : ""}${o.ready === false ? " (not installed)" : ""}`;
        if (inUse) {
          opt.className = "v2-step-hw-inuse";
          opt.style.cssText = "color:var(--c-ok);font-weight:700";
        }
        sel.appendChild(opt);
      });
      sel.value = isOverride ? info.override : "auto";
      sel.classList.add("v2-step-hw-select--inuse");           // the shown choice is the one in use: green
    }
    if (step === 18) fillV2KfModel(info);
    if (isOverride) {
      _syncNativeStepEngineControl(step, info.override);
    }
  }

  function activateStep(stepNum) {
    const prevStep = currentStep;
    currentStep = Math.max(1, Math.min(V2_STEPS.length, stepNum));
    if (currentStep > v2FurthestStep) v2FurthestStep = currentStep;

    // Ensure we are in pipeline mode so zero legacy cards render below the approve button
    document.body.classList.remove("lora-open");      // a step pill closes the LoRA Learning panel (lora_studio.js)
    document.querySelectorAll(".lora-branch.active").forEach(b => b.classList.remove("active"));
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
    if (currentStep === 18 || currentStep === 19) refreshV2AutopilotReview(currentStep);

    // Check for storyline drift, update the step bar, and load step autopilot
    checkStepStorylineDrift();
    renderV2SyncPills();
    if (window.V2StepLock) window.V2StepLock.refresh();
    loadStepAutopilot();
  }

  // ===== STEP 05: COVERAGE & LOGLINE =====
  async function loadV2Coverage() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const loglineEl = $("v2Logline");
    const synopsisEl = $("v2Synopsis");
    const metaEl = $("v2CovMeta");
    const badgeEl = $("v2CovBadge");
    const extraEl = $("v2CovExtra");

    if (!loglineEl || !synopsisEl) return;
    loadV2CovRating(slug);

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
        synParts.push(readin.treatment.trim());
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
            if (cn[k]) extras.push(`<div><strong style="color:var(--c-tungsten)">${k.charAt(0).toUpperCase() + k.slice(1)} Notes:</strong> ${cn[k]}</div>`);
          });
        } else if (cov.notes) {
          extras.push(`<div><strong style="color:var(--c-tungsten)">Coverage Notes:</strong> ${cov.notes}</div>`);
        }
        if (Array.isArray(cov.themes) && cov.themes.length) {
          extras.push(`<div><strong style="color:var(--c-tungsten)">Themes:</strong> ${cov.themes.join(", ")}</div>`);
        }
        if (Array.isArray(cov.characters) && cov.characters.length) {
          extras.push(`<div><strong style="color:var(--c-tungsten)">Key Characters:</strong> ${cov.characters.map(c => `${c.name}${c.role ? ` (${c.role})` : ""}`).join(", ")}</div>`);
        }
        if (cov.filmable) {
          extras.push(`<div><strong style="color:var(--c-tungsten)">Filmability Notes:</strong> ${cov.filmable}</div>`);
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

  // The rating (production.py): from the story's audience (the coverage's genre and target audience) until the user
  // picks one here; "From the story's audience" gives it back. The Make Full Film window can override it for a run.
  const V2_RATING_NAMES = { all: "All ages", "8": "8+", "13": "13+", adult: "Adult" };
  function showV2CovRating(v) {
    const sel = $("v2CovRating"), why = $("v2CovRatingWhy");
    if (!sel || !v) return;
    sel.value = v.from === "user" ? String(v.rating) : "auto";
    const name = V2_RATING_NAMES[v.rating] || v.rating;
    if (why) {
      why.textContent = v.from === "user" ? `Your choice: ${name}.` + (v.story_rating && v.story_rating !== v.rating ? ` The story's audience would give ${V2_RATING_NAMES[v.story_rating] || v.story_rating} (${v.story_why}).` : "")
        : v.from === "story" ? `${name}: ${v.story_why || "from the story's audience"}.`
        : `${name} (the default: the coverage does not say who the story is for yet).`;
    }
  }
  async function loadV2CovRating(slug) {
    const sel = $("v2CovRating");
    if (!sel) return;
    sel.disabled = !slug;
    if (!slug) { const w = $("v2CovRatingWhy"); if (w) w.textContent = ""; return; }
    try { showV2CovRating(await callApi(`/api/production_rating?project=${encodeURIComponent(slug)}`)); } catch (e) {}
  }

  function initV2Coverage() {
    const ratingSel = $("v2CovRating");
    if (ratingSel) {
      ratingSel.addEventListener("change", async () => {
        const slug = ($("proj") && $("proj").value) || activeProject || "";
        if (!slug) return;
        const why = $("v2CovRatingWhy");
        try {
          showV2CovRating(await callApi("/api/production_rating", { project: slug, rating: ratingSel.value }));
        } catch (err) {
          if (why) why.textContent = "Rating not saved: " + err.message;
        }
      });
    }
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
        const cfg = _v2JobConfigForStep(5);
        if (metaEl) metaEl.textContent = `Starting coverage analysis for "${slug}"…`;
        try {
          const o = await v2WriterForStep(5);
          await callApi("/api/read_it_in", { project: slug, engine: o.engine || "local", claude_model: o.claude_model, force: true });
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

  // ===== STEP 06: DYNAMIC BOOK-BASED FORMAT & RUNTIME SCOPE =====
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
        statsEl.innerHTML = `<strong style="color:var(--c-tungsten)">${slug}</strong> · <strong>${chaps.length}</strong> chapter(s) · <strong>${totalWords.toLocaleString()}</strong> words · ~<strong>${readMin} min</strong> unabridged spoken reading time`;
      } else {
        statsEl.textContent = `Book "${slug}" has not been split into chapters yet — showing standard film formats. Run Read Book in Step 01/04 to unlock word-count-based options.`;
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
          if ($("v2ChainShots") && pr && pr.film_format) $("v2ChainShots").checked = !!pr.film_format.chain;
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

  // "3-5", "1,4,7-8", "S003-S005" -> Set of scene numbers; null = every scene; false = unreadable.
  function v2ParseSceneRange(spec) {
    const txt = String(spec || "").trim().toUpperCase().replace(/\s+/g, "");
    if (!txt || txt === "ALL" || txt === "*") return null;
    const out = new Set();
    for (const part of txt.split(",")) {
      const m = part.match(/^S?(\d{1,3})(?:-S?(\d{1,3}))?$/);
      if (!m) return false;
      const lo = parseInt(m[1], 10);
      const hi = parseInt(m[2] || m[1], 10);
      if (lo < 1 || hi < lo || hi - lo > 999) return false;
      for (let n = lo; n <= hi; n++) out.add(n);
    }
    return out;
  }

  // Step 19: show the saved batch checkpoint (render_queue.json) so a reload/restart can resume it.
  async function showV2VideoQueueResume(slug) {
    const st = $("v2LocalVideoStatus");
    if (!slug || !st) return;
    try {
      const r = await callApi("/api/v2_video_queue", { project: slug, action: "get" });
      const q = r && r.queue;
      if (!q || (!(q.pending || []).length && !(q.failed || []).length)) return;
      if ($("v2LocalVideoBatchScenes") && q.scenes && !$("v2LocalVideoBatchScenes").value) $("v2LocalVideoBatchScenes").value = q.scenes;
      st.style.color = "var(--c-tungsten)";
      st.textContent = `⏸ Unfinished batch from ${q.updated || "earlier"}${q.scenes ? ` (scenes ${q.scenes})` : ""}: ` +
        `${(q.done || []).length} done, ${(q.pending || []).length} pending, ${(q.failed || []).length} failed` +
        ((q.failed || []).length ? ` (${q.failed.map(f => f.id).join(", ")})` : "") + ". Click ⚡ Render All to resume.";
    } catch (e) { /* no checkpoint */ }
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
          chain: !!($("v2ChainShots") && $("v2ChainShots").checked),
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
    if ($("v2ChainShots")) $("v2ChainShots").addEventListener("change", persistScopeMinutes);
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
    const step4NextBtn = document.querySelector("#panel-step-6 .btn-step-next");
    if (step4NextBtn) {
      step4NextBtn.addEventListener("click", persistScopeMinutes);
    }
    if (btnReload) btnReload.addEventListener("click", () => loadV2Scope());
  }

  // ===== STEP 07: STORY STRUCTURE, BEATS & SCENE BREAKDOWN =====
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
          p.style.flexGrow = "0";        // .deliverable-desc grows: in a stretched act card it pushed the beats to the bottom
          p.textContent = act.purpose;
          card.appendChild(p);
        }

        const ol = document.createElement("ol");
        ol.style.cssText = "margin:0;padding-left:18px;font-size:var(--text-xs);color:var(--c-text);display:flex;flex-direction:column;gap:6px;";
        (act.beats || []).forEach((b, bIdx) => {
          const li = document.createElement("li");
          const titleEl = document.createElement("strong");
          titleEl.style.color = "var(--c-tungsten)";
          titleEl.textContent = b.name || b.beat || `Beat ${b.n ?? (bIdx + 1)}`;
          li.appendChild(titleEl);
          const descText = b.description || b.summary || "";
          if (descText) li.appendChild(document.createTextNode(`: ${descText}`));
          if (b.viewer_expectation || b.open_loop) {
            const meta = document.createElement("div");
            meta.style.cssText = "margin-top:3px;padding-left:8px;border-left:2px solid var(--c-line);color:var(--c-muted);font-size:11px;display:flex;flex-direction:column;gap:2px";
            if (b.viewer_expectation) {
              const ex = document.createElement("span");
              ex.textContent = `👁 Expects: ${b.viewer_expectation}`;
              meta.appendChild(ex);
            }
            if (b.open_loop) {
              const lp = document.createElement("span");
              lp.style.color = "var(--c-blue)";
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
        ol.style.cssText = "margin:6px 0 0;padding-left:18px;font-size:var(--text-xs);color:var(--c-text);display:flex;flex-direction:column;gap:6px;";
        actScenes.forEach(s => {
          const li = document.createElement("li");
          li.innerHTML = `<strong style="color:var(--c-tungsten)">${s.id} ${s.title || ""}</strong>: ${s.summary || ""}`;
          ol.appendChild(li);
        });
        card.appendChild(ol);
        gridEl.appendChild(card);
      });
    } else {
      const p = document.createElement("p");
      p.style.cssText = "color:var(--c-muted);font-size:var(--text-sm);margin:0;";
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
        summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${scenes.length} scenes</strong>` +
          (totalBeats ? ` · <strong>${totalBeats} story beats</strong>` : "") +
          ` · ${adapt.active_clips || 0} clips · ${rt.minutes || "?"} min planned` +
          (plan.logline ? `<div style="margin-top:4px;color:var(--c-muted);font-size:var(--text-xs)">${plan.logline}</div>` : "");
      }
      if (badgeEl) {
        badgeEl.textContent = plan.stale ? "⚠️ Chapters Changed — Rebuild Recommended" : `✓ ${scenes.length} Scenes Planned`;
        badgeEl.className = "status-badge " + (plan.stale ? "status-badge--drift" : "status-badge--synced");
      }
      if (countEl) countEl.textContent = `Showing all ${scenes.length} scenes`;

      scenes.forEach((s, i) => {
        const tr = document.createElement("tr");
        tr.dataset.sceneId = s.id;
        tr.style.borderBottom = "1px solid var(--c-line-soft)";

        const tdId = document.createElement("td");
        tdId.style.cssText = "padding:8px;font-weight:700;color:var(--c-tungsten);white-space:nowrap;";
        tdId.textContent = s.id;

        const tdAct = document.createElement("td");
        tdAct.style.padding = "8px";
        tdAct.textContent = String(s.act || 1);

        const tdTitle = document.createElement("td");
        tdTitle.style.padding = "8px";
        const inpTitle = _v2WholeTextBox();
        inpTitle.value = s.title || "";
        inpTitle.dataset.beatField = "title";
        inpTitle.setAttribute("aria-label", `Scene ${s.id} title`);
        inpTitle.style.cssText = "width:100%;min-width:140px;padding:4px 6px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;";
        inpTitle.addEventListener("change", () => v2AdaptEdit({ action: "rename", id: s.id, title: inpTitle.value }));
        tdTitle.appendChild(inpTitle);

        const tdCh = document.createElement("td");
        tdCh.style.cssText = "padding:8px;white-space:nowrap;color:var(--c-muted);";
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
        inpClips.style.cssText = "width:58px;padding:4px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;";
        inpClips.addEventListener("change", () => v2AdaptEdit({ action: "set_clips", id: s.id, clips: Number(inpClips.value) }));
        tdClips.appendChild(inpClips);

        const tdSec = document.createElement("td");
        tdSec.style.cssText = "padding:8px;white-space:nowrap;color:var(--c-muted);";
        tdSec.textContent = `${s.seconds || 0}s`;

        const tdSum = document.createElement("td");
        tdSum.style.cssText = "padding:8px;color:var(--c-text);min-width:280px;";
        const inpSum = document.createElement("textarea");
        inpSum.rows = 3;
        inpSum.value = s.summary || "";
        inpSum.dataset.beatField = "summary";
        inpSum.setAttribute("aria-label", `Scene ${s.id} scene breakdown summary`);
        inpSum.style.cssText = "width:100%;min-width:260px;box-sizing:border-box;padding:5px 7px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-family:inherit;font-size:var(--text-xs);line-height:1.45;resize:vertical;";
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
          metaBox.style.cssText = "margin-top:5px;display:flex;flex-direction:column;gap:4px;font-size:11px;color:var(--c-muted);line-height:1.35;";
          if (hasTags) {
            const tagsRow = document.createElement("div");
            tagsRow.style.cssText = "display:flex;flex-wrap:wrap;gap:4px;";
            if (s.scene_type) {
              const st = document.createElement("span");
              st.style.cssText = "background:color-mix(in srgb, var(--c-blue) 16%, transparent);color:var(--c-blue);border:1px solid color-mix(in srgb, var(--c-blue) 35%, transparent);padding:1px 6px;border-radius:999px;font-size:10.5px;font-weight:700";
              st.textContent = s.scene_type;
              tagsRow.appendChild(st);
            }
            if (s.sequence) {
              const sq = document.createElement("span");
              sq.style.cssText = "background:color-mix(in srgb, var(--c-ok) 14%, transparent);color:var(--c-ok);border:1px solid color-mix(in srgb, var(--c-ok) 35%, transparent);padding:1px 6px;border-radius:999px;font-size:10.5px";
              sq.textContent = `Seq: ${s.sequence}`;
              tagsRow.appendChild(sq);
            }
            (Array.isArray(s.story_beats) ? s.story_beats : []).forEach(sb => {
              const b = document.createElement("span");
              b.style.cssText = "background:color-mix(in srgb, var(--c-tungsten) 14%, transparent);color:var(--c-tungsten-soft);border:1px solid color-mix(in srgb, var(--c-tungsten) 35%, transparent);padding:1px 6px;border-radius:999px;font-size:10.5px";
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
          activateStep(8);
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
        tr.style.borderBottom = "1px solid var(--c-line-soft)";
        tr.innerHTML = `<td style="padding:8px;font-weight:700;color:var(--c-tungsten)">CH${String(c.n).padStart(2, "0")}</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px;color:var(--c-strong)">${c.title || `Chapter ${c.n}`}</td>` +
          `<td style="padding:8px">${c.n}</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px">-</td>` +
          `<td style="padding:8px;color:var(--c-muted)">${c.starts_with || ""} (${c.words || 0} words)</td>` +
          `<td style="padding:8px;color:var(--c-faint)">Pending plan</td>`;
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
        if (summaryEl) summaryEl.textContent = "Syncing Step 07 Story Outline & Beat Sheet from Step 08 Screenplay…";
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
        const cfg = _v2JobConfigForStep(7);
        if (summaryEl) summaryEl.textContent = "Starting story breakdown & beat sheet generation…";
        try {
          const o = await v2WriterForStep(7);
          await callApi("/api/read_it_in", { project: slug, engine: o.engine || "local", claude_model: o.claude_model, force: true });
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
        if (currentStep === 7) loadV2StoryBreakdown();
      });
    }
  }

  // ===== STEP 08: MULTI-SCENE SCREENPLAY EDITOR =====
  let spScenesData = [];
  let spFlagsData = {};
  let spActiveIdx = 0;
  let spViewMode = "single"; // "single" | "all"
  let spSourceKind = "adaptation"; // "adaptation" | "readin" | "chapters"
  let spFilter = "ADT"; // "A" | "D" | "T" | "AD" | "AT" | "DT" | "ADT" - default to All, so action-only scenes are not shown empty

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
        meta.innerHTML = `<strong style="color:var(--c-tungsten)">${s.id}</strong>: <strong style="color:var(--c-strong)">${s.title || ""}</strong>${dur}${summary}`;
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
          card.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:8px;padding:12px;";
          const headRow = document.createElement("div");
          headRow.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;";
          const title = document.createElement("strong");
          title.style.color = "var(--c-tungsten)";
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
          // the AI rewrite lives in the one-scene editor: from here it opens this scene there, at its instructions box
          const aiBtn = document.createElement("button");
          aiBtn.type = "button";
          aiBtn.className = "btn btn--primary";
          aiBtn.style.cssText = "padding:3px 10px;font-size:var(--text-xs)";
          aiBtn.textContent = "✨ Update Scene (AI)";
          aiBtn.title = `Open ${s.id} and write what the AI should change`;
          aiBtn.addEventListener("click", () => {
            spActiveIdx = idx;
            spViewMode = "single";
            renderV2Screenplay();
            const box = $("v2SpInstructions");
            if (box) {
              box.scrollIntoView({ block: "center" });
              box.focus();
            }
          });
          const btns = document.createElement("div");
          btns.style.cssText = "display:flex;gap:6px;flex-wrap:wrap";
          btns.append(editBtn, aiBtn);
          headRow.appendChild(title);
          headRow.appendChild(btns);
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
            hInp.style.cssText = "width:100%;box-sizing:border-box;padding:5px 8px;margin-bottom:6px;background:var(--c-sunk);color:var(--c-blue);font-family:var(--font-mono);font-size:var(--text-xs);font-weight:700;border:1px solid var(--c-line);border-radius:4px;";
            const bArea = document.createElement("textarea");
            bArea.rows = 6;
            bArea.value = curBody;
            bArea.spellcheck = false;
            bArea.setAttribute("aria-label", `${s.id} scene script`);
            bArea.style.cssText = "width:100%;box-sizing:border-box;padding:8px;background:var(--c-sunk);color:var(--c-text);font-family:var(--font-mono);font-size:var(--text-xs);line-height:1.5;border:1px solid var(--c-line);border-radius:4px;resize:vertical;";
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
            slugLine.style.cssText = "font-family:var(--font-mono);font-size:var(--text-xs);color:var(--c-blue);margin-bottom:6px;";
            slugLine.textContent = curHeading || "(No heading yet)";
            card.appendChild(slugLine);

            const pre = document.createElement("pre");
            pre.style.cssText = "margin:0;white-space:pre-wrap;font-family:var(--font-mono);font-size:var(--text-xs);color:var(--c-text);line-height:1.5;max-height:180px;overflow:auto;";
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
          const o = await v2WriterForStep(8);   // the writer chosen in "Choose the AI to Write Prompts"
          await callApi("/api/screenplay_edit", {
            project: slug,
            action: "rewrite_scene",
            scene: s.id,
            instructions: instructions,
            engine: o.engine || "local",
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

    // Import screenplay (.fdx or .fountain) — list files in steps/08_script/ first (matching Manual), with Browse fallback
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
        backdrop.style.cssText = "position:fixed;inset:0;background:color-mix(in srgb, var(--c-sunk) 82%, transparent);backdrop-filter:blur(5px);display:flex;align-items:center;justify-content:center;z-index:9999;padding:16px";
        const box = document.createElement("div");
        box.style.cssText = "background:var(--c-field);border:1px solid var(--c-tungsten);border-radius:12px;max-width:480px;width:100%;padding:18px;color:var(--c-strong);box-shadow:0 20px 50px rgba(0,0,0,0.75)";
        box.innerHTML = `<h3 style="margin:0 0 8px;font-size:16px;color:var(--c-tungsten)">📥 Import Screenplay (.fdx / .fountain)</h3>
          <p style="margin:0 0 12px;font-size:12.5px;color:var(--c-text)">Pick a screenplay file from <code>steps/08_script/</code> or <code>books/</code>, or browse your computer:</p>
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
          rowBtn.style.cssText = "justify-content:space-between;text-align:left;padding:8px 10px;border:1px solid var(--c-line);border-radius:6px;font-size:12.5px";
          rowBtn.innerHTML = `<span><strong>${f.name}</strong> <span style="color:var(--c-muted);font-size:11px">(${f.location})</span></span><span style="color:var(--c-tungsten);font-size:11px">Import →</span>`;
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
      mcpStatus.style.color = isErr ? "var(--c-red)" : "var(--c-ok)";
      mcpStatus.textContent = "";
      const span = document.createElement("span");
      span.textContent = msg;
      mcpStatus.appendChild(span);
      links.forEach(({ label, href, external }) => {
        if (!href) return;
        const a = document.createElement("a");
        a.href = href;
        a.textContent = label;
        a.style.cssText = "margin-left:8px;color:var(--c-blue);text-decoration:underline;font-weight:600";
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
          msg.style.color = "var(--c-tungsten)";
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
            msg.style.color = "var(--c-ok)";
            msg.textContent = `✓ Saved all ${savedN} scene script(s) & updated storyline sync.`;
          }
        } catch (err) {
          if (msg) {
            msg.style.color = "var(--c-red)";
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
        if (currentStep === 8) loadV2Screenplay();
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
      statusEl.style.color = "var(--c-muted)";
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
        statusEl.style.color = "var(--c-ok)";
        statusEl.textContent = `✓ Saved (${r.dialect || dialect || "custom"} · ${r.mode || "dialogue"} mode)${r.note ? " — " + r.note : ""}`;
      }
      if (currentStep === 15) await loadV2VoiceCast();
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = "var(--c-red)";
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
      const slugAp = (($("proj") && $("proj").value) || activeProject || "").trim();
      const rec = await callApi(`/api/autopilot_recommend?look=${encodeURIComponent(look)}&step=${encodeURIComponent(stepMeta.id)}&hardware=${encodeURIComponent(hw)}&project=${encodeURIComponent(slugAp)}`);
      const recBadges = document.querySelectorAll(`.step-panel[data-step="${currentStep}"] .autopilot-badge`);
      const isFluxFallback = rec && !rec.from_plan && (rec.model === "flux1_dev" || /flux1?[\s._-]*dev/i.test(rec.label || "") || /FLUX\.1-dev: State-of-the-art cinematic lighting/i.test(rec.why || ""));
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

  // ===== STEP 09: CONTINUITY & WORLD RULES =====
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
          cbStatusEl.innerHTML = `<strong style="color:var(--c-strong)">${nc} characters, ${nl} locations, ${np} props</strong> · ` +
            (gate.approved ? `<span style="color:var(--c-ok)">✓ Approved ${gate.approved_at ? gate.approved_at.slice(0, 16).replace("T", " ") : ""}</span>` : `<span style="color:var(--c-tungsten)">Not approved yet — click ✓ Approve Continuity Book to unlock Shot List.</span>`);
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
            det.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;padding:8px 10px;";
            const sum = document.createElement("summary");
            sum.style.cssText = "cursor:pointer;font-weight:700;color:var(--c-tungsten);font-size:var(--text-xs);";
            sum.textContent = `${label} (${items.length})`;
            det.appendChild(sum);
            items.forEach(item => {
              const row = document.createElement("div");
              row.style.cssText = "display:flex;gap:8px;align-items:flex-start;margin-top:8px;flex-wrap:wrap;";
              const nm = document.createElement("strong");
              nm.style.cssText = "min-width:120px;padding-top:6px;font-size:var(--text-xs);color:var(--c-strong);";
              nm.textContent = item.name || "";
              const val = item.token || item.description || "";
              const inp = document.createElement("textarea");
              inp.value = val;
              inp.setAttribute("aria-label", `Continuity book ${kind.replace(/s$/, "")} ${item.name || ""}`);
              inp.rows = Math.max(2, Math.min(6, Math.ceil(Math.max(val.length, 1) / 85)));
              inp.style.cssText = "flex:1;min-width:240px;padding:6px 8px;background:var(--c-surface);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font:inherit;font-size:var(--text-xs);line-height:1.45;resize:vertical;white-space:pre-wrap;";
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
        det.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:8px;padding:8px 10px;";

        const charsTxt = (s.characters || []).map(c => c.name).join(", ") || "No characters listed";
        const placeName = s.location || (s.place && s.place.name) || "Unspecified set";
        const lockedCharCount = (s.characters || []).filter(c => c.locked && (c.locked.token || c.locked.reference)).length;
        const placeLocked = Boolean(s.place && s.place.locked && s.place.locked.reference);
        const anyLocked = lockedCharCount > 0 || placeLocked;

        const sum = document.createElement("summary");
        sum.style.cssText = "cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;list-style:none;";
        const sumLeft = document.createElement("div");
        sumLeft.innerHTML = `<strong style="color:var(--c-tungsten)">${s.id}</strong> <strong style="color:var(--c-strong)">${s.title || ""}</strong> &mdash; <span style="color:var(--c-text)">Cast: ${charsTxt}</span> · <span style="color:var(--c-muted)">Set: ${placeName}</span>`;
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
        body.style.cssText = "margin-top:10px;padding-top:10px;border-top:1px solid var(--c-line-soft);display:flex;flex-direction:column;gap:10px;";
        const sceneMsg = document.createElement("div");
        sceneMsg.style.cssText = "font-size:11px;color:var(--c-ok);min-height:14px;";

        const sendLock = async (payload, okMsg) => {
          sceneMsg.style.color = "var(--c-tungsten)";
          sceneMsg.textContent = payload.remove ? "Removing…" : "Saving lock…";
          try {
            const updated = await callApi("/api/cast_lock", { project: slug, scene: s.id, ...payload });
            renderV2ContLocks(updated);
            const reopened = locksList.querySelector(`details[data-scene-id="${s.id}"]`);
            if (reopened) {
              reopened.open = true;
              const m = reopened.querySelector(".v2-cont-lock-msg");
              if (m) { m.style.color = "var(--c-ok)"; m.textContent = okMsg; }
            }
          } catch (err) {
            sceneMsg.style.color = "var(--c-red)";
            sceneMsg.textContent = "Could not save lock: " + (err.message || err);
          }
        };

        const addCharEditor = (c) => {
          const isLocked = Boolean(c.locked && (c.locked.token || c.locked.reference));
          const card = document.createElement("div");
          card.style.cssText = "padding:8px 10px;background:var(--c-field);border:1px solid " + (isLocked ? "rgba(16,185,129,0.45)" : "#263248") + ";border-radius:6px;display:flex;flex-direction:column;gap:6px;";

          const hdr = document.createElement("div");
          hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;";
          const nm = document.createElement("strong");
          nm.style.color = "var(--c-strong)";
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
          ta.value = (c.locked && c.locked.token) || c.current || "";
          ta.placeholder = `Scene-specific costume, prop, or appearance for ${c.name} in ${s.id}…`;
          ta.setAttribute("aria-label", `${c.name} in ${s.id} continuity`);
          ta.style.cssText = "width:100%;padding:6px 8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:5px;font:inherit;font-size:11px;";
          card.appendChild(ta);

          const ctrlRow = document.createElement("div");
          ctrlRow.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";

          const thumb = document.createElement("img");
          thumb.style.cssText = "width:34px;height:34px;border-radius:4px;object-fit:cover;border:1px solid var(--c-line);display:none;";
          const sel = document.createElement("select");
          sel.style.cssText = "flex:1;min-width:180px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:5px;padding:4px 6px;font-size:11px;";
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
              sceneMsg.style.color = "var(--c-tungsten)";
              sceneMsg.textContent = `Edit ${c.name}'s costume description or pick a reference image to lock ${s.id}.`;
              return;
            }
            sendLock({ kind: "character", name: c.name, token: tok, reference: sel.value }, `✓ Locked ${c.name} for ${s.id}.`);
          });

          const btnUnlock = document.createElement("button");
          btnUnlock.type = "button";
          btnUnlock.className = "btn btn--ghost";
          btnUnlock.style.cssText = "padding:4px 10px;font-size:11px;color:var(--c-red);";
          btnUnlock.textContent = "🔓 Unlock";
          btnUnlock.disabled = !isLocked;
          btnUnlock.addEventListener("click", () => {
            sendLock({ kind: "character", name: c.name, token: "", reference: "" }, `✓ Unlocked ${c.name} in ${s.id}.`);
          });

          // Take the character out of this scene: its place in the scene's cast (film plan), its lock here and the
          // scene's shots. The continuity book and the other scenes keep it.
          const btnRemove = document.createElement("button");
          btnRemove.type = "button";
          btnRemove.className = "btn btn--ghost";
          btnRemove.style.cssText = "padding:4px 10px;font-size:11px;color:var(--c-red);margin-left:auto;";
          btnRemove.textContent = "✕ Remove from scene";
          btnRemove.title = `Take ${c.name} out of ${s.id}: the scene's cast, its lock here and its shots. Other scenes keep ${c.name}.`;
          btnRemove.setAttribute("aria-label", `Remove ${c.name} from ${s.id}`);
          btnRemove.addEventListener("click", () => {
            if (c.pending) { card.remove(); return; }            // picked from the list, never saved: nothing to delete
            if (!confirm(`Remove ${c.name} from ${s.id}?\n\nThey leave this scene's cast, its lock and its shots. The continuity book and other scenes keep them.`)) return;
            sendLock({ kind: "character", name: c.name, remove: true }, `✓ Removed ${c.name} from ${s.id}.`);
          });

          ctrlRow.appendChild(thumb);
          ctrlRow.appendChild(sel);
          ctrlRow.appendChild(btnLock);
          ctrlRow.appendChild(btnUnlock);
          ctrlRow.appendChild(btnRemove);
          card.appendChild(ctrlRow);
          body.appendChild(card);
        };

        if ((s.characters || []).length) {
          s.characters.forEach(addCharEditor);
        } else {
          const noneMsg = document.createElement("div");
          noneMsg.style.cssText = "color:var(--c-muted);font-size:11px;";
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
          addSel.style.cssText = "background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:5px;padding:3px 6px;font-size:11px;";
          addSel.appendChild(new Option("➕ Add character lock to this scene…", ""));
          extraChars.forEach(ec => addSel.appendChild(new Option(ec.name, ec.name)));
          addSel.addEventListener("change", () => {
            const pick = extraChars.find(ec => ec.name === addSel.value);
            if (!pick) return;
            addCharEditor({ name: pick.name, current: pick.token || "", locked: {}, references: pick.references || [], pending: true });
            addSel.value = "";
          });
          addRow.appendChild(addSel);
          body.appendChild(addRow);
        }

        // Location / Set Reference Lock row
        const locCard = document.createElement("div");
        locCard.style.cssText = "padding:8px 10px;background:var(--c-field);border:1px solid " + (placeLocked ? "rgba(16,185,129,0.45)" : "#263248") + ";border-radius:6px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;";
        const locLbl = document.createElement("strong");
        locLbl.style.color = "var(--c-tungsten)";
        locLbl.textContent = `🏛️ Set: ${placeName}`;
        const locSel = document.createElement("select");
        locSel.style.cssText = "flex:1;min-width:180px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:5px;padding:4px 6px;font-size:11px;";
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
      if (locksSum) locksSum.textContent = "Run Story Breakdown (Step 07) to populate per-scene locks.";
    }

    if (badgeEl) {
      badgeEl.textContent = `✓ Rules Loaded (${slug})`;
      badgeEl.className = "status-badge status-badge--synced";
    }
  }

  let v2PropsItems = [];

  function _readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("Could not read selected image file."));
      reader.readAsDataURL(file);
    });
  }

  // Step 11: the character's id, and the other character it can be linked to by hand (off unless picked)
  function castLinkRow(c, rows, slug) {
    const names = [c.name, ...(c.aliases || [])].map(n => n.toLowerCase());
    const me = rows.find(r => names.includes(r.name.toLowerCase()));
    const box = document.createElement("div");
    box.className = "v2-cast-link";
    box.style.cssText = "margin-bottom:6px;";
    const lbl = document.createElement("label");
    lbl.className = "f";
    lbl.textContent = "Linked to";
    const sel = document.createElement("select");
    sel.id = `v2CastLink_${c.name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}`;
    lbl.htmlFor = sel.id;
    sel.style.cssText = "width:100%;padding:5px 7px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:11px;";
    sel.appendChild(new Option("Not linked", ""));
    rows.filter(r => r !== me).forEach(r => sel.appendChild(new Option(r.name, r.name)));
    sel.value = (me && me.link) || "";
    sel.disabled = !me;
    const hint = document.createElement("div");
    hint.style.cssText = "font-size:10px;line-height:15px;min-height:30px;color:var(--c-muted);margin-top:2px;";   // two lines on every card: the fields below line up
    hint.setAttribute("role", "status");
    const say = () => {
      const from = me ? rows.filter(r => r.link === me.name).map(r => r.name) : [];
      hint.textContent = !me ? "Save this character first to give it an ID."
        : `ID: ${me.id}` + (from.length ? ` · ${from.join(", ")} linked to this character` : "")
          + (sel.value ? " · each scene uses the one it names; looks are not shared" : "");
    };
    say();
    sel.addEventListener("change", async () => {
      const before = me.link || "";
      sel.disabled = true;
      try {
        await callApi("/api/character_links", { project: slug, character: me.name, target: sel.value });
        await loadV2Cast();
      } catch (err) {
        sel.value = before;
        sel.disabled = false;
        hint.textContent = "The link was not saved: " + (err.message || err);
      }
    });
    box.append(lbl, sel, hint);
    return box;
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

  // A text box that shows all of its text (studio.css makes it as tall as it) but holds one paragraph, as a
  // one-line box does: Enter finishes the edit, pasted line breaks become spaces.
  function _v2WholeTextBox() {
    const ta = document.createElement("textarea");
    ta.rows = 1;
    ta.classList.add("v2-whole-text");
    ta.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); ta.blur(); } });
    ta.addEventListener("input", () => { if (/[\r\n]/.test(ta.value)) ta.value = ta.value.replace(/\s*[\r\n]+\s*/g, " "); });
    return ta;
  }

  function attachPromptGenAndImportTools({ container, textarea, getProject, kind, getName, getContext, getShot, setStatus, compact }) {
    if (!container || !textarea) return;
    const pad = compact ? "padding:4px 8px;font-size:11px;" : "padding:5px 10px;font-size:var(--text-xs);";

    const btnGenPrompt = document.createElement("button");
    btnGenPrompt.type = "button";
    btnGenPrompt.className = "btn btn--secondary";
    btnGenPrompt.style.cssText = pad;
    btnGenPrompt.textContent = "✨ Generate Prompt";
    const fromSteps = typeof getShot === "function";          // a keyframe: written from its shot in Steps 02-14
    btnGenPrompt.title = fromSteps
      ? "Write this shot's prompt from Steps 02–14: its cast, set, props, action, light and the film style. The local AI (Ollama) words it; without it Studio builds it itself"
      : "Generate a detailed local-GPU prompt (uses Ollama/local LLM first) into the editable box";
    btnGenPrompt.addEventListener("click", async () => {
      const slug = typeof getProject === "function" ? getProject() : "";
      const name = typeof getName === "function" ? getName() : "";
      const ctx = typeof getContext === "function" ? getContext() : "";
      btnGenPrompt.disabled = true;
      if (fromSteps) {
        try { await _v2KfWritePrompt(slug, getShot(), textarea); }
        catch (err) { if (setStatus) setStatus("Generate prompt failed: " + (err.message || err), true); }
        finally { btnGenPrompt.disabled = false; }
        return;
      }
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
      modal.style.cssText = "position:fixed;inset:0;z-index:9999;background:color-mix(in srgb, var(--c-sunk) 90%, transparent);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:20px;gap:12px;";
      modal.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;width:min(1100px,95vw);gap:10px;color:var(--c-strong);font-size:13px;">
          <strong id="v2ImgViewerCap"></strong>
          <div style="display:flex;gap:8px;align-items:center;">
            <span id="v2ImgViewerCount" style="color:var(--c-muted);font-size:12px;"></span>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerPrev" style="padding:4px 10px">◀ Prev</button>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerNext" style="padding:4px 10px">Next ▶</button>
            <a id="v2ImgViewerTab" href="#" target="_blank" rel="noopener" class="btn btn--secondary" style="padding:4px 10px;text-decoration:none">↗ Open Tab</a>
            <button type="button" class="btn btn--ghost" id="v2ImgViewerClose" style="padding:4px 10px">✕ Close</button>
          </div>
        </div>
        <img id="v2ImgViewerImg" alt="" style="max-width:95vw;max-height:82vh;object-fit:contain;border-radius:8px;border:1px solid var(--c-line);background:var(--c-sunk);">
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

  // Pull from Script also finds what the user deleted here before: say so, and offer to list it again.
  function _v2PropsHidden(slug, names) {
    const box = $("v2PropsHidden");
    if (!box) return;
    box.textContent = "";
    box.style.display = names.length ? "flex" : "none";
    if (!names.length) return;
    const btn = (label, aria, back) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--secondary";
      b.style.cssText = "padding:3px 8px;font-size:var(--text-xs)";
      b.textContent = label;
      b.setAttribute("aria-label", aria);
      b.addEventListener("click", () => _v2PropsPull(slug, back));
      return b;
    };
    const say = document.createElement("span");
    say.textContent = "Also in the story, but you deleted them here. Bring back:";
    box.append(say, ...names.map(n => btn(`↩ ${n}`, `Bring back ${n}`, [n])));
    if (names.length > 1) box.append(btn("↩ All", "Bring back all of them", names));
  }

  async function _v2PropsPull(slug, bringBack) {
    const btns = [$("bV2PropsExtract"), ...document.querySelectorAll("#v2PropsHidden button")].filter(Boolean);
    const sumEl = $("v2PropsSummary");
    btns.forEach(b => { b.disabled = true; });
    if (sumEl) sumEl.textContent = `Scanning "${slug}" script, beats & continuity book for props & backdrops…`;
    try {
      const data = await callApi("/api/v2_props_backdrops_extract", { project: slug, merge_existing: true, bring_back: bringBack || [] });
      if (($("proj")?.value || activeProject || "") !== slug) return;          // another project was opened meanwhile
      v2PropsItems = (data && Array.isArray(data.items)) ? data.items : [];
      renderV2PropsBackdrops(slug);
      _v2PropsHidden(slug, (data && data.hidden) || []);
      if (!v2PropsItems.length && data?.hidden?.length) {
        if (sumEl) sumEl.textContent = "Everything the story has here is something you deleted.";
        $("v2PropsEmpty")?.classList.add("hidden");
      }
    } catch (err) {
      if (sumEl) sumEl.textContent = "Pull failed: " + (err.message || err);
    } finally {
      btns.forEach(b => { b.disabled = false; });
    }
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
        ? `<strong style="color:var(--c-strong)">${allItems.length} item(s)</strong> (${propsCount} props · ${backdropsCount} backdrops · ${imgCount} with visuals)`
        : `No props or backdrops pulled yet for "${slug}". Click ⚡ Pull from Script or ➕ Add Prop / Backdrop.`;
    }

    // Props and backdrops each have their own frame; a frame with nothing in it is not shown.
    const visible = allItems;
    const bgGrid = $("v2BackdropsGrid");
    const emptyEl = $("v2PropsEmpty");
    grid.textContent = "";
    if (bgGrid) bgGrid.textContent = "";
    const showFrame = (id, on) => { const f = $(id); if (f) f.classList.toggle("hidden", !on); };
    showFrame("v2PropsFrame", propsCount > 0);
    showFrame("v2BackdropsFrame", backdropsCount > 0);
    if (emptyEl) {
      emptyEl.classList.toggle("hidden", allItems.length > 0);
      emptyEl.textContent = allItems.length ? "" : "Click ⚡ Pull from Script to scan your screenplay, beats, and continuity book for props & dynamic backdrops. A story with no props or backdrops shows nothing here.";
    }
    if (!visible.length) return;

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
      card.style.cssText = "background:var(--c-sunk);border:1px solid " + (isBackdrop ? "rgba(139,92,246,0.4)" : "rgba(56,189,248,0.3)") + ";border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:8px;";

      const hdr = document.createElement("div");
      hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;";
      const titleWrap = document.createElement("div");
      titleWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
      const nm = document.createElement("strong");
      nm.style.cssText = "color:var(--c-strong);font-size:13px;";
      nm.textContent = it.name || "";
      const kindPill = document.createElement("span");
      kindPill.style.cssText = isBackdrop
        ? "padding:1px 7px;border-radius:999px;background:rgba(139,92,246,0.18);border:1px solid rgba(139,92,246,0.45);color:#c4b5fd;font-size:10px;font-weight:700;"
        : "padding:1px 7px;border-radius:999px;background:rgba(56,189,248,0.16);border:1px solid rgba(56,189,248,0.4);color:#7dd3fc;font-size:10px;font-weight:700;";
      kindPill.textContent = isBackdrop ? "🌌 BACKDROP" : "📦 PROP";
      titleWrap.appendChild(nm);
      titleWrap.appendChild(kindPill);
      if (it.record_id) {
        const idPill = document.createElement("code");
        idPill.style.cssText = "padding:1px 6px;border-radius:4px;background:var(--c-field);color:var(--c-violet);font-size:10px;";
        idPill.textContent = it.record_id;
        idPill.title = "Record ID: keyframes and the continuity book refer to this item by it";
        titleWrap.appendChild(idPill);
      }

      if (it.state || it.home_room) {
        const stPill = document.createElement("span");
        stPill.style.cssText = "padding:1px 6px;border-radius:4px;background:var(--c-line-soft);color:var(--c-text);font-size:10px;";
        stPill.textContent = [it.state, it.home_room].filter(Boolean).join(" · ");
        titleWrap.appendChild(stPill);
      }

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn--ghost";
      btnDel.style.cssText = "padding:2px 6px;font-size:11px;color:var(--c-red);";
      btnDel.textContent = "🗑️";
      btnDel.title = `Delete ${it.name}`;
      hdr.appendChild(titleWrap);
      hdr.appendChild(btnDel);
      card.appendChild(hdr);

      if (Array.isArray(it.scenes) && it.scenes.length) {
        const scRow = document.createElement("div");
        scRow.style.cssText = "font-size:10px;color:var(--c-muted);";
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
          refLbl.style.cssText = "font-size:10px;color:var(--c-muted);";
          refLbl.textContent = "📷 Imported Ref";
          const refImg = document.createElement("img");
          const refFullUrl = it.ref_url + bust;
          refImg.src = refFullUrl;
          refImg.alt = `${it.name} reference photo`;
          refImg.title = "Click to view full-size image";
          refImg.style.cssText = "width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid var(--c-line);background:var(--c-sunk);cursor:zoom-in;";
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
          pltLbl.style.cssText = "font-size:10px;color:var(--c-ok);font-weight:600;";
          pltLbl.textContent = isBackdrop ? "🎨 Backdrop Image" : "🎨 Prop Image";
          const pltImg = document.createElement("img");
          const pltFullUrl = it.image_url + bust;
          pltImg.src = pltFullUrl;
          pltImg.alt = `${it.name} ${isBackdrop ? "backdrop" : "prop"} image`;
          pltImg.title = "Click to view full-size image";
          pltImg.style.cssText = "width:100%;height:110px;object-fit:cover;border-radius:6px;border:1px solid color-mix(in srgb, var(--c-ok) 45%, transparent);background:var(--c-sunk);cursor:zoom-in;";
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
        ph.style.cssText = "width:100%;height:74px;border-radius:6px;border:1px dashed var(--c-line);background:var(--c-sunk);display:flex;align-items:center;justify-content:center;color:var(--c-faint);font-size:11px;text-align:center;padding:8px;";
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
      promptTa.style.cssText = "width:100%;padding:6px 8px;background:var(--c-surface);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font:inherit;font-size:11px;";
      card.appendChild(promptTa);
      mountRefPrompt(propRefSlot, 10, it.name, promptTa);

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
      btnImportConv.style.cssText = "padding:4px 8px;font-size:11px;border-color:color-mix(in srgb, var(--c-blue) 50%, transparent);color:var(--c-blue);";
      btnImportConv.textContent = "📷 Import & Convert";
      btnImportConv.title = "Import a photo, convert it AS-IS to the Step 02 style, run image-to-text to update prompts; the later steps follow when you click Approve & Next";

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
      msg.style.cssText = "font-size:11px;color:var(--c-muted);min-height:14px;";
      if (it.vision_engine) {
        msg.textContent = `✓ Prompt synced from photo (${it.vision_engine})`;
        msg.style.color = "var(--c-ok)";
      }

      btnSave.addEventListener("click", async () => {
        btnSave.disabled = true;
        msg.style.color = "var(--c-tungsten)";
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
          msg.style.color = "var(--c-ok)";
          msg.textContent = kfN ? `✓ Saved & updated ${kfN} Step 18 prompt(s).` : "✓ Saved to Step 10 & Continuity Book.";
        } catch (err) {
          msg.style.color = "var(--c-red)";
          msg.textContent = "Save failed: " + (err.message || err);
        } finally {
          btnSave.disabled = false;
        }
      });

      btnGen.addEventListener("click", async () => {
        btnGen.disabled = true;
        msg.style.color = "var(--c-tungsten)";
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
          msg.style.color = "var(--c-ok)";
          msg.textContent = `✓ Generated via ${(r && r.model) || "local renderer"}.`;
          await loadV2PropsBackdrops(slug);
        } catch (err) {
          msg.style.color = "var(--c-red)";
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
        msg.style.color = "var(--c-tungsten)";
        msg.textContent = pendingConvertNow
          ? "Importing photo, converting as-is, running image-to-text…"
          : "Importing photo, running image-to-text…";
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
          if (r && r.reference_prompt && window.studioRefPrompt) window.studioRefPrompt.show(r.reference_prompt);
          const visOk = r && r.vision_sync && r.vision_sync.ok;
          const statusNote = visOk
            ? "✓ Imported, prompt updated via vision; later steps follow when you click Approve & Next."
            : "✓ Imported; later steps follow when you click Approve & Next.";
          const sEl = $("v2PropsSummary");
          if (sEl) sEl.innerHTML += ` · <span style="color:var(--c-ok)">${statusNote}</span>`;
        } catch (err) {
          msg.style.color = "var(--c-red)";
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
          msg.style.color = "var(--c-red)";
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
        setStatus: (t, isErr) => { msg.style.color = isErr ? "var(--c-red)" : "var(--c-ok)"; msg.textContent = t; },
        compact: true,
      });
      actions.appendChild(btnGen);
      if (it.ref_url) {
        const btnReconv = document.createElement("button");
        btnReconv.type = "button";
        btnReconv.className = "btn btn--ghost";
        btnReconv.style.cssText = "padding:4px 8px;font-size:11px;color:var(--c-ok);";
        btnReconv.textContent = "🎨 Re-convert Ref";
        btnReconv.addEventListener("click", async () => {
          btnReconv.disabled = true;
          msg.style.color = "var(--c-tungsten)";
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
            msg.style.color = "var(--c-red)";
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
      ((isBackdrop && bgGrid) ? bgGrid : grid).appendChild(card);
    });
  }

  async function loadV2PropsBackdrops(slugArg) {
    const selProj = $("proj");
    const slug = slugArg || (selProj && selProj.value) || activeProject || "";
    const sumEl = $("v2PropsSummary");
    const badgeEl = $("v2PropsBadge");
    const grid = $("v2PropsGrid");
    if (!grid) return;
    _v2PropsHidden(slug, []);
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

    if (btnExtract) {
      btnExtract.addEventListener("click", async () => {
        const selProj = $("proj");
        const slug = (selProj && selProj.value) || activeProject || "";
        if (!slug) { alert("Pick or save a book in Step 01 first."); return; }
        _v2PropsPull(slug);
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
        const cfg = _v2JobConfigForStep(9);
        if (statusEl) statusEl.textContent = `Starting continuity book generation for "${slug}"…`;
        if (logEl) logEl.classList.add("hidden");
        try {
          const o = await v2WriterForStep(9);
          await callApi("/api/continuity_book", {
            project: slug,
            engine: o.engine || "local",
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
          if (window.V2StepLock) window.V2StepLock.refresh();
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
        if (currentStep === 9) loadV2Continuity();
      });
    }
  }

  // ===== STEP 03 & STEP 19: HARDWARE SELECTION & GEMINI OMNI 1.2 FLASH =====
  const V2_HW_LABELS = {
    gemini: "Google Gemini API (Omni 1.2 Flash)",
    huggingface: "Hugging Face Spaces (ZeroGPU)",
    cloud_api: "Direct Cloud API (Fal / Replicate)",
    kaggle: "Kaggle Dual T4",
    computer: "Local Computer GPU",
  };
  let v2SelectedHardware = "computer";
  let hwReady = false;                 // a choice made before the page is set up is not saved
  let v2GpuProfile = null;
  let v2OmniInteractions = {};

  // Step 03's choice belongs to the project (steps/03_hardware/hardware.json): each project keeps its own
  function _v2SaveProjectHardware(key) {
    const slug = (($("proj") && $("proj").value) || activeProject || "").trim();
    if (!slug) return;
    callApi("/api/v2_hardware", { project: slug, hardware: key }).catch(() => {});
  }

  async function loadV2ProjectHardware() {
    const slug = (($("proj") && $("proj").value) || activeProject || "").trim();
    if (!slug) return;
    try {
      const res = await callApi(`/api/v2_hardware?project=${encodeURIComponent(slug)}`);
      if (res && res.hardware && res.hardware !== v2SelectedHardware) selectV2Hardware(res.hardware, { fromProject: true });
      else if (res && !res.hardware) _v2SaveProjectHardware(v2SelectedHardware);   // first time: keep what it runs on now
    } catch (_) { /* the choice on the page stays */ }
  }

  function selectV2Hardware(hwKey, opts) {
    const fromProject = !!(opts && opts.fromProject);
    const key = V2_HW_LABELS[hwKey] ? hwKey : "computer";
    v2SelectedHardware = key;

    document.querySelectorAll(".v2-hw-card").forEach(card => {
      const active = card.dataset.hw === key;
      card.style.borderColor = active ? "var(--c-tungsten)" : "var(--c-line-soft)";
      card.style.background = active ? "color-mix(in srgb, var(--c-tungsten) 10%, transparent)" : "var(--c-surface)";
      card.style.boxShadow = active ? "0 0 14px color-mix(in srgb, var(--c-tungsten) 25%, transparent)" : "none";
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
      status.innerHTML = `<strong style="color:var(--c-tungsten)">Active Backend:</strong> ${V2_HW_LABELS[key]} &mdash; Autopilot and video/image runners will target this backend.`;
    }
    try { localStorage.setItem("studio_v2_hardware", key); } catch (e) {}
    if (!fromProject && hwReady) _v2SaveProjectHardware(key);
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
        omniBadge.textContent = ready ? "✓ Omni 1.2 Flash Ready" : "Configure GEMINI_API_KEY in Step 03";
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
    // Bind all 5 hardware backend cards and their Select buttons in Step 03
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
    selectV2Hardware(savedHw, { fromProject: true });        // until the project's own choice has loaded
    hwReady = true;
    loadV2ProjectHardware();
    if ($("proj")) $("proj").addEventListener("change", () => loadV2ProjectHardware());

    const btnLocalVid = $("bV2RunLocalVideo");
    const btnLocalVidBatch = $("bV2RunLocalVideoBatch");
    const btnReloadVid = $("bV2ReloadVideos");
    if (btnReloadVid) btnReloadVid.addEventListener("click", () => loadV2VideoClips());
    // A different project: drop Step 19's clips, shot list and status at once (they used to stay until a page reload).
    const selProjVid = $("proj");
    if (selProjVid) {
      selProjVid.addEventListener("change", () => {
        const grid = $("v2VideoClipsGrid");
        if (grid) grid.textContent = "";
        if (window.StudioCentre) window.StudioCentre.filmStrip($("v2ClipStrip"), []);
        const st = $("v2LocalVideoStatus");
        if (st) st.textContent = "";
        const sel = $("v2LocalVideoShotSelect");
        if (sel) sel.textContent = "";
        if ($("v2LocalVideoCfg")) $("v2LocalVideoCfg").value = "";
        if ($("v2LocalVideoBatchScenes")) $("v2LocalVideoBatchScenes").value = "";
        loadV2VideoClips();
        showV2VideoQueueResume(selProjVid.value);
      });
    }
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
        const dur = parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4;
        const st = $("v2LocalVideoStatus");
        const shot = v2ClipShots.find(s => s.id === shotId);
        if (shot && !_v2ClipReady(shot)) {
          _v2ClipSay(`${shotId} has no keyframe yet: make it in Step 18${shot.text_ok ? `, or choose "From text" on its card below` : ""}.`, true);
          return;
        }
        const payload = _v2ClipBody(slug, shotId, dur);
        const stopBusy = startBusyFeedback(btnLocalVid, $("v2LocalVideoCard"), `Synthesizing ${shotId} video locally…`);
        _v2ClipSay(`Synthesizing ${shotId} (${dur}s) via ${_v2ClipModel(payload)}…`);
        try {
          const cfgVal = parseFloat($("v2LocalVideoCfg")?.value || "");
          if (Number.isFinite(cfgVal)) payload.motion_cfg = cfgVal;
          const res = await runV2ClipWithProgress(payload, st, shotId);
          _v2ClipRendered(slug, payload);
          _v2ClipSay(_v2ClipDone(shotId, res));
          await loadV2VideoClips();
        } catch (err) {
          if (err && err.name === "RenderCancelled") { if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = `⏹ Cancelled ${shotId}; its earlier clip (if any) is kept.`; } return; }
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Local video synthesis failed: " + (err.message || err); }
        } finally {
          stopBusy();
        }
      });
    }
    if ($("bV2ClearVideoQueue")) {
      $("bV2ClearVideoQueue").addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) return;
        await callApi("/api/v2_video_queue", { project: slug, action: "clear" }).catch(() => {});
        const st = $("v2LocalVideoStatus");
        if (st) { st.style.color = "var(--c-muted)"; st.textContent = "Batch checkpoint cleared."; }
      });
    }
    if (btnLocalVidBatch) {
      btnLocalVidBatch.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) return;
        const dur = parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4;
        const st = $("v2LocalVideoStatus");
        const stopBusy = startBusyFeedback(btnLocalVidBatch, $("v2LocalVideoCard"), "Synthesizing the remaining shots…");
        try {
          const kf = await callApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
          const allKf = (kf.scenes || []).flatMap(sc => sc.shots || []).filter(_v2ClipReady);
          if (!allKf.length) {
            if (st) { st.style.color = "var(--c-red)"; st.textContent = "No shot is ready yet. Generate keyframes in Step 18, or choose From text on a shot with nobody in it."; }
            return;
          }
          // Feature-length queue: limit to a scene/chapter range, skip shots that already have a clip (resume),
          // checkpoint after every shot (render_queue.json survives a reload or restart), retry each failure once.
          const sceneSpec = ($("v2LocalVideoBatchScenes")?.value || "").trim();
          const sceneSet = v2ParseSceneRange(sceneSpec);
          if (sceneSet === false) {
            if (st) { st.style.color = "var(--c-red)"; st.textContent = `Bad scene range "${sceneSpec}": use e.g. 3-5 or 1,4,7-8.`; }
            return;
          }
          const inRange = allKf.filter(s => !sceneSet || sceneSet.has(parseInt(String(s.id).slice(1, 4), 10)));
          const pending = inRange.filter(s => !s.has_video);
          const skipped = inRange.length - pending.length;
          if (!pending.length) {
            if (st) { st.style.color = "var(--c-ok)"; st.textContent = `✓ All ${inRange.length} ready shot(s)${sceneSpec ? ` in scenes ${sceneSpec}` : ""} already have rendered video clips (nothing to resume).`; }
            callApi("/api/v2_video_queue", { project: slug, action: "clear" }).catch(() => {});
            return;
          }
          const failed = [];
          const doneIds = inRange.filter(s => s.has_video).map(s => s.id);
          const saveCheckpoint = (rest) => callApi("/api/v2_video_queue", {
            project: slug, action: "save", scenes: sceneSpec, pending: rest, done: doneIds, failed,
          }).catch(() => {});
          await saveCheckpoint(pending.map(s => s.id));
          let doneCount = 0;
          for (let i = 0; i < pending.length; i++) {
            const s = pending[i];
            const shotDur = Number(s.seconds) || dur;
            if (st) {
              st.style.color = "var(--c-ok)";
              st.textContent = `Synthesizing ${s.id} (${i + 1}/${pending.length}` + (skipped ? `, ${skipped} already done` : "") + ")…";
            }
            const payload = _v2ClipBody(slug, s.id, shotDur);
            const batchCfg = parseFloat($("v2LocalVideoCfg")?.value || "");
            if (Number.isFinite(batchCfg)) payload.motion_cfg = batchCfg;
            let lastErr = null;
            for (let attempt = 1; attempt <= 2; attempt++) {
              try {
                await runV2ClipWithProgress(payload, st, `${s.id} (${i + 1}/${pending.length})` + (attempt > 1 ? " — retry" : ""));
                _v2ClipRendered(slug, payload);
                lastErr = null;
                break;
              } catch (shotErr) {
                if (shotErr && shotErr.name === "RenderCancelled") throw shotErr;
                lastErr = shotErr;
                if (attempt < 2 && st) { st.style.color = "var(--c-tungsten)"; st.textContent = `⚠ ${s.id} failed (${shotErr?.message || shotErr}) — retrying once…`; }
              }
            }
            if (lastErr) {
              failed.push({ id: s.id, error: String(lastErr?.message || lastErr), tries: 2 });
              if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = `⚠ ${s.id} failed twice (${lastErr?.message || lastErr}) — continuing queue…`; }
            } else {
              doneCount++;
              doneIds.push(s.id);
            }
            await saveCheckpoint(pending.slice(i + 1).map(p => p.id));
          }
          if (!failed.length) callApi("/api/v2_video_queue", { project: slug, action: "clear" }).catch(() => {});
          if (st) {
            st.style.color = failed.length ? "var(--c-tungsten)" : "var(--c-ok)";
            st.textContent = `✓ Batch complete: ${doneCount} rendered` +
              (skipped ? `, ${skipped} skipped (already done)` : "") +
              (failed.length ? `, ${failed.length} failed (${failed.map(f => f.id).join(", ")}) — click Batch again to retry failed.` : "!");
          }
          await loadV2VideoClips();
        } catch (err) {
          if (err && err.name === "RenderCancelled") {
            if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = "⏹ Cancelled: completed clips are saved; click Batch again to resume."; }
            await loadV2VideoClips();
            return;
          }
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Batch video synthesis stopped: " + (err.message || err); }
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

  function populateStyleSelect(selEl, selectedVal = "", emptyLabel = "Book Default (Step 02)") {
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

  // ===== STEP 11: CAST & CHARACTERS =====
  // Force-refresh a cast character's Step 12 turnaround images after its dossier/wardrobe changed.
  // Re-renders Front first (fresh seed), then any existing 3/4 and Profile views (they are conditioned on Front).

  async function loadV2Cast() {
    const selProj = $("proj");
    const slug = (selProj && selProj.value) || activeProject || "";
    const grid = $("v2CastGrid");
    const summaryEl = $("v2CastSummary");
    const badgeEl = $("v2CastBadge");

    if (!grid) return;

    await loadV2CharacterTypes();
    populateArchetypeSelect($("v2CastNewArchetype"), "");
    populateStyleSelect($("v2CastNewStyle"), "", "Book Default (Step 02)");
    populateStyleSelect($("v2CastImportStyle"), "", "Book Default (Step 02)");

    if (!slug) {
      grid.textContent = "";
      if (window.StudioCentre) window.StudioCentre.lineup($("v2CastLineup"), []);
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

    // 1. Saved character dossiers (and any Step 09 removed-cast exclusions)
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

    // 1b. Step 09 Continuity (authoritative script-synced descriptions take priority over stale Coverage). Once it has a
    // cast, it decides who is in the film: the book's read-in (Coverage) only fills in roles, it adds no characters.
    let continuityCast = false;
    try {
      const cb = await callApi(`/api/continuity_book?project=${encodeURIComponent(slug)}`);
      const cbChars = (cb && cb.book && Array.isArray(cb.book.characters)) ? cb.book.characters : [];
      continuityCast = cbChars.some(c => c && c.name);
      cbChars.forEach(c => {
        if (!c || !c.name) return;
        const tok = String(c.token || c.description || "").trim();
        upsert(c.name, {
          description: tok,
          visual_token: tok,
        }, "Continuity");
      });
    } catch (e) {}

    // 2. Coverage characters (from Read It In). Spellings compare loosely: "Panther (Antagonist)" is "The Panther".
    const castKey = (n) => String(n || "").toLowerCase().replace(/\([^)]*\)/g, " ").replace(/^\s*(the|a|an)\s+/, "").replace(/\s+/g, " ").trim();
    const castKeys = () => new Set([...merged.keys()].map(castKey));
    try {
      const rd = await callApi(`/api/readin?project=${encodeURIComponent(slug)}`);
      const covChars = (rd && rd.coverage && Array.isArray(rd.coverage.characters)) ? rd.coverage.characters : [];
      covChars.forEach(c => {
        if (!c) return;
        if (continuityCast && !castKeys().has(castKey(c.name || c))) return;   // not in Step 09's cast (any spelling)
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
    let castLinks = [];                                   // each character's id and the one it is linked to (cast_ids.py)
    await Promise.all([
      (async () => {
        try {
          const cl = await callApi(`/api/character_links?project=${encodeURIComponent(slug)}`);
          castLinks = (cl && cl.characters) || [];
        } catch (e) {}
      })(),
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
      const castPhoto = castRefsList.find(r => r.source === "Step 11 Reference" && (_normSlug(r.character) === target || r.slug === target));
      const frontView = castRefsList.find(r => r.source === "Step 12 Front View" && (_normSlug(r.character) === target || r.slug === target));
      return { castPhoto, frontView, primary: castPhoto || frontView || null };
    };
    const archById = new Map(((v2CharTypesCache && v2CharTypesCache.archetypes) || []).map(a => [a.id, a]));

    const allChars = [...merged.values()].sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" })
    );
    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${allChars.length} character(s)</strong> found for <strong>${slug}</strong>` +
        (allChars.length ? " — upload reference pictures, pick character types or mixed-media styles, edit dossiers, or add characters." : " — click <strong>➕ Add Character</strong> or <strong>🔄 Sync from Continuity</strong> to load the cast of Step 09 Continuity.");
    }
    if (badgeEl) {
      badgeEl.textContent = allChars.length ? `✓ ${allChars.length} Characters` : "No Characters Yet";
      badgeEl.className = "status-badge " + (allChars.length ? "status-badge--synced" : "status-badge--drift");
    }

    // Populate Step 11 top Import Photo character dropdown (just like Step 13 Sets)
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

    // The cast lineup above the cards: each character's film-style front view, or the photo until one is drawn
    if (window.StudioCentre) {
      const stamp = Date.now();
      window.StudioCentre.lineup($("v2CastLineup"), allChars.map(c => {
        const r = [c.name, ...(c.aliases || [])].map(findCharRefs).find(x => x.primary) || findCharRefs(c.name);
        const pic = r.frontView || r.castPhoto;
        const key = c.name.toLowerCase();
        return {
          name: c.name,
          role: c.role || "",
          url: pic && pic.url ? `${pic.url}?t=${stamp}` : "",
          onPick: () => window.StudioCentre.openCard(grid.querySelector(`[data-cast-key="${CSS.escape(key)}"]`)),
        };
      }));
    }

    if (!allChars.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:var(--c-muted);font-size:var(--text-sm);";
      empty.textContent = "No characters yet. Click '🔄 Sync from Continuity' once Step 09 Continuity has a cast, or click '➕ Add Character' to add your cast manually.";
      grid.appendChild(empty);
      return;
    }

    allChars.forEach(c => {
      const card = document.createElement("div");
      card.className = "direct-story-card";
      card.dataset.castKey = c.name.toLowerCase();

      const head = document.createElement("div");
      head.className = "card-head";
      const titleWrap = document.createElement("div");
      titleWrap.className = "card-head__title";
      const title = document.createElement("strong");
      title.style.cssText = "font-size:var(--text-base);color:var(--c-strong);";
      title.textContent = c.name + (c.role ? ` (${c.role})` : "");
      titleWrap.appendChild(title);
      if (c.aliases && c.aliases.length) {          // the other spellings merged into this one character
        const aka = document.createElement("div");
        aka.className = "v2-cast-aliases";
        aka.style.cssText = "font-size:11px;color:var(--c-muted);margin-top:2px;display:flex;flex-wrap:wrap;align-items:center;gap:4px;";
        aka.appendChild(document.createTextNode("Also called: " + c.aliases.join(", ")));
        c.aliases.forEach(al => {                    // a different character after all: give it its own tile
          const split = document.createElement("button");
          split.type = "button";
          split.className = "btn btn--ghost";
          split.style.cssText = "padding:1px 6px;font-size:10px;";
          split.textContent = `✂ ${al}`;
          split.title = `${al} is a different character: give it its own tile (Identity: Keep as a separate character)`;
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

      // Reference Picture Upload / Preview (Original Photo -> Converted Film-Style Front View, mirroring Step 13 Sets)
      const refInfo = [c.name, ...(c.aliases || [])].map(findCharRefs).find(r => r.primary) || findCharRefs(c.name);
      const refBox = document.createElement("div");
      refBox.style.cssText = "display:flex;align-items:center;gap:10px;margin:8px 0;padding:8px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;flex-wrap:wrap;";
      const thumbsWrap = document.createElement("div");
      thumbsWrap.style.cssText = "display:flex;align-items:center;gap:6px;flex-shrink:0;";
      const makeThumb = (url, labelTxt, borderCol) => {
        const box = document.createElement("div");
        box.style.cssText = `position:relative;width:64px;height:64px;flex-shrink:0;border-radius:6px;overflow:hidden;background:var(--c-sunk);border:1px solid ${borderCol};display:flex;align-items:center;justify-content:center;color:var(--c-faint);font-size:10px;text-align:center;`;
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
            tag.style.cssText = "position:absolute;bottom:0;left:0;right:0;background:color-mix(in srgb, var(--c-sunk) 78%, transparent);color:var(--c-text);font-size:9px;text-align:center;padding:1px 2px;";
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
        arr.style.cssText = "color:var(--c-muted);font-weight:700;font-size:12px;";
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
      refLbl.style.cssText = "font-size:11px;color:var(--c-text);font-weight:600;";
      refLbl.textContent = refInfo.castPhoto
        ? (refInfo.frontView ? "📷 Photo Imported & Styled (Step 11 → Step 12)" : "📷 Reference Photo Uploaded (ready to convert to film style)")
        : (refInfo.frontView ? "📷 Using Step 12 Front View (import a photo to override)" : "📷 Cast Reference Picture (optional)");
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
        btnDelRef.style.cssText = "padding:3px 8px;font-size:11px;color:var(--c-red);";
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
      typeRow.className = "v2-cast-types";
      typeRow.style.cssText = "display:grid;grid-template-columns:minmax(0,1fr);gap:6px;margin-bottom:4px;";   // one under the other: side by side their text was cut off
      const archWrap = document.createElement("div");
      const archLbl = document.createElement("label");
      archLbl.className = "f";
      archLbl.textContent = "Character Type";
      const archSel = document.createElement("select");
      archSel.style.cssText = "width:100%;padding:5px 7px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:11px;";
      const savedArch = (c.rawChar && c.rawChar.archetype) || "";
      populateArchetypeSelect(archSel, savedArch);
      archWrap.appendChild(archLbl);
      archWrap.appendChild(archSel);

      const styleWrap = document.createElement("div");
      const styleLbl = document.createElement("label");
      styleLbl.className = "f";
      styleLbl.textContent = "Style Override (Mixed-Media)";
      const styleSel = document.createElement("select");
      styleSel.style.cssText = "width:100%;padding:5px 7px;background:var(--c-sunk);color:var(--c-blue);border:1px solid var(--c-line);border-radius:6px;font-size:11px;";
      const savedStyleOv = (c.rawChar && c.rawChar.style_override) || "";
      populateStyleSelect(styleSel, savedStyleOv, "Book Default (Step 02)");
      styleWrap.appendChild(styleLbl);
      styleWrap.appendChild(styleSel);

      typeRow.appendChild(archWrap);
      typeRow.appendChild(styleWrap);
      card.appendChild(typeRow);

      const archHint = document.createElement("div");
      archHint.style.cssText = "font-size:10px;color:var(--c-muted);margin-bottom:4px;min-height:13px;";
      const updateArchHint = () => {
        const a = archById.get(archSel.value);
        archHint.textContent = a && a.hint ? `💡 ${a.hint}` : "";
      };
      updateArchHint();
      archSel.addEventListener("change", updateArchHint);
      card.appendChild(archHint);
      card.appendChild(castLinkRow(c, castLinks, slug));

      const tokLabel = document.createElement("label");
      tokLabel.className = "f";
      tokLabel.textContent = "Visual Consistency Token";
      const tokInput = document.createElement("textarea");     // grows to show all of it (studio.css)
      tokInput.rows = 1;
      tokInput.addEventListener("keydown", e => { if (e.key === "Enter") e.preventDefault(); });   // it is one line of text
      tokInput.value = c.visual_token || c.name.toLowerCase().replace(/[^a-z0-9]+/g, "_");
      tokInput.style.cssText = "width:100%;padding:6px 8px;background:var(--c-sunk);color:var(--c-tungsten);border:1px solid var(--c-line);border-radius:6px;font-family:var(--font-mono);font-size:var(--text-xs);";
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
      descTa.style.cssText = "width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font:inherit;font-size:var(--text-xs);";
      card.appendChild(descLabel);
      card.appendChild(descTa);
      mountRefPrompt(castRefSlot, 11, c.name, descTa);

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
      wsBox.style.cssText = "margin-top:8px;padding:8px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;";
      const wsHdr = document.createElement("div");
      wsHdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:6px;flex-wrap:wrap;";
      const wsLbl = document.createElement("span");
      wsLbl.style.cssText = "font-size:11px;font-weight:700;color:var(--c-tungsten-soft);";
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
        r.style.cssText = "display:flex;flex-direction:column;gap:5px;padding:6px;background:var(--c-field);border:1px solid var(--c-line-soft);border-radius:6px;box-sizing:border-box;width:100%;min-width:0;";

        const topLine = document.createElement("div");
        topLine.style.cssText = "display:flex;gap:5px;align-items:center;width:100%;min-width:0;";
        const inSc = _v2WholeTextBox();
        inSc.classList.add("v2-ws-scenes"); inSc.setAttribute("aria-label", `Scenes of this outfit of ${c.name}`); inSc.placeholder = "S001-S003"; inSc.value = st.scenes || "";
        inSc.style.cssText = "width:96px;min-width:0;padding:5px 6px;background:var(--c-sunk);color:var(--c-tungsten);border:1px solid var(--c-line);border-radius:4px;font-size:11px;box-sizing:border-box;";
        const inLoc = _v2WholeTextBox();
        inLoc.classList.add("v2-ws-loc"); inLoc.setAttribute("aria-label", `Location of this outfit of ${c.name}`); inLoc.placeholder = "Location (e.g. Living Room)"; inLoc.value = st.location || "";
        inLoc.style.cssText = "flex:1;min-width:0;padding:5px 6px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px;box-sizing:border-box;";
        const bRm = document.createElement("button");
        bRm.type = "button"; bRm.className = "btn btn--ghost"; bRm.style.cssText = "padding:3px 7px;font-size:11px;color:var(--c-red);flex-shrink:0;"; bRm.textContent = "✕";
        bRm.title = "Remove this outfit state";
        bRm.addEventListener("click", () => r.remove());
        topLine.appendChild(inSc); topLine.appendChild(inLoc); topLine.appendChild(bRm);

        const inW = _v2WholeTextBox();
        inW.classList.add("v2-ws-wardrobe"); inW.setAttribute("aria-label", `Outfit of ${c.name}`); inW.placeholder = "Exact outfit (e.g. solid brown t-shirt, blue jeans, white socks)"; inW.value = st.wardrobe || "";
        inW.style.cssText = "width:100%;min-width:0;padding:6px 8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:12px;box-sizing:border-box;";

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
          // Step 12 (a later step) is redrawn there, after Step 11's Approve & Next flags it
          msg.textContent = `✓ Saved ${states.length} wardrobe state(s) — Step 12 turnarounds follow when you click Approve & Next`;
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
      msg.style.cssText = "font-size:var(--text-xs);color:var(--c-muted);";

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
          const newTok = tokInput.value.replace(/\s+/g, " ").trim();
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
          if (changed) {
            // Step 12 (a later step) is redrawn there, after Step 11's Approve & Next flags it
            msg.textContent = "✓ Saved — Step 12 turnarounds follow when you click Approve & Next";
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
        setStatus: (t, isErr) => { msg.style.color = isErr ? "var(--c-red)" : "var(--c-ok)"; msg.textContent = t; },
      });

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn--ghost";
      btnDel.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:var(--c-red);border:1px solid color-mix(in srgb, var(--c-red) 35%, transparent);";
      btnDel.textContent = "🗑️ Delete";
      btnDel.title = `Remove ${c.name} from Step 11 Cast`;
      btnDel.addEventListener("click", async () => {
        const also = (c.aliases && c.aliases.length) ? ` (also called ${c.aliases.join(", ")})` : "";
        if (!confirm(`Delete character "${c.name}"${also} from Step 11 Cast for ${slug}?`)) return;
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

    // Step 11 Top Import Photo & Convert to Film Style panel (mirrors Step 13 Sets Import)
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
          castImpMsg.textContent = convertNow
            ? `✓ Imported & converted "${charName}" as-is into ${res.style_name || "film style"}${vSyncNote}!`
            : `✓ Imported reference photo for "${charName}"${vSyncNote}!`;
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
        if (summaryEl) summaryEl.textContent = `Syncing characters from Step 09 Continuity of "${slug}"…`;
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
          if (summaryEl) summaryEl.innerHTML += ` <span style="color:var(--c-ok)">(Synced from Step 09 Continuity: ${detail})</span>`;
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
        if (currentStep === 11) loadV2Cast();
      });
    }
  }

  // ===== STEP 02: ART DIRECTION & STYLE RECIPE =====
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
      card.style.borderColor = isSelected ? "var(--c-tungsten)" : "var(--c-line-soft)";
      card.style.background = isSelected ? "color-mix(in srgb, var(--c-tungsten) 12%, transparent)" : "var(--c-surface)";
      card.style.boxShadow = isSelected ? "0 0 14px color-mix(in srgb, var(--c-tungsten) 25%, transparent)" : "none";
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

  window.v2ReloadSettings = () => { loadV2Style(); loadV2Scope(); loadV2PostProd(); };      // after File, Film Settings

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
          // the look's own words, as they came: an audit may add to them. Words the user typed stay as they are.
          ...(["StylePos:positives", "StyleNeg:negatives", "StyleMotion:motion_cadence"].every((x) => {
            const [f, k] = x.split(":");
            return (($("v2" + f) || {}).value || "") === ((V2_STYLE_RECIPES[v2SelectedLook] || {})[k] || "");
          }) ? { words_from: "look" } : {}),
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

  // ===== STEP 13: LOCATIONS & SETS =====
  let v2LocCurrentList = [];
  const V2_SET_ANGLES = [["angle_left", "45° left"], ["angle_right", "45° right"], ["angle_far_left", "90° left"], ["angle_far_right", "90° right"],
    ["angle_close", "closer"], ["angle_top", "from above"], ["angle_low", "low angle"]];      // set_views.ANGLES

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
      if (window.StudioCentre) window.StudioCentre.plates($("v2LocPlates"), []);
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
    v2LocCurrentList = allLocs.map(l => ({ name: l.name, key: l.name.toLowerCase(),
      angles: ((diskSetViews[l.name.toLowerCase()] || {}).views || []).filter(v => v.converted_url).map(v => v.id) }));
    const numIn = $("v2LocNewNumber");
    if (numIn && $("v2LocAddForm") && $("v2LocAddForm").classList.contains("hidden")) {
      numIn.value = String(allLocs.length + 1);
    }
    updateV2LocInsertHint();

    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${allLocs.length} location(s) / set(s)</strong> found for <strong>${slug}</strong>` +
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

    // The plate board above the cards: each set's baselined plate, else its first converted view, else the older plate
    if (window.StudioCentre) {
      const stamp = Date.now();
      const plateOf = loc => {
        const sv = diskSetViews[loc.name.toLowerCase()] || {};
        const views = Array.isArray(sv.views) ? sv.views : [];
        const pick = views.find(v => v.id === sv.baseline_view_id && v.converted_url)
          || views.find(v => v.id === "main" && v.converted_url)
          || views.find(v => v.converted_url);
        const legacy = diskSetImages[loc.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "set"] || "";
        const url = (pick && pick.converted_url) || legacy;
        return url ? `${url}?t=${stamp}` : "";
      };
      v2LocCurrentList.forEach((l, i) => { l.url = plateOf(allLocs[i]); });
      const with3d = v2LocCurrentList.some(l => !l.url);         // the 3D rooms are for sets with no picture
      if ($("bV2LocBlenderAngles")) $("bV2LocBlenderAngles").classList.toggle("hidden", !with3d);
      const ready = v2LocCurrentList.filter(l => l.url).length;
      if ($("bV2LocAngles") && !$("bV2LocAngles").dataset.busy) $("bV2LocAngles").disabled = !ready;
      window.StudioCentre.plates($("v2LocPlates"), allLocs.map((loc, i) => {
        const key = loc.name.toLowerCase();
        return {
          num: i + 1,
          name: loc.name,
          url: plateOf(loc),
          onPick: () => window.StudioCentre.openCard(grid.querySelector(`[data-loc-key="${CSS.escape(key)}"]`)),
        };
      }));
    }

    if (!allLocs.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:var(--c-muted);font-size:var(--text-sm);";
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
          card.style.outline = "2px dashed var(--c-tungsten)";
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
      dragHandle.style.cssText = "cursor:grab;color:var(--c-faint);font-weight:700;font-size:14px;letter-spacing:-1px;user-select:none;padding:0 2px;";
      titleGroup.appendChild(dragHandle);

      const numSel = document.createElement("select");
      numSel.title = `Assign set number for "${loc.name}" (all other sets automatically renumber)`;
      numSel.style.cssText = "background:var(--c-field);color:var(--c-tungsten);font-weight:700;border:1px solid var(--c-line);border-radius:6px;padding:2px 6px;font-size:12px;";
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
      title.style.cssText = "font-size:var(--text-base);color:var(--c-strong);";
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
      const lightInput = _v2WholeTextBox();
      lightInput.setAttribute("aria-label", `Lighting of ${loc.name}`);
      lightInput.value = loc.lighting || "";
      lightInput.placeholder = "e.g. Warm golden hour, foggy twilight, soft interior glow…";
      lightInput.style.cssText = "width:100%;padding:6px 8px;background:var(--c-sunk);color:var(--c-tungsten);border:1px solid var(--c-line);border-radius:6px;font-size:var(--text-xs);";
      lightInput.dataset.setLight = "1";
      card.appendChild(lightLabel);
      card.appendChild(lightInput);

      const descLabel = document.createElement("label");
      descLabel.className = "f";
      descLabel.textContent = "Set Architecture, Landmarks & Visual Details";
      const descTa = document.createElement("textarea");
      descTa.rows = 3;
      descTa.value = loc.description || "";
      descTa.dataset.setDesc = "1";
      descTa.placeholder = "Describe terrain, architecture, key props, and colors to keep consistent…";
      descTa.setAttribute("aria-label", `Description of ${loc.name}`);
      descTa.style.cssText = "width:100%;padding:8px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font:inherit;font-size:var(--text-xs);";
      card.appendChild(descLabel);
      card.appendChild(descTa);

      // Save Prompt: this set's prompt (its description and lighting) on its own, next to the box
      const promptRow = document.createElement("div");
      promptRow.className = "v2-set-prompt-row";
      promptRow.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";
      const btnSavePrompt = document.createElement("button");
      btnSavePrompt.type = "button";
      btnSavePrompt.className = "btn btn--secondary";
      btnSavePrompt.style.cssText = "padding:4px 10px;font-size:11px;";
      btnSavePrompt.textContent = "💾 Save Prompt";
      btnSavePrompt.title = `Save the prompt of ${loc.name} (its description and lighting); Steps 09, 14 and 18 follow it`;
      const promptMsg = document.createElement("span");
      promptMsg.setAttribute("role", "status");
      promptMsg.style.cssText = "font-size:11px;color:var(--c-muted);";
      promptRow.appendChild(btnSavePrompt);
      promptRow.appendChild(promptMsg);
      card.appendChild(promptRow);
      const markPromptEdited = () => {
        btnSavePrompt.textContent = "💾 Save Prompt •";
        promptMsg.textContent = "";
      };
      descTa.addEventListener("input", markPromptEdited);
      lightInput.addEventListener("input", markPromptEdited);

      // Step 13 Multi-View Reference Photo Import, Side-by-Side Film Style Conversion & Baseline Locking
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
      setPlateWrap.style.cssText = "margin-top:6px;padding:8px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;display:flex;flex-direction:column;gap:6px;";
      const gapLbl = document.createElement("label");
      gapLbl.style.cssText = "display:inline-flex;align-items:center;gap:6px;font-size:11px;color:var(--c-tungsten-soft);font-weight:600;cursor:pointer;";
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
      gapInput.style.cssText = "width:100%;padding:5px 8px;background:var(--c-field);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px;";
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
        bClr.style.cssText = "padding:2px 7px;font-size:10.5px;color:var(--c-red)";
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
      vCountLbl.style.cssText = "font-size:11px;font-weight:700;color:var(--c-blue);";
      vCountLbl.textContent = `🏛 Set Views (${viewsList.length}) · Target Style: ${filmStyleLabel}`;
      const btnAddView = document.createElement("button");
      btnAddView.type = "button";
      btnAddView.className = "btn btn--ghost";
      btnAddView.style.cssText = "padding:3px 8px;font-size:11px;color:var(--c-blue);";
      btnAddView.textContent = "➕ Add View";
      // the set from other camera places, drawn from its own picture (set_views.py): Step 18 uses them
      const btnAngles = document.createElement("button");
      btnAngles.type = "button";
      btnAngles.className = "btn btn--primary v2-set-angles";
      btnAngles.style.cssText = "padding:3px 8px;font-size:11px;";
      btnAngles.textContent = "🎥 Make Camera Angles";
      btnAngles.title = "Draw this set from 7 other camera places, from its own picture (about 20 seconds each). Step 18 uses them.";
      btnAngles.disabled = !viewsList.some(v => v.id === "main" && v.has_converted);
      btnAngles.addEventListener("click", async () => {
        const all = V2_SET_ANGLES;
        let todo = all.filter(([id]) => !viewsList.some(v => v.id === id && v.has_converted));
        if (!todo.length) {
          if (!confirm(`${loc.name} already has every camera angle. Draw them all again?`)) return;
          todo = all;
        }
        btnAngles.disabled = true;
        let made = 0;
        try {
          for (const [id, words] of todo) {
            btnAngles.textContent = `⏳ ${made + 1} of ${todo.length}: ${words}…`;
            await callApi("/api/v2_set_angle", { project: slug, name: loc.name, angle: id });
            made += 1;
          }
          await loadV2Locations();
        } catch (err) {
          if (made) await loadV2Locations();
          alert(`Camera angles of ${loc.name}: ${made} of ${todo.length} made. ${err.message || err}`);
        } finally {
          btnAngles.disabled = false;
          btnAngles.textContent = "🎥 Make Camera Angles";
        }
      });
      viewsHdr.appendChild(vCountLbl);
      viewsHdr.appendChild(btnAngles);
      viewsHdr.appendChild(btnAddView);
      setPlateWrap.appendChild(viewsHdr);

      const addViewForm = document.createElement("div");
      addViewForm.style.cssText = "display:none;gap:6px;flex-wrap:wrap;padding:6px;background:var(--c-field);border:1px solid var(--c-line);border-radius:6px;";
      const avName = document.createElement("input");
      avName.type = "text";
      avName.placeholder = "View name (e.g. Kitchen Doorway, Window & Sofa)…";
      avName.style.cssText = "flex:1;min-width:140px;padding:4px 7px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px;";
      const avNotes = document.createElement("input");
      avNotes.type = "text";
      avNotes.placeholder = "Camera angle / view details (optional)…";
      avNotes.style.cssText = "flex:1;min-width:140px;padding:4px 7px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px;";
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
        vTag.style.cssText = "font-size:10px;color:var(--c-muted);";
        if (vw.has_ref && vw.has_converted) vTag.textContent = "📷 Ref Photo → 🎨 Converted";
        else if (vw.has_ref) vTag.textContent = "📷 Ref Photo Ready (Click Convert)";
        else if (vw.has_converted) vTag.textContent = "🎨 Generated Set Plate (No Ref Photo)";
        else vTag.textContent = "Optional Ref Photo · Ready to Generate";
        vHdr.appendChild(vTitle);
        vHdr.appendChild(vTag);
        vItem.appendChild(vHdr);

        if (vw.notes) {
          const vNoteEl = document.createElement("div");
          vNoteEl.style.cssText = "font-size:10.5px;color:var(--c-muted);";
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

        if (vw.has_converted) {
          const btnScale = document.createElement("button");
          btnScale.type = "button";
          btnScale.className = "btn btn--secondary v2-set-scale";
          btnScale.textContent = vw.scale === "ok" ? "📏 Scale set ✓" : vw.scale === "older" ? "📏 Set scale again (new picture)" : "📏 Set scale";
          btnScale.title = "Mark something of known height, so Step 18 draws the characters at their true size in this set";
          btnScale.addEventListener("click", () => window.V2SizeGuide.setScale({ project: slug, name: loc.name, view: vw.id, label: vw.label, callApi,
            done: async (kept) => { await loadV2Locations(); msg.textContent = kept ? "✓ Scale saved. Step 18 uses it for this picture." : "✓ Scale removed."; } })
            .catch(err => { msg.textContent = "Could not open the scale: " + (err.message || err); }));
          vAct.appendChild(btnScale);
        }

        if (vw.has_converted || vw.has_ref) {
          const btnBase = document.createElement("button");
          btnBase.type = "button";
          btnBase.className = "btn " + (vw.is_baseline ? "btn--primary" : "btn--ghost");
          btnBase.style.cssText = vw.is_baseline ? "background:#059669;border-color:#10b981;" : "color:#6ee7b7;";
          btnBase.textContent = vw.is_baseline ? "📌 Baseline ✓ (Update & Sync)" : "📌 Use as Baseline";
          btnBase.title = vw.is_baseline
            ? "Update the locked Baseline snapshot, analyze the set image to text, and sync Steps 09, 13, 14 & 18"
            : `Set "${vw.label}" as ${loc.name}'s Baseline, analyze its visual layout to text, and sync Steps 09, 13, 14 & 18`;
          btnBase.addEventListener("click", async () => {
            const stopBusy = startBusyFeedback(btnBase, vItem, `Pinning baseline & reading set layout → syncing Steps 09/14/18…`);
            msg.textContent = `Pinning "${vw.label}" as Baseline & translating set image to text for Steps 09, 14 & 18…`;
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
            btnVisionSync.title = "Analyze this baselined set image to text and align Step 09 Continuity, Step 14 Shot List, and Step 18 Keyframe Prompts";
            btnVisionSync.addEventListener("click", async () => {
              const stopBusy = startBusyFeedback(btnVisionSync, vItem, `Analyzing ${loc.name} baseline image → syncing Steps 09/14/18…`);
              msg.textContent = `Translating "${loc.name}" baselined image into set description & aligning Steps 09, 14 & 18…`;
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
          btnDelImg.style.color = "var(--c-red)";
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
          btnRmRef.style.color = "var(--c-red)";
          btnRmRef.textContent = "🗑️ Delete Reference Photo";
          btnRmRef.title = `Delete ONLY the reference photo of "${vw.label}" (keeps the view and its converted image)`;
          btnRmRef.addEventListener("click", async () => {
            btnRmRef.disabled = true;
            try {
              await callApi("/api/v2_set_ref_delete", { project: slug, name: loc.name, view_id: vw.id });
              await loadV2Locations();
            } catch (err) {
              msg.textContent = "Delete reference photo failed: " + (err.message || err);
              btnRmRef.disabled = false;
            }
          });
          vAct.appendChild(btnRmRef);
        }

        if (vw.id !== "main") {
          const btnRmView = document.createElement("button");
          btnRmView.type = "button";
          btnRmView.className = "btn btn--ghost";
          btnRmView.style.cssText = "color:var(--c-red);margin-left:auto;";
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
        if (vw.has_ref) mountRefPrompt(vItem, 13, (!vw.id || vw.id === "main") ? loc.name : `${loc.name} (${vw.label || String(vw.id).replace(/_/g, " ")})`, descTa);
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
      btnInsertAfter.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:var(--c-blue);";
      btnInsertAfter.textContent = `➕ Insert After Set ${setNum}`;
      btnInsertAfter.title = `Insert a new set as Set ${setNum + 1} right after "${loc.name}" (subsequent sets auto-renumber)`;
      btnInsertAfter.addEventListener("click", () => openV2LocAddFormAt(setNum + 1));

      const msg = document.createElement("span");
      msg.style.cssText = "font-size:var(--text-xs);color:var(--c-muted);";

      // One save for both buttons: the set's fields, its prompt file (steps/13_static_sets/prompts) and the later steps
      async function saveThisSet(btn, statusEl) {
        btn.disabled = true;
        statusEl.style.color = "var(--c-muted)";
        statusEl.textContent = "Saving & syncing…";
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
          statusEl.style.color = "var(--c-ok)";
          statusEl.textContent = synced.length ? `✓ Saved & synced (${synced.length} step(s))` : "✓ Saved to project sets";
          btnSavePrompt.textContent = "💾 Save Prompt";
        } catch (err) {
          statusEl.style.color = "var(--c-red)";
          statusEl.textContent = "Saved in this browser only: " + (err.message || err);
        } finally {
          btn.disabled = false;
        }
      }
      btnSave.addEventListener("click", () => saveThisSet(btnSave, msg));
      btnSavePrompt.addEventListener("click", () => saveThisSet(btnSavePrompt, promptMsg));

      const btnDelete = document.createElement("button");
      btnDelete.type = "button";
      btnDelete.className = "btn btn--ghost";
      btnDelete.style.cssText = "padding:5px 10px;font-size:var(--text-xs);color:var(--c-red);margin-left:auto;";
      btnDelete.textContent = "🗑️ Delete Set";
      btnDelete.title = `Delete Set ${setNum} ("${loc.name}") and automatically renumber remaining sets`;
      btnDelete.addEventListener("click", async () => {
        const ok = await showInstallApprovalModal(
          `Delete Set ${setNum}: "${loc.name}"?`,
          `This removes Set ${setNum} ("${loc.name}") from Step 13 (Static Sets)` +
            (loc.inContinuity ? " and from the Continuity Book (Step 02)" : "") +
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
        setStatus: (t, isErr) => { msg.style.color = isErr ? "var(--c-red)" : "var(--c-ok)"; msg.textContent = t; },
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
          impMsg.textContent = convertNow
            ? `✓ Imported & converted "${setName}" (${viewLabel}) as-is${vSyncNote}!`
            : `✓ Imported photo for "${setName}" (${viewLabel})${vSyncNote}!`;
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
        const cfg = _v2JobConfigForStep(13);
        if (summaryEl) summaryEl.textContent = `Starting continuity book & set extraction for "${slug}"…`;
        try {
          const o = await v2WriterForStep(13);
          await callApi("/api/continuity_book", { project: slug, engine: o.engine || "local", claude_model: o.claude_model });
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
        if (currentStep === 13) loadV2Locations();
      });
    }
  }

  // ===== STEP 14: SHOT LIST & CINEMATOGRAPHY =====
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
      if (sc.heading) bits.push(`<strong style="color:var(--c-tungsten)">${sc.id}</strong> ${sc.heading}`);
      if (bd.intent) bits.push(`<strong>Intent:</strong> ${bd.intent}`);
      if (bd.emotional_beat) bits.push(`<strong>Beat:</strong> ${bd.emotional_beat}`);
      if (bd.blocking) bits.push(`<strong>Blocking:</strong> ${bd.blocking}`);
      noteEl.innerHTML = bits.join(" &middot; ") || `${sc.id} — ${shots.length} shot(s)`;
    }

    const shotTaStyle = "width:100%;min-height:86px;padding:6px 8px;background:#0a0d14;color:#e2e8f0;border:1px solid #334155;border-radius:4px;font-size:11px;line-height:1.45;resize:vertical;font-family:inherit;box-sizing:border-box;";

    shots.forEach((s, idx) => {
      const tr = document.createElement("tr");
      tr.style.borderBottom = "1px solid var(--c-line-soft)";

      const tdN = document.createElement("td");
      tdN.style.cssText = "padding:8px;font-weight:700;color:var(--c-tungsten);white-space:nowrap;vertical-align:top;";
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
        tdCam.style.color = "var(--c-muted)";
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
        secInp.style.cssText = "width:60px;padding:4px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;";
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
        btnWrap.innerHTML = `<span style="font-size:var(--text-xs);color:var(--c-faint)">CSV shot</span>`;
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
        summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${totalShots} shot(s)</strong> across <strong>${L.scenes.length} scene(s)</strong> · Runtime ${mins(L.runtime_seconds)} / ${mins(L.target_seconds)}`;
        // Wan 2.2 4-step Lightning (the local default) drifts past ~6 s: finger deformation, ping-pong loops, new objects.
        // On local hardware, name the long shots so they can be split or shortened to 4-6 s here, before Step 19.
        if (v2SelectedHardware === "computer") {
          const longShots = [];
          L.scenes.forEach(sc => (sc.shots || []).forEach((sh, i) => {
            const secs = Number(sh.seconds) || 0;
            if (secs > 6) longShots.push(`${sc.id}-${String(sh.n || i + 1).padStart(2, "0")} (${Math.round(secs * 10) / 10}s)`);
          }));
          if (longShots.length) {
            const warn = document.createElement("div");
            warn.style.cssText = "margin-top:4px;color:var(--c-tungsten);font-size:var(--text-xs)";
            warn.textContent = `⚠ ${longShots.length} shot(s) run over 6 s: ${longShots.slice(0, 8).join(", ")}${longShots.length > 8 ? "…" : ""}. ` +
              "Local Wan 2.2 Lightning (4-step) clips drift past about 6 s (hand deformation, ping-pong motion, hallucinated objects): keep shots at 4-6 s, or split long ones.";
            summaryEl.appendChild(warn);
          }
        }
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
        summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${shots.length} shot(s)</strong> loaded from project storyboard for <strong>${slug}</strong>.`;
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

  // A note under the shot list toolbar that a reload of the list does not overwrite (the toolbar title does)
  function _v2ShotListNote(text) {
    const btn = $("bV2ShotsBuild");
    const card = btn && btn.closest(".direct-story-card");
    if (!card) return;
    let note = card.querySelector(".v2-shots-note");
    if (!note) {
      note = document.createElement("p");
      note.className = "v2-shots-note";
      note.setAttribute("role", "alert");
      note.style.cssText = "margin:6px 0 0;font-size:var(--text-xs);color:var(--c-red);";
      card.appendChild(note);
    }
    note.textContent = text || "";
    note.hidden = !text;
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
      _v2ShotListNote("");
      const summaryEl = $("v2ShotsSummary");
      const cfg = _v2JobConfigForStep(14);
      if (summaryEl) {
        summaryEl.textContent = force
          ? `Syncing upstream Steps 06–13 & rebuilding shot list for "${slug}"…`
          : `Starting director's shot list generation for "${slug}"…`;
      }
      try {
        const o = await v2WriterForStep(14);
        await callApi("/api/shot_list", {
          project: slug,
          engine: o.engine || "local",
          claude_model: o.claude_model,
          force: !!force,
        });
        watchV2JobProgress({ ...cfg, fresh: true });
      } catch (err) {
        const why = String(err.message || err || "");
        if (/already running/i.test(why)) {
          watchV2JobProgress({ ...cfg, fresh: false });
        } else {
          if (btnBuild) btnBuild.disabled = false;
          if (btnSync) btnSync.disabled = false;
          _v2ShotListNote("Could not start the shot list: " + why);
          if (/approve the continuity book/i.test(why)) {
            // the shot list is written from the approved book: say so where it cannot be missed, and offer the way there
            const go = await showInstallApprovalModal(
              "Approve the Continuity Book first",
              "The shot list is written from the approved Continuity Book, and the book has changed since it was approved " +
                "(or was never approved).\n\nClick OK to open Step 09 Continuity, check the book and approve it, then come back " +
                "and click Generate Shot List again."
            );
            if (go) activateStep(9);
          }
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
          if (window.V2StepLock) window.V2StepLock.refresh();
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
        if (currentStep === 14) loadV2ShotList();
      });
    }

    initV2EarlyPromptAudit();
    initV2BlenderIntegrations();
  }

  function initV2BlenderIntegrations() {
    const _slug = () => (($("proj") && $("proj").value) || activeProject || "").trim();

    // 1. Step 14: Render 3D Previs PNGs & 3D Camera-Move MP4 Animatic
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
          hdr.style.cssText = "font-weight:700;color:var(--c-ok);margin-bottom:6px;display:flex;flex-wrap:wrap;gap:10px;align-items:center";
          hdr.textContent = `✓ Blender rendered ${res.shots_rendered || 0} 3D previs frame(s) for ${sid}`;
          if (res.blend_url) { const a = document.createElement("a"); a.href = res.blend_url; a.download = ""; a.textContent = "⬇ .blend"; a.style.color = "var(--c-blue)"; hdr.appendChild(a); }
          if (res.glb_url) { const a = document.createElement("a"); a.href = res.glb_url; a.download = ""; a.textContent = "⬇ .glb"; a.style.color = "var(--c-blue)"; hdr.appendChild(a); }
          if (res.animatic_url) { const a = document.createElement("a"); a.href = res.animatic_url; a.download = ""; a.textContent = "⬇ Animatic MP4"; a.style.color = "var(--c-tungsten)"; hdr.appendChild(a); }
          out.appendChild(hdr);
          if (res.animatic_file_url) {
            const vid = document.createElement("video");
            vid.controls = true;
            vid.src = res.animatic_file_url + "?t=" + Date.now();
            vid.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid var(--c-line);margin-bottom:6px;display:block";
            out.appendChild(vid);
          }
          const strip = document.createElement("div");
          strip.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill, minmax(160px, 1fr));gap:8px";
          (res.shots || []).forEach(sh => {
            const box = document.createElement("div");
            box.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;padding:4px";
            const img = document.createElement("img");
            img.src = sh.image_url + "?t=" + Date.now();
            img.alt = sh.shot_id || "Previs";
            img.style.cssText = "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;display:block";
            const cap = document.createElement("div");
            cap.style.cssText = "font-size:10px;color:var(--c-muted);margin-top:3px;text-align:center";
            cap.textContent = sh.shot_id || `Shot ${sh.n}`;
            box.appendChild(img);
            box.appendChild(cap);
            strip.appendChild(box);
          });
          out.appendChild(strip);
        }
      } catch (err) {
        if (out) { out.classList.remove("hidden"); out.style.color = "var(--c-red)"; out.textContent = `Blender previs failed: ${err.message || err}`; }
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    };
    const bPrevis = $("bV2ShotsBlenderPrevis");
    if (bPrevis && !bPrevis.dataset.blBound) { bPrevis.dataset.blBound = "1"; bPrevis.addEventListener("click", () => runShotsBlender(false, bPrevis)); }
    const bAnim = $("bV2ShotsBlenderAnimatic");
    if (bAnim && !bAnim.dataset.blBound) { bAnim.dataset.blBound = "1"; bAnim.addEventListener("click", () => runShotsBlender(true, bAnim)); }

    // Step 13: the camera angles of every set that has a picture, one after the other
    const bAllAng = $("bV2LocAngles");
    if (bAllAng && !bAllAng.dataset.blBound) {
      bAllAng.dataset.blBound = "1";
      bAllAng.addEventListener("click", async () => {
        const slug = _slug();
        const out = $("v2LocBlenderOut");
        const say = (text, bad) => { out.classList.remove("hidden"); out.style.color = bad ? "var(--c-red)" : ""; out.textContent = text; };
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        const todo = v2LocCurrentList.filter(s => s.url).map(s => ({ ...s, angles: V2_SET_ANGLES.filter(([id]) => !(s.angles || []).includes(id)) }))
          .filter(s => s.angles.length);
        const total = todo.reduce((n, s) => n + s.angles.length, 0);
        if (!total) { say("Every set with a picture already has its camera angles. To draw a set's again, use the button on its card."); return; }
        if (!confirm(`Draw ${total} camera angles of ${todo.length} set(s): ${todo.map(s => s.name).join(", ")}?\n\nAbout ${Math.max(1, Math.round(total / 3))} minutes. Your sets' pictures are not changed.`)) return;
        const orig = bAllAng.textContent;
        bAllAng.dataset.busy = "1";
        bAllAng.disabled = true;
        let made = 0;
        const failed = [];
        for (const s of todo) {
          try {
            for (const [id, words] of s.angles) {
              say(`🎥 ${s.name}: ${words} (${made + 1} of ${total})…`);
              await callApi("/api/v2_set_angle", { project: slug, name: s.name, angle: id });
              made += 1;
            }
          } catch (err) { failed.push(`${s.name}: ${err.message || err}`); }
        }
        delete bAllAng.dataset.busy;
        bAllAng.disabled = false;
        bAllAng.textContent = orig;
        await loadV2Locations();
        say(`${made} of ${total} camera angles made (on the set cards below).` + (failed.length ? ` Not made: ${failed.join(" · ")}` : ""), failed.length > 0);
      });
    }

    // 2. Step 13: Multi-Angle Consistent 3D Set Plates
    const bSetAng = $("bV2LocBlenderAngles");
    if (bSetAng && !bSetAng.dataset.blBound) {
      bSetAng.dataset.blBound = "1";
      const out = $("v2LocBlenderOut");
      const say = (text, bad) => { out.classList.remove("hidden"); out.style.color = bad ? "var(--c-red)" : ""; out.textContent = text; };
      // one set, built by itself from its own card: its description and light, as they are in the boxes now
      const build = async (slug, set) => {
        const card = [...document.querySelectorAll("[data-loc-key]")].find(x => x.dataset.locKey === set.key);
        const boxText = (sel) => { const e = card && card.querySelector(sel); return e ? e.value.trim() : ""; };
        const res = await callApi("/api/v2_blender_set_angles", { project: slug, set_name: set.name, description: boxText("[data-set-desc]"), lighting: boxText("[data-set-light]") });
        const block = document.createElement("div");
        block.style.cssText = "margin-top:10px;color:var(--c-text)";
        const hdr = document.createElement("div");
        hdr.style.cssText = "font-weight:700;color:var(--c-ok);margin-bottom:6px;display:flex;gap:10px;flex-wrap:wrap";
        hdr.textContent = `✓ ${res.set_name}: ${res.views_rendered || 0} views made (on its card below)`;
        if (res.glb_url) { const a = document.createElement("a"); a.href = res.glb_url; a.download = ""; a.textContent = "⬇ Download 3D Set .glb"; a.style.color = "var(--c-blue)"; hdr.appendChild(a); }
        const builtEl = document.createElement("div");
        builtEl.style.marginBottom = "6px";
        builtEl.textContent = `Built from its description: ${res.built || ""}. To change it, edit the set's description or lighting and render again.`;
        const grid = document.createElement("div");
        grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill, minmax(160px, 1fr));gap:8px";
        (res.views || []).forEach(v => {
          const box = document.createElement("div");
          box.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;padding:4px";
          const img = document.createElement("img");
          img.src = v.image_url + "?t=" + Date.now();
          img.alt = v.label || v.angle;
          img.style.cssText = "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;display:block";
          const cap = document.createElement("div");
          cap.style.cssText = "font-size:10px;color:var(--c-muted);margin-top:3px;text-align:center";
          cap.textContent = v.label || v.angle;
          box.append(img, cap);
          grid.appendChild(box);
        });
        block.append(hdr, builtEl, grid);
        return block;
      };
      const buildAll = async (slug, sets) => {
        const orig = bSetAng.textContent;
        bSetAng.disabled = true;
        const results = [];
        let made = 0;
        for (const [i, set] of sets.entries()) {
          bSetAng.textContent = `⏳ ${set.name} (${i + 1} of ${sets.length})…`;
          say(`Blender is building ${set.name} (${i + 1} of ${sets.length})…`);
          try { results.push(await build(slug, set)); made += 1; }
          catch (err) {
            const bad = document.createElement("div");
            bad.style.cssText = "margin-top:10px;color:var(--c-red)";
            bad.textContent = `✕ ${set.name} was not made: ${err.message || err}`;
            results.push(bad);
          }
        }
        say(`${made} of ${sets.length} sets made.`);
        out.append(...results);
        bSetAng.disabled = false;
        bSetAng.textContent = orig;
        if (made && typeof loadV2Locations === "function") await loadV2Locations();
      };
      bSetAng.addEventListener("click", () => {
        const slug = _slug();
        if (!slug) { alert("Pick a book in Step 01 first."); return; }
        if (!v2LocCurrentList.length) { say("This project has no sets yet. Add one with ➕ Add Set first.", true); return; }
        if (!out.classList.contains("hidden") && out.querySelector(".v2-set-picker")) { out.classList.add("hidden"); return; }
        say("");
        const sets = v2LocCurrentList.filter(s => !s.url);        // a set with a picture has its camera angles instead
        if (!sets.length) { say("Every set has a picture. Use 🎥 Make Camera Angles for other views of them."); return; }
        const panel = document.createElement("fieldset");
        panel.className = "v2-set-picker";
        panel.style.cssText = "border:0;margin:0;padding:0;min-width:0";
        const legend = document.createElement("legend");
        legend.style.cssText = "font-weight:700;margin-bottom:4px";
        legend.textContent = "Which sets should Blender build?";
        const note = document.createElement("div");
        note.style.cssText = "margin-bottom:8px;color:var(--c-muted)";
        note.textContent = "Each set you tick is built by itself, from its own description only. Nothing is shared between sets, and sets you leave out are not changed. "
          + "Only sets with no picture are listed: a set that has one gets its other views from 🎥 Make Camera Angles.";
        const grid = document.createElement("div");
        grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill, minmax(170px, 1fr));gap:8px";
        const go = document.createElement("button");
        const boxes = sets.map(set => {
          const label = document.createElement("label");
          label.style.cssText = "display:block;padding:6px;border:1px solid var(--c-line);border-radius:6px;cursor:pointer;overflow-wrap:anywhere";
          if (set.url) {
            const img = document.createElement("img");
            img.src = set.url;
            img.dataset.noSaveAs = "1";
            img.alt = "";
            img.style.cssText = "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;display:block;margin-bottom:4px";
            label.appendChild(img);
          }
          const box = document.createElement("input");
          box.type = "checkbox";
          box.value = set.key;
          box.style.marginRight = "6px";
          box.addEventListener("change", () => { go.disabled = !boxes.some(x => x.checked); });
          label.append(box, set.name + (set.url ? "" : " (no picture yet)"));
          grid.appendChild(label);
          return box;
        });
        const row = document.createElement("div");
        row.style.cssText = "display:flex;gap:8px;margin-top:8px";
        go.type = "button";
        go.className = "btn btn--primary";
        go.textContent = "Build ticked sets";
        go.disabled = true;
        go.addEventListener("click", () => buildAll(slug, sets.filter((_s, i) => boxes[i].checked)));
        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "btn btn--ghost";
        cancel.textContent = "Cancel";
        cancel.addEventListener("click", () => { out.classList.add("hidden"); bSetAng.focus(); });
        row.append(go, cancel);
        panel.append(legend, note, grid, row);
        out.appendChild(panel);
        boxes[0].focus();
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
        bKfGuide.textContent = "⏳ Laying out shots…";
        const statusEl = $("v2KfStatus");
        if (statusEl) statusEl.textContent = `Laying out the shots of ${sid} in 3D (Blender)…`;
        try {
          const res = await callApi("/api/v2_shot_layouts", { project: slug, scene: sid });
          const skipped = (res.skipped || []).length;
          if (statusEl) statusEl.textContent = `✓ ${res.count || 0} shot layout(s) for ${sid}` + (skipped ? ` (${skipped} with nobody to place)` : "")
            + ". Each keyframe render uses its shot's layout for where everyone stands, how big, and the camera.";
        } catch (err) {
          if (statusEl) statusEl.textContent = `3D shot layouts failed: ${err.message || err}`;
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
              v.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid var(--c-line)";
              prevEl.appendChild(v);
            } else if (res.still_url) {
              const img = document.createElement("img");
              img.src = res.still_url + "?t=" + Date.now();
              img.alt = title;
              img.style.cssText = "width:100%;max-width:560px;border-radius:6px;border:1px solid var(--c-line)";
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

    // 5. Step 11 & Step 12: True-Scale 3D Cast Height Lineup & 4-Angle Character Turnaround Guides
    const runCastBlenderGuides = async (includeTurnarounds, btn, outEl) => {
      const slug = _slug();
      if (!slug) { alert("Pick a book in Step 01 first."); return; }
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = includeTurnarounds ? "⏳ Rendering Turnarounds…" : "⏳ Rendering Lineup…";
      if (outEl) {
        outEl.classList.remove("hidden");
        outEl.style.color = "var(--c-text)";
        outEl.textContent = includeTurnarounds
          ? "Rendering true-scale Cast Height Lineup + 4-angle (Front, 3/4, Profile, Back) 3D Turnaround guides in standalone Blender 5.4…"
          : "Rendering true-scale 3D Cast Height Lineup (adult vs child vs dog vs toy) in standalone Blender 5.4…";
      }
      try {
        const res = await callApi("/api/v2_blender_cast_guides", { project: slug, include_turnarounds: !!includeTurnarounds });
        if (outEl) {
          outEl.textContent = "";
          const hdr = document.createElement("div");
          hdr.style.cssText = "font-weight:700;color:var(--c-ok);margin-bottom:8px;display:flex;gap:12px;flex-wrap:wrap;align-items:center";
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
            a.style.color = "var(--c-blue)";
            hdr.appendChild(a);
          }
          if (res.glb_url) {
            const a = document.createElement("a");
            a.href = res.glb_url;
            a.download = "";
            a.textContent = "⬇ .glb";
            a.style.color = "var(--c-blue)";
            hdr.appendChild(a);
          }
          outEl.appendChild(hdr);
          const sizes = document.createElement("div");
          sizes.style.cssText = "margin-bottom:8px;color:var(--c-text)";
          sizes.textContent = (res.characters || []).map(c => `${c.name}: ${c.height_ft >= 1 ? c.height_ft + " ft" : Math.round(c.height_m / 0.0254) + " in"} (${c.kind})`).join(" · ")
            + ". If one is wrong, write its size in its Step 11 description, for example \"six inches tall\", save it and render again."
            + ((res.left_out || []).length ? ` Left out because they are never seen: ${res.left_out.join(", ")}.` : "")
            + ((res.no_picture || []).length ? ` Shown as a block figure, because Step 12 has no front view yet: ${res.no_picture.join(", ")}.` : "");
          outEl.appendChild(sizes);
          if (res.lineup_url) {
            const img = document.createElement("img");
            img.src = res.lineup_url + "?t=" + Date.now();
            img.alt = "True-scale 3D Cast Height Lineup";
            img.style.cssText = "width:100%;max-width:720px;border-radius:6px;border:1px solid var(--c-line);display:block;margin-bottom:8px";
            img.style.maxWidth = "100%";
            outEl.appendChild(img);
          }
          if (Array.isArray(res.turnarounds) && res.turnarounds.length) {
            const grid = document.createElement("div");
            grid.style.cssText = "display:flex;flex-direction:column;gap:8px";
            res.turnarounds.forEach((t) => {
              const card = document.createElement("div");
              card.style.cssText = "background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;padding:6px";
              const cap = document.createElement("div");
              cap.style.cssText = "font-size:11px;font-weight:700;color:var(--c-tungsten-soft);margin-bottom:4px";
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
          outEl.style.color = "var(--c-red)";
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

    // 6. Launch Standalone Blender 5.4 Live MCP Bridge (Steps 12 Cast/Turnarounds, 11 Sets, 17 Keyframes)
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
          const payload = { project: slug, context: ctxKind };
          if (ctxKind === "keyframe" && typeof v2KfState !== "undefined" && v2KfState.activeScene && v2KfState.activeScene !== "ALL") {
            payload.scene_id = v2KfState.activeScene;
          }
          const res = await callApi("/api/mcp/blender/launch_live", payload);
          const msg = `✓ ${res.message}`;
          if (ctxKind === "cast" && $("v2TurnStatus")) $("v2TurnStatus").textContent = msg;
          else if (ctxKind === "keyframe" && $("v2KfStatus")) $("v2KfStatus").textContent = msg;
          else if ($("v2LocBlenderOut")) {
            $("v2LocBlenderOut").classList.remove("hidden");
            $("v2LocBlenderOut").style.color = "var(--c-ok)";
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
    5: "Step 05: Coverage & Logline",
    6: "Step 06: Format & Runtime Scope",
    7: "Step 07: Story Structure & Beats",
    8: "Step 08: Screenplay Continuity",
    9: "Step 09: Continuity Book & Scale",
    12: "Step 12: Character Appearance & Turnarounds",
    14: "Step 14: Shot List Continuity",
    18: "Step 18: Keyframes & Shot Continuity",
  };

  function _v2AuditReportStep(stepNum) {
    return Number(stepNum) === 18 ? 14 : Number(stepNum || 8);
  }

  function updateResolveBtnCount(stepNum, rep) {
    const norm = _v2AuditReportStep(stepNum);
    const stepsToUpdate = norm === 14 ? [14, 18] : [norm];
    const pending = _v2GetPendingDecisions(rep).length;
    stepsToUpdate.forEach((st) => {
      document.querySelectorAll(`.v2-resolve-decisions-btn[data-resolve-step="${st}"]`).forEach((btn) => {
        if (pending > 0) {
          btn.textContent = `⚖️ Resolve Decisions (${pending})`;
          btn.style.borderColor = "var(--c-tungsten)";
          btn.style.color = "var(--c-tungsten-soft)";
        } else {
          btn.textContent = "⚖️ Resolve Decisions";
          btn.style.borderColor = "var(--c-tungsten)";
          btn.style.color = "var(--c-tungsten-soft)";
        }
      });
    });
  }

  function updateSpResolveBtnCount(rep) {
    updateResolveBtnCount(8, rep);
  }

  function _v2RenderHighlightedLine(container, fullText, highlight) {
    container.textContent = "";
    const txt = String(fullText || "");
    const hl = String(highlight || "").trim();
    if (!txt) {
      const empty = document.createElement("span");
      empty.style.cssText = "color:var(--c-muted);font-style:italic;";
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
    mark.style.cssText = "background:color-mix(in srgb, var(--c-tungsten) 34%, transparent);color:var(--c-tungsten-soft);border-bottom:2px solid var(--c-tungsten);padding:1px 4px;border-radius:4px;font-weight:600;";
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

  // How a character, prop or set looks: the text now and the suggested one side by side (the new one can be edited).
  function _v2ShowLookSideBySide(isLook) {
    const now = $("v2DecisionNow");
    const next = $("v2DecisionNew");
    const choices = $("v2DecisionChoices");
    if (!now || !next || !choices) return;
    let pair = $("v2DecisionPair");
    if (isLook && !pair) {
      pair = document.createElement("div");
      pair.id = "v2DecisionPair";
      pair.style.cssText = "display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;align-items:stretch;";
      now.before(pair);
      pair.append(now, next);
    } else if (!isLook && pair) {
      pair.before(now);
      choices.after(next);
      pair.remove();
    }
    const nowLabel = $("v2DecisionNowLabel");
    const newLabel = $("v2DecisionNewLabel");
    const keep = $("bV2DecisionKeep");
    const apply = $("bV2DecisionApply");
    if (nowLabel) nowLabel.textContent = isLook ? "Now (stays unless you accept)" : "Current Line on Disk (Area of Concern Highlighted)";
    if (newLabel) newLabel.textContent = isLook ? "New (you can edit it)" : "Resulting Line to Save (Editable)";
    if (keep) keep.textContent = isLook ? "Keep it as it is now" : "Keep Current Line (Dismiss)";
    if (apply) apply.textContent = isLook ? "✓ Use the new text" : "✓ Apply Resolution";
    const box = $("v2DecisionCustomText");
    if (box) box.style.minHeight = isLook ? "120px" : "";
  }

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
        statusEl.style.color = "var(--c-ok)";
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
    _v2ShowLookSideBySide(!!item.look);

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
          card.style.borderColor = isSel ? "var(--c-blue)" : "color-mix(in srgb, var(--c-muted) 28%, transparent)";
          card.style.background = isSel ? "color-mix(in srgb, var(--c-blue) 12%, transparent)" : "color-mix(in srgb, var(--c-sunk) 45%, transparent)";
          const dot = card.querySelector(".v2-opt-dot");
          if (dot) {
            dot.style.borderColor = isSel ? "var(--c-blue)" : "var(--c-faint)";
            dot.style.background = isSel ? "var(--c-blue)" : "transparent";
          }
        });
      };

      opts.forEach((opt, idx) => {
        const card = document.createElement("button");
        card.type = "button";
        card.setAttribute("role", "radio");
        card.setAttribute("aria-checked", idx === 0 ? "true" : "false");
        card.style.cssText = "width:100%;text-align:left;padding:10px 12px;border-radius:8px;border:1px solid color-mix(in srgb, var(--c-muted) 28%, transparent);background:color-mix(in srgb, var(--c-sunk) 45%, transparent);color:var(--c-strong);cursor:pointer;display:flex;align-items:flex-start;gap:10px;transition:border-color 0.15s,background 0.15s;";

        const dot = document.createElement("span");
        dot.className = "v2-opt-dot";
        dot.style.cssText = "width:14px;height:14px;min-width:14px;border-radius:999px;border:2px solid var(--c-faint);margin-top:3px;box-sizing:border-box;";

        const body = document.createElement("div");
        body.style.cssText = "flex:1;min-width:0;";

        const lbl = document.createElement("div");
        lbl.style.cssText = "font-size:13px;font-weight:700;color:var(--c-strong);";
        lbl.textContent = String(opt.label || `Option ${idx + 1}`);
        body.appendChild(lbl);

        if (opt.summary) {
          const sum = document.createElement("div");
          sum.style.cssText = "font-size:12px;color:var(--c-text);margin-top:2px;line-height:1.4;";
          sum.textContent = String(opt.summary);
          body.appendChild(sum);
        }
        if (opt.replacement_text) {
          const prev = document.createElement("div");
          prev.style.cssText = "font-size:11.5px;color:var(--c-blue);margin-top:5px;padding:5px 8px;border-radius:5px;background:color-mix(in srgb, var(--c-sunk) 65%, transparent);font-family:var(--font-mono, ui-monospace, Consolas, monospace);white-space:pre-wrap;word-break:break-word;";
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
        statusEl.style.color = "var(--c-red)";
        statusEl.textContent = "Please select an option or enter the replacement line (or click Keep Current Line).";
      }
      return;
    }

    if (applyBtn) applyBtn.disabled = true;
    if (keepBtn) keepBtn.disabled = true;
    if (statusEl) {
      statusEl.style.color = "var(--c-tungsten)";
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
        record_sync: true,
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
      const stepsToRender = reportStep === 14 ? [14, 18] : [reportStep];
      stepsToRender.forEach((sNum) => {
        const outEl = $(`v2EarlyAuditOut${sNum}`);
        if (outEl && st.report && (!outEl.classList.contains("hidden") || sNum === st.stepNum)) {
          renderV2EarlyAuditPanel(sNum, outEl, st.report);
        }
      });

      if (reportStep === 5 && typeof loadV2Coverage === "function") await loadV2Coverage();
      else if (reportStep === 6 && typeof loadV2Scope === "function") await loadV2Scope();
      else if (reportStep === 7 && typeof loadV2StoryBreakdown === "function") await loadV2StoryBreakdown();
      else if (reportStep === 8 && typeof loadV2Screenplay === "function") await loadV2Screenplay();
      else if (reportStep === 9 && typeof loadV2Continuity === "function") await loadV2Continuity();
      else if (reportStep === 12) {
        if (typeof loadV2Turnarounds === "function") await loadV2Turnarounds({ skipAutoAudit: true });
      }
      else if (reportStep === 14) {
        if (typeof loadV2ShotList === "function") await loadV2ShotList();
        if (typeof loadV2Keyframes === "function") await loadV2Keyframes();
      }

      _renderV2AuditDecisionModalItem();
      if (!st.pending.length) {
        setTimeout(() => _closeV2AuditDecisionModal(), 900);
      }
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = "var(--c-red)";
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
    let pending = _v2GetPendingDecisions(reportData);
    // nothing waits, but the user asked: what they dismissed before can be looked at again
    if (!pending.length) pending = ((reportData && reportData.issues) || []).filter((it) => it && it.dismissed);
    if (!pending.length) return false;
    const sNum = Number(stepNum || 8);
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
    outEl.style.borderColor = ambCount > 0 ? "var(--c-tungsten)" : (issues.length ? "var(--c-blue)" : "var(--c-ok)");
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
        pill.style.cssText = `font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid ${col};color:${col};background:color-mix(in srgb, var(--c-sunk) 45%, transparent);`;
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
        if (sev === "CRITICAL" && !it.fixed) span.style.color = "var(--c-red)";
        else if (isAmb) span.style.color = "var(--c-tungsten)";
        else if (it.resolved_by === "user") span.style.color = "var(--c-ok)";
        li.appendChild(span);

        if (isAmb) {
          const pIdx = pendingDecisions.indexOf(it);
          const pickBtn = document.createElement("button");
          pickBtn.type = "button";
          pickBtn.className = "btn btn--ghost";
          pickBtn.style.cssText = "font-size:11px;padding:1px 7px;margin-left:8px;border:1px solid color-mix(in srgb, var(--c-tungsten) 50%, transparent);color:var(--c-tungsten-soft);";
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
      bsBox.style.cssText = "margin-top:6px;padding-top:6px;border-top:1px dashed color-mix(in srgb, var(--c-muted) 35%, transparent);font-size:11.5px;color:var(--c-muted);";
      bsBox.textContent = `Audit Blind Spots (not verified): ${blindSpots.slice(0, 3).join(" · ")}`;
      outEl.appendChild(bsBox);
    }
  }

  // Every step has an auditor (scripts/studio_app/step_standards.py): it checks the step against its craft standard
  // and the story and fixes what is safe to fix. A step panel without an Audit button gets one here, with a Resolve
  // Decisions button and a results box, before the buttons are bound below.
  function ensureV2StepAuditButtons() {
    document.querySelectorAll("section.step-panel[data-step]").forEach((panel) => {
      const n = Number(panel.getAttribute("data-step") || 0);
      if (!n || panel.querySelector(`.v2-early-audit-btn[data-audit-step="${n}"]`)) return;
      const header = panel.querySelector(".step-zone-header");
      if (!header) return;
      const nn = String(n).padStart(2, "0");
      const bar = document.createElement("div");
      bar.className = "v2-step-audit-bar";
      bar.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:6px 0 8px";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn--secondary v2-early-audit-btn";
      btn.setAttribute("data-audit-step", String(n));
      btn.style.cssText = "padding:5px 12px;font-size:var(--text-xs)";
      btn.title = `Check Step ${nn} against its craft standard and the story, and fix what is safe to fix. `
        + "Prompts you edited or locked are never rewritten: their fix is offered as a decision.";
      btn.textContent = `🔍 Audit Step ${nn} (Standards & Story)`;
      bar.appendChild(btn);
      if (!panel.querySelector(`.v2-resolve-decisions-btn[data-resolve-step="${n}"]`)) {
        const rb = document.createElement("button");
        rb.type = "button";
        rb.className = "btn btn--secondary v2-resolve-decisions-btn";
        rb.setAttribute("data-resolve-step", String(n));
        rb.style.cssText = "padding:5px 12px;font-size:var(--text-xs);border-color:var(--c-tungsten);color:var(--c-tungsten-soft)";
        rb.title = `Open the Step ${nn} audit findings and decide the ones that need you`;
        rb.textContent = "⚖️ Resolve Decisions";
        bar.appendChild(rb);
      }
      header.insertAdjacentElement("afterend", bar);
      if (!$(`v2EarlyAuditOut${n}`)) {
        const out = document.createElement("div");
        out.id = `v2EarlyAuditOut${n}`;
        out.className = "hidden";
        out.setAttribute("aria-live", "polite");
        out.style.cssText = "margin-bottom:8px;padding:8px 10px;background:var(--c-sunk);border:1px solid var(--c-line);"
          + "border-radius:6px;font-size:var(--text-xs);color:#cbd5e1";
        bar.insertAdjacentElement("afterend", out);
      }
    });
  }

  function initV2EarlyPromptAudit() {
    ensureV2StepAuditButtons();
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
        const uiStep = Number(resolveBtn.getAttribute("data-resolve-step") || 8);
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
              outEl.style.borderColor = "var(--c-red)";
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
            outEl.style.borderColor = "var(--c-blue)";
            outEl.textContent = `No Step ${String(uiStep).padStart(2, "0")} audit results found yet — run the Audit button first.`;
          }
          return;
        }
        const opened = openV2AuditDecisionModal(uiStep, rep, 0);
        if (!opened && outEl) {
          renderV2EarlyAuditPanel(uiStep, outEl, rep);
          const note = document.createElement("div");
          note.style.cssText = "margin-top:6px;color:var(--c-ok);font-weight:600;";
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
          outEl.style.borderColor = "var(--c-tungsten)";
          outEl.textContent = `Running AI prompt continuity audit for Step ${String(stepNum).padStart(2, "0")}…`;
        }
        try {
          const payload = { project: slug, step: stepNum, use_llm: true, auto_apply: true, record_sync: true };
          if (stepNum === 14 && v2ShotScenes[v2ShotActiveSceneIdx]) {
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
          if (stepNum === 14) {
            await loadV2ShotList();
            if (typeof loadV2Keyframes === "function") await loadV2Keyframes();
          }
          else if (stepNum === 12) {
            if (typeof loadV2Turnarounds === "function") await loadV2Turnarounds({ skipAutoAudit: true });
          }
          else if (stepNum === 9 && typeof loadV2Continuity === "function") await loadV2Continuity();
          else if (stepNum === 8 && typeof loadV2Screenplay === "function") await loadV2Screenplay();
          else if (stepNum === 7 && typeof loadV2StoryBreakdown === "function") await loadV2StoryBreakdown();
          else if (stepNum === 6 && typeof loadV2Scope === "function") await loadV2Scope();
          else if (stepNum === 5 && typeof loadV2Coverage === "function") await loadV2Coverage();
          else {
            // The other steps: show what the auditor fixed; its decisions wait behind Resolve Decisions.
            const reloaders = {
              7: typeof loadV2Style === "function" ? loadV2Style : null,
              9: typeof loadV2PropsBackdrops === "function" ? loadV2PropsBackdrops : null,
              10: typeof loadV2Cast === "function" ? loadV2Cast : null,
              12: typeof loadV2Locations === "function" ? loadV2Locations : null,
              15: typeof loadV2VoiceCast === "function" ? loadV2VoiceCast : null,
              16: typeof loadV2Dialogue === "function" ? loadV2Dialogue : null,
              17: typeof loadV2SoundDesign === "function" ? loadV2SoundDesign : null,
              18: typeof loadV2Keyframes === "function" ? loadV2Keyframes : null,
              19: typeof loadV2VideoClips === "function" ? loadV2VideoClips : null,
              20: typeof loadV2PostProd === "function" ? loadV2PostProd : null,
              22: typeof loadV2PostProd === "function" ? loadV2PostProd : null,
            };
            if (reloaders[stepNum]) {
              try { await reloaders[stepNum](); } catch (e) { console.warn(`Step ${stepNum} reload after audit:`, e); }
            }
          }
        } catch (err) {
          if (outEl) {
            outEl.classList.remove("hidden");
            outEl.style.borderColor = "var(--c-red)";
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
    //    and deduplicate them with the exact same /api/v2_cast_groups engine used by Step 11.
    const chars = new Map(); // lower -> { name, hint, defaultVoice, aliases }
    const _cleanVoiceName = (raw) => String(raw || "")
      .replace(/\s*\((?:v\.o\.|o\.s\.|cont'd|contd|off-screen|voice over)\)\s*/gi, "")
      .trim();
    // Voice gender from the bio: the continuity book's explicit voice ("female" / "male") outweighs pronouns, and
    // pronouns are counted, so "Arthur's estranged daughter... Her motivation" reads female while a father whose bio
    // mentions "his daughter ... her safety" still reads male (more he/his/father cues than she/her).
    const _voiceGender = (clean, hint) => {
      const low = (clean + " " + (hint || "")).toLowerCase();
      const count = (re) => (low.match(re) || []).length;
      const fem = 5 * count(/\b(?:female|woman|girl|actress|heroine)\b/g)
        + 2 * count(/\b(?:mom|mother|queen|princess|aunt|sister|daughter|wife|grandmother|grandma|niece|lady|mrs|ms|miss|madam)\b/g)
        + count(/\b(?:she|her|hers|herself)\b/g);
      const male = 5 * count(/\b(?:male|man|boy|actor|hero|elder)\b/g)
        + 2 * count(/\b(?:dad|father|king|prince|uncle|brother|son|husband|grandfather|grandpa|nephew|lord|mr|sir)\b/g)
        + count(/\b(?:he|him|his|himself)\b/g);
      return fem > male ? "f" : male > fem ? "m" : "";
    };
    const _pickDefaultVoice = (clean, hint) => {
      const low = (clean + " " + (hint || "")).toLowerCase();
      const isFemale = _voiceGender(clean, hint) === "f";
      const isYoung = /\b(boy|girl|kid|child|toddler|[1-9]-year|1[0-2]-year|young|little|doll|toy|puck)\b/.test(low);
      // a girl gets a light voice too (every child used to get a grown woman's or man's voice)
      if (isFemale && isYoung) return savedDialect === "british" ? "bf_lily" : "af_sky";
      return isFemale ? (savedDialect === "british" ? "bf_emma" : "af_bella")
        : isYoung ? (savedDialect === "british" ? "bm_fable" : "am_puck")
        : (savedDialect === "british" ? "bm_george" : "am_michael");
    };
    const addChar = (name, hint) => {
      const clean = _cleanVoiceName(name);
      if (!clean) return;
      const key = clean.toLowerCase();
      if (!chars.has(key)) {
        chars.set(key, { name: clean, hint: hint || "", defaultVoice: _pickDefaultVoice(clean, hint), aliases: [] });
      } else if (hint && !chars.get(key).hint) {
        const cur = chars.get(key);
        cur.hint = hint;
        cur.defaultVoice = _pickDefaultVoice(cur.name, cur.hint);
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

    // Deduplicate aliases (e.g. ARTHUR <-> Arthur Penn) and drop characters removed in Step 11
    let deduped = [...chars.values()];
    if (deduped.length > 0) {
      try {
        const grpRes = await callApi("/api/v2_cast_groups", {
          project: slug,
          names: deduped.map(c => c.name),
          saved: [],
        });
        if (grpRes && Array.isArray(grpRes.groups)) {
          deduped = grpRes.groups.map(g => {
            const spellings = [g.name, ...(g.aliases || [])].filter(Boolean);
            const members = spellings.map(sp => chars.get(String(sp).toLowerCase())).filter(Boolean);
            const combinedHint = members.map(m => m.hint).filter(Boolean).join(" ").trim();
            // Prefer the fullest non-ALL-CAPS spelling (e.g. "Arthur Penn" over "ARTHUR")
            const bestName = spellings.reduce((best, cur) => {
              const bestCaps = best === best.toUpperCase() && /[A-Z]/.test(best);
              const curCaps = cur === cur.toUpperCase() && /[A-Z]/.test(cur);
              if (bestCaps && !curCaps) return cur;
              if (!bestCaps && curCaps) return best;
              const bw = best.split(/\s+/).length, cw = cur.split(/\s+/).length;
              if (cw !== bw) return cw > bw ? cur : best;
              return cur.length > best.length ? cur : best;
            }, g.name || spellings[0] || "");
            return {
              name: bestName,
              hint: combinedHint,
              defaultVoice: _pickDefaultVoice(bestName, combinedHint),
              aliases: spellings.filter(sp => sp.toLowerCase() !== bestName.toLowerCase()),
            };
          });
        }
      } catch (e) {}
    }

    const list = deduped.sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" })
    );
    if (summaryEl) {
      summaryEl.innerHTML = `<strong style="color:var(--c-tungsten)">${list.length} character(s)</strong> · Active dialect: <strong style="color:var(--c-strong)">${savedDialect}</strong> (${savedMode} mode)`;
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
      empty.style.cssText = "grid-column:1/-1;color:var(--c-muted);font-size:var(--text-sm);";
      empty.textContent = "No characters found yet. Run Step 09 (Continuity Book) or Step 11 (Cast) first.";
      grid.appendChild(empty);
      return;
    }

    // Rotate varied male/female defaults so characters sound distinct out of the box
    // by sex and age, from the character's own words (_pickDefaultVoice): a boy is never given a woman's voice
    // because his book voice was "child" (af_sky), nor a grown man's from the rotation
    const malePool = savedDialect === "british" ? ["bm_george", "bm_lewis", "bm_daniel"] : ["am_michael", "am_adam", "am_eric", "am_onyx"];
    const femPool = savedDialect === "british" ? ["bf_emma", "bf_alice", "bf_isabella"] : ["af_bella", "af_sarah", "af_nicole", "af_heart"];
    const boyPool = savedDialect === "british" ? ["bm_fable"] : ["am_puck", "am_echo", "am_liam"];
    const girlPool = savedDialect === "british" ? ["bf_lily"] : ["af_sky", "af_nova", "af_jessica"];
    const youngVoices = new Set([...boyPool, ...girlPool, "am_puck", "bm_fable", "af_sky", "bf_lily"]);
    let mIdx = 0, fIdx = 0, bIdx = 0, gIdx = 0;

    list.forEach(c => {
      // Find saved voice case-insensitively across canonical name and any merged aliases
      const matchNames = new Set([c.name, ...(c.aliases || [])].map(n => String(n || "").toLowerCase()));
      const savedKey = Object.keys(savedCast).find(k => matchNames.has(k.toLowerCase()));
      let assigned = savedKey ? savedCast[savedKey] : "";
      if (!assigned) {
        const isFem = c.defaultVoice.startsWith("af_") || c.defaultVoice.startsWith("bf_");
        const isYoung = youngVoices.has(c.defaultVoice);
        assigned = isYoung ? (isFem ? girlPool[gIdx++ % girlPool.length] : boyPool[bIdx++ % boyPool.length])
          : isFem ? femPool[fIdx++ % femPool.length] : malePool[mIdx++ % malePool.length];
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
      sel.style.cssText = "padding:6px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;flex:1;font-size:var(--text-xs);";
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
  let v2DialogueState = { project: "", lines: [], scenes: [], dialect: "american", activeScene: "ALL", engine: "", engines: {}, baselines: {}, profiles: {} };
  // Local-first TTS: on "This Computer" hardware use Kokoro when it is installed (or not yet known), never drift to Gemini.
  const _defaultTtsEngine = () => (v2SelectedHardware === "computer" && (v2DialogueState.engines || {}).kokoro !== false ? "kokoro" : "gemini-tts");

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
    lbl.style.cssText = "font-size:var(--text-xs);color:var(--c-muted);font-weight:600";
    lbl.textContent = "🎯 Character Voice Baselines:";
    bar.appendChild(lbl);

    chars.forEach(ch => {
      const base = getCharacterBaseline(ch);
      const pill = document.createElement("div");
      pill.style.cssText = "display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border-radius:6px;font-size:var(--text-xs);border:1px solid " + (base ? "#f59e0b" : "#334155") + ";background:" + (base ? "rgba(245,158,11,0.12)" : "#0f172a");

      const nameEl = document.createElement("span");
      nameEl.style.color = base ? "var(--c-tungsten-soft)" : "var(--c-text)";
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
        clearBtn.style.cssText = "padding:1px 5px;font-size:11px;color:var(--c-red)";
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
    const active = v2DialogueState.engine || _defaultTtsEngine();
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
    [["v2DlgEngBadgeChatterbox", "chatterbox_turbo"], ["v2DlgEngBadgeQwen", "qwen3_tts"]].forEach(([id, key]) => {
      const b = $(id);
      if (!b) return;
      b.textContent = eng[key] ? "✓ Installed" : "Not Installed";
      b.className = "status-badge " + (eng[key] ? "status-badge--synced" : "");
    });
    document.querySelectorAll("#v2DialogueEngineBar .v2-dlg-engine-card").forEach(card => {
      const isSel = card.dataset.engine === active;
      card.setAttribute("aria-pressed", isSel ? "true" : "false");
      card.style.borderColor = isSel ? "var(--c-tungsten)" : "";
      card.style.boxShadow = isSel ? "0 0 0 1px color-mix(in srgb, var(--c-tungsten) 50%, transparent)" : "";
      card.style.background = isSel ? "color-mix(in srgb, var(--c-tungsten) 8%, transparent)" : "";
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
      "chatterbox_turbo": "🗯️ Chatterbox-Turbo (copies each character's baseline voice)",
      "qwen3_tts": "🎬 Qwen3-TTS (a voice per line, follows the emotion and note)",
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
    st.style.color = isErr ? "var(--c-red)" : "var(--c-ok)";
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
    const eng = v2DialogueState.engine || _defaultTtsEngine();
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
      qwen_voice: eng === "qwen3_tts" ? pickedVoice : (line.qwen_voice || ""),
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
    const engine = v2DialogueState.engine || _defaultTtsEngine();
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
      const ask = { project: proj, dialect: v2DialogueState.dialect || "american", engine, lines: linesToRender };
      const res = ["chatterbox_turbo", "qwen3_tts"].includes(engine)      // these load a model for a while: a background job
        ? await window.runRenderJob("/api/v2_dialogue_render", ask, { onProgress: p => setV2DialogueStatus(`${p.label || label}${p.total ? ` ${p.step}/${p.total}` : ""}…`) })
        : await callApi("/api/v2_dialogue_render", ask);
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

    const eng = v2DialogueState.engine || _defaultTtsEngine();
    const filtered = v2DialogueState.activeScene === "ALL"
      ? v2DialogueState.lines
      : v2DialogueState.lines.filter(l => l.scene === v2DialogueState.activeScene);

    const renderedCount = v2DialogueState.lines.filter(l => l.has_audio).length;
    if (summary) {
      summary.textContent = v2DialogueState.lines.length
        ? `${v2DialogueState.lines.length} spoken dialogue lines across ${v2DialogueState.scenes.length} scenes · ${renderedCount} rendered`
        : "No spoken dialogue lines found in screenplay yet. Complete Step 08 (Screenplay) first.";
    }
    if (badge) {
      badge.textContent = renderedCount > 0 ? `✓ ${renderedCount}/${v2DialogueState.lines.length} Rendered` : `${v2DialogueState.lines.length} Lines Ready`;
    }

    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "color:var(--c-muted);grid-column:1 / -1";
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
      strong.style.color = "var(--c-tungsten)";
      strong.textContent = `${line.id} · ${line.character.toUpperCase()}`;
      left.appendChild(strong);
      if (line.heading) {
        const sub = document.createElement("span");
        sub.style.cssText = "color:var(--c-muted);font-size:var(--text-xs)";
        sub.textContent = line.heading;
        left.appendChild(sub);
      }
      const charBase = getCharacterBaseline(line.character);
      if (charBase && charBase.audio_url) {
        const baseWrap = document.createElement("span");
        baseWrap.style.cssText = "display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-tungsten) 14%, transparent);border:1px solid color-mix(in srgb, var(--c-tungsten) 55%, transparent);color:var(--c-tungsten-soft);font-size:11px;font-weight:600";
        const baseTxt = document.createElement("span");
        baseTxt.textContent = `🎯 Baseline: ${charBase.source}${charBase.saved_to_library ? " · 📚 Library" : ""}`;
        baseWrap.appendChild(baseTxt);

        const btnPlayBase = document.createElement("button");
        btnPlayBase.type = "button";
        btnPlayBase.className = "btn btn--ghost";
        btnPlayBase.style.cssText = "padding:1px 6px;font-size:11px;color:var(--c-tungsten-soft);border-color:color-mix(in srgb, var(--c-tungsten) 40%, transparent)";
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
          : eng === "indextts2" || eng === "chatterbox_turbo" ? "baseline" : eng === "qwen3_tts" ? (line.qwen_voice || "Ryan") : (line.macos_voice || "");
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
            kokoro_voice: p.kokoro_voice,
            kokoro_blend: p.kokoro_blend,
            macos_voice: p.macos_voice,
            persona: p.persona,
            speed: p.speed,
          });
          // Update in-memory state for all lines of this character WITHOUT touching emotion/tone or note
          applyVoiceProfileInMemory(line.character, res.profile || p);
          renderV2DialogueList();
          setV2DialogueStatus(`✓ Saved ${line.character}'s voice profile (voice, blend, persona, speed) across ${res.updated_lines || 0} lines in all scenes (scene tones untouched).`);
        } catch (err) {
          setV2DialogueStatus("Could not apply voice profile: " + (err.message || err), true);
        }
      });

      // Upload Custom Take (.wav / .mp3 / .m4a)
      const fileIn = document.createElement("input");
      fileIn.type = "file";
      fileIn.accept = "audio/*";
      fileIn.style.display = "none";
      fileIn.addEventListener("change", () => {
        const f = fileIn.files && fileIn.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          setV2DialogueStatus(`Uploading custom take for ${line.id}…`);
          try {
            const res = await callApi("/api/v2_dialogue_upload", {
              project: v2DialogueState.project,
              id: line.id,
              filename: f.name,
              audio_base64: reader.result,
            });
            line.has_audio = true;
            line.audio_url = res.audio_url + "?t=" + Date.now();
            renderV2DialogueList();
            setV2DialogueStatus(`✓ Uploaded custom take "${f.name}" for ${line.id}.`);
          } catch (err) {
            setV2DialogueStatus("Upload failed: " + (err.message || err), true);
          }
        };
        reader.readAsDataURL(f);
      });
      const btnUpload = document.createElement("button");
      btnUpload.type = "button";
      btnUpload.className = "btn btn--ghost";
      btnUpload.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
      btnUpload.textContent = "⬆ Upload Take";
      btnUpload.addEventListener("click", () => fileIn.click());

      actions.appendChild(btnPlay);
      actions.appendChild(btnRedo);

      if (line.has_audio) {
        const curBase = getCharacterBaseline(line.character);
        const isThisBase = curBase && curBase.source === line.id;
        const btnBase = document.createElement("button");
        btnBase.type = "button";
        btnBase.className = "btn " + (isThisBase ? "btn--primary" : "btn--secondary");
        btnBase.style.cssText = "padding:4px 10px;font-size:var(--text-xs)";
        btnBase.textContent = isThisBase ? `✓ ${line.character.toUpperCase()} Baseline` : `🎯 Set as ${line.character.toUpperCase()} Baseline`;
        btnBase.title = `Lock this exact rendered take as ${line.character}'s audio voice baseline for all other lines`;
        btnBase.addEventListener("click", async () => {
          const p = extractCardPayload(card, line);
          setV2DialogueStatus(`Locking ${line.id} as ${line.character}'s voice baseline and filling voice profile across all scenes…`);
          try {
            const res = await callApi("/api/v2_voice_baseline_set", {
              project: v2DialogueState.project,
              character: line.character,
              from_line_id: line.id,
              text: p.text || line.text || "",
              gemini_voice: p.gemini_voice,
              kokoro_voice: p.kokoro_voice,
              kokoro_blend: p.kokoro_blend,
              macos_voice: p.macos_voice,
              persona: p.persona,
              speed: p.speed,
            });
            v2DialogueState.baselines[line.character] = res.baseline;
            applyVoiceProfileInMemory(line.character, res.profile || p);
            renderV2DialogueBaselines();
            renderV2DialogueList();
            setV2DialogueStatus(`✓ Locked ${line.id} as ${line.character}'s voice baseline and filled voice profile settings across ${res.updated_lines || 0} lines in all scenes (scene tones untouched).`);
          } catch (err) {
            setV2DialogueStatus("Could not set baseline: " + (err.message || err), true);
          }
        });
        actions.appendChild(btnBase);
      }

      actions.appendChild(btnApplyAll);
      actions.appendChild(btnUpload);
      actions.appendChild(fileIn);
      hdr.appendChild(actions);
      card.appendChild(hdr);

      // Editable line textarea
      const ta = document.createElement("textarea");
      ta.className = "v2-dlg-text";
      ta.rows = 3;
      ta.value = line.text || "";
      ta.setAttribute("aria-label", `Spoken dialogue text for ${line.id}`);
      ta.style.cssText = "width:100%;padding:8px 10px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:var(--text-sm);resize:vertical;box-sizing:border-box;";
      card.appendChild(ta);

      // Row 1: Engine-specific Voice selector (+ Kokoro Blend selector) + Character Voice Persona
      const voiceRow = document.createElement("div");
      voiceRow.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center";

      const selVoice = document.createElement("select");
      selVoice.className = "v2-dlg-voice";
      selVoice.setAttribute("aria-label", `Voice for ${line.id}`);
      selVoice.style.cssText = "flex:1 1 160px;min-width:0;max-width:100%;padding:5px 8px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:var(--text-xs)";
      let voiceOpts = GEMINI_VOICES;
      let activeVal = line.gemini_voice || defaultGeminiForKokoro(line.voice);
      if (eng === "kokoro") {
        voiceOpts = KOKORO_VOICES;
        activeVal = line.kokoro_voice || line.voice || "am_puck";
      } else if (eng === "macos-say") {
        voiceOpts = macVoices;
        activeVal = line.macos_voice || (macVoices[0] && macVoices[0][0]) || "Samantha";
      } else if (eng === "indextts2") {
        voiceOpts = [["baseline", `🎭 ${line.character || "Character"}'s Step 15 baseline voice (cloned)`]];
        activeVal = "baseline";
      } else if (eng === "chatterbox_turbo") {
        voiceOpts = [["baseline", `🗯️ ${line.character || "Character"}'s Step 15 baseline voice, or Chatterbox's own`]];
        activeVal = "baseline";
      } else if (eng === "qwen3_tts") {
        voiceOpts = v2DialogueState.qwen_voices || [["Ryan", "Ryan"]];
        activeVal = line.qwen_voice || "Ryan";
      }
      voiceOpts.forEach(([vid, vlabel]) => {
        const opt = document.createElement("option");
        opt.value = vid;
        opt.textContent = vlabel;
        if (vid === activeVal) opt.selected = true;
        selVoice.appendChild(opt);
      });
      voiceRow.appendChild(selVoice);

      if (eng === "kokoro") {
        const selBlend = document.createElement("select");
        selBlend.className = "v2-dlg-blend";
        selBlend.setAttribute("aria-label", `Blend voice for ${line.id}`);
        selBlend.style.cssText = "flex:1 1 150px;min-width:0;max-width:100%;padding:5px 8px;background:var(--c-field);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:var(--text-xs)";
        const noneOpt = document.createElement("option");
        noneOpt.value = "";
        noneOpt.textContent = "Blend: None (single voice)";
        selBlend.appendChild(noneOpt);
        KOKORO_VOICES.forEach(([vid, vlabel]) => {
          const opt = document.createElement("option");
          opt.value = vid;
          opt.textContent = "Blend + " + vlabel;
          if (vid === (line.kokoro_blend || "")) opt.selected = true;
          selBlend.appendChild(opt);
        });
        voiceRow.appendChild(selBlend);
      }

      const personaIn = document.createElement("input");
      personaIn.type = "text";
      personaIn.className = "v2-dlg-persona";
      personaIn.setAttribute("aria-label", `Voice persona for ${line.id}`);
      personaIn.placeholder = "Voice Persona (e.g. energetic 5-year-old boy, warm gentle mother)…";
      personaIn.value = line.persona || "";
      personaIn.style.cssText = "flex:1 1 180px;min-width:0;padding:5px 8px;background:var(--c-field);color:var(--c-tungsten-soft);border:1px solid var(--c-faint);border-radius:4px;font-size:var(--text-xs)";
      voiceRow.appendChild(personaIn);
      card.appendChild(voiceRow);

      // Row 2: Per-scene Tone, Speed, and Delivery Direction Note
      const ctrl = document.createElement("div");
      ctrl.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center";

      const selEmo = document.createElement("select");
      selEmo.className = "v2-dlg-emotion";
      selEmo.setAttribute("aria-label", `Scene tone for ${line.id}`);
      selEmo.style.cssText = "flex:1 1 120px;min-width:0;padding:5px 8px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:var(--text-xs)";
      ["natural", "excited", "warm", "whisper", "dramatic", "sad", "curious", "playful", "urgent", "sleepy", "amazed"].forEach(em => {
        const opt = document.createElement("option");
        opt.value = em;
        opt.textContent = "Scene Tone: " + em;
        if (em === (line.emotion || "natural")) opt.selected = true;
        selEmo.appendChild(opt);
      });
      ctrl.appendChild(selEmo);

      const selSpd = document.createElement("select");
      selSpd.className = "v2-dlg-speed";
      selSpd.setAttribute("aria-label", `Speech speed for ${line.id}`);
      selSpd.style.cssText = "flex:0 1 105px;min-width:0;padding:5px 8px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:var(--text-xs)";
      [0.8, 0.9, 1.0, 1.1, 1.2, 1.3].forEach(sp => {
        const opt = document.createElement("option");
        opt.value = String(sp);
        opt.textContent = `Speed: ${sp.toFixed(1)}x`;
        if (Math.abs(sp - (line.speed || 1.0)) < 0.05) opt.selected = true;
        selSpd.appendChild(opt);
      });
      ctrl.appendChild(selSpd);

      const noteIn = document.createElement("input");
      noteIn.type = "text";
      noteIn.className = "v2-dlg-note";
      noteIn.setAttribute("aria-label", `Delivery direction note for ${line.id}`);
      noteIn.placeholder = "Scene delivery direction (e.g. waving, soft whisper)…";
      noteIn.value = line.note || "";
      noteIn.style.cssText = "flex:1 1 150px;min-width:0;padding:5px 8px;background:var(--c-field);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:var(--text-xs)";
      ctrl.appendChild(noteIn);
      card.appendChild(ctrl);

      // Audio player bar (pinned to bottom of each tile for aligned grid rows)
      const playerWrap = document.createElement("div");
      playerWrap.style.cssText = "margin-top:auto;display:flex;align-items:center;gap:8px;background:var(--c-sunk);padding:6px 8px;border-radius:6px";
      if (line.has_audio && line.audio_url) {
        const aud = document.createElement("audio");
        aud.controls = true;
        aud.preload = "none";
        aud.src = line.audio_url;
        aud.style.cssText = "width:100%;height:30px";
        playerWrap.appendChild(aud);
      } else {
        const ph = document.createElement("span");
        ph.style.cssText = "flex:1;color:var(--c-faint);font-size:var(--text-xs)";
        ph.textContent = "Not rendered yet — click ▶ Render & Play, 🎙️ Render Scene Audio, or ⬆ Upload Take";
        playerWrap.appendChild(ph);
      }
      card.appendChild(playerWrap);
      list.appendChild(card);
    });
    window.scrollTo({ left: savedX, top: savedY, behavior: "instant" });
    requestAnimationFrame(() => {
      window.scrollTo({ left: savedX, top: savedY, behavior: "instant" });
      list.style.minHeight = "";
    });
  }

  async function loadV2Dialogue() {
    const selProj = $("proj");
    const proj = selProj ? (selProj.value || "").trim() : "";
    const summary = $("v2DialogueSummary");
    const list = $("v2DialogueList");
    if (!list) return;
    if (!proj) {
      if (summary) summary.textContent = "Select a book in Step 01 first to load its spoken dialogue.";
      list.innerHTML = "";
      return;
    }
    if (summary) summary.textContent = "Loading spoken dialogue lines…";
    try {
      const data = await callApi(`/api/v2_dialogue?project=${encodeURIComponent(proj)}`);
      v2DialogueState.project = proj;
      v2DialogueState.lines = data.lines || [];
      v2DialogueState.scenes = data.scenes || [];
      v2DialogueState.dialect = data.dialect || "american";
      v2DialogueState.engines = data.engines || {};
      v2DialogueState.engine = data.engine || _defaultTtsEngine();
      v2DialogueState.macos_voices = data.macos_voices || [];
      v2DialogueState.qwen_voices = data.qwen_voices || null;
      v2DialogueState.baselines = data.baselines || {};
      v2DialogueState.profiles = data.profiles || {};
      if (v2DialogueState.activeScene !== "ALL" && !v2DialogueState.scenes.includes(v2DialogueState.activeScene)) {
        v2DialogueState.activeScene = v2DialogueState.scenes[0] || "ALL";
      }
      renderV2DialogueEngineUI();
      renderV2DialogueScenes();
      renderV2DialogueBaselines();
      renderV2DialogueList();
    } catch (e) {
      setV2DialogueStatus("Could not load dialogue: " + (e.message || e), true);
    }
  }

  function initV2Dialogue() {
    document.querySelectorAll("#v2DialogueEngineBar .v2-dlg-engine-card").forEach(card => {
      if (window.studioEngines && ["chatterbox_turbo", "qwen3_tts"].includes(card.dataset.engine)) {
        card.appendChild(window.studioEngines.installButton(() => card.dataset.engine, [], (t) => setV2DialogueStatus(t)).btn);
      }
      card.addEventListener("click", (e) => {
        if (e.target && e.target.id === "bV2InstallKokoro") return;
        const eng = card.dataset.engine;
        if (eng) selectV2DialogueEngine(eng, true);
      });
      card.addEventListener("keydown", (e) => {
        if (e.target !== card || (e.key !== "Enter" && e.key !== " ")) return;
        e.preventDefault();
        const eng = card.dataset.engine;
        if (eng) selectV2DialogueEngine(eng, true);
      });
    });
    document.addEventListener("studio:engine-installed", (e) => { (v2DialogueState.engines || {})[e.detail.engine] = true; renderV2DialogueEngineUI(); });
    const btnInstKok = $("bV2InstallKokoro");
    if (btnInstKok) {
      btnInstKok.addEventListener("click", async (e) => {
        e.stopPropagation();
        btnInstKok.disabled = true;
        btnInstKok.textContent = "⏳ Installing Kokoro-82M…";
        setV2DialogueStatus("Waiting for approval to install Kokoro-82M…");
        try {
          const ok = await requestInstallWithApproval("kokoro", "Kokoro-82M Neural TTS", "kokoro, soundfile");
          if (!ok) {
            btnInstKok.textContent = "⬇ Install Kokoro-82M (Approved)";
            setV2DialogueStatus("Installation cancelled.");
            return;
          }
          v2DialogueState.engines.kokoro = true;
          selectV2DialogueEngine("kokoro", true);
          setV2DialogueStatus("✓ Kokoro-82M installed and selected!");
        } catch (err) {
          setV2DialogueStatus("Install failed: " + (err.message || err), true);
          btnInstKok.textContent = "⬇ Install Kokoro-82M (Approved)";
        } finally {
          btnInstKok.disabled = false;
        }
      });
    }
    const btnReload = $("bV2DialogueReload");
    const btnSaveAll = $("bV2DialogueSaveAll");
    const btnRenderScene = $("bV2DialogueRenderScene");
    if (btnReload) btnReload.addEventListener("click", () => loadV2Dialogue());
    if (btnSaveAll) {
      btnSaveAll.addEventListener("click", async () => {
        const proj = v2DialogueState.project;
        if (!proj) return;
        const edits = collectVisibleDialogueEdits();
        if (!edits.length) return;
        setV2DialogueStatus("Saving dialogue edits…");
        try {
          const res = await callApi("/api/v2_dialogue_save", { project: proj, engine: v2DialogueState.engine, lines: edits });
          setV2DialogueStatus(`✓ Saved ${res.saved || edits.length} dialogue line edits.`);
        } catch (e) {
          setV2DialogueStatus("Save failed: " + (e.message || e), true);
        }
      });
    }
    if (btnRenderScene) {
      btnRenderScene.addEventListener("click", async () => {
        const edits = collectVisibleDialogueEdits();
        if (!edits.length) return;
        await renderV2DialogueLines(edits, null);
      });
    }
    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 16) loadV2Dialogue();
        if (currentStep === 17) loadV2SoundDesign();
      });
    }
  }

  // ===== STEP 17: SCORE & FOLEY SOUND DESIGN =====
  let v2SoundState = { project: "", sfx_mode: "hybrid", scenes: [] };

  // One Step 17 track with the engine its pull-down names. The built-in synthesiser answers at once; the others take a while.
  function renderV2Sound(body) {
    const sel = $(body.kind === "score" ? "v2ScoreEngine" : "v2FoleyEngine");
    const ask = { ...body, engine: (sel && sel.value) || "local_synth" };
    return ask.engine === "local_synth" ? callApi("/api/v2_sound_design_render", ask)
      : window.runRenderJob("/api/v2_sound_design_render", ask, { onProgress: p => setV2SoundStatus(`${p.label || "Working"}${p.total > 1 ? ` ${p.step}/${p.total}` : ""}…`) });
  }

  function renderV2SoundModeUI() {
    const active = v2SoundState.sfx_mode || "hybrid";
    document.querySelectorAll("#v2SoundModeBar .v2-sound-mode-card").forEach(card => {
      const isSel = card.dataset.mode === active;
      card.style.borderColor = isSel ? "var(--c-tungsten)" : "";
      card.style.boxShadow = isSel ? "0 0 0 1px color-mix(in srgb, var(--c-tungsten) 55%, transparent)" : "";
      card.style.background = isSel ? "color-mix(in srgb, var(--c-tungsten) 8%, transparent)" : "";
    });
  }

  function renderV2SoundScenesList() {
    const list = $("v2SoundScenesList");
    const summary = $("v2SoundScenesSummary");
    if (!list) return;
    const savedY = window.scrollY || 0;
    const prevH = list.offsetHeight;
    if (prevH > 0) list.style.minHeight = prevH + "px";
    list.innerHTML = "";

    const scenes = v2SoundState.scenes || [];
    if (summary) {
      const done = scenes.filter(s => s.has_sfx).length;
      summary.textContent = scenes.length
        ? `${scenes.length} scenes auto-cued from screenplay · ${done} custom SFX rendered`
        : "No screenplay scenes found yet.";
    }
    if (!scenes.length) {
      list.style.minHeight = "";
      return;
    }

    function populateV2FoleyPresetSelect(selEl, selectedVal) {
      if (!selEl) return;
      const list = (Array.isArray(v2SoundState.presets) && v2SoundState.presets.length)
        ? v2SoundState.presets
        : [
            { id: "custom", label: "✏️ Custom (From Text)", prompt: "", group: "Core" },
            { id: "silent", label: "🔇 Silent (No SFX)", prompt: "Silent (no ambient SFX or foley).", group: "Core" },
            { id: "soft_rain_room", label: "Soft Distant Rain & Quiet Room", prompt: "Subtle muffled distant rain outside a quiet cozy room.", group: "Universal" },
            { id: "rainy_home", label: "Rain on Window & Cozy Room", prompt: "Steady rain pattering on a living room window.", group: "Universal" },
            { id: "forest_nature", label: "Quiet Night & Nature Breeze", prompt: "Gentle evening breeze with distant night crickets.", group: "Universal" },
          ];
      const byGroup = new Map();
      list.forEach(p => {
        const g = p.group || "Story";
        if (!byGroup.has(g)) byGroup.set(g, []);
        byGroup.get(g).push(p);
      });
      selEl.textContent = "";
      byGroup.forEach((items, gName) => {
        const grp = document.createElement("optgroup");
        grp.label = gName;
        items.forEach(p => {
          const o = document.createElement("option");
          o.value = p.id;
          o.textContent = p.label || p.id;
          if (p.id === selectedVal) o.selected = true;
          grp.appendChild(o);
        });
        selEl.appendChild(grp);
      });
      if (selectedVal && [...selEl.options].some(o => o.value === selectedVal)) {
        selEl.value = selectedVal;
      }
    }
    window._populateV2FoleyPresetSelect = populateV2FoleyPresetSelect;

    const MOODS = [
      ["drama", "Score: Drama"],
      ["noir", "Score: Noir"],
      ["thriller", "Score: Thriller"],
      ["horror", "Score: Horror"],
      ["action", "Score: Action"],
      ["comedy", "Score: Comedy"],
      ["romance", "Score: Romance"],
      ["wonder", "Score: Wonder"],
      ["epic", "Score: Epic"],
      ["cozy", "Score: Cozy"],
      ["mysterious", "Score: Mysterious"],
      ["playful", "Score: Playful"],
      ["none", "Score: Silent"],
    ];

    scenes.forEach(sc => {
      const row = document.createElement("div");
      row.className = "v2-sound-scene-row" + (sc.has_sfx ? " has-audio" : "");
      row.dataset.sceneId = sc.scene;

      // Tile Header: Scene ID Pill + Heading + Status Badge
      const hdr = document.createElement("div");
      hdr.className = "v2-sc-hdr";
      const titleGroup = document.createElement("div");
      titleGroup.className = "v2-sc-title-group";
      const idPill = document.createElement("span");
      idPill.className = "v2-sc-id-pill";
      idPill.textContent = sc.scene;
      const headEl = document.createElement("span");
      headEl.className = "v2-sc-heading";
      headEl.textContent = sc.heading || "Scene";
      titleGroup.appendChild(idPill);
      titleGroup.appendChild(headEl);

      const stBadge = document.createElement("span");
      stBadge.className = "status-badge " + (sc.has_sfx ? "status-badge--synced" : "");
      stBadge.style.cssText = "font-size:10px;flex-shrink:0;";
      stBadge.textContent = sc.has_sfx ? "✓ Custom SFX" : "Default";
      hdr.appendChild(titleGroup);
      hdr.appendChild(stBadge);
      row.appendChild(hdr);

      // Full untruncated scene action description
      if (sc.hint) {
        const hint = document.createElement("div");
        hint.className = "v2-sc-desc";
        hint.textContent = sc.hint;
        row.appendChild(hint);
      }

      const normCue = s => String(s || "").trim().toLowerCase().replace(/\s+/g, " ");
      const origCue = (sc.sfx_cue || "").trim();
      const origPreset = sc.sfx_preset || "";
      const sameDescCount = scenes.filter(x => normCue(x.sfx_cue) && normCue(x.sfx_cue) === normCue(origCue)).length;

      // Controls: Full-width SFX text override + 2-column Preset & Score Mood selects
      const ctrls = document.createElement("div");
      ctrls.className = "v2-sc-controls";

      const cueWrap = document.createElement("div");
      const cueLbl = document.createElement("label");
      cueLbl.className = "v2-sc-field-lbl";
      cueLbl.textContent = "SFX Description (custom text overrides preset)";
      const cueIn = document.createElement("textarea");
      cueIn.rows = 2;
      cueIn.className = "v2-sc-sfx-cue";
      cueIn.value = sc.sfx_cue || "";
      cueIn.placeholder = "Type custom SFX (e.g. a low spaceship hum and distant voices in background)…";
      cueIn.setAttribute("aria-label", `${sc.id} sound effects cue`);
      cueWrap.appendChild(cueLbl);
      cueWrap.appendChild(cueIn);

      const selRow = document.createElement("div");
      selRow.className = "v2-sc-selects";

      const preWrap = document.createElement("div");
      const preLbl = document.createElement("label");
      preLbl.className = "v2-sc-field-lbl";
      preLbl.textContent = "SFX Preset";
      const selPre = document.createElement("select");
      selPre.className = "v2-sc-sfx-preset";
      populateV2FoleyPresetSelect(selPre, sc.sfx_preset);
      selPre.addEventListener("change", () => {
        const picked = (v2SoundState.presets || []).find(p => p.id === selPre.value);
        if (picked && picked.prompt && selPre.value !== "custom") {
          cueIn.value = picked.prompt;
        }
      });
      cueIn.addEventListener("input", () => {
        if (cueIn.value.trim() && cueIn.value.trim() !== origCue) {
          selPre.value = "custom";
        }
      });
      preWrap.appendChild(preLbl);
      preWrap.appendChild(selPre);

      const moodWrap = document.createElement("div");
      const moodLbl = document.createElement("label");
      moodLbl.className = "v2-sc-field-lbl";
      moodLbl.textContent = "Score Mood";
      const selMood = document.createElement("select");
      selMood.className = "v2-sc-score-mood";
      MOODS.forEach(([k, l]) => {
        const o = document.createElement("option");
        o.value = k; o.textContent = l;
        if (k === sc.score_mood) o.selected = true;
        selMood.appendChild(o);
      });
      moodWrap.appendChild(moodLbl);
      moodWrap.appendChild(selMood);

      selRow.appendChild(preWrap);
      selRow.appendChild(moodWrap);
      ctrls.appendChild(cueWrap);
      ctrls.appendChild(selRow);
      row.appendChild(ctrls);

      // Action buttons row
      const btns = document.createElement("div");
      btns.className = "v2-sc-actions";
      const btnRen = document.createElement("button");
      btnRen.type = "button";
      btnRen.className = "btn btn--primary";
      btnRen.style.flex = "1";
      btnRen.textContent = sc.has_sfx ? "↺ Redo SFX" : "✨ Render SFX";

      const btnProp = document.createElement("button");
      btnProp.type = "button";
      btnProp.className = "btn btn--secondary";
      btnProp.textContent = sameDescCount > 1
        ? `📌 Propagate (${sameDescCount})`
        : "📌 Save & Propagate";
      btnProp.title = "Save this SFX preset, description (or blank), score mood, and audio clip, and copy it to every scene with the same SFX description";

      const upIn = document.createElement("input");
      upIn.type = "file";
      upIn.accept = "audio/*";
      upIn.style.display = "none";
      const btnUp = document.createElement("button");
      btnUp.type = "button";
      btnUp.className = "btn btn--ghost";
      btnUp.textContent = "⬆ Upload";
      btnUp.addEventListener("click", () => upIn.click());

      btns.appendChild(btnRen);
      btns.appendChild(btnProp);
      btns.appendChild(btnUp);
      btns.appendChild(upIn);
      row.appendChild(btns);

      // Audio player pinned evenly at tile bottom
      const player = document.createElement("div");
      player.className = "v2-sc-player";
      if (sc.has_sfx && sc.sfx_url) {
        const aud = document.createElement("audio");
        aud.controls = true;
        aud.preload = "none";
        aud.src = sc.sfx_url + (sc.sfx_url.includes("?") ? "&" : "?") + "t=" + Date.now();
        player.appendChild(aud);
      } else {
        player.textContent = "Using master / video-aligned SFX — click ✨ Render SFX or ⬆ Upload";
      }
      row.appendChild(player);

      btnRen.addEventListener("click", async () => {
        const stopBusy = startBusyFeedback(btnRen, row, `Rendering ${sc.scene} SFX…`);
        setV2SoundStatus(`Rendering custom SFX for ${sc.scene}…`);
        try {
          const res = await renderV2Sound({
            project: v2SoundState.project,
            kind: "foley",
            scene: sc.scene,
            prompt: cueIn.value.trim(),
            preset: selPre.value,
            duration: 8,
          });
          sc.sfx_cue = cueIn.value.trim();
          sc.sfx_preset = selPre.value;
          sc.score_mood = selMood.value;
          sc.has_sfx = true;
          sc.sfx_url = res.audio_url;
          renderV2SoundScenesList();
          const lyrTag = (res.layers && res.layers.length) ? ` (layers: ${res.layers.join(", ")})` : "";
          setV2SoundStatus(`✓ Rendered custom SFX for ${sc.scene}${lyrTag}!`);
          const newAud = document.querySelector(`#v2SoundScenesList .v2-sound-scene-row[data-scene-id="${sc.scene}"] audio`);
          if (newAud) newAud.play().catch(() => {});
        } catch (err) {
          setV2SoundStatus(`Scene ${sc.scene} SFX failed: ` + (err.message || err), true);
        } finally {
          stopBusy();
        }
      });

      btnProp.addEventListener("click", async () => {
        const curCue = cueIn.value.trim();
        const curPre = selPre.value;
        const curMood = selMood.value;
        const presetChanged = curPre !== origPreset;
        const cueChanged = curCue !== origCue;
        const stopBusy = startBusyFeedback(btnProp, row, `Propagating ${sc.scene} SFX to matching scenes…`);
        setV2SoundStatus(`Saving & propagating ${sc.scene}'s SFX to all scenes with the same description…`);
        try {
          let renderSource = presetChanged || cueChanged || !sc.has_sfx;
          if (renderSource && ($("v2FoleyEngine")?.value || "local_synth") !== "local_synth") {      // made here with the picked engine, then copied
            await renderV2Sound({ project: v2SoundState.project, kind: "foley", scene: sc.scene, prompt: curCue, preset: curPre, duration: 8 });
            renderSource = false;
          }
          const res = await callApi("/api/v2_sound_sfx_propagate", {
            project: v2SoundState.project,
            source_scene: sc.scene,
            match_cue: origCue,
            sfx_cue: curCue,
            sfx_preset: curPre,
            score_mood: curMood,
            duration: 8,
            render_source: renderSource,
          });
          const updatedIds = new Set(res.updated_scenes || [sc.scene]);
          const urls = res.audio_urls || {};
          (v2SoundState.scenes || []).forEach(item => {
            if (!updatedIds.has(item.scene)) return;
            item.sfx_cue = curCue;
            item.sfx_preset = curPre;
            item.score_mood = curMood;
            if (urls[item.scene]) {
              item.has_sfx = true;
              item.sfx_url = urls[item.scene];
            }
          });
          renderV2SoundScenesList();
          setV2SoundStatus(`✓ Saved & propagated SFX to ${res.count || updatedIds.size} matching scene(s): ${(res.updated_scenes || []).join(", ")}`);
        } catch (err) {
          setV2SoundStatus(`Propagate failed for ${sc.scene}: ` + (err.message || err), true);
        } finally {
          stopBusy();
        }
      });

      upIn.addEventListener("change", () => {
        const f = upIn.files && upIn.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const stopBusy = startBusyFeedback(btnUp, row, `Uploading ${f.name} for ${sc.scene}…`);
          try {
            const res = await callApi("/api/v2_sound_design_render", {
              project: v2SoundState.project,
              kind: "foley",
              scene: sc.scene,
              filename: f.name,
              audio_base64: reader.result,
            });
            sc.has_sfx = true;
            sc.sfx_url = res.audio_url;
            renderV2SoundScenesList();
            setV2SoundStatus(`✓ Uploaded "${f.name}" for ${sc.scene}.`);
          } catch (err) {
            setV2SoundStatus("Upload failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        };
        reader.readAsDataURL(f);
      });

      list.appendChild(row);
    });

    window.scrollTo({ top: savedY, behavior: "instant" });
    requestAnimationFrame(() => {
      window.scrollTo({ top: savedY, behavior: "instant" });
      list.style.minHeight = "";
    });
  }

  function _renderV2SoundPlayer(containerId, audioUrl, emptyText) {
    const wrap = $(containerId);
    if (!wrap) return;
    wrap.innerHTML = "";
    if (audioUrl) {
      const aud = document.createElement("audio");
      aud.controls = true;
      aud.preload = "none";
      aud.src = audioUrl + (audioUrl.includes("?") ? "&" : "?") + "t=" + Date.now();
      aud.style.cssText = "width:100%;height:32px";
      wrap.appendChild(aud);
      return aud;
    }
    wrap.textContent = emptyText;
    return null;
  }

  function setV2SoundStatus(msg, isErr) {
    const el = $("v2SoundStatus");
    if (!el) return;
    el.textContent = msg || "";
    el.style.color = isErr ? "var(--c-red)" : "var(--c-ok)";
  }

  async function loadV2SoundDesign() {
    const selProj = $("proj");
    const slug = selProj ? (selProj.value || "").trim() : "";
    if (!slug) return;
    try {
      const data = await callApi(`/api/v2_sound_design?project=${encodeURIComponent(slug)}`);
      v2SoundState.project = slug;
      v2SoundState.sfx_mode = data.sfx_mode || "hybrid";
      v2SoundState.presets = Array.isArray(data.presets) ? data.presets : [];
      v2SoundState.scenes = data.scenes || [];
      renderV2SoundModeUI();
      renderV2SoundScenesList();
      const f = data.foley || {};
      const s = data.score || {};
      if (window._populateV2FoleyPresetSelect) {
        window._populateV2FoleyPresetSelect($("v2FoleyPreset"), f.preset || "custom");
      }
      if ($("v2FoleyPrompt")) $("v2FoleyPrompt").value = f.prompt || "";
      if ($("v2FoleyPreset") && f.preset) $("v2FoleyPreset").value = f.preset;
      if ($("v2FoleyDuration") && f.duration) $("v2FoleyDuration").value = String(f.duration);
      if (window.studioEngines) { window.studioEngines.pick($("v2FoleyEngine"), f.engine || "local_synth"); window.studioEngines.pick($("v2ScoreEngine"), s.engine || "local_synth"); }
      const pinned = _v2StepHwCache.slug === slug && _v2StepHwCache.data?.steps?.["17"]?.override;      // the engine pinned for Step 17 wins over the last one used
      if (pinned) _syncNativeStepEngineControl(17, pinned);
      if ($("v2ScorePrompt")) $("v2ScorePrompt").value = s.prompt || "";
      if ($("v2ScoreMood") && s.mood) $("v2ScoreMood").value = s.mood;
      if ($("v2ScoreDuration") && s.duration) $("v2ScoreDuration").value = String(s.duration);

      const bF = $("v2FoleyStatusBadge");
      if (bF) {
        bF.textContent = f.has_audio ? "✓ Rendered" : "Ready";
        bF.className = "status-badge " + (f.has_audio ? "status-badge--synced" : "");
      }
      const bS = $("v2ScoreStatusBadge");
      if (bS) {
        bS.textContent = s.has_audio ? "✓ Rendered" : "Ready";
        bS.className = "status-badge " + (s.has_audio ? "status-badge--synced" : "");
      }
      _renderV2SoundPlayer("v2FoleyPlayerWrap", f.has_audio ? f.audio_url : "", "Not rendered yet — click ✨ Generate & Preview Foley");
      _renderV2SoundPlayer("v2ScorePlayerWrap", s.has_audio ? s.audio_url : "", "Not rendered yet — click ✨ Generate & Preview Score");
    } catch (e) {
      setV2SoundStatus("Could not load sound plan: " + (e.message || e), true);
    }
  }

  function initV2SoundDesign() {
    const btnFoley = $("bV2RenderFoley");
    const btnScore = $("bV2RenderScore");
    const btnSave = $("bV2SaveSoundPlan");
    const btnReload = $("bV2ReloadSoundPlan");
    const btnUpFoley = $("bV2UploadFoley");
    const inUpFoley = $("v2UploadFoleyInput");
    const btnUpScore = $("bV2UploadScore");
    const inUpScore = $("v2UploadScoreInput");

    const getSlug = () => ($("proj")?.value || "").trim();

    document.querySelectorAll("#v2SoundModeBar .v2-sound-mode-card").forEach(card => {
      card.addEventListener("click", async () => {
        const mode = card.dataset.mode;
        if (!mode) return;
        v2SoundState.sfx_mode = mode;
        renderV2SoundModeUI();
        const names = {
          hybrid: "✨ Hybrid (Video-Aligned Shot SFX + Scene Cues)",
          video_aligned: "🎬 Video-Aligned Native SFX (Step 19 Auto)",
          scene_cues: "🎚️ Scene-by-Scene Custom SFX & Score Cues",
        };
        setV2SoundStatus(`Selected sound strategy: ${names[mode] || mode}`);
        const slug = getSlug();
        if (slug) {
          try { await callApi("/api/v2_sound_design_save", { project: slug, sfx_mode: mode }); } catch (e) {}
        }
      });
    });

    const FOLEY_PRESET_PROMPTS = {
      space_adventure: "Starship bridge hum, cockpit console telemetry chimes, and clean sci-fi instrumentation.",
      spaceship_voices: "A low spaceship hum and distant voices in background.",
      rainy_home: "Steady rain pattering on a living room window, individual droplets on glass, and soft distant thunder.",
      soft_rain_room: "Subtle muffled distant rain outside a quiet cozy room (not hitting the window), gentle soft indoor room tone.",
      cosmic_storm: "Sweeping atmospheric wind gusts, sparkling ice-ring crystal chimes, and deep planetary resonance.",
      action_launch: "Building rocket engine roar, heavy sub-bass ignition rumble, and rising thruster turbine whine.",
      forest_nature: "Gentle evening breeze with rhythmic distant night crickets and quiet outdoor air.",
      silent: "Silent (no ambient SFX or foley).",
    };
    const selFoleyPreset = $("v2FoleyPreset");
    const taFoleyPrompt = $("v2FoleyPrompt");
    if (selFoleyPreset) {
      selFoleyPreset.addEventListener("change", () => {
        const found = (v2SoundState.presets || []).find(x => x.id === selFoleyPreset.value);
        const p = (found && found.prompt) || FOLEY_PRESET_PROMPTS[selFoleyPreset.value];
        if (p && taFoleyPrompt) taFoleyPrompt.value = p;
      });
    }
    if (taFoleyPrompt && selFoleyPreset) {
      taFoleyPrompt.addEventListener("input", () => {
        const curTxt = taFoleyPrompt.value.trim();
        const isStock = (v2SoundState.presets || []).some(x => String(x.prompt || "").trim() === curTxt) ||
          Object.values(FOLEY_PRESET_PROMPTS).some(v => v.trim() === curTxt);
        if (curTxt && !isStock) {
          selFoleyPreset.value = "custom";
        }
      });
    }
    const btnSavePreset = $("bV2SaveSfxPreset");
    if (btnSavePreset) {
      btnSavePreset.addEventListener("click", async () => {
        const slug = getSlug();
        const prompt = (taFoleyPrompt?.value || "").trim();
        if (!prompt) { setV2SoundStatus("Type an SFX description first before saving as a reusable preset.", true); return; }
        const label = window.prompt("Name for this reusable SFX preset (available in all stories):", prompt.slice(0, 36));
        if (!label || !label.trim()) return;
        btnSavePreset.disabled = true;
        try {
          const res = await callApi("/api/v2_sound_preset_save", { project: slug, label: label.trim(), prompt });
          if (Array.isArray(res.presets) && res.presets.length) {
            v2SoundState.presets = res.presets;
            if (window._populateV2FoleyPresetSelect) {
              window._populateV2FoleyPresetSelect($("v2FoleyPreset"), res.saved?.id || "custom");
            }
            renderV2SoundScenesList();
          }
          setV2SoundStatus(`✓ Saved "${label.trim()}" to Reusable SFX Library (available across all stories).`);
        } catch (err) {
          setV2SoundStatus("Could not save preset: " + (err.message || err), true);
        } finally {
          btnSavePreset.disabled = false;
        }
      });
    }

    const SCORE_MOOD_PROMPTS = {
      wonder: "Sweeping cinematic orchestral strings, warm French horns, and sparkling celesta arpeggios in major key.",
      epic: "Driving 120 BPM pulsing bass ostinato, bold heroic brass fifths, and deep booming timpani drums.",
      cozy: "Gentle 3/4 family waltz with warm Rhodes electric piano chords, soft bass, and delicate music-box twinkles.",
      mysterious: "Dark minor-key cosmic synth drone, eerie glass-harmonica shimmer, and sparse echoing metallic bells.",
      playful: "Bouncy 145 BPM pizzicato strings and cheerful staccato xylophone & glockenspiel adventure melody.",
      none: "Silent (no musical score).",
    };
    const selScoreMood = $("v2ScoreMood");
    if (selScoreMood) {
      selScoreMood.addEventListener("change", () => {
        const p = SCORE_MOOD_PROMPTS[selScoreMood.value];
        if (p && $("v2ScorePrompt")) $("v2ScorePrompt").value = p;
      });
    }

    if (window.studioEngines) {
      window.studioEngines.setUp($("v2FoleyEngine"), "sfx", [btnFoley], $("v2SoundStatus"));
      window.studioEngines.setUp($("v2ScoreEngine"), "music", [btnScore], $("v2SoundStatus"));
    }
    if (btnFoley) {
      btnFoley.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) { setV2SoundStatus("Select a book in Step 01 first.", true); return; }
        const stopBusy = startBusyFeedback(btnFoley, $("v2FoleyCard"), "Generating Foley (SFX) track…");
        setV2SoundStatus("Generating Foley (SFX) track…");
        try {
          const res = await renderV2Sound({
            project: slug,
            kind: "foley",
            prompt: ($("v2FoleyPrompt")?.value || "").trim(),
            preset: $("v2FoleyPreset")?.value || "space_adventure",
            duration: parseInt($("v2FoleyDuration")?.value || "12", 10) || 12,
          });
          const aud = _renderV2SoundPlayer("v2FoleyPlayerWrap", res.audio_url, "");
          const bF = $("v2FoleyStatusBadge");
          if (bF) { bF.textContent = "✓ Rendered"; bF.className = "status-badge status-badge--synced"; }
          const lyrTag = (res.layers && res.layers.length) ? ` (${res.layers.join(", ")})` : "";
          setV2SoundStatus(`✓ Generated ${res.duration || 12}s Foley track${lyrTag}!`);
          if (aud) aud.play().catch(() => {});
        } catch (err) {
          setV2SoundStatus("Foley render failed: " + (err.message || err), true);
        } finally {
          stopBusy();
        }
      });
    }

    if (btnScore) {
      btnScore.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) { setV2SoundStatus("Select a book in Step 01 first.", true); return; }
        const stopBusy = startBusyFeedback(btnScore, $("v2ScoreCard"), "Generating Cinematic Score…");
        setV2SoundStatus("Generating Cinematic Score track…");
        try {
          const res = await renderV2Sound({
            project: slug,
            kind: "score",
            prompt: ($("v2ScorePrompt")?.value || "").trim(),
            mood: $("v2ScoreMood")?.value || "wonder",
            duration: parseInt($("v2ScoreDuration")?.value || "12", 10) || 12,
          });
          const aud = _renderV2SoundPlayer("v2ScorePlayerWrap", res.audio_url, "");
          const bS = $("v2ScoreStatusBadge");
          if (bS) { bS.textContent = "✓ Rendered"; bS.className = "status-badge status-badge--synced"; }
          setV2SoundStatus(`✓ Generated ${res.duration || 12}s Cinematic Score!`);
          if (aud) aud.play().catch(() => {});
        } catch (err) {
          setV2SoundStatus("Score render failed: " + (err.message || err), true);
        } finally {
          stopBusy();
        }
      });
    }

    const bindUpload = (btn, input, kind, cardId, wrapId, badgeId) => {
      if (!btn || !input) return;
      btn.addEventListener("click", () => input.click());
      input.addEventListener("change", () => {
        const f = input.files && input.files[0];
        const slug = getSlug();
        if (!f || !slug) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const stopBusy = startBusyFeedback(btn, $(cardId), `Uploading ${f.name}…`);
          setV2SoundStatus(`Uploading custom ${kind} "${f.name}"…`);
          try {
            const res = await callApi("/api/v2_sound_design_render", {
              project: slug,
              kind,
              filename: f.name,
              audio_base64: reader.result,
            });
            const aud = _renderV2SoundPlayer(wrapId, res.audio_url, "");
            const b = $(badgeId);
            if (b) { b.textContent = "✓ Custom Track"; b.className = "status-badge status-badge--synced"; }
            setV2SoundStatus(`✓ Uploaded "${f.name}" for ${kind}.`);
            if (aud) aud.play().catch(() => {});
          } catch (err) {
            setV2SoundStatus("Upload failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        };
        reader.readAsDataURL(f);
      });
    };
    bindUpload(btnUpFoley, inUpFoley, "foley", "v2FoleyCard", "v2FoleyPlayerWrap", "v2FoleyStatusBadge");
    bindUpload(btnUpScore, inUpScore, "score", "v2ScoreCard", "v2ScorePlayerWrap", "v2ScoreStatusBadge");

    if (btnSave) {
      btnSave.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        setV2SoundStatus("Saving sound plan…");
        try {
          const scenesPayload = {};
          document.querySelectorAll("#v2SoundScenesList .v2-sound-scene-row").forEach(row => {
            const sid = row.dataset.sceneId;
            if (!sid) return;
            scenesPayload[sid] = {
              sfx_cue: (row.querySelector(".v2-sc-sfx-cue")?.value || "").trim(),
              sfx_preset: row.querySelector(".v2-sc-sfx-preset")?.value || "space_adventure",
              score_mood: row.querySelector(".v2-sc-score-mood")?.value || "wonder",
            };
          });
          await callApi("/api/v2_sound_design_save", {
            project: slug,
            sfx_mode: v2SoundState.sfx_mode || "hybrid",
            foley: {
              prompt: ($("v2FoleyPrompt")?.value || "").trim(),
              preset: $("v2FoleyPreset")?.value || "space_adventure",
              duration: parseInt($("v2FoleyDuration")?.value || "12", 10) || 12,
              engine: $("v2FoleyEngine")?.value || "local_synth",
            },
            score: {
              prompt: ($("v2ScorePrompt")?.value || "").trim(),
              mood: $("v2ScoreMood")?.value || "wonder",
              duration: parseInt($("v2ScoreDuration")?.value || "12", 10) || 12,
              engine: $("v2ScoreEngine")?.value || "local_synth",
            },
            scenes: scenesPayload,
          });
          setV2SoundStatus("✓ Saved Step 17 sound strategy, master tracks, and all scene cues.");
        } catch (err) {
          setV2SoundStatus("Save failed: " + (err.message || err), true);
        }
      });
    }
    if (btnReload) btnReload.addEventListener("click", () => loadV2SoundDesign());
  }

  // ===== STEP 18: STORYBOARD KEYFRAMES =====
  let v2KfState = { project: "", scenes: [], activeSceneId: "", look: "", total_shots: 0, rendered_shots: 0 };

  // Step 18 prompt drafts: an edit not yet saved is kept per project (localStorage) so switching scenes, a grid
  // refresh after a render, or a page reload never reverts it. Cleared only when that prompt is saved.
  const v2KfDraftKey = proj => `v2KfPromptDrafts:${proj}`;
  function v2KfDrafts(proj) {
    if (!proj) return {};
    try { return JSON.parse(localStorage.getItem(v2KfDraftKey(proj)) || "{}") || {}; } catch (e) { return {}; }
  }
  function v2KfSetDraft(proj, sid, text) {
    if (!proj || !sid) return;
    const d = v2KfDrafts(proj);
    if (text === null) delete d[sid]; else d[sid] = text;
    try {
      if (Object.keys(d).length) localStorage.setItem(v2KfDraftKey(proj), JSON.stringify(d));
      else localStorage.removeItem(v2KfDraftKey(proj));
    } catch (e) { /* storage full or blocked: the edit stays on screen only */ }
  }
  function v2KfClearDrafts(proj, sids) {
    (sids || []).forEach(sid => v2KfSetDraft(proj, sid, null));
  }
  // Rendered count from the shots themselves (a re-roll used to add one more each time: "✓ 6/5 Rendered").
  function _v2KfRecount() {
    let n = 0;
    (v2KfState.scenes || []).forEach(sc => (sc.shots || []).forEach(sh => { if (sh && sh.has_image) n++; }));
    v2KfState.rendered_shots = v2KfState.total_shots ? Math.min(n, v2KfState.total_shots) : n;
    return v2KfState.rendered_shots;
  }
  // Shots set to "From text" in Step 19 need no keyframe: they are left out of the count and named here.
  const _v2KfTextShots = () => (v2KfState.scenes || []).flatMap(sc => sc.shots || []).filter(s => s.clip_source === "text" && !s.has_image).map(s => s.id);
  function _v2KfByText() {
    const ids = _v2KfTextShots();
    return ids.length ? ` · made from text in Step 19, no keyframe needed: ${ids.join(", ")}` : "";
  }
  // A picture was made for `shot`: show it. The shots are loaded anew while a picture renders (a tab change, a Sync), and
  // then `shot` is no longer the one on the page: the one that is gets the picture too.
  function _v2KfPictureMade(shot, url) {
    const base = String(url || "").split("?")[0];
    if (!base) return;
    const fresh = `${base}?t=${Date.now()}`;
    const here = base.startsWith(`/file/${v2KfState.project}/`);       // not another project's shot of the same name
    const live = here ? (v2KfState.scenes || []).flatMap(sc => sc.shots || []).find(s => s.id === shot.id) : null;
    [shot, live].forEach(s => { if (s) { s.has_image = true; s.image_url = fresh; } });
    if (live && live !== shot && shot.prompt) live.prompt = shot.prompt;
    v2KfState.pictureMadeAt = Date.now();
    _v2KfRecount();
  }
  const v2KfFreshSeedSet = new Set();
  const v2KfUndo = new Map();                                // "project:shot" -> the prompt before the last rewrite

  // Put a prompt that took a while into the shot's box. The grid may have been drawn anew, or another scene or project opened,
  // meanwhile: the box on the page gets it, else it waits as the shot's unsaved draft.
  function _v2KfPutPrompt(project, shotId, text) {
    const box = v2KfState.project === project
      ? [...document.querySelectorAll(".v2-kf-prompt")].find(t => t.dataset.shot === shotId) : null;
    if (!box) { v2KfSetDraft(project, shotId, text); return; }
    box.value = text;
    box.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // ✨ Generate Prompt on a keyframe: the local AI words the shot's facts; when it cannot, Studio's own builder does.
  async function _v2KfWritePrompt(project, shotId, ta) {
    const say = t => setV2KfStatus(`${shotId}: ${t}`);
    say("writing the prompt from Steps 02–14…");
    ta.readOnly = true;
    let res, why = "";
    try {
      try {
        res = await window.runRenderJob("/api/keyframe_write", { project, shot: shotId }, { onProgress: p => say(window.renderProgressText(p)) });
        if (res.fallback) why = `${res.model}'s text did not pass the checks (${(res.notes || []).join("; ")})`;
      } catch (err) {
        why = err.message || String(err);
        res = await callApi("/api/v2_generate_asset_prompt", { project, kind: "keyframe", shot: shotId, name: shotId, engine: "local" });
      }
    } finally {
      ta.readOnly = false;
    }
    _v2KfPutPrompt(project, shotId, res.prompt);
    setV2KfStatus(why ? `✓ ${shotId}'s prompt was built by Studio from Steps 02–14, without the local AI: ${why}. Edit it or click Save Prompt.`
      : `✓ ${shotId}'s prompt written by ${res.model} from Steps 02–14. Edit it or click Save Prompt.`);
  }

  // "✏️ Rewrite prompt" under a prompt box (Steps 18 and 19): the local AI rewrites the prompt for the change written beside the
  // button, or words the whole prompt anew when nothing is written there. o: { id, key, ta, locked, example, scratch: the steps a new
  // prompt is written from, keep: how to keep it, say(text, isErr), run(before, change, onProgress) -> result, put(text) }.
  function _v2RewriteRow(o) {
    const row = document.createElement("form");
    row.className = "v2-kf-change";
    row.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:4px";
    const inp = document.createElement("input");
    inp.type = "text";
    inp.autocomplete = "off";
    inp.className = "v2-kf-change__text";
    inp.placeholder = o.example;
    inp.setAttribute("aria-label", `What to change in the prompt of ${o.id}`);
    inp.style.cssText = "flex:1;min-width:150px;padding:5px 8px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
    const go = document.createElement("button");
    go.type = "submit";
    go.className = "btn btn--secondary v2-rewrite-btn";
    go.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
    go.textContent = "✏️ Rewrite prompt";
    go.title = `qwen3.8:27b, on this computer, rewrites the prompt above. ${o.keep}`;
    const undo = document.createElement("button");
    undo.type = "button";
    undo.className = "btn btn--ghost";
    undo.style.cssText = go.style.cssText;
    undo.textContent = "↩ Undo";
    undo.title = "Put back the prompt from before the last rewrite";
    const note = document.createElement("small");
    note.style.cssText = "flex-basis:100%;color:var(--c-muted);font-size:10.5px";
    note.textContent = `Uses qwen3.8:27b on this computer. Box empty: a new prompt from ${o.scratch}.`;
    const showUndo = () => { undo.style.display = v2KfUndo.has(o.key) ? "" : "none"; };      // .btn's display beats [hidden]
    showUndo();
    inp.disabled = go.disabled = undo.disabled = Boolean(o.locked);
    undo.addEventListener("click", () => {
      o.put(v2KfUndo.get(o.key));
      v2KfUndo.delete(o.key);
      showUndo();
      o.say(`✓ ${o.id}'s prompt is as it was before the rewrite.`);
    });
    row.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (go.disabled) return;
      const change = inp.value.trim(), before = o.ta.value.trim();
      go.disabled = o.ta.readOnly = true;
      go.textContent = "⏳ Rewriting…";
      o.say(`${o.id}: rewriting the prompt with qwen3.8:27b…`);
      try {
        const res = await o.run(before, change, p => o.say(`${o.id}: ${window.renderProgressText(p)}`));
        v2KfUndo.set(o.key, before);
        showUndo();
        inp.value = "";
        o.put(res.prompt);
        const notes = (res.notes || []).filter(Boolean).join("; ");
        const did = res.fallback ? "Studio built the prompt itself, without the local AI." : `${(res.changed || "the prompt was written anew").replace(/\.$/, "")} (${res.model}).`;
        o.say(`✓ ${o.id}: ${did} ${o.keep}${notes ? ` Note: ${notes}.` : ""}`);
      } catch (err) {
        o.say(`Could not rewrite ${o.id}'s prompt: ` + (err.message || err), true);
      } finally {
        go.disabled = o.ta.readOnly = false;
        go.textContent = "✏️ Rewrite prompt";
      }
    });
    row.append(inp, go, undo, note);
    return row;
  }

  function _v2KfChangeRow(shot, ta) {
    const project = v2KfState.project;
    return _v2RewriteRow({
      id: shot.id, key: `${project}:${shot.id}`, ta, locked: shot.locked, example: "e.g. move the stone to the back", scratch: "Steps 02–14",
      keep: "Save the prompt or render to keep it.", say: setV2KfStatus, put: text => _v2KfPutPrompt(project, shot.id, text),
      run: (before, change, onProgress) => (change
        ? window.runRenderJob("/api/keyframe_revise", { project, shot: shot.id, prompt: before, change }, { onProgress })
        : window.runRenderJob("/api/keyframe_write", { project, shot: shot.id }, { onProgress })),
    });
  }

  function setV2KfStatus(msg, isErr) {
    const el = $("v2KfStatus");
    if (!el) return;
    el.textContent = msg || "";
    el.style.color = isErr ? "var(--c-red)" : "var(--c-ok)";
  }

  function renderV2KfScenesBar() {
    const bar = $("v2KfScenes");
    if (!bar) return;
    preserveHorizontalScroll(bar, () => {
      bar.innerHTML = "";
      (v2KfState.scenes || []).forEach(sc => {
        const isAct = sc.id === v2KfState.activeSceneId;
        const done = (sc.shots || []).filter(s => s.has_image).length;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn " + (isAct ? "btn--primary" : "btn--ghost");
        btn.style.cssText = "white-space:nowrap;padding:5px 12px;font-size:var(--text-xs)";
        btn.textContent = `${sc.id} (${done}/${(sc.shots || []).length})`;
        btn.title = sc.heading || sc.id;
        btn.addEventListener("click", () => {
          v2KfState.activeSceneId = sc.id;
          renderV2KfScenesBar();
          renderV2KfGrid();
        });
        bar.appendChild(btn);
      });
    });
    _v2KfContactSheet();
  }

  // The contact sheet above the scene bar: every keyframe of the film, one row per scene. A frame opens its shot's card.
  function _v2KfContactSheet() {
    if (!window.StudioCentre) return;
    const openShot = (sceneId, shotId) => {
      if (v2KfState.activeSceneId !== sceneId) {
        v2KfState.activeSceneId = sceneId;
        renderV2KfScenesBar();
        renderV2KfGrid();
      }
      window.StudioCentre.openCard(document.querySelector(`#v2KfGrid .v2-kf-card[data-shot-id="${CSS.escape(shotId)}"]`));
    };
    window.StudioCentre.contactSheet($("v2KfContact"), (v2KfState.scenes || []).map(sc => ({
      id: sc.id,
      heading: sc.heading || "",
      shots: (sc.shots || []).map(s => ({
        id: s.id,
        url: s.has_image && s.image_url ? s.image_url : "",
        attention: Boolean(s.needs_attention),
        onPick: () => openShot(sc.id, s.id),
      })),
    })), v2KfState.activeSceneId);
  }

  function _currentV2VisualEngine() {
    return v2SelectedHardware === "computer" ? "local" : v2SelectedHardware;
  }

  // ---- Step 19's shots: each clip is made from its keyframe (image to video) or, when nobody is in the shot, from text alone
  const v2ClipDrafts = new Map();                            // "project:shot:source" -> a prompt typed or rewritten, not rendered yet
  const _v2ClipKey = (slug, id, source) => `${slug}:${id}:${source}`;
  const _v2ClipReady = s => Boolean(s.has_image || s.clip_source === "text");
  const _v2ClipCard = id => [...document.querySelectorAll("#v2VideoClipsGrid .deliverable-card")].find(c => c.dataset.shotId === id);
  let v2ClipShots = [];

  function _v2ClipSay(text, isErr) {
    const st = $("v2LocalVideoStatus");
    if (st) { st.style.color = isErr ? "var(--c-red)" : "var(--c-ok)"; st.textContent = text; }
  }

  // What /api/v2_video_render gets for a shot: its card's source and prompts, and the model picked for that source.
  function _v2ClipBody(slug, id, duration) {
    const card = _v2ClipCard(id);
    const text = (card ? card.dataset.source : v2ClipShots.find(s => s.id === id)?.clip_source) === "text";
    const prompt = (card?.querySelector(".v2-vid-motion-prompt")?.value || "").trim();
    const negative = (card?.querySelector(".v2-vid-neg-motion-prompt")?.value || "").trim();
    const body = { project: slug, id, engine: $("v2LocalVideoEngine")?.value || "auto", duration, source: text ? "text" : "keyframe" };
    if (prompt) body.prompt = prompt;
    if (negative || (text && card)) body.negative_prompt = negative;
    if (text) body.text_model = $("v2TextVideoModel")?.value || "";
    else if (body.engine.startsWith("pika_") && $("v2KeepPikaSound")?.checked) body.keep_sound = true;
    return body;
  }
  const _v2ClipModel = body => (body.source === "text" ? (body.text_model || "the text to video model") : body.engine);
  const _v2ClipRendered = (slug, body) => v2ClipDrafts.delete(_v2ClipKey(slug, body.id, body.source));

  // What a finished clip says: the model, why a still took its place, and what its prompt misses.
  function _v2ClipDone(id, res) {
    return `✓ Rendered ${id} (${res.engine}) -> ${res.video_url}`
      + (res.fallback_reason ? `\n⚠ An animated still was made instead: ${res.fallback_reason}` : "")
      + (res.negative_prompt_note ? `\n⚠ ${res.negative_prompt_note}` : "")
      + (res.notes || []).map(n => `\n⚠ ${n}`).join("")
      + (res.prompt_audit && res.prompt_audit.summary ? `\n${res.prompt_audit.summary}` : "")
      + ((res.prompt_audit?.findings || []).filter(f => !f.fixed).map(f => `\n⚠ ${f.message}${f.words ? ` (“${f.words}”)` : ""}`).join(""));
  }

  // The sound kept from a Pika clip, to hear it and to stop using it. The clip above it is silent.
  function _v2ClipSoundRow(s, slug) {
    const row = document.createElement("div");
    row.className = "v2-clip-sound";
    row.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:4px;font-size:10.5px;color:var(--c-muted)";
    const name = document.createElement("span");
    name.style.flexBasis = "100%";
    name.textContent = "🔊 Pika's sound, used in Step 22 in place of the Step 17 effects";
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = s.sound_url;
    audio.style.cssText = "flex:1;min-width:140px;height:30px";
    audio.setAttribute("aria-label", `Sound of ${s.id}`);
    const off = document.createElement("button");
    off.type = "button";
    off.className = "btn btn--ghost";
    off.style.cssText = "padding:3px 8px;font-size:10.5px";
    off.textContent = "Remove sound";
    off.setAttribute("aria-label", `Remove the sound of ${s.id}`);
    off.addEventListener("click", async () => {
      off.disabled = true;
      try {
        await callApi("/api/clip_sound_remove", { project: slug, shot: s.id });
        s.sound_url = "";
        row.remove();
        _v2ClipSay(`✓ ${s.id}: its sound is removed. Step 22 uses the Step 17 effects for it: mix again if you already mixed.`);
      } catch (err) {
        off.disabled = false;
        _v2ClipSay(`Could not remove ${s.id}'s sound: ` + (err.message || err), true);
      }
    });
    row.append(name, audio, off);
    return row;
  }

  // The "Clip from" choice. Only a shot with nobody in it has one: text to video would invent a new look for a character.
  function _v2ClipSourceRow(s, slug) {
    const row = document.createElement("div");
    row.style.cssText = "margin-top:4px;font-size:10.5px;color:var(--c-muted)";
    const sel = document.createElement("select");
    sel.className = "v2-clip-source";
    sel.setAttribute("aria-label", `What ${s.id}'s clip is made from`);
    sel.style.cssText = "width:100%;margin-top:2px;padding:5px 6px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:11.5px";
    sel.append(new Option("From keyframe (image to video)", "keyframe"), new Option("From text (text to video, no keyframe)", "text"));
    sel.value = s.clip_source;
    sel.addEventListener("change", async () => {
      const want = sel.value;
      sel.disabled = true;
      try {
        await callApi("/api/clip_source", { project: slug, shot: s.id, source: want });
        s.clip_source = want;
        const card = _v2ClipCard(s.id);
        if (card && ($("proj")?.value || activeProject || "").trim() === slug) {
          const fresh = _v2BuildClipCard(s, slug);
          card.replaceWith(fresh);
          _v2ClipSummary();
          fresh.querySelector(".v2-clip-source")?.focus();
        }
      } catch (err) {
        sel.value = s.clip_source;
        sel.disabled = false;
        _v2ClipSay(`Could not change ${s.id}: ` + (err.message || err), true);
      }
    });
    row.append("Clip from", sel);
    if (s.clip_source === "text" && (s.text_refs || []).length) {
      const warn = document.createElement("div");
      warn.className = "v2-clip-warn";
      warn.style.cssText = "margin-top:3px;color:var(--c-tungsten)";
      warn.textContent = `⚠ The approved pictures of ${s.text_refs.join(", ")} are not used: the model draws its own version, so it may not match the other shots.`;
      row.append(warn);
    }
    return row;
  }

  function _v2ClipSummary() {
    const summary = document.querySelector("#v2VideoClipsGrid > .v2-clip-summary");
    if (!summary) return;
    const shots = v2ClipShots, missing = shots.filter(s => !_v2ClipReady(s)).map(s => s.id);
    const words = shots.filter(s => s.clip_source === "text").length;
    summary.style.color = missing.length ? "var(--c-tungsten)" : "var(--c-muted)";
    summary.textContent = `${shots.filter(s => s.has_image).length} of ${shots.length} shots have a keyframe.` +
      (words ? ` ${words} ${words === 1 ? "is" : "are"} made from text.` : "") +
      (missing.length ? ` Still to make in Step 18: ${missing.join(", ")}.` : " Every shot can be rendered.");
  }

  // The film strip above the clips: every shot in cutting order, each frame as wide as its clip is long.
  function _v2ClipFilmStrip(shots) {
    if (!window.StudioCentre) return;
    window.StudioCentre.filmStrip($("v2ClipStrip"), shots.map(s => ({
      id: s.id,
      seconds: Number(s.seconds) || 4,
      url: s.image_url || "",
      filmed: Boolean(s.has_video && _v2ClipReady(s)),
      onPick: () => window.StudioCentre.openCard(_v2ClipCard(s.id)),
    })));
  }

  function _v2BuildClipCard(s, slug) {
    const byText = s.clip_source === "text", source = byText ? "text" : "keyframe";
    const card = document.createElement("div");
    card.className = "deliverable-card";
    card.dataset.shotId = s.id;
    card.dataset.source = source;
    const title = document.createElement("strong");
    title.style.cssText = "color:var(--c-tungsten);margin-top:6px";
    title.textContent = `${s.id} · ${s.type || "Shot"} (${s.seconds || 4}s)${s.has_video && _v2ClipReady(s) ? " ✓" : ""}`;
    if (!_v2ClipReady(s)) {
      const box = document.createElement("div");
      box.style.cssText = "background:var(--c-sunk);aspect-ratio:16/9;border-radius:6px;border:1px dashed var(--c-faint);display:flex;align-items:center;justify-content:center;color:var(--c-muted);font-size:var(--text-xs);text-align:center;padding:8px";
      box.textContent = "No keyframe yet: make it in Step 18" + (s.text_ok ? ", or choose From text below" : "");
      card.append(box, title);
      if (s.text_ok) card.append(_v2ClipSourceRow(s, slug));
      return card;
    }
    card.innerHTML = `
      <div style="background:#000;aspect-ratio:16/9;border-radius:6px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--c-blue);position:relative">
        <video controls preload="metadata" style="width:100%;height:100%;object-fit:cover"></video>
      </div>
      <label style="display:block;font-size:10.5px;color:var(--c-muted);margin-top:4px"><span class="v2-vid-prompt-name"></span>
        <textarea class="v2-vid-motion-prompt" style="width:100%;margin-top:2px;padding:6px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:6px;font-size:11.5px;resize:vertical"></textarea></label>
      <label style="display:block;font-size:10.5px;color:var(--c-red);margin-top:4px">Negative prompt (avoid, e.g. wings, jumping train, man emerging from clock)
        <textarea class="v2-vid-neg-motion-prompt" rows="1" placeholder="wings, jumping train, morphing, extra people…" style="width:100%;margin-top:2px;padding:5px 6px;background:var(--c-sunk);color:var(--c-red);border:1px solid var(--c-faint);border-radius:6px;font-size:11px;resize:vertical"></textarea></label>
      <button type="button" class="btn btn--secondary v2-redo-clip-btn" style="margin-top:4px;font-size:var(--text-xs)">🎬 Synthesize / Redo Clip</button>
    `;
    const video = card.querySelector("video");
    if (s.has_video) video.src = `/file/${slug}/videos/${s.id}.mp4?t=${Date.now()}`;
    if (s.image_url && !byText) video.poster = s.image_url;
    video.parentElement.after(title);
    if (s.text_ok) title.after(_v2ClipSourceRow(s, slug));
    if (s.sound_url) title.after(_v2ClipSoundRow(s, slug));
    card.querySelector(".v2-vid-prompt-name").textContent = byText ? "Text to video prompt (describe everything: the model sees no picture)"
      : "Motion Prompt (describe only what SHOULD move)";
    const ta = card.querySelector(".v2-vid-motion-prompt"), neg = card.querySelector(".v2-vid-neg-motion-prompt"), btn = card.querySelector(".v2-redo-clip-btn");
    ta.rows = byText ? 6 : 2;
    ta.placeholder = byText ? "Leave empty and qwen3.8:27b writes it from the shot list when you render, or click Rewrite prompt"
      : "Describe subtle subject motion (e.g. rain falls softly, train glides forward smoothly)…";
    const key = _v2ClipKey(slug, s.id, source);
    ta.value = v2ClipDrafts.has(key) ? v2ClipDrafts.get(key) : String(byText ? s.text_prompt || "" : s.motion_prompt || s.action || "").trim();
    ta.addEventListener("input", () => v2ClipDrafts.set(key, ta.value));
    neg.value = String((byText ? s.text_negative_prompt : s.negative_motion_prompt) || "").trim();
    ta.closest("label").after(_v2RewriteRow({
      id: s.id, key: `clip:${key}`, ta, example: byText ? "e.g. make it a stormy night" : "e.g. the camera slowly pushes in", scratch: "the shot list (Step 14)",
      keep: "Render the clip to keep it.", say: _v2ClipSay,
      put: text => {
        v2ClipDrafts.set(key, text);
        const now = _v2ClipCard(s.id);                       // the grid may have been drawn anew, or another project opened, meanwhile
        if (now && now.dataset.source === source && ($("proj")?.value || activeProject || "").trim() === slug) now.querySelector(".v2-vid-motion-prompt").value = text;
      },
      run: (before, change, onProgress) => window.runRenderJob("/api/clip_prompt", { project: slug, shot: s.id, source, prompt: before, change }, { onProgress }),
    }));
    btn.dataset.shotId = s.id;
    btn.addEventListener("click", async () => {
      const selShot = $("v2LocalVideoShotSelect"), st = $("v2LocalVideoStatus");
      if (selShot) selShot.value = s.id;
      const dur = Number(s.seconds) || parseInt($("v2LocalVideoDuration")?.value || "4", 10) || 4;
      const body = _v2ClipBody(slug, s.id, dur);
      const stopBusy = startBusyFeedback(btn, card, `Synthesizing ${s.id} video…`);
      _v2ClipSay(`Synthesizing ${s.id} (${dur}s) via ${_v2ClipModel(body)}…`);
      try {
        const res = await runV2ClipWithProgress(body, st, s.id);
        _v2ClipRendered(slug, body);
        _v2ClipSay(_v2ClipDone(s.id, res));
        await loadV2VideoClips();
      } catch (err) {
        if (err && err.name === "RenderCancelled") { if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = `⏹ Cancelled ${s.id}; its earlier clip (if any) is kept.`; } return; }
        _v2ClipSay(`Clip ${s.id} failed: ` + (err.message || err), true);
      } finally {
        stopBusy();
      }
    });
    return card;
  }

  // The image to video models that cannot run on this computer now say so in the list.
  const V2_PIKA_NOTE = "Runs on ComfyUI. The clip is cut to the shot's length. ";
  const V2_PIKA_SILENT = "Its sound is left out: the film's sound comes from Steps 16 and 17.";
  const V2_PIKA_SOUND = "Its sound is kept for the shot: Step 22 plays it in place of the Step 17 effects.";
  async function _v2MarkClipModels() {
    const sel = $("v2LocalVideoEngine"), note = $("v2LocalVideoEngineNote");
    if (!sel) return;
    const keep = $("v2KeepPikaSound"), keepRow = $("v2KeepSoundRow");
    const sayNote = () => {
      const pika = sel.value.startsWith("pika_") || sel.value === "ltx25_uncensored";   // the ComfyUI apps that make their own sound
      if (keepRow) keepRow.style.display = pika ? "flex" : "none";
      if (note) note.textContent = pika ? V2_PIKA_NOTE + (keep?.checked ? V2_PIKA_SOUND : V2_PIKA_SILENT) : "";
    };
    if (!sel.dataset.noted) {
      sel.dataset.noted = "1";
      if (keep) {
        try { keep.checked = localStorage.getItem("studio.step19.keepSound") === "1"; } catch (e) { /* private window */ }
        keep.addEventListener("change", () => {
          try { localStorage.setItem("studio.step19.keepSound", keep.checked ? "1" : "0"); } catch (e) { /* private window */ }
          sayNote();
        });
      }
      sel.addEventListener("change", sayNote);
    }
    sayNote();
    try {
      const { missing } = await callApi("/api/clip_models");
      [...sel.options].forEach(o => {
        o.dataset.name = o.dataset.name || o.textContent;
        o.textContent = o.dataset.name + (missing[o.value] ? ` (${missing[o.value]})` : "");
      });
    } catch (e) { /* the plain names stay */ }
  }

  async function loadV2VideoClips() {
    const slug = ($("proj")?.value || activeProject || "").trim();
    const grid = $("v2VideoClipsGrid");
    const selShot = $("v2LocalVideoShotSelect");
    if (!grid || !slug) return;
    try {
      const kf = await callApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
      if (($("proj")?.value || activeProject || "").trim() !== slug) return;   // the project changed while loading
      const shots = (kf.scenes || []).flatMap(sc => sc.shots || []);
      if (selShot) {
        const prev = selShot.value;
        selShot.textContent = "";
        shots.forEach(s => {
          const o = document.createElement("option");
          o.value = s.id;
          o.textContent = `${s.id} · ${s.type || "Shot"} (${Math.round((Number(s.seconds) || 4) * 10) / 10}s)${s.has_image ? " ✓KF" : ""}${s.clip_source === "text" ? " · from text" : ""}`;
          selShot.appendChild(o);
        });
        if (shots.some(s => s.id === prev)) selShot.value = prev;
      }
      grid.innerHTML = "";
      // Every shot of the film, in order: the film is cut from all of them, so none may be left out of view.
      v2ClipShots = shots;
      _v2MarkClipModels();
      if (!shots.some(s => _v2ClipReady(s) || s.text_ok)) {
        const empty = document.createElement("div");
        empty.className = "direct-story-card";
        empty.style.cssText = "grid-column:1/-1;color:var(--c-muted);font-size:var(--text-sm)";
        empty.textContent = "Render keyframes in Step 18 or select a shot above and click 🎬 Synthesize Shot Video Locally.";
        grid.appendChild(empty);
        _v2ClipFilmStrip([]);
        return;
      }
      const summary = document.createElement("div");
      summary.className = "v2-clip-summary";
      summary.style.cssText = "grid-column:1/-1;font-size:var(--text-sm)";
      summary.setAttribute("role", "status");
      grid.appendChild(summary);
      _v2ClipSummary();
      shots.forEach(s => grid.appendChild(_v2BuildClipCard(s, slug)));
      _v2ClipFilmStrip(shots);
    } catch (e) {
      grid.textContent = "";                         // never leave another project's clips on screen
      _v2ClipFilmStrip([]);
      const err = document.createElement("div");
      err.className = "direct-story-card";
      err.style.cssText = "grid-column:1/-1;color:var(--c-red);font-size:var(--text-sm)";
      err.textContent = "Could not load this project's shots: " + (e && e.message ? e.message : e);
      grid.appendChild(err);
    }
  }

  async function renderSingleKeyframe(shot, promptText, triggerBtn, cardEl, opts = {}) {
    const stopBusy = startBusyFeedback(triggerBtn, cardEl, `Generating keyframe ${shot.id}…`);
    setV2KfStatus(`Generating 16:9 keyframe for ${shot.id} (${_currentV2VisualEngine()})…`);
    try {
      const payload = {
        project: v2KfState.project,
        id: shot.id,
        prompt: promptText,
        aspect_ratio: "16:9",
        engine: _currentV2VisualEngine(),
      };
      if (opts.initStrength !== undefined && opts.initStrength !== null && opts.initStrength !== "auto") {
        payload.init_strength = Number(opts.initStrength);
      }
      if (opts.freshSeed) {
        payload.fresh_seed = true;
      }
      const keep = $("v2KfPictureEngine")?.value || "";      // "pose" / "instantid": keeps the pose of the picture, or the face
      if (keep) payload.engine = keep;
      let res;
      try {
        res = await callApi("/api/v2_keyframe_render", payload);
      } catch (err) {
        // The server holds a prompt the picture checks find wrong (a character twice, movement): fix it or go on.
        if (!/needs fixing first/i.test(String(err.message || ""))) throw err;
        const msg = String(err.message || "").replace(/^.*?needs fixing first:\s*/i, "");
        if (window.confirm(`${shot.id}'s prompt needs fixing first:\n${msg}\n\nOK: fix the prompt (one still moment, each character once) and render.\nCancel: more choices.`)) {
          payload.fix_findings = true;
        } else if (window.confirm(`Render ${shot.id} with its prompt as it is?`)) {
          payload.allow_findings = true;
        } else {
          setV2KfStatus(`${shot.id} not rendered: its prompt needs fixing (🩹 Fix prompt).`, true);
          return;
        }
        res = await callApi("/api/v2_keyframe_render", payload);
      }
      shot.prompt = res.prompt || promptText;
      const cardTa = cardEl && cardEl.querySelector ? cardEl.querySelector(".v2-kf-prompt") : null;
      if (cardTa && res.prompt) cardTa.value = res.prompt;
      _v2KfPictureMade(shot, res.image_url);
      if (res.physics_passed === false && res.physics_issues && res.physics_issues.length) {
        shot.needs_attention = true;
        shot.attention_reason = "Physics QA flagged: " + res.physics_issues.join("; ");
      } else {
        shot.needs_attention = false;
        shot.attention_reason = "";
      }
      renderV2KfScenesBar();
      renderV2KfGrid();
      const qaLbl = res.qa_engine ? ` (${res.qa_engine})` : "";
      const physTag = res.physics_repaired
        ? (res.physics_passed ? ` · ✓ QA auto-repaired${qaLbl}` : ` · ⚠️ QA flagged${qaLbl}`)
        : (res.physics_passed === false ? ` · ⚠️ QA flagged${qaLbl}` : ` · ✓ QA verified${qaLbl}`);
      const refNames = (res.char_refs_used || []).map(x => x.name).filter(Boolean);
      const setTag = res.set_ref_used && res.set_ref_used.name ? ` · Set: ${res.set_ref_used.name}` : "";
      const refTag = refNames.length
        ? `${setTag} · Turnarounds: ${refNames.join(", ")}`
        : (setTag || (res.refs_used ? ` · ${res.refs_used} ref(s)` : ""));
      const lockTag = res.init_strength_used
        ? ` · Lock ${Number(res.init_strength_used).toFixed(2)} (${res.primary_ref_id || res.continuity_mode})`
        : (res.anchor_shot_ref ? ` · Anchor ${res.anchor_shot_ref}` : "");
      const missing = (res.prompt_formula && res.prompt_formula.missing) || [];
      const formulaTag = missing.length ? ` · ⚠️ Prompt misses the ${res.prompt_formula.formula} formula's ${missing.join(", ")}` : "";
      setV2KfStatus(`✓ Rendered keyframe ${shot.id} (${res.model || "image"}${refTag}${lockTag})${physTag}${formulaTag}`, res.physics_passed === false);
    } catch (err) {
      setV2KfStatus(`Keyframe ${shot.id} failed: ` + (err.message || err), true);
    } finally {
      stopBusy();
    }
  }

  function refreshV2KeyframeCardImage(shotId, rawImageUrl, cacheBust) {
    if (!shotId || !v2KfState || !Array.isArray(v2KfState.scenes)) return false;
    let targetShot = null;
    for (const sc of v2KfState.scenes) {
      const hit = (sc.shots || []).find(sh => sh.id === shotId);
      if (hit) { targetShot = hit; break; }
    }
    if (!targetShot) return false;
    const baseUrl = String(rawImageUrl || targetShot.image_url || "").split("?")[0];
    if (!baseUrl) return false;
    const bustedUrl = `${baseUrl}?t=${cacheBust || Date.now()}`;
    targetShot.has_image = true;
    _v2KfRecount();
    targetShot.image_url = bustedUrl;
    v2KfState.pictureMadeAt = Date.now();
    renderV2KfScenesBar();
    const summaryEl = $("v2KfSummary");
    const badgeEl = $("v2KfBadge");
    if (summaryEl && v2KfState.total_shots) {
      summaryEl.textContent = `${v2KfState.rendered_shots || 0}/${v2KfState.total_shots} storyboard keyframes rendered across ${v2KfState.scenes.length} scene(s)`;
    }
    if (badgeEl && v2KfState.total_shots) {
      badgeEl.textContent = `✓ ${v2KfState.rendered_shots || 0}/${v2KfState.total_shots} Rendered`;
    }
    const card = document.querySelector(`#v2KfGrid .v2-kf-card[data-shot-id="${shotId}"]`);
    if (!card) return true;
    card.classList.remove("v2-busy-card");
    const preview = card.querySelector(".v2-kf-preview") || card.firstElementChild;
    if (preview) {
      let img = preview.querySelector("img");
      if (!img) {
        preview.textContent = "";
        img = document.createElement("img");
        img.alt = `Keyframe ${shotId}`;
        img.style.cssText = "width:100%;height:100%;object-fit:cover;cursor:zoom-in;display:block";
        img.title = "Click to view full-size keyframe";
        img.addEventListener("click", () => window.open(img.src, "_blank"));
        preview.appendChild(img);
        if (targetShot.is_anchor) {
          const ab = document.createElement("span");
          ab.style.cssText = "position:absolute;top:6px;left:6px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-blue) 92%, transparent);color:var(--c-blue-bg);font-size:10.5px;font-weight:700;";
          ab.textContent = "📍 Scene Anchor";
          preview.appendChild(ab);
        }
        if (targetShot.locked) {
          const lbadge = document.createElement("span");
          lbadge.style.cssText = "position:absolute;top:6px;right:6px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-ok) 92%, transparent);color:var(--c-ok-bg);font-size:11px;font-weight:700;";
          lbadge.textContent = "🔒 Locked";
          preview.appendChild(lbadge);
        }
      }
      img.src = bustedUrl;
    }
    return true;
  }

  function renderV2KfGrid() {
    const grid = $("v2KfGrid");
    const summary = $("v2KfSummary");
    const badge = $("v2KfBadge");
    if (!grid) return;

    const savedY = window.scrollY || 0;
    const prevH = grid.offsetHeight;
    if (prevH > 0) grid.style.minHeight = prevH + "px";
    grid.innerHTML = "";

    const sc = (v2KfState.scenes || []).find(s => s.id === v2KfState.activeSceneId) || (v2KfState.scenes || [])[0];
    if (summary) {
      const totalTc = v2KfState.scenes && v2KfState.scenes.length
        ? v2KfState.scenes[v2KfState.scenes.length - 1].timeline_end
        : 0;
      const scSpan = (sc && sc.timeline_range) ? ` (${sc.timeline_range})` : "";
      summary.textContent = v2KfState.total_shots
        ? `${v2KfState.scenes.length} scenes · ${v2KfState.total_shots + _v2KfTextShots().length} shots · ${v2KfState.rendered_shots} rendered · Total ${totalTc || 0}s` + _v2KfByText() + (sc ? ` · Viewing ${sc.id}: ${sc.heading}${scSpan}` : "")
        : "No shots found yet. Generate your Shot List in Step 14 first.";
    }
    if (badge) {
      badge.textContent = v2KfState.rendered_shots > 0
        ? `✓ ${v2KfState.rendered_shots}/${v2KfState.total_shots} Rendered`
        : `${v2KfState.total_shots} Shots Ready`;
    }

    if (!sc || !(sc.shots || []).length) {
      const empty = document.createElement("div");
      empty.className = "direct-story-card";
      empty.style.cssText = "grid-column:1/-1;color:var(--c-muted)";
      empty.textContent = "No shots in this scene yet.";
      grid.appendChild(empty);
      grid.style.minHeight = "";
      return;
    }

    sc.shots.forEach(shot => {
      const card = document.createElement("div");
      card.className = "deliverable-card v2-kf-card";
      card.dataset.shotId = shot.id;
      if (shot.needs_attention) {
        flagNeedsAttention(card, shot.attention_reason || "Specify exact character wardrobe/colors in Step 09");
      }

      // 16:9 Preview Box
      const preview = document.createElement("div");
      preview.style.cssText = "background:#000;aspect-ratio:16/9;border-radius:6px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--c-faint);position:relative;border:1px solid var(--c-line-soft)";
      preview.classList.add("v2-kf-preview");
      if (shot.has_image && shot.image_url) {
        const img = document.createElement("img");
        img.src = shot.image_url;
        img.alt = `Keyframe ${shot.id}`;
        img.style.cssText = "width:100%;height:100%;object-fit:cover;cursor:zoom-in;display:block";
        img.title = "Click to view full-size keyframe";
        img.addEventListener("click", () => window.open(img.src, "_blank"));
        preview.appendChild(img);
        if (shot.has_pass1 && shot.pass1_url) {
          let showingBefore = false;
          const btnReveal = document.createElement("button");
          btnReveal.type = "button";
          btnReveal.className = "btn btn--secondary";
          btnReveal.style.cssText = "position:absolute;bottom:6px;left:6px;padding:2px 8px;font-size:10px;background:color-mix(in srgb, var(--c-sunk) 88%, transparent);border:1px solid var(--c-tungsten);color:var(--c-tungsten-soft);";
          btnReveal.textContent = "👁️ Show Pass 1 (Before 2D)";
          btnReveal.addEventListener("click", (ev) => {
            ev.stopPropagation();
            showingBefore = !showingBefore;
            img.src = showingBefore ? shot.pass1_url : shot.image_url;
            btnReveal.textContent = showingBefore ? "👁️ Show Pass 2 (With 2D Cast)" : "👁️ Show Pass 1 (Before 2D)";
          });
          preview.appendChild(btnReveal);
        }
        if (shot.is_anchor) {
          const ab = document.createElement("span");
          ab.style.cssText = "position:absolute;top:6px;left:6px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-blue) 92%, transparent);color:var(--c-blue-bg);font-size:10.5px;font-weight:700;";
          ab.textContent = "📍 Scene Anchor";
          preview.appendChild(ab);
        }
        if (shot.locked) {
          const lbadge = document.createElement("span");
          lbadge.style.cssText = "position:absolute;top:6px;right:6px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-ok) 92%, transparent);color:var(--c-ok-bg);font-size:11px;font-weight:700;";
          lbadge.textContent = "🔒 Locked";
          preview.appendChild(lbadge);
          card.style.borderColor = "var(--c-ok)";
        }
      } else if (shot.has_pass1 && shot.pass1_url) {
        const img = document.createElement("img");
        img.src = shot.pass1_url;
        img.alt = `Pass 1 Live Plate ${shot.id}`;
        img.style.cssText = "width:100%;height:100%;object-fit:cover;cursor:zoom-in;display:block";
        img.addEventListener("click", () => window.open(shot.pass1_url, "_blank"));
        preview.appendChild(img);
        const p1Badge = document.createElement("span");
        p1Badge.style.cssText = "position:absolute;top:6px;left:6px;padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-tungsten) 90%, transparent);color:var(--c-field);font-size:10px;font-weight:700;";
        p1Badge.textContent = "1️⃣ Pass 1 Ready · Run Pass 2 for 2D Cast";
        preview.appendChild(p1Badge);
      } else {
        const ph = document.createElement("span");
        ph.style.cssText = "font-size:var(--text-xs);padding:12px;text-align:center";
        ph.textContent = `[${shot.id} · ${shot.type} · Not rendered yet]`;
        preview.appendChild(ph);
      }
      card.appendChild(preview);

      // Title + Shot specs + Movie Timeline alignment row
      const title = document.createElement("strong");
      title.style.cssText = "color:var(--c-tungsten);margin-top:6px;font-size:var(--text-sm)";
      title.textContent = `${shot.id} · ${shot.type} · ${shot.lens_mm}mm · ${shot.movement} (${shot.seconds}s)`;
      card.appendChild(title);

      const tcRow = document.createElement("div");
      tcRow.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:11px;color:var(--c-muted);margin-top:2px";
      const tcBadge = document.createElement("span");
      tcBadge.style.cssText = "padding:2px 8px;border-radius:999px;background:color-mix(in srgb, var(--c-blue) 12%, transparent);border:1px solid color-mix(in srgb, var(--c-blue) 35%, transparent);color:var(--c-blue);font-family:var(--font-mono)";
      tcBadge.title = "Cumulative movie timeline position (synced with Step 14 Shot List & Step 21 Timeline)";
      tcBadge.textContent = `⏱ ${shot.timeline_range || `${shot.seconds}s`}`;
      const durWrap = document.createElement("label");
      durWrap.style.cssText = "display:inline-flex;align-items:center;gap:4px;font-size:11px;color:var(--c-text)";
      durWrap.textContent = "Duration:";
      const durIn = document.createElement("input");
      durIn.type = "number";
      durIn.min = "1.5";
      durIn.max = "12";
      durIn.step = "0.5";
      durIn.value = String(Math.round((Number(shot.seconds) || 4) * 10) / 10);   // 5.199999809265137 -> 5.2
      durIn.ariaLabel = `Duration seconds for ${shot.id}`;
      durIn.style.cssText = "width:58px;padding:2px 5px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
      durIn.addEventListener("change", async () => {
        const slug = v2KfState.project || ($("proj")?.value || "").trim();
        const nextSec = Math.round(Math.max(1.5, Math.min(12, parseFloat(durIn.value) || 4)) * 10) / 10;
        durIn.value = String(nextSec);
        if (!slug) return;
        // Same payload as Step 14 (v2ShotEdit): {n, fields: {seconds}}. Sending {shot, seconds} made the route read
        // n = 0 and fields = undefined -> HTTP 400.
        const shotN = Number(shot.n) || parseInt(String(shot.id || "").split("-").pop(), 10) || 0;
        try {
          await callApi("/api/shot_edit", { project: slug, scene: sc.id, n: shotN, action: "edit", fields: { seconds: nextSec } });
          setV2KfStatus(`✓ Aligned ${shot.id} to ${nextSec}s across Step 14, Step 18 & Step 21`);
          await loadV2Keyframes();
        } catch (err) {
          setV2KfStatus("Could not update shot duration: " + (err.message || err), true);
        }
      });
      durWrap.appendChild(durIn);
      durWrap.appendChild(document.createTextNode("s"));
      tcRow.appendChild(tcBadge);
      tcRow.appendChild(durWrap);
      card.appendChild(tcRow);

      // Attached Step 12 Turnaround & Step 13 Set Reference Strip
      const charRefs = Array.isArray(shot.char_refs) ? shot.char_refs : [];
      const matchedLocs = Array.isArray(shot.matched_locations) ? shot.matched_locations : [];
      const castEdit = v2KfCastEditor(sc, shot);
      {
        const refBar = document.createElement("div");
        refBar.className = "v2-kf-refs";
        charRefs.forEach(cr => {
          const chip = document.createElement("span");
          if (cr.has_ref && cr.ref_url) {
            chip.className = "v2-kf-ref-chip";
            chip.title = `Attached ${cr.ref_source || "turnaround"} reference for ${cr.name} (click to inspect)`;
            const thumb = document.createElement("img");
            thumb.src = cr.ref_url;
            thumb.alt = cr.name;
            chip.appendChild(thumb);
            const lbl = document.createElement("span");
            lbl.textContent = cr.name;
            chip.appendChild(lbl);
            chip.addEventListener("click", () => window.open(cr.ref_url, "_blank"));
          } else {
            chip.className = "v2-kf-ref-chip v2-kf-ref-chip--missing";
            chip.title = `No Step 12 turnaround found for ${cr.name} yet — generate in Step 12 for visual lock`;
            chip.textContent = `⚠ ${cr.name} (no turnaround)`;
          }
          refBar.appendChild(chip);
        });
        refBar.appendChild(castEdit.button);
        if (matchedLocs.length || shot.set_ref_url) {
          const locChip = document.createElement("span");
          locChip.className = "v2-kf-ref-chip v2-kf-ref-chip--set";
          if (shot.set_ref_url) {
            const setThumb = document.createElement("img");
            setThumb.src = shot.set_ref_url;
            setThumb.alt = matchedLocs.join(" + ") || "Set Plate";
            locChip.appendChild(setThumb);
          }
          const locLbl = document.createElement("span");
          locLbl.textContent = `🏛 ${matchedLocs.join(" + ") || "Set Plate"}`;
          locChip.appendChild(locLbl);
          locChip.title = shot.set_ref_url
            ? "Locked Step 13 Set Plate attached as primary environment reference (click to inspect)"
            : "Step 13 locked location description applied";
          if (shot.set_ref_url) {
            locChip.style.cursor = "pointer";
            locChip.addEventListener("click", () => window.open(shot.set_ref_url, "_blank"));
          }
          refBar.appendChild(locChip);
        }
        if (shot.prompt_outdated && shot.default_prompt && !shot.locked) {
          const syncChip = document.createElement("button");
          syncChip.type = "button";
          syncChip.className = "v2-kf-ref-chip v2-kf-ref-chip--sync";
          syncChip.textContent = "🔄 Sync Prompt";
          syncChip.title = "Saved prompt differs from latest Steps 02–14 cast/set/shot details — click to refresh this shot's prompt";
          syncChip.addEventListener("click", () => {
            ta.value = shot.default_prompt;
            shot.prompt = shot.default_prompt;
            shot.prompt_outdated = false;
            syncChip.remove();
            setV2KfStatus(`✓ Refreshed ${shot.id} prompt from latest Steps 02–14 (click Save Prompts or Generate to persist).`);
          });
          refBar.appendChild(syncChip);
        }
        card.appendChild(refBar);
        card.appendChild(castEdit.panel);
        const setRow = v2KfSetRow(sc, shot);
        if (setRow) card.appendChild(setRow);
        const viewRow = v2KfSetViewRow(sc, shot);
        if (viewRow) card.appendChild(viewRow);
        if (shot.set_ref_url && (shot.characters || []).length) {
          const guide = document.createElement("button");
          guide.type = "button";
          guide.className = "btn btn--secondary v2-kf-size-guide";
          guide.style.cssText = "font-size:11px;padding:3px 8px;margin:4px 0";
          guide.textContent = "📏 Size guide";
          guide.title = "See the characters at their true size in this set, and move them";
          guide.addEventListener("click", async () => {
            guide.disabled = true;
            try {
              const why = await window.V2SizeGuide.shotGuide({ project: v2KfState.project, scene: sc.id, shot, callApi,
                done: async () => { await loadV2Keyframes(); setV2KfStatus(`✓ ${shot.id}: places saved. Generate the picture again to use them.`); } });
              if (why) setV2KfStatus(`${shot.id}: ${why}`, true);
            } catch (err) {
              setV2KfStatus("Could not open the size guide: " + (err.message || err), true);
            } finally { guide.disabled = false; }
          });
          card.appendChild(guide);
        }
      }
      (shot.cast_notes || []).forEach(t => {              // who the scene check changed or left out (keyframe_context.scene_forms)
        const note = document.createElement("div");
        note.className = "v2-kf-cast-note";
        note.style.cssText = "font-size:11px;color:var(--c-tungsten-soft);margin:4px 0;";
        note.textContent = "👥 " + t;
        card.appendChild(note);
      });
      const modelsBox = buildV2KfModelsBox(shot);
      if (modelsBox) card.appendChild(modelsBox);

      // Editable visual prompt
      const ta = document.createElement("textarea");
      ta.className = "v2-kf-prompt";
      ta.dataset.shot = shot.id;
      ta.rows = 4;
      ta.value = shot.prompt || "";
      const kfDraft = v2KfDrafts(v2KfState.project)[shot.id];
      if (typeof kfDraft === "string" && kfDraft.trim() !== String(shot.prompt || "").trim()) ta.value = kfDraft;
      else if (typeof kfDraft === "string") v2KfSetDraft(v2KfState.project, shot.id, null);
      ta.setAttribute("aria-label", `Prompt for keyframe ${shot.id}`);
      ta.style.cssText = "width:100%;padding:6px 8px;background:var(--c-sunk);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px;resize:vertical;margin-top:4px";
      card.appendChild(ta);
      card.appendChild(_v2KfChangeRow(shot, ta));

      // Same-Angle Camera Lock, Similarity Slider & Scene Seed controls (#1)
      let selectedStrength = "auto";
      const hasSpatialBase = Boolean(shot.prev_rendered_id || (sc.anchor_shot_id && sc.anchor_shot_id !== shot.id));
      const camBox = document.createElement("div");
      camBox.className = "v2-kf-camlock";
      const camTop = document.createElement("div");
      camTop.className = "v2-kf-camlock__row";

      const modeBadge = document.createElement("span");
      const isSame = shot.camera_match_mode === "same_angle";
      const isInc = shot.camera_match_mode === "incremental";
      modeBadge.className = "v2-kf-camlock__badge" + (isSame ? " v2-kf-camlock__badge--locked" : "");
      if (isSame) {
        modeBadge.textContent = `🎯 Same Angle · Auto Lock (${shot.recommended_strength || 0.45})`;
      } else if (isInc) {
        modeBadge.textContent = `🔄 Incremental · Auto Lock (${shot.recommended_strength || 0.62})`;
      } else if (sc.anchor_shot_id && sc.anchor_shot_id !== shot.id) {
        modeBadge.textContent = `📍 Anchor: ${sc.anchor_shot_id}`;
      } else {
        modeBadge.textContent = `🎬 Scene Seed Locked`;
      }
      camTop.appendChild(modeBadge);

      const seedKey = `${v2KfState.project || ""}:${shot.id}`;
      const seedLbl = document.createElement("label");
      seedLbl.style.cssText = "display:inline-flex;align-items:center;gap:4px;font-size:10.5px;color:var(--c-muted);cursor:pointer";
      const freshSeedChk = document.createElement("input");
      freshSeedChk.type = "checkbox";
      freshSeedChk.className = "v2-kf-fresh-seed";
      freshSeedChk.checked = v2KfFreshSeedSet.has(seedKey);
      freshSeedChk.addEventListener("change", () => {
        if (freshSeedChk.checked) v2KfFreshSeedSet.add(seedKey);
        else v2KfFreshSeedSet.delete(seedKey);
      });
      seedLbl.appendChild(freshSeedChk);
      seedLbl.appendChild(document.createTextNode("🎲 New Seed"));
      seedLbl.title = "Unchecked = share deterministic Scene Seed across this scene for maximum consistency; check to roll a random seed";
      camTop.appendChild(seedLbl);
      camBox.appendChild(camTop);

      if (hasSpatialBase && !shot.locked) {
        const sliderRow = document.createElement("div");
        sliderRow.className = "v2-kf-camlock__row";
        const sLbl = document.createElement("span");
        sLbl.style.cssText = "font-size:10.5px;color:var(--c-muted);white-space:nowrap";
        sLbl.textContent = "Change:";
        const sRange = document.createElement("input");
        sRange.type = "range";
        sRange.min = "0.25";
        sRange.max = "1.00";
        sRange.step = "0.05";
        sRange.value = String(shot.recommended_strength != null ? shot.recommended_strength : 1.0);
        sRange.title = "Lower (0.30-0.45) = lock background & only shift character pose/expression; 1.00 = fresh camera angle using references only";
        const sVal = document.createElement("span");
        sVal.style.cssText = "font-size:10.5px;color:var(--c-tungsten-soft);min-width:68px;text-align:right;font-weight:600";
        sVal.textContent = shot.recommended_strength != null ? `Auto (${Number(shot.recommended_strength).toFixed(2)})` : "Auto (Fresh)";
        sRange.addEventListener("input", () => {
          const v = parseFloat(sRange.value);
          selectedStrength = v;
          sVal.textContent = v >= 0.99 ? "Fresh (1.0)" : `Lock (${v.toFixed(2)})`;
        });
        sliderRow.appendChild(sLbl);
        sliderRow.appendChild(sRange);
        sliderRow.appendChild(sVal);
        camBox.appendChild(sliderRow);
      }
      card.appendChild(camBox);

      // Action buttons
      const row = document.createElement("div");
      row.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;margin-top:6px";

      const btnGen = document.createElement("button");
      btnGen.type = "button";
      btnGen.className = "btn " + (shot.has_image ? "btn--secondary" : "btn--primary");
      btnGen.style.cssText = "padding:4px 10px;font-size:var(--text-xs);flex:1";
      btnGen.textContent = shot.locked ? "🔒 Locked" : (shot.has_image ? "↺ Re-roll" : "✨ Generate Keyframe");
      btnGen.disabled = Boolean(shot.locked);
      btnGen.addEventListener("click", () => renderSingleKeyframe(shot, ta.value.trim(), btnGen, card, {
        initStrength: selectedStrength,
        freshSeed: Boolean(freshSeedChk.checked),
      }));

      const upIn = document.createElement("input");
      upIn.type = "file";
      upIn.accept = "image/*";
      upIn.style.display = "none";
      upIn.addEventListener("change", () => {
        const f = upIn.files && upIn.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const stopBusy = startBusyFeedback(btnUp, card, `Uploading ${f.name}…`);
          try {
            const res = await callApi("/api/v2_keyframe_render", {
              project: v2KfState.project,
              id: shot.id,
              prompt: ta.value.trim(),
              image_base64: reader.result,
            });
            _v2KfPictureMade(shot, res.image_url);
            renderV2KfScenesBar();
            renderV2KfGrid();
            if (res.reference_prompt && window.studioRefPrompt) window.studioRefPrompt.show(res.reference_prompt);
            setV2KfStatus(`✓ Uploaded custom keyframe "${f.name}" for ${shot.id} — writing its prompt from the picture.`);
          } catch (err) {
            setV2KfStatus("Upload failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        };
        reader.readAsDataURL(f);
      });

      const btnSavePrompt = document.createElement("button");
      btnSavePrompt.type = "button";
      btnSavePrompt.className = "btn btn--secondary v2-kf-save-prompt-btn";
      btnSavePrompt.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
      btnSavePrompt.textContent = "💾 Save Prompt";
      btnSavePrompt.title = `Save edited prompt for ${shot.id} without regenerating the image`;
      const markPromptDirty = () => {
        const isDirty = ta.value.trim() !== String(shot.prompt || "").trim();
        btnSavePrompt.textContent = isDirty ? "💾 Save Prompt •" : "💾 Save Prompt";
        btnSavePrompt.style.borderColor = isDirty ? "var(--c-tungsten)" : "";
        btnSavePrompt.style.color = isDirty ? "var(--c-tungsten-soft)" : "";
      };
      ta.addEventListener("input", () => {
        markPromptDirty();
        const dirty = ta.value.trim() !== String(shot.prompt || "").trim();
        v2KfSetDraft(v2KfState.project, shot.id, dirty ? ta.value : null);
      });
      markPromptDirty();
      btnSavePrompt.addEventListener("click", async () => {
        if (!v2KfState.project) return;
        const newPrompt = ta.value.trim();
        btnSavePrompt.disabled = true;
        btnSavePrompt.textContent = "⏳ Saving…";
        try {
          await callApi("/api/v2_keyframe_prompts_save", {
            project: v2KfState.project,
            prompts: { [shot.id]: newPrompt },
          });
          shot.prompt = newPrompt;
          shot.prompt_outdated = false;
          v2KfSetDraft(v2KfState.project, shot.id, null);
          btnSavePrompt.style.borderColor = "var(--c-ok)";
          btnSavePrompt.style.color = "var(--c-ok)";
          btnSavePrompt.textContent = "✓ Saved";
          setV2KfStatus(`✓ Saved prompt for ${shot.id} (no image re-rendered).`);
          setTimeout(() => {
            btnSavePrompt.disabled = false;
            markPromptDirty();
          }, 1400);
        } catch (err) {
          btnSavePrompt.disabled = false;
          markPromptDirty();
          setV2KfStatus(`Could not save prompt for ${shot.id}: ` + (err.message || err), true);
        }
      });

      const btnUp = document.createElement("button");
      btnUp.type = "button";
      btnUp.className = "btn btn--ghost";
      btnUp.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
      btnUp.textContent = "⬆ Upload";
      btnUp.disabled = Boolean(shot.locked);
      btnUp.addEventListener("click", () => upIn.click());

      // 🩹 Fix prompt: the prompt review's fix (one still moment, each character once), saved as this shot's prompt.
      const btnFix = document.createElement("button");
      btnFix.type = "button";
      btnFix.className = "btn btn--ghost v2-kf-fix-prompt-btn";
      btnFix.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
      btnFix.textContent = "🩹 Fix prompt";
      btnFix.title = `Rewrite ${shot.id}'s prompt as one still moment with each character once (movement becomes one held pose)`;
      btnFix.disabled = Boolean(shot.locked);
      btnFix.addEventListener("click", async () => {
        if (!v2KfState.project) return;
        btnFix.disabled = true;
        try {
          const res = await callApi("/api/v2_prompt_fix", {
            project: v2KfState.project, step: 18, shot: shot.id, prompt: ta.value.trim(),
          });
          if (!res.changed) {
            setV2KfStatus(`✓ ${shot.id}'s prompt is already one still moment with each character once.`);
          } else {
            ta.value = res.prompt;
            shot.prompt = res.prompt;
            shot.prompt_outdated = false;
            markPromptDirty();
            setV2KfStatus(`✓ Fixed ${shot.id}'s prompt (${(res.problems || []).length} problem(s)) and saved it as yours.`);
          }
        } catch (err) {
          setV2KfStatus(`Could not fix ${shot.id}'s prompt: ` + (err.message || err), true);
        } finally {
          btnFix.disabled = Boolean(shot.locked);
        }
      });

      row.appendChild(btnGen);
      row.appendChild(btnSavePrompt);
      row.appendChild(btnFix);
      attachPromptGenAndImportTools({
        container: row,
        textarea: ta,
        getProject: () => v2KfState.project,
        kind: "keyframe",
        getName: () => `${shot.id} (${sc.heading || ""})`,
        getShot: () => shot.id,
        setStatus: (t, isErr) => setV2KfStatus(t, !!isErr),
        compact: true,
      });
      row.appendChild(btnUp);

      // #3 Clone Prev Frame & Edit button (shown when a prior rendered shot or Scene Anchor exists and shot is unlocked)
      const cloneSourceId = shot.prev_rendered_id || (sc.anchor_shot_id && sc.anchor_shot_id !== shot.id ? sc.anchor_shot_id : "");
      let clonePanel = null;
      if (cloneSourceId && !shot.locked) {
        const btnClone = document.createElement("button");
        btnClone.type = "button";
        btnClone.className = "btn btn--ghost";
        btnClone.style.cssText = "padding:4px 8px;font-size:var(--text-xs);color:var(--c-blue)";
        btnClone.textContent = "📋 Clone Prev";
        btnClone.title = `Clone ${cloneSourceId} directly into ${shot.id} and apply a tight locked-camera edit (or copy frame for Canvas mask inpainting)`;
        btnClone.addEventListener("click", () => {
          if (clonePanel) clonePanel.style.display = clonePanel.style.display === "none" ? "flex" : "none";
        });
        row.appendChild(btnClone);

        clonePanel = document.createElement("div");
        clonePanel.className = "v2-kf-clone-panel";
        clonePanel.style.display = "none";
        const cHdr = document.createElement("div");
        cHdr.style.cssText = "font-size:11px;font-weight:700;color:var(--c-blue)";
        cHdr.textContent = `📋 Clone ${cloneSourceId} → ${shot.id} (Locked-Camera Background)`;
        const cIn = document.createElement("input");
        cIn.type = "text";
        cIn.value = [shot.action, shot.expression].filter(Boolean).join(". ");
        cIn.placeholder = "Describe ONLY what changes (e.g. Judah flops down beside Tommy)…";
        cIn.style.cssText = "width:100%;padding:5px 8px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
        const cBtns = document.createElement("div");
        cBtns.style.cssText = "display:flex;gap:6px;flex-wrap:wrap";
        const btnCloneApply = document.createElement("button");
        btnCloneApply.type = "button";
        btnCloneApply.className = "btn btn--primary";
        btnCloneApply.style.cssText = "padding:4px 9px;font-size:11px";
        btnCloneApply.textContent = "✨ Clone & Apply Action";
        btnCloneApply.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnCloneApply, card, `Cloning ${cloneSourceId} & applying action…`);
          try {
            const res = await callApi("/api/v2_keyframe_clone_edit", {
              project: v2KfState.project,
              id: shot.id,
              source_id: cloneSourceId,
              edit_instruction: cIn.value.trim(),
              prompt: ta.value.trim(),
              apply_edit: true,
              strength: 0.38,
              engine: _currentV2VisualEngine(),
            });
            _v2KfPictureMade(shot, res.image_url);
            renderV2KfScenesBar();
            renderV2KfGrid();
            setV2KfStatus(`✓ Cloned ${res.source_id} & applied locked-camera edit for ${shot.id} (strength ${res.strength_used}).`);
          } catch (err) {
            setV2KfStatus("Clone & edit failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        const btnCloneOnly = document.createElement("button");
        btnCloneOnly.type = "button";
        btnCloneOnly.className = "btn btn--secondary";
        btnCloneOnly.style.cssText = "padding:4px 9px;font-size:11px";
        btnCloneOnly.textContent = "📋 Copy Frame Only (for Canvas)";
        btnCloneOnly.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnCloneOnly, card, `Copying ${cloneSourceId}…`);
          try {
            const res = await callApi("/api/v2_keyframe_clone_edit", {
              project: v2KfState.project,
              id: shot.id,
              source_id: cloneSourceId,
              apply_edit: false,
            });
            _v2KfPictureMade(shot, res.image_url);
            renderV2KfScenesBar();
            renderV2KfGrid();
            setV2KfStatus(`✓ Copied ${res.source_id} into ${shot.id} — click 🎨 Mask Inpaint to edit only the changing region!`);
          } catch (err) {
            setV2KfStatus("Copy failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        cBtns.appendChild(btnCloneApply);
        cBtns.appendChild(btnCloneOnly);
        clonePanel.appendChild(cHdr);
        clonePanel.appendChild(cIn);
        clonePanel.appendChild(cBtns);
      }

      // #4 Camera-Angle Shift button (ComfyUI Qwen-Image-Edit `apps/angles` + free local Kontext/FLUX.2 fallback)
      const angleSourceAvail = Boolean(cloneSourceId || sc.has_set_plate);
      let anglePanel = null;
      if (angleSourceAvail && !shot.locked) {
        const btnAngle = document.createElement("button");
        btnAngle.type = "button";
        btnAngle.className = "btn btn--ghost";
        btnAngle.style.cssText = "padding:4px 8px;font-size:var(--text-xs);color:var(--c-violet)";
        btnAngle.textContent = "🎥 New Angle";
        btnAngle.title = "Generate a new camera angle of this scene's Anchor / Set Plate using ComfyUI Angles (Qwen-Image-Edit) or free local Kontext/FLUX.2";
        btnAngle.addEventListener("click", () => {
          if (anglePanel) anglePanel.style.display = anglePanel.style.display === "none" ? "flex" : "none";
        });
        row.appendChild(btnAngle);

        anglePanel = document.createElement("div");
        anglePanel.className = "v2-kf-angle-panel";
        anglePanel.style.display = "none";
        const aHdr = document.createElement("div");
        aHdr.style.cssText = "font-size:11px;font-weight:700;color:var(--c-violet)";
        aHdr.textContent = `🎥 Shift Camera Angle from ${cloneSourceId || "Step 13 Set Plate"}`;
        const aRow = document.createElement("div");
        aRow.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center";
        const aSel = document.createElement("select");
        aSel.style.cssText = "flex:1;min-width:140px;padding:4px 7px;background:var(--c-field);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
        [
          ["rotate_left_45", "↺ Rotate 45° Left"],
          ["rotate_right_45", "↻ Rotate 45° Right"],
          ["move_forward", "🔍 Move Forward (Closer)"],
          ["move_back", "🔭 Move Back (Wider)"],
          ["move_left", "⬅ Truck Left"],
          ["move_right", "➡ Truck Right"],
          ["move_up", "⬆ Crane Up"],
          ["move_down", "⬇ Crane Down"],
          ["low_angle", "📐 Low Angle"],
          ["top_down", "🦅 Top-Down View"],
        ].forEach(([val, lbl]) => {
          const opt = document.createElement("option");
          opt.value = val;
          opt.textContent = lbl;
          aSel.appendChild(opt);
        });
        const btnRunAngle = document.createElement("button");
        btnRunAngle.type = "button";
        btnRunAngle.className = "btn btn--primary";
        btnRunAngle.style.cssText = "padding:4px 10px;font-size:11px";
        btnRunAngle.textContent = "✨ Render Angle";
        btnRunAngle.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnRunAngle, card, `Generating ${aSel.options[aSel.selectedIndex].textContent} for ${shot.id}…`);
          try {
            const res = await callApi("/api/v2_keyframe_angle_shift", {
              project: v2KfState.project,
              id: shot.id,
              source_id: cloneSourceId,
              move: aSel.value,
              details: ta.value.trim(),
              engine: _currentV2VisualEngine(),
            });
            _v2KfPictureMade(shot, res.image_url);
            renderV2KfScenesBar();
            renderV2KfGrid();
            setV2KfStatus(`✓ Rendered ${res.move_label} for ${shot.id} from ${res.source} (${res.model}).`);
          } catch (err) {
            setV2KfStatus("Camera angle shift failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        aRow.appendChild(aSel);
        aRow.appendChild(btnRunAngle);
        anglePanel.appendChild(aHdr);
        anglePanel.appendChild(aRow);
      }

      if (shot.has_image) {
        // #2 Pin as Scene Anchor button
        const btnAnchor = document.createElement("button");
        btnAnchor.type = "button";
        btnAnchor.className = "btn " + (shot.is_anchor ? "btn--secondary" : "btn--ghost");
        btnAnchor.style.cssText = "padding:4px 8px;font-size:var(--text-xs);" + (shot.is_anchor ? "border-color:#38bdf8;color:#bae6fd" : "color:#94a3b8");
        btnAnchor.textContent = shot.is_anchor ? "📍 Anchor ✓" : "📍 Set Anchor";
        btnAnchor.title = shot.is_anchor
          ? `Pinned as ${sc.id}'s Scene Master Anchor (click to unpin)`
          : `Pin ${shot.id} as ${sc.id}'s Scene Master Anchor so all other shots in ${sc.id} match this room & lighting`;
        btnAnchor.addEventListener("click", async () => {
          const nextAnchor = shot.is_anchor ? "" : shot.id;
          try {
            await callApi("/api/v2_keyframe_anchor", {
              project: v2KfState.project,
              scene: sc.id,
              shot_id: nextAnchor,
            });
            sc.anchor_shot_id = nextAnchor;
            (sc.shots || []).forEach(s => { s.is_anchor = Boolean(nextAnchor && s.id === nextAnchor); });
            renderV2KfGrid();
            setV2KfStatus(nextAnchor ? `📍 Pinned ${nextAnchor} as Scene Anchor for ${sc.id} — subsequent shots will lock to it.` : `Cleared Scene Anchor for ${sc.id}.`);
          } catch (err) {
            setV2KfStatus("Could not update Scene Anchor: " + (err.message || err), true);
          }
        });
        row.appendChild(btnAnchor);

        // #4 Direct Mask Inpaint in Canvas Studio
        const btnCanvas = document.createElement("button");
        btnCanvas.type = "button";
        btnCanvas.className = "btn btn--ghost";
        btnCanvas.style.cssText = "padding:4px 8px;font-size:var(--text-xs);color:var(--c-blue)";
        btnCanvas.textContent = "🎨 Mask Inpaint";
        btnCanvas.title = `Open ${shot.id} in Canvas Studio to paint a mask over ONLY the changing region (100% pixel-identical background)`;
        btnCanvas.addEventListener("click", () => {
          const wbCompareBtn = document.querySelector('#workbenchDropdown .wb-tab-btn[data-target="panel-compare"]');
          if (wbCompareBtn) wbCompareBtn.click();
          else if (typeof window.activateWorkspaceTab === "function") window.activateWorkspaceTab("canvas-compare", true);
          setTimeout(() => {
            if (typeof window.openKeyframeInCanvasStudio === "function") {
              window.openKeyframeInCanvasStudio({
                project: v2KfState.project,
                shotId: shot.id,
                imageUrl: shot.image_url,
                prompt: [shot.action, shot.expression].filter(Boolean).join(". ") || ta.value.trim(),
                engine: _currentV2VisualEngine(),
              });
            }
          }, 80);
        });
        row.appendChild(btnCanvas);

        const btnLock = document.createElement("button");
        btnLock.type = "button";
        btnLock.className = "btn " + (shot.locked ? "btn--primary" : "btn--ghost");
        btnLock.style.cssText = "padding:4px 8px;font-size:var(--text-xs)";
        btnLock.textContent = shot.locked ? "🔓 Unlock" : "🔒 Lock";
        btnLock.title = shot.locked ? `Unlock ${shot.id} so it can be re-rolled or deleted` : `Lock ${shot.id} to prevent accidental overwrite or deletion`;
        btnLock.addEventListener("click", async () => {
          const nextLock = !shot.locked;
          const stopBusy = nextLock ? startBusyFeedback(btnLock, card, `Locking ${shot.id} & cascading modifications into prompt…`) : () => {};
          try {
            const boxEdits = [...card.querySelectorAll(".v2-kf-mod-input")]
              .map(inp => (inp.value || "").trim())
              .filter(Boolean);
            const res = await callApi("/api/v2_keyframe_lock", {
              project: v2KfState.project,
              id: shot.id,
              locked: nextLock,
              prompt: ta.value.trim(),
              edits: boxEdits,
            });
            shot.locked = nextLock;
            if (res.updated_prompt) {
              shot.prompt = res.updated_prompt;
            }
            if (nextLock) {
              shot.pending_edits = [];
            }
            renderV2KfGrid();
            setV2KfStatus(
              nextLock
                ? (res.updated_prompt ? `🔒 Locked ${shot.id}, updated prompt from cascade, and cleared modification boxes!` : `🔒 Locked keyframe ${shot.id}.`)
                : `🔓 Unlocked keyframe ${shot.id}.`
            );
          } catch (err) {
            setV2KfStatus("Lock toggle failed: " + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        row.appendChild(btnLock);

        if (!shot.locked) {
          const btnDel = document.createElement("button");
          btnDel.type = "button";
          btnDel.className = "btn btn--ghost";
          btnDel.style.cssText = "padding:4px 8px;font-size:var(--text-xs);color:var(--c-red)";
          btnDel.textContent = "🗑️";
          btnDel.title = `Delete keyframe ${shot.id} so it cannot be used as a reference`;
          btnDel.addEventListener("click", async () => {
            const ok = await showInstallApprovalModal(
              `Delete keyframe ${shot.id}?`,
              `This removes the generated image for ${shot.id} so it will NOT be used as a continuity reference for subsequent shots.\n\nClick OK to delete, or Cancel to keep it.`
            );
            if (!ok) return;
            try {
              await callApi("/api/v2_keyframe_delete", { project: v2KfState.project, id: shot.id });
              if (shot.has_image) v2KfState.rendered_shots = Math.max(0, v2KfState.rendered_shots - 1);
              shot.has_image = false;
              shot.image_url = "";
              renderV2KfScenesBar();
              renderV2KfGrid();
              setV2KfStatus(`✓ Deleted keyframe ${shot.id}.`);
            } catch (err) {
              setV2KfStatus("Delete failed: " + (err.message || err), true);
            }
          });
          row.appendChild(btnDel);
        }
      }

      row.appendChild(upIn);
      card.appendChild(row);
      if (clonePanel) card.appendChild(clonePanel);
      mountRefPrompt(card, 18, shot.id, ta);
      if (anglePanel) card.appendChild(anglePanel);

      // Separate Cascading Modification Boxes (clears automatically when 🔒 Lock is pushed)
      if (shot.has_image && !shot.locked) {
        const modBox = document.createElement("div");
        modBox.style.cssText = "margin-top:8px;padding:8px;background:var(--c-sunk);border:1px solid var(--c-line-soft);border-radius:6px;display:flex;flex-direction:column;gap:6px;";

        const modHdr = document.createElement("div");
        modHdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px;";
        const modTitle = document.createElement("span");
        modTitle.style.cssText = "font-size:11px;font-weight:700;color:var(--c-tungsten-soft);";
        modTitle.textContent = "✏️ Modification Cascade (clears on Lock)";
        const btnAddMod = document.createElement("button");
        btnAddMod.type = "button";
        btnAddMod.className = "btn btn--ghost";
        btnAddMod.style.cssText = "padding:2px 7px;font-size:11px;";
        btnAddMod.textContent = "+ Add Box";
        modHdr.appendChild(modTitle);
        modHdr.appendChild(btnAddMod);
        modBox.appendChild(modHdr);

        const modList = document.createElement("div");
        modList.style.cssText = "display:flex;flex-direction:column;gap:5px;";

        const syncLocalEdits = () => {
          shot.pending_edits = [...modList.querySelectorAll(".v2-kf-mod-input")].map(i => i.value);
        };

        const addModRow = (val = "") => {
          const r = document.createElement("div");
          r.style.cssText = "display:flex;gap:5px;align-items:center;";
          const idxTag = document.createElement("span");
          idxTag.style.cssText = "font-size:10px;color:var(--c-muted);min-width:16px;";
          idxTag.textContent = `${modList.children.length + 1}.`;
          const inp = document.createElement("input");
          inp.type = "text";
          inp.className = "v2-kf-mod-input";
          inp.value = val;
          inp.placeholder = "Describe one tweak (e.g. move tail onto rug, warm light)…";
          inp.style.cssText = "flex:1;min-width:0;padding:5px 7px;background:var(--c-field);color:var(--c-tungsten-soft);border:1px solid var(--c-faint);border-radius:4px;font-size:11px;box-sizing:border-box;";
          inp.addEventListener("input", syncLocalEdits);
          const bRm = document.createElement("button");
          bRm.type = "button";
          bRm.className = "btn btn--ghost";
          bRm.style.cssText = "padding:2px 6px;font-size:11px;color:var(--c-red);";
          bRm.textContent = "✕";
          bRm.addEventListener("click", () => {
            r.remove();
            [...modList.children].forEach((rowEl, i) => {
              const tag = rowEl.querySelector("span");
              if (tag) tag.textContent = `${i + 1}.`;
            });
            syncLocalEdits();
          });
          r.appendChild(idxTag);
          r.appendChild(inp);
          r.appendChild(bRm);
          modList.appendChild(r);
        };

        const initEdits = (Array.isArray(shot.pending_edits) && shot.pending_edits.length) ? shot.pending_edits : [""];
        initEdits.forEach(txt => addModRow(txt));
        btnAddMod.addEventListener("click", () => addModRow(""));
        modBox.appendChild(modList);

        const modFoot = document.createElement("div");
        modFoot.style.cssText = "display:flex;justify-content:flex-end;gap:6px;";
        const btnApplyCascade = document.createElement("button");
        btnApplyCascade.type = "button";
        btnApplyCascade.className = "btn btn--secondary";
        btnApplyCascade.style.cssText = "padding:4px 10px;font-size:11px;";
        btnApplyCascade.textContent = "✨ Apply Modifications";
        btnApplyCascade.addEventListener("click", async () => {
          const edits = [...modList.querySelectorAll(".v2-kf-mod-input")]
            .map(i => (i.value || "").trim())
            .filter(Boolean);
          if (!edits.length) {
            const first = modList.querySelector(".v2-kf-mod-input");
            if (first) first.focus();
            return;
          }
          const stopBusy = startBusyFeedback(btnApplyCascade, card, `Applying ${edits.length} modification(s) to ${shot.id}…`);
          setV2KfStatus(`Applying ${edits.length} cascaded modification(s) to ${shot.id}…`);
          try {
            const res = await callApi("/api/v2_keyframe_edit", {
              project: v2KfState.project,
              id: shot.id,
              edits,
              prompt: ta.value.trim(),
              engine: _currentV2VisualEngine(),
            });
            _v2KfPictureMade(shot, res.image_url);
            shot.pending_edits = res.pending_edits || edits;
            if (res.physics_passed === false && res.physics_issues && res.physics_issues.length) {
              shot.needs_attention = true;
              shot.attention_reason = "Physics QA flagged: " + res.physics_issues.join("; ");
            } else {
              shot.needs_attention = false;
              shot.attention_reason = "";
            }
            renderV2KfGrid();
            setV2KfStatus(`✓ Applied ${edits.length} modification(s) to ${shot.id}. Click 🔒 Lock when happy to update the prompt & clear boxes.`);
          } catch (err) {
            setV2KfStatus(`Modify ${shot.id} failed: ` + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        modFoot.appendChild(btnApplyCascade);
        modBox.appendChild(modFoot);
        card.appendChild(modBox);
      }

      // Two-Pass "2D Meets Realism" Hybrid Controls (Pass 1 Live Plate w/ Gaps -> Pass 2 Bring 2D Cast In)
      if (!shot.locked) {
        const hybDet = document.createElement("details");
        hybDet.style.cssText = "margin-top:8px;padding:6px 8px;background:var(--c-sunk);border:1px solid color-mix(in srgb, var(--c-tungsten) 32%, transparent);border-radius:6px;";
        if ((v2KfState.hybrid_mode && v2KfState.hybrid_mode.enabled) || shot.has_pass1) {
          hybDet.open = true;
        }
        const hybSum = document.createElement("summary");
        hybSum.style.cssText = "cursor:pointer;font-size:11px;font-weight:700;color:var(--c-tungsten-soft);";
        hybSum.textContent = shot.has_pass1
          ? "🎭 Two-Pass Hybrid (✓ Pass 1 Ready → Bring 2D Cast In)"
          : "🎭 Two-Pass 2D-Meets-Realism (Pass 1 Gaps → Pass 2 2D Cast)";
        hybDet.appendChild(hybSum);

        const gapIn = document.createElement("input");
        gapIn.type = "text";
        gapIn.placeholder = "Empty space / 2D placement (e.g. Bear in empty chair on right, Otter on table foreground)";
        gapIn.style.cssText = "width:100%;margin-top:6px;padding:5px 7px;background:var(--c-field);color:var(--c-text);border:1px solid var(--c-line);border-radius:4px;font-size:11px;";
        hybDet.appendChild(gapIn);

        const sheetChecks = [];
        if (Array.isArray(v2KfState.cast_sheets) && v2KfState.cast_sheets.length) {
          const csWrap = document.createElement("div");
          csWrap.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;";
          v2KfState.cast_sheets.forEach(cs => {
            const lb = document.createElement("label");
            lb.style.cssText = "display:inline-flex;align-items:center;gap:4px;font-size:10px;color:var(--c-blue);background:var(--c-field);border:1px solid var(--c-line);border-radius:4px;padding:2px 6px;cursor:pointer;";
            const ck = document.createElement("input");
            ck.type = "checkbox";
            ck.value = cs.rel_book;
            if ((shot.characters || []).some(cn => cn.toLowerCase() === cs.name.toLowerCase())) ck.checked = true;
            lb.appendChild(ck);
            lb.appendChild(document.createTextNode(`${cs.name} (${cs.kind})`));
            csWrap.appendChild(lb);
            sheetChecks.push(ck);
          });
          hybDet.appendChild(csWrap);
        }

        const hybBtns = document.createElement("div");
        hybBtns.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;";
        const btnP1 = document.createElement("button");
        btnP1.type = "button";
        btnP1.className = "btn btn--secondary";
        btnP1.style.cssText = "flex:1;padding:4px 8px;font-size:11px;";
        btnP1.textContent = shot.has_pass1 ? "↺ Redo Pass 1 (Gaps)" : "1️⃣ Pass 1: Live Plate w/ Gaps";
        btnP1.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnP1, card, `Pass 1 live plate for ${shot.id}…`);
          setV2KfStatus(`Rendering Pass 1 Live-Action Plate (with reserved 2D gaps) for ${shot.id}…`);
          try {
            const res = await callApi("/api/v2_keyframe_hybrid_pass", {
              project: v2KfState.project,
              id: shot.id,
              pass_num: 1,
              prompt: ta.value.trim(),
              gap_notes: gapIn.value.trim(),
              engine: _currentV2VisualEngine(),
            });
            shot.has_pass1 = true;
            shot.pass1_url = res.pass1_url + "?t=" + Date.now();
            renderV2KfGrid();
            setV2KfStatus(`✓ Pass 1 Live Plate saved for ${shot.id}. Now click "2️⃣ Pass 2: Bring 2D Cast In"!`);
          } catch (err) {
            setV2KfStatus(`Pass 1 failed for ${shot.id}: ` + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });

        const btnP2 = document.createElement("button");
        btnP2.type = "button";
        btnP2.className = "btn btn--primary";
        btnP2.style.cssText = "flex:1;padding:4px 8px;font-size:11px;";
        btnP2.textContent = "2️⃣ Pass 2: Bring 2D Cast In";
        btnP2.disabled = !shot.has_pass1;
        btnP2.title = shot.has_pass1 ? "Composite checked 2D character sheets into Pass 1's empty gaps" : "Run Pass 1 first to lock the live-action plate";
        btnP2.addEventListener("click", async () => {
          const pickedSheets = sheetChecks.filter(c => c.checked).map(c => c.value);
          const stopBusy = startBusyFeedback(btnP2, card, `Pass 2 bringing 2D cast into ${shot.id}…`);
          setV2KfStatus(`Pass 2: Locking Pass 1 & compositing ${pickedSheets.length} 2D character sheet(s) into ${shot.id}…`);
          try {
            const res = await callApi("/api/v2_keyframe_hybrid_pass", {
              project: v2KfState.project,
              id: shot.id,
              pass_num: 2,
              prompt: ta.value.trim(),
              placement_notes: gapIn.value.trim(),
              cartoon_refs: pickedSheets,
              engine: _currentV2VisualEngine(),
            });
            _v2KfPictureMade(shot, res.image_url);
            renderV2KfScenesBar();
            renderV2KfGrid();
            setV2KfStatus(`✓ Pass 2 Hybrid composite rendered for ${shot.id} (${res.model || "local"}) — use 👁️ toggle for Before/After reveal!`);
          } catch (err) {
            setV2KfStatus(`Pass 2 failed for ${shot.id}: ` + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });

        hybBtns.appendChild(btnP1);
        hybBtns.appendChild(btnP2);
        hybDet.appendChild(hybBtns);
        card.appendChild(hybDet);
      }

      attachInlineDebugPane({
        card,
        mediaUrl: "/api/v2_keyframe_render",
        promptTextarea: ta,
        getBody: () => ({
          project: v2KfState.project,
          shot_id: shot.id,
          prompt: ta.value.trim(),
          engine: _currentV2VisualEngine(),
        }),
        onReload: () => loadV2Keyframes(),
      });
      grid.appendChild(card);
    });

    window.scrollTo({ top: savedY, behavior: "instant" });
    requestAnimationFrame(() => {
      window.scrollTo({ top: savedY, behavior: "instant" });
      grid.style.minHeight = "";
    });
  }

  const v2KfDismissedSetPopupFor = new Set();

  function updateV2KfMissingSetsWarning(slug, setPlatesCount, missingList) {
    const banner = $("v2KfMissingSetsBanner");
    const modal = $("v2KfMissingSetsModal");
    const listEl = $("v2KfMissingSetsList");
    const missing = Array.isArray(missingList) ? missingList : [];
    const totalPlates = Number(setPlatesCount || 0);

    if (banner) {
      if (totalPlates === 0 || missing.length > 0) {
        banner.style.display = "flex";
        banner.textContent = "";
        const txt = document.createElement("span");
        txt.textContent = totalPlates === 0
          ? `⚠️ No Step 13 set plates rendered yet (${missing.length} location(s) need plates) — backgrounds may drift between shots until Step 13 set plates are generated.`
          : `⚠️ ${missing.length} location(s) still lack Step 13 set plates: ${missing.slice(0, 4).join(", ")}${missing.length > 4 ? "…" : ""}`;
        const goBtn = document.createElement("button");
        goBtn.type = "button";
        goBtn.className = "btn btn--primary";
        goBtn.style.cssText = "padding:4px 10px;font-size:11px;white-space:nowrap";
        goBtn.textContent = "🏛 Go to Step 13";
        goBtn.addEventListener("click", () => activateStep(13));
        banner.appendChild(txt);
        banner.appendChild(goBtn);
      } else {
        banner.style.display = "none";
      }
    }

    // Pop up the modal dialog whenever entering Step 18 with ZERO Step 13 set plates
    if (modal && currentStep === 18 && totalPlates === 0 && !v2KfDismissedSetPopupFor.has(slug)) {
      if (listEl) {
        listEl.textContent = "";
        missing.slice(0, 10).forEach(locName => {
          const sp = document.createElement("span");
          sp.textContent = `🏛 ${locName}`;
          listEl.appendChild(sp);
        });
      }
      modal.style.display = "flex";
    }
  }

  // "✎ Characters" on a Step 18 card: who is in this shot, ticked by the user. Saved in the shot list (Step 14), and
  // from then on no check of Studio's changes it; "Use Studio's choice" gives it back.
  function v2KfCastEditor(sc, shot) {
    const inShot = Array.isArray(shot.characters) ? shot.characters : [];
    const names = [...new Set([...(v2KfState.cast_names || []), ...inShot])];
    const panelId = `v2KfCast_${shot.id}`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "v2-kf-ref-chip v2-kf-ref-chip--set v2-kf-cast-edit";
    button.textContent = shot.cast_by_user ? "✎ Characters (your choice)" : "✎ Characters";
    button.title = "Choose who is in this shot";
    button.style.cursor = "pointer";
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", panelId);
    const panel = document.createElement("fieldset");
    panel.id = panelId;
    panel.className = "v2-kf-cast-panel";
    panel.hidden = true;
    panel.style.cssText = "margin:4px 0;padding:8px;border:1px solid var(--c-line);border-radius:6px;min-width:0;font-size:11px;color:var(--c-text)";
    const legend = document.createElement("legend");
    legend.textContent = `Who is in ${shot.id}?`;
    panel.appendChild(legend);
    const boxes = names.map(name => {
      const label = document.createElement("label");
      label.style.cssText = "display:flex;align-items:center;gap:6px;padding:2px 0;overflow-wrap:anywhere";
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = name;
      box.checked = inShot.some(c => c.toLowerCase() === name.toLowerCase());
      label.append(box, name);
      panel.appendChild(label);
      return box;
    });
    if (!names.length) panel.append("There are no characters yet. Add them in Step 11.");
    const row = document.createElement("div");
    row.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;margin-top:6px";
    const save = async (cast) => {
      const slug = v2KfState.project;
      const buttons = [...row.querySelectorAll("button")];
      buttons.forEach(b => { b.disabled = true; });
      try {
        await callApi("/api/shot_edit", { project: slug, scene: sc.id, n: Number(shot.n), action: "edit", fields: { cast } });
        await loadV2Keyframes();
        const now = v2KfState.scenes.flatMap(s => s.shots || []).find(s => s.id === shot.id) || {};
        const who = (now.characters || []).join(", ") || "nobody";
        setV2KfStatus(`✓ ${shot.id} now has: ${who}. ` + (now.locked ? "Its prompt is locked: unlock it to update it."
          : now.prompt_outdated ? "You edited its prompt, so it was kept: click 🔄 Sync Prompt to use the new characters."
            : "Its prompt is updated: generate the picture again."));
      } catch (err) {
        buttons.forEach(b => { b.disabled = false; });
        setV2KfStatus("Could not change the characters: " + (err.message || err), true);
      }
    };
    const add = (text, cls, onClick) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn " + cls;
      b.style.cssText = "padding:3px 9px;font-size:11px";
      b.textContent = text;
      b.addEventListener("click", onClick);
      row.appendChild(b);
    };
    if (names.length) add("Save characters", "btn--primary", () => save(boxes.filter(b => b.checked).map(b => b.value)));
    if (shot.cast_by_user) add("Use Studio's choice", "btn--ghost", () => save(null));
    panel.appendChild(row);
    button.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      button.setAttribute("aria-expanded", String(!panel.hidden));
    });
    return { button, panel };
  }

  // Which Step 13 set the shot plays in: the one of the scene heading, or the user's own pick for this shot or the scene.
  function v2KfSetRow(sc, shot) {
    const sets = v2KfState.set_choices || [];
    if (!sets.length) return null;
    const row = document.createElement("div");
    row.className = "v2-kf-set";
    row.style.cssText = "display:grid;grid-template-columns:minmax(0,1fr);gap:4px;margin:4px 0;font-size:11px;color:var(--c-text)";
    const label = document.createElement("label");
    label.style.cssText = "display:flex;flex-direction:column;gap:2px;min-width:0";
    label.append("Set");
    const sel = document.createElement("select");
    sel.dataset.setName = shot.id;
    sel.style.cssText = "width:100%;min-width:0;padding:3px 5px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
    [["", `From the scene heading (${sc.set_label || "no set found"})`], ...sets.map(s => [s.id, s.label])]
      .forEach(([v, t]) => sel.add(new Option(t, v)));
    sel.value = shot.set_name || "";
    label.appendChild(sel);
    const all = document.createElement("button");
    all.type = "button";
    all.className = "btn btn--secondary";
    all.style.cssText = "font-size:11px;padding:3px 8px;justify-self:start";
    all.textContent = "Use this set for the whole scene";
    all.title = `Give every shot of ${sc.id} the set shown here`;
    all.hidden = (sc.shots || []).every(s => (s.set_name || "") === sel.value);
    const send = async (body, done) => {
      sel.disabled = all.disabled = true;
      try {
        await callApi("/api/shot_edit", { project: v2KfState.project, scene: sc.id, n: Number(shot.n), ...body });
        await loadV2Keyframes();
        setV2KfStatus(done);
      } catch (err) {
        sel.disabled = all.disabled = false;
        sel.value = shot.set_name || "";
        setV2KfStatus("Could not change the set: " + (err.message || err), true);
      }
    };
    const words = () => sel.selectedOptions[0].textContent;
    const next = "Click Sync Prompt if the card shows it, then generate the picture again.";
    sel.addEventListener("change", () => send({ action: "edit", fields: { set_name: sel.value } }, `✓ ${shot.id}, set: ${words()}. ${next}`));
    all.addEventListener("click", () => send({ action: "scene_set", set_name: sel.value }, `✓ Every shot of ${sc.id}, set: ${words()}. ${next}`));
    row.append(label, all);
    return row;
  }

  // Where the camera is in the set, and where it ends for a pan or a zoom: the set's finished views from Step 13.
  function v2KfSetViewRow(sc, shot) {
    const sv = shot.set_view || {};
    if (!shot.set_ref_url) return null;
    const row = document.createElement("div");
    row.className = "v2-kf-set-view";
    row.style.cssText = "display:grid;grid-template-columns:minmax(0,1fr);gap:6px;margin:4px 0;font-size:11px;color:var(--c-text)";
    if (!(sv.options || []).length) {
      row.style.display = "block";
      row.style.color = "var(--c-muted)";
      row.textContent = "🎥 One view of this set. For others, click Make Camera Angles on its card in Step 13.";
      return row;
    }
    const list = (text, key, first, value) => {
      const label = document.createElement("label");
      label.style.cssText = "display:flex;flex-direction:column;gap:2px;min-width:0";
      label.append(text);
      const sel = document.createElement("select");
      sel.dataset.setView = key;
      sel.style.cssText = "width:100%;min-width:0;padding:3px 5px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
      [["", first], ["main", "Main view"], ...sv.options.map(o => [o.id, o.label])].forEach(([v, t]) => sel.add(new Option(t, v)));
      sel.value = value;
      sel.addEventListener("change", async () => {
        sel.disabled = true;
        const words = sel.selectedOptions[0].textContent;
        try {
          await callApi("/api/shot_edit", { project: v2KfState.project, scene: sc.id, n: Number(shot.n), action: "edit", fields: { [key]: sel.value } });
          await loadV2Keyframes();
          setV2KfStatus(`✓ ${shot.id}, ${text.toLowerCase()}: ${words}. Generate the picture again to use it.`
            + (key === "set_view_end" && sel.value && !v2KfState.end_views_used ? " The end view is used only when Step 19's video model is Wan2GP." : ""));
        } catch (err) {
          sel.disabled = false;
          sel.value = value;
          setV2KfStatus("Could not change the set view: " + (err.message || err), true);
        }
      });
      label.appendChild(sel);
      row.appendChild(label);
    };
    list("Set view", "set_view", sv.by === "user" ? "Automatic" : `Automatic (${sv.label || "Main view"})`, sv.by === "user" ? sv.id : "");
    list("Camera ends on", "set_view_end", "Same view", sv.end || "");
    return row;
  }

  async function loadV2Keyframes() {
    const selProj = $("proj");
    const slug = selProj ? (selProj.value || "").trim() : "";
    const summary = $("v2KfSummary");
    const grid = $("v2KfGrid");
    if (!grid) return;
    if (!slug) {
      if (summary) summary.textContent = "Select a book in Step 01 first.";
      grid.innerHTML = "";
      if (window.StudioCentre) window.StudioCentre.contactSheet($("v2KfContact"), []);
      return;
    }
    if (summary) summary.textContent = "Loading scenes & shots…";
    try {
      const asked = Date.now();
      let data = await callApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
      if ((v2KfState.pictureMadeAt || 0) >= asked) {                    // a picture was finished meanwhile: this list is too old
        data = await callApi(`/api/v2_keyframes?project=${encodeURIComponent(slug)}`);
      }
      v2KfState.project = slug;
      v2KfState.scenes = data.scenes || [];
      v2KfState.look = data.look || "";
      v2KfState.hybrid_mode = data.hybrid_mode || {};
      v2KfState.cast_sheets = data.cast_sheets || [];
      v2KfState.cast_names = data.cast_names || [];
      v2KfState.end_views_used = Boolean(data.end_views_used);
      v2KfState.set_choices = data.set_choices || [];
      v2KfState.set_plates_count = Number(data.set_plates_count || 0);
      v2KfState.missing_set_plates = data.missing_set_plates || [];
      v2KfState.total_shots = data.total_shots || 0;
      v2KfState.rendered_shots = data.rendered_shots || 0;
      v2KfState.model_choices = data.model_choices || null;
      fillV2KfEditModel(slug, v2KfState.model_choices);
      if (!v2KfState.activeSceneId || !v2KfState.scenes.some(s => s.id === v2KfState.activeSceneId)) {
        v2KfState.activeSceneId = (v2KfState.scenes[0] && v2KfState.scenes[0].id) || "";
      }
      renderV2KfScenesBar();
      renderV2KfGrid();
      updateV2KfMissingSetsWarning(slug, v2KfState.set_plates_count, v2KfState.missing_set_plates);
    } catch (e) {
      setV2KfStatus("Could not load keyframes: " + (e.message || e), true);
    }
  }

  let v2LocalModelsPollTimer = null;

  async function loadV2LocalConsistencyPanel(stepNum = 18, targetBox = null, showAll = false) {
    const step = Number(stepNum || 18);
    const box = targetBox || $("v2KfLocalModelsBox");
    if (!box || box.style.display === "none") return;
    const slug = ($("proj")?.value || activeProject || "").trim();
    try {
      const qs = slug ? `?project=${encodeURIComponent(slug)}` : "";
      const st = await callApi(`/api/v2_local_consistency_status${qs}`);
      const activeModel = (st.step_models && st.step_models[String(step)]) || "auto";
      box.textContent = "";

      const hdr = document.createElement("div");
      hdr.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap";
      const hTitle = document.createElement("strong");
      hTitle.style.cssText = "font-size:12.5px;color:var(--c-ok)";
      hTitle.textContent = `🆓 Free Local Engines — Step ${String(step).padStart(2, "0")} Default: ${activeModel}`;
      const hdrBtns = document.createElement("div");
      hdrBtns.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap";
      const btnRef = document.createElement("button");
      btnRef.type = "button";
      btnRef.className = "btn btn--ghost";
      btnRef.style.cssText = "padding:3px 8px;font-size:11px";
      btnRef.textContent = "↻ Refresh Status";
      btnRef.addEventListener("click", () => loadV2LocalConsistencyPanel(step, box, showAll));
      hdrBtns.appendChild(btnRef);
      hdr.appendChild(hTitle);
      hdr.appendChild(hdrBtns);
      box.appendChild(hdr);

      const grid = document.createElement("div");
      grid.className = "v2-kf-local-grid";

      const makeSelectBtn = (modelId, ready) => {
        const isSelected = activeModel === modelId;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn " + (isSelected ? "btn--primary" : "btn--secondary");
        btn.style.cssText = "margin-top:6px;padding:4px 8px;font-size:11px;width:100%";
        btn.textContent = isSelected ? `✓ Default for Step ${String(step).padStart(2, "0")}` : `Use as Step ${String(step).padStart(2, "0")} Default`;
        btn.disabled = isSelected || !ready;
        btn.addEventListener("click", async () => {
          const curSlug = ($("proj")?.value || activeProject || "").trim();
          if (!curSlug) { alert("Pick or save a book in Step 01 first."); return; }
          btn.disabled = true;
          btn.textContent = "Saving default…";
          try {
            await callApi("/api/v2_step_models", { project: curSlug, step: String(step), model_id: modelId });
            if (step === 19 && $("v2LocalVideoEngine")) {
              $("v2LocalVideoEngine").value = modelId;
            }
            await loadV2LocalConsistencyPanel(step, box, showAll);
            refreshV2StepHardwareBar(step, true);
          } catch (err) {
            alert("Could not save step model default: " + (err.message || err));
            btn.disabled = false;
          }
        });
        return btn;
      };

      const makeAutoCard = () => {
        const ac = document.createElement("div");
        ac.className = "v2-kf-local-card" + (activeModel === "auto" ? " is-ready" : "");
        ac.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <strong style="color:var(--c-strong)">✨ Auto (Smart Default)</strong>
            <span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;background:color-mix(in srgb, var(--c-ok) 20%, transparent);color:var(--c-ok)">✓ Ready</span>
          </div>
          <div style="font-size:10.5px;color:var(--c-muted);line-height:1.35">Automatically picks the best installed local engine for this step.</div>`;
        ac.appendChild(makeSelectBtn("auto", true));
        return ac;
      };

      const makePackCard = (pk) => {
        const pc = document.createElement("div");
        pc.className = "v2-kf-local-card" + (pk.ready && activeModel === pk.id ? " is-ready" : "");
        pc.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <strong style="color:var(--c-strong)">${escapeHtml(pk.label || pk.pack_id)}</strong>
            <span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;${pk.ready ? "background:rgba(16,185,129,0.2);color:#6ee7b7" : "background:rgba(245,158,11,0.18);color:#fde68a"}">${pk.ready ? "✓ Ready" : `${pk.missing_gb} GB`}</span>
          </div>
          <div style="font-size:10.5px;color:var(--c-muted);line-height:1.35">${escapeHtml(pk.summary || "")}</div>`;
        if (!pk.ready) {
          const pBtn = document.createElement("button");
          pBtn.type = "button";
          pBtn.className = "btn btn--secondary";
          pBtn.style.cssText = "margin-top:6px;padding:4px 8px;font-size:11px;width:100%";
          pBtn.textContent = `⬇ Install ${pk.pack_id} (${pk.missing_gb} GB)`;
          pBtn.addEventListener("click", async () => {
            pBtn.disabled = true;
            pBtn.textContent = "Installing pack…";
            try {
              const st = await callApi(`/api/packs/${encodeURIComponent(pk.pack_id)}/download`, {});
              if (st && st.started === false) throw new Error(st.message || "another model download is running");
              const done = await waitForPack(pk.pack_id, job => {
                pBtn.textContent = `Downloading… ${Number(job.done_gb || 0).toFixed(1)} of ${Number(job.total_gb || 0).toFixed(1)} GB`;
              });
              if (!done) throw new Error("the download stopped before every file was in (see Models → Packs); press Install to resume");
              loadV2LocalConsistencyPanel(step, box, showAll);
            } catch (err) {
              pBtn.disabled = false;
              pBtn.textContent = `⬇ Install ${pk.pack_id}`;
              alert("Pack install failed: " + (err.message || err));
            }
          });
          pc.appendChild(pBtn);
        } else {
          pc.appendChild(makeSelectBtn(pk.id, true));
        }
        return pc;
      };

      let anyDownloading = false;
      const allCards = [];
      if (step === 19) {
        (st.video_models || []).forEach(vm => {
          if (vm.pack_id) {
            allCards.push(makePackCard(vm));
            return;
          }
          const vc = document.createElement("div");
          vc.className = "v2-kf-local-card" + (activeModel === vm.id ? " is-ready" : "");
          vc.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
              <strong style="color:var(--c-strong)">${escapeHtml(vm.label || vm.id)}</strong>
              <span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;${vm.ready ? "background:rgba(16,185,129,0.2);color:#6ee7b7" : "background:rgba(245,158,11,0.18);color:#fde68a"}">${vm.ready ? "✓ Ready" : "Not installed"}</span>
            </div>
            <div style="font-size:10.5px;color:var(--c-muted);line-height:1.35">${escapeHtml(vm.summary || "")}</div>`;
          vc.appendChild(makeSelectBtn(vm.id, Boolean(vm.ready)));
          allCards.push(vc);
        });
      } else {
        allCards.push(makeAutoCard());
        const downloads = st.downloads || {};
        (st.sd_cli_models || []).forEach(m => {
          const c = document.createElement("div");
          c.className = "v2-kf-local-card" + (m.ready ? " is-ready" : "");
          const top = document.createElement("div");
          top.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px";
          const nm = document.createElement("strong");
          nm.style.color = "var(--c-strong)";
          nm.textContent = m.label;
          const bdg = document.createElement("span");
          bdg.style.cssText = "font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;" +
            (m.ready ? "background:rgba(16,185,129,0.2);color:#6ee7b7" : "background:rgba(245,158,11,0.18);color:#fde68a");
          bdg.textContent = m.ready ? "✓ Ready" : `${m.missing_gb} GB`;
          top.appendChild(nm);
          top.appendChild(bdg);
          const sm = document.createElement("div");
          sm.style.cssText = "font-size:10.5px;color:var(--c-muted);line-height:1.35";
          sm.textContent = m.summary;
          c.appendChild(top);
          c.appendChild(sm);

          const job = downloads[m.id];
          if (!m.ready) {
            if (job && job.state === "downloading") {
              anyDownloading = true;
              const prog = document.createElement("div");
              prog.style.cssText = "font-size:10.5px;color:var(--c-blue);margin-top:4px";
              prog.textContent = `⬇ Downloading ${job.current_file} (${job.pct || 0}%)…`;
              c.appendChild(prog);
            } else {
              const dlBtn = document.createElement("button");
              dlBtn.type = "button";
              dlBtn.className = "btn btn--secondary";
              dlBtn.style.cssText = "margin-top:4px;padding:4px 8px;font-size:11px;width:100%";
              dlBtn.textContent = `⬇ Free Download (${m.missing_gb} GB)`;
              dlBtn.addEventListener("click", async () => {
                dlBtn.disabled = true;
                dlBtn.textContent = "Starting free download…";
                try {
                  await callApi("/api/v2_local_consistency_download", { model_id: m.id });
                  loadV2LocalConsistencyPanel(step, box, showAll);
                } catch (err) {
                  setV2KfStatus("Download failed: " + (err.message || err), true);
                  dlBtn.disabled = false;
                }
              });
              c.appendChild(dlBtn);
              if (job && job.state === "error" && job.error) {
                const er = document.createElement("div");
                er.style.cssText = "font-size:10px;color:var(--c-red)";
                er.textContent = job.error;
                c.appendChild(er);
              }
            }
          } else {
            c.appendChild(makeSelectBtn(m.id, true));
          }
          allCards.push(c);
        });

        // ComfyUI Qwen-Image-Edit Angles card (top 5)
        const cf = st.comfyui || {};
        const cfCard = document.createElement("div");
        cfCard.className = "v2-kf-local-card" + (cf.angles_ready ? " is-ready" : "");
        cfCard.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <strong style="color:var(--c-strong)">🎥 ComfyUI Angles (Qwen-Edit)</strong>
            <span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;${cf.angles_ready ? "background:rgba(16,185,129,0.2);color:#6ee7b7" : "background:rgba(168,85,247,0.2);color:#e9d5ff"}">${cf.angles_ready ? "✓ Ready" : (cf.angles_missing_gb ? cf.angles_missing_gb + " GB pack" : "Not installed")}</span>
          </div>
          <div style="font-size:10.5px;color:var(--c-muted);line-height:1.35">
            ${cf.angles_ready ? "Active! New camera angles rotate your Set Plate / Anchor automatically." : "Install the free <code>image-qwen-edit</code> pack for native 3D camera rotation."}
          </div>`;
        if (!cf.angles_ready) {
          const cfInstallBtn = document.createElement("button");
          cfInstallBtn.type = "button";
          cfInstallBtn.className = "btn btn--secondary";
          cfInstallBtn.style.cssText = "margin-top:6px;padding:4px 8px;font-size:11px;width:100%";
          cfInstallBtn.textContent = "⬇ Install image-qwen-edit Pack";
          cfInstallBtn.addEventListener("click", async () => {
            cfInstallBtn.disabled = true;
            cfInstallBtn.textContent = "Installing pack…";
            try {
              const st = await callApi("/api/packs/image-qwen-edit/download", {});
              if (st && st.started === false) throw new Error(st.message || "another model download is running");
              const done = await waitForPack("image-qwen-edit", job => {
                cfInstallBtn.textContent = `Downloading… ${Number(job.done_gb || 0).toFixed(1)} of ${Number(job.total_gb || 0).toFixed(1)} GB`;
              });
              if (!done) throw new Error("the download stopped before every file was in (see Models → Packs); press Install to resume");
              loadV2LocalConsistencyPanel(step, box, showAll);
            } catch (err) {
              cfInstallBtn.disabled = false;
              cfInstallBtn.textContent = "⬇ Install image-qwen-edit Pack";
              alert("Pack install failed: " + (err.message || err));
            }
          });
          cfCard.appendChild(cfInstallBtn);
        } else {
          cfCard.appendChild(makeSelectBtn("comfyui", true));
        }
        allCards.push(cfCard);

        // Additional image packs & Ollama Vision QA (revealed via "Show more models")
        (st.extra_image_packs || []).forEach(pk => allCards.push(makePackCard(pk)));

        const ol = st.ollama || {};
        const olReady = Boolean(ol.running && ol.best_model);
        const olCard = document.createElement("div");
        olCard.className = "v2-kf-local-card" + (olReady ? " is-ready" : "");
        olCard.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <strong style="color:var(--c-strong)">👁️ Ollama Vision QA (Free)</strong>
            <span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:999px;${olReady ? "background:rgba(16,185,129,0.2);color:#6ee7b7" : "background:rgba(148,163,184,0.2);color:#cbd5e1"}">${olReady ? "✓ " + ol.best_model : (ol.running ? "No VL model" : "Offline")}</span>
          </div>
          <div style="font-size:10.5px;color:var(--c-muted);line-height:1.35">
            ${olReady ? "Automatically checks physics &amp; room continuity locally at $0 cost." : "Install Ollama &amp; run <code>ollama pull qwen2.5vl:7b</code> (or <code>gemma3:12b</code>) for free local Vision QA."}
          </div>`;
        allCards.push(olCard);
      }

      // Cap to at most the top 5 models unless the user asks for more models
      const MAX_TOP = 5;
      const visibleCards = showAll ? allCards : allCards.slice(0, MAX_TOP);
      visibleCards.forEach(cardEl => grid.appendChild(cardEl));
      box.appendChild(grid);

      if (allCards.length > MAX_TOP) {
        const moreBtn = document.createElement("button");
        moreBtn.type = "button";
        moreBtn.className = "btn btn--secondary";
        moreBtn.style.cssText = "padding:3px 10px;font-size:11px";
        moreBtn.textContent = showAll ? "▲ Show Top 5 Only" : `➕ More Models (${allCards.length - MAX_TOP} more)`;
        moreBtn.addEventListener("click", () => loadV2LocalConsistencyPanel(step, box, !showAll));
        hdrBtns.insertBefore(moreBtn, btnRef);
      }

      if (v2LocalModelsPollTimer) { clearTimeout(v2LocalModelsPollTimer); v2LocalModelsPollTimer = null; }
      if (anyDownloading) {
        v2LocalModelsPollTimer = setTimeout(() => loadV2LocalConsistencyPanel(step, box, showAll), 2500);
      }
    } catch (err) {
      box.textContent = "Could not probe local consistency models: " + (err.message || err);
    }
  }

  function initAllFreeLocalEngineFrames() {
    [9, 10, 11, 12, 19].forEach(stepNum => {   // props, cast, turnarounds, sets (pictures), video
      const panel = document.querySelector(`.step-panel[data-step="${stepNum}"]`);
      if (!panel) return;
      const hdr = panel.querySelector(".step-zone-header");
      const ws = panel.querySelector(".step-zone-workspace");
      if (!hdr || !ws || panel.querySelector(".btn-local-engines-toggle")) return;

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "btn btn--ghost btn-local-engines-toggle";
      toggleBtn.dataset.localStep = String(stepNum);
      toggleBtn.style.cssText = "padding:4px 10px;font-size:var(--text-xs);margin-right:6px;white-space:nowrap";
      toggleBtn.title = `Select or install free local ${stepNum === 19 ? "video" : "image"} models for Step ${String(stepNum).padStart(2, "0")}`;
      toggleBtn.textContent = "🆓 Free Local Engines";

      const box = document.createElement("div");
      box.id = `v2Step${stepNum}LocalModelsBox`;
      box.className = "v2-kf-local-panel";
      box.style.display = "none";
      box.style.marginBottom = "12px";

      toggleBtn.addEventListener("click", () => {
        const open = box.style.display === "none" || !box.style.display;
        box.style.display = open ? "flex" : "none";
        if (open) loadV2LocalConsistencyPanel(stepNum, box);
      });

      const syncBtn = hdr.querySelector(".btn-step-sync");
      if (syncBtn) {
        hdr.insertBefore(toggleBtn, syncBtn);
      } else {
        hdr.appendChild(toggleBtn);
      }
      ws.insertBefore(box, ws.firstChild);
    });
  }

  function initV2Keyframes() {
    if (window.studioEngines && $("v2KfPictureEngine")) {
      const sel = $("v2KfPictureEngine"), hints = {
        pose: "The new picture copies how the people stand in the shot's present picture (render or upload one first).",
        instantid: "The new picture keeps the face of the shot's first character, from its Step 11 / 12 picture. One person per shot.",
      };
      window.studioEngines.setUp(sel, "picture", [], $("v2KfStatus"));
      sel.addEventListener("change", () => { $("v2KfPictureNote").textContent = hints[sel.value] || ""; });
    }
    const btnLocalToggle = $("bV2KfLocalModelsToggle");
    const localBox = $("v2KfLocalModelsBox");
    if (btnLocalToggle && localBox) {
      btnLocalToggle.addEventListener("click", () => {
        const open = localBox.style.display === "none" || !localBox.style.display;
        localBox.style.display = open ? "flex" : "none";
        if (open) loadV2LocalConsistencyPanel(18, localBox);
      });
    }
    const btnContAudit = $("bV2KfContAudit");
    if (btnContAudit) {
      btnContAudit.addEventListener("click", async () => {
        const slug = v2KfState.project || ($("proj")?.value || "").trim();
        if (!slug) { setV2KfStatus("Select a book in Step 01 first.", true); return; }
        const curSc = v2KfState.activeScene || "";
        const stopBusy = startBusyFeedback(btnContAudit, $("v2KfGrid"), `Auditing shot continuity & scale (${curSc || "ALL"})…`);
        setV2KfStatus(`Auditing shot-to-shot prop persistence, grounded surfaces & character/prop scale (${curSc || "all scenes"})…`);
        try {
          const res = await _v2AuditWithLog($("v2EarlyAuditOut18") || $("v2KfGrid"), `Shot continuity audit (${curSc || "all scenes"})`,
            (runId) => callApi("/api/v2_shot_continuity_audit", { project: slug, scene: curSc, record_sync: true, source_step: 18, audit_run: runId }));
          const rep12 = res && res.report ? res.report : {
            step: 14,
            label: "Step 14: Shot List",
            engine: res.engine || "deterministic",
            issues: Array.isArray(res.issues) ? res.issues : [],
            scorecard: Array.isArray(res.scorecard) ? res.scorecard : [],
            blind_spots: Array.isArray(res.blind_spots) ? res.blind_spots : [],
            ambiguous_count: Number(res.ambiguous_count || 0),
            message: res.fixes_applied
              ? `Continuity Audit (${res.engine}): ${res.fixes_applied} fix(es) applied` + (res.ambiguous_count ? `, ${res.ambiguous_count} need decision.` : ".")
              : `Continuity Audit (${res.engine}): All ${res.scenes_audited} scene(s) checked` + (res.ambiguous_count ? ` — ${res.ambiguous_count} need decision.` : "."),
          };
          window._v2EarlyAuditCache = window._v2EarlyAuditCache || {};
          window._v2EarlyAuditCache[`${slug}:13`] = rep12;
          updateResolveBtnCount(14, rep12);
          const out18 = $("v2EarlyAuditOut18");
          if (out18) renderV2EarlyAuditPanel(18, out18, rep12);
          const out13 = $("v2EarlyAuditOut14");
          if (out13 && !out13.classList.contains("hidden")) renderV2EarlyAuditPanel(14, out13, rep12);
          await loadV2Keyframes();
          if (typeof loadV2WorkflowSync === "function") await loadV2WorkflowSync(slug);
          setV2KfStatus(
            res.fixes_applied
              ? `✓ Continuity Audit (${res.engine}): ${res.fixes_applied} fix(es) applied & synced → ${(res.updated_steps || []).join(" · ")}`
              : (res.ambiguous_count
                ? `⚠️ Continuity Audit (${res.engine}): ${res.ambiguous_count} finding(s) need your decision — click ⚖️ Resolve Decisions.`
                : `✓ Continuity Audit (${res.engine}): All ${res.scenes_audited} scene(s) passed with no prop or scale conflicts.`)
          );
        } catch (err) {
          setV2KfStatus("Continuity audit failed: " + (err.message || err), true);
        } finally {
          stopBusy();
        }
      });
    }
    const btnPlateAudit = $("bV2KfPlateAudit");
    const plateAuditBox = $("v2KfPlateAuditBox");
    if (btnPlateAudit && plateAuditBox) {
      btnPlateAudit.addEventListener("click", async () => {
        const slug = v2KfState.project || ($("proj")?.value || "").trim();
        if (!slug) { setV2KfStatus("Select a book in Step 01 first.", true); return; }
        plateAuditBox.style.display = "block";
        plateAuditBox.innerHTML = `<div style="font-size:12px;color:var(--c-muted)">🧩 Building per-plate consistency contact sheets (Step 12 characters &amp; Step 13 sets vs Step 18 keyframes)…</div>`;
        try {
          const res = await _v2AuditWithLog(plateAuditBox, "Plate consistency audit",
            (runId) => callApi("/api/v2_plate_audit", { project: slug, audit_run: runId }));
          const sheets = res.sheets || [];
          const warns = res.warnings || [];
          const ts = Date.now();
          let html = `<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">
            <strong style="color:${res.passed ? "#34d399" : "#fbbf24"};font-size:13px">${res.passed ? "✓ Plate Consistency Audit Passed" : "⚠️ Plate Consistency Audit"} (${res.plate_count || 0} plates · ${res.total_rendered_stills || 0} keyframes)</strong>
            <button type="button" class="btn btn--ghost" id="bV2KfPlateAuditClose" style="padding:2px 8px;font-size:11px">✕ Close</button>
          </div>`;
          if (warns.length) {
            html += `<div style="font-size:11px;color:var(--c-tungsten);margin-bottom:8px">${warns.map(w => `• ${esc(w)}`).join("<br>")}</div>`;
          }
          if (!sheets.length) {
            html += `<div style="font-size:12px;color:var(--c-muted)">No plate sheets built yet — render Step 12 character turnarounds / Step 13 set plates and Step 18 keyframes first.</div>`;
          } else {
            html += `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px">` +
              sheets.map(s => `<div style="background:var(--c-sunk);border:1px solid var(--c-line);border-radius:8px;padding:8px">
                <div style="font-size:12px;font-weight:700;color:var(--c-text);margin-bottom:4px">${s.kind === "character" ? "👤" : "🏛️"} ${esc(s.label)} <span style="color:var(--c-muted);font-weight:400">(${s.still_count} shot${s.still_count === 1 ? "" : "s"})</span></div>
                <a href="${esc(s.sheet_url)}?t=${ts}" target="_blank" rel="noopener"><img src="${esc(s.sheet_url)}?t=${ts}" alt="${esc(s.label)} plate sheet" style="width:100%;border-radius:6px;display:block"></a>
              </div>`).join("") + `</div>`;
          }
          plateAuditBox.innerHTML = html;
          const btnClose = $("bV2KfPlateAuditClose");
          if (btnClose) btnClose.addEventListener("click", () => { plateAuditBox.style.display = "none"; });
        } catch (err) {
          plateAuditBox.innerHTML = `<div style="font-size:12px;color:var(--c-red)">Plate audit failed: ${esc(err.message || err)}</div>`;
        }
      });
    }
    const btnGoStep12 = $("bV2KfGoStep12");
    const btnDismissWarn = $("bV2KfDismissSetsWarn");
    const warnModal = $("v2KfMissingSetsModal");
    if (btnGoStep12) {
      btnGoStep12.addEventListener("click", () => {
        if (warnModal) warnModal.style.display = "none";
        activateStep(13);
      });
    }
    if (btnDismissWarn) {
      btnDismissWarn.addEventListener("click", () => {
        if (v2KfState.project) v2KfDismissedSetPopupFor.add(v2KfState.project);
        if (warnModal) warnModal.style.display = "none";
      });
    }
    window.__v2ActivateStep = activateStep;
    const btnReload = $("bV2KfReload");
    const btnRenderScene = $("bV2KfRenderScene");
    const btnSavePrompts = $("bV2KfSavePrompts");
    const btnRebuildPrompts = $("bV2KfRebuildPrompts");
    const btnRebuildAllPrompts = $("bV2KfRebuildAllPrompts");
    if (btnReload) btnReload.addEventListener("click", () => loadV2Keyframes());
    if (btnRebuildPrompts) {
      btnRebuildPrompts.addEventListener("click", async () => {
        const sc = (v2KfState.scenes || []).find(s => s.id === v2KfState.activeSceneId);
        if (!sc || !v2KfState.project) return;
        setV2KfStatus(`Syncing ${sc.id} prompts from latest Steps 02–14 (cast, turnarounds, sets, shotlist)…`);
        try {
          const res = await callApi("/api/v2_keyframe_sync_prompts", {
            project: v2KfState.project,
            scene: sc.id,
            replace_edited: window.confirm(`Sync ${sc.id}'s prompts from Steps 02–14.\n\nOK: also replace the prompts you edited.\nCancel: keep your edited prompts.`),
          });
          await loadV2Keyframes();
          const skipNote = (res.skipped_locked || res.skipped_user_edited) ? ` (${res.skipped_locked || 0} locked, ${res.skipped_user_edited || 0} edited by you kept)` : "";
          setV2KfStatus(`✓ Synced ${res.updated || 0} prompt(s) in ${sc.id} with latest Steps 02–14 cast, turnarounds & sets${skipNote}.`);
        } catch (err) {
          setV2KfStatus("Sync failed: " + (err.message || err), true);
        }
      });
    }
    if (btnRebuildAllPrompts) {
      btnRebuildAllPrompts.addEventListener("click", async () => {
        if (!v2KfState.project) return;
        setV2KfStatus("Syncing ALL unlocked scenes' prompts from latest Steps 02–14…");
        try {
          const res = await callApi("/api/v2_keyframe_sync_prompts", {
            project: v2KfState.project,
            replace_edited: window.confirm("Sync every scene's prompts from Steps 02–14.\n\nOK: also replace the prompts you edited.\nCancel: keep your edited prompts."),
          });
          await loadV2Keyframes();
          const skipNote = (res.skipped_locked || res.skipped_user_edited) ? ` (${res.skipped_locked || 0} locked, ${res.skipped_user_edited || 0} edited by you kept)` : "";
          setV2KfStatus(`✓ Synced ${res.updated || 0} prompt(s) across all scenes with latest Steps 02–14 cast, turnarounds & sets${skipNote}.`);
        } catch (err) {
          setV2KfStatus("Sync all failed: " + (err.message || err), true);
        }
      });
    }
    const btnFixPrompts = $("bV2KfFixPrompts");
    if (btnFixPrompts) {
      btnFixPrompts.addEventListener("click", async () => {
        const sc = (v2KfState.scenes || []).find(s => s.id === v2KfState.activeSceneId);
        if (!sc || !v2KfState.project) return;
        btnFixPrompts.disabled = true;
        setV2KfStatus(`Fixing the prompts of ${sc.id}…`);
        try {
          const res = await _v2AuditWithLog($("v2EarlyAuditOut18") || $("v2KfGrid"), `Fixing the prompts of ${sc.id}`,
            (runId) => callApi("/api/v2_prompt_fix", { project: v2KfState.project, step: 18, scene: sc.id, audit_run: runId }));
          await loadV2Keyframes();
          const left = (res.left || []).length;
          const skipped = (res.skipped || []).length;
          setV2KfStatus(`✓ Fixed ${(res.fixed || []).length} prompt(s) of ${sc.id}` + (skipped ? `, ${skipped} locked or not fixable` : "")
            + (left ? `; ${left} finding(s) left for you (🔍 Audit, ⚖️ Resolve Decisions).` : "; the review finds nothing left."), left > 0);
        } catch (err) {
          setV2KfStatus(`Could not fix the prompts of ${sc.id}: ` + (err.message || err), true);
        } finally {
          btnFixPrompts.disabled = false;
        }
      });
    }
    const btnSaveAllPrompts = $("bV2KfSaveAllPrompts");
    if (btnSaveAllPrompts) {
      btnSaveAllPrompts.addEventListener("click", async () => {
        const proj = v2KfState.project;
        if (!proj || !(v2KfState.scenes || []).length) return;
        // Every shot of every scene: the box on screen, else an unsaved draft, else the prompt already saved.
        const drafts = v2KfDrafts(proj);
        const onScreen = {};
        document.querySelectorAll("#v2KfGrid .v2-kf-card").forEach(cardEl => {
          const sid = cardEl.dataset.shotId;
          const ta = cardEl.querySelector(".v2-kf-prompt");
          if (sid && ta) onScreen[sid] = ta.value;
        });
        const prompts = {};
        (v2KfState.scenes || []).forEach(sc => (sc.shots || []).forEach(sh => {
          if (!sh || !sh.id) return;
          const txt = (onScreen[sh.id] ?? drafts[sh.id] ?? sh.prompt ?? "").trim();
          if (txt) prompts[sh.id] = txt;
        }));
        const n = Object.keys(prompts).length;
        if (!n) { setV2KfStatus("No keyframe prompts to save yet.", true); return; }
        btnSaveAllPrompts.disabled = true;
        setV2KfStatus(`Saving ${n} prompt(s) across ${(v2KfState.scenes || []).length} scene(s)…`);
        try {
          const res = await callApi("/api/v2_keyframe_prompts_save", { project: proj, prompts });
          (v2KfState.scenes || []).forEach(sc => (sc.shots || []).forEach(sh => {
            if (sh && prompts[sh.id] !== undefined) { sh.prompt = prompts[sh.id]; sh.prompt_outdated = false; }
          }));
          v2KfClearDrafts(proj, Object.keys(prompts));
          document.querySelectorAll("#v2KfGrid .v2-kf-card").forEach(cardEl => {
            const ta = cardEl.querySelector(".v2-kf-prompt");
            if (ta) ta.dispatchEvent(new Event("input"));       // refresh the per-card "unsaved" markers
          });
          setV2KfStatus(`✓ Saved all prompts: ${res.saved || 0} changed, ${res.unchanged || 0} already saved, across every scene. ` +
            `${(res.yours || []).length} prompt(s) are marked as yours and will not be rebuilt unless you click Sync.`);
        } catch (err) {
          setV2KfStatus("Could not save all prompts: " + (err.message || err), true);
        } finally {
          btnSaveAllPrompts.disabled = false;
        }
      });
    }
    if (btnSavePrompts) {
      btnSavePrompts.addEventListener("click", async () => {
        const sc = (v2KfState.scenes || []).find(s => s.id === v2KfState.activeSceneId);
        if (!sc || !v2KfState.project) return;
        const prompts = {};
        document.querySelectorAll("#v2KfGrid .v2-kf-card").forEach(cardEl => {
          const sid = cardEl.dataset.shotId;
          const val = (cardEl.querySelector(".v2-kf-prompt")?.value || "").trim();
          if (sid) {
            prompts[sid] = val;
            const sh = (sc.shots || []).find(x => x.id === sid);
            if (sh) sh.prompt = val;
          }
        });
        setV2KfStatus(`Saving prompts for ${sc.id}…`);
        try {
          const res = await callApi("/api/v2_keyframe_prompts_save", { project: v2KfState.project, prompts });
          v2KfClearDrafts(v2KfState.project, Object.keys(prompts));
          setV2KfStatus(`✓ Saved ${res.saved || 0} changed prompt(s) for ${sc.id} (no images re-rendered).`);
        } catch (err) {
          setV2KfStatus("Could not save prompts: " + (err.message || err), true);
        }
      });
    }
    if (btnRenderScene) {
      btnRenderScene.addEventListener("click", async () => {
        const sc = (v2KfState.scenes || []).find(s => s.id === v2KfState.activeSceneId);
        if (!sc || !(sc.shots || []).length) return;
        const skipDone = Boolean($("v2KfSkipRendered")?.checked);
        const targets = sc.shots.filter(s => !s.locked && (!skipDone || !_v2ClipReady(s)));
        if (!targets.length) {
          setV2KfStatus(`No shot in ${sc.id} still needs a keyframe! Uncheck "Skip already rendered" or click ↺ Re-roll on a specific shot.`);
          return;
        }
        const cards = targets
          .map(s => document.querySelector(`#v2KfGrid .v2-kf-card[data-shot-id="${s.id}"]`))
          .filter(Boolean);
        const stopBusy = startBusyFeedback(btnRenderScene, cards, `Generating ${targets.length} keyframe(s) for ${sc.id}…`);
        let okCount = 0;
        let fixChoice = "";               // asked once per scene: "fix" | "as_is" when a prompt needs fixing
        try {
          for (const shot of targets) {
            const cardEl = document.querySelector(`#v2KfGrid .v2-kf-card[data-shot-id="${shot.id}"]`);
            const promptText = (cardEl?.querySelector(".v2-kf-prompt")?.value || shot.prompt || "").trim();
            setV2KfStatus(`Generating ${shot.id} (${okCount + 1}/${targets.length})…`);
            try {
              const body = {
                project: v2KfState.project,
                id: shot.id,
                prompt: promptText,
                aspect_ratio: "16:9",
                engine: _currentV2VisualEngine(),
              };
              if (fixChoice === "fix") body.fix_findings = true;
              if (fixChoice === "as_is") body.allow_findings = true;
              let res;
              try {
                res = await callApi("/api/v2_keyframe_render", body);
              } catch (err) {
                if (fixChoice || !/needs fixing first/i.test(String(err.message || ""))) throw err;
                if (window.confirm(`${String(err.message || "")}\n\nOK: fix every prompt of ${sc.id} that needs it, then render.\nCancel: more choices.`)) {
                  fixChoice = "fix";
                } else if (window.confirm(`Render the prompts of ${sc.id} as they are?`)) {
                  fixChoice = "as_is";
                } else {
                  throw err;
                }
                body[fixChoice === "fix" ? "fix_findings" : "allow_findings"] = true;
                res = await callApi("/api/v2_keyframe_render", body);
              }
              shot.prompt = res.prompt || promptText;
              okCount++;
              refreshV2KeyframeCardImage(shot.id, res.image_url, Date.now());
            } catch (err) {
              setV2KfStatus(`Stopped at ${shot.id}: ` + (err.message || err), true);
              break;
            }
          }
          if (okCount > 0) setV2KfStatus(`✓ Rendered ${okCount}/${targets.length} keyframe(s) for ${sc.id}!`);
        } finally {
          stopBusy();
        }
      });
    }
    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep === 18) loadV2Keyframes();
      });
    }
  }

  // ===== STEP 12: LOOK DEVELOPMENT & TURNAROUNDS =====
  let v2TurnState = { project: "", look: "pixar_3d", characters: [] };

  function setV2TurnStatus(msg, isErr) {
    const el = $("v2TurnStatus");
    if (!el) return;
    el.textContent = msg || "";
    el.classList.toggle("is-error", Boolean(isErr));
  }

  // The prompt of every Step 12 picture: what it was drawn with, and what the button would send now (turnaround_prompts.py)
  let _v2TurnPrompts = { project: "", characters: {} };
  let _v2TurnPromptsRun = 0;

  function mountV2TurnPrompt(container, charName, outfitId, key, label) {
    const box = document.createElement("section");
    box.className = "ref-prompt-window v2-turn-prompt";
    box.dataset.turnPrompt = JSON.stringify([charName, outfitId, key]);
    box.setAttribute("aria-label", `Prompt of ${charName}, ${label}`);
    const part = (cls, title) => {
      const wrap = document.createElement("div");
      wrap.className = cls;
      const head = document.createElement("div");
      head.className = "ref-prompt-window__head";
      const t = document.createElement("strong");
      t.className = "ref-prompt-window__title";
      t.textContent = title;
      const meta = document.createElement("span");
      meta.className = "ref-prompt-window__meta";
      head.append(t, meta);
      const ta = document.createElement("textarea");
      ta.readOnly = true;
      ta.rows = 5;
      ta.setAttribute("data-no-field-memory", "");
      ta.setAttribute("aria-label", `${title}: ${charName}, ${label}`);
      const acts = document.createElement("div");
      acts.className = "ref-prompt-window__actions";
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "btn btn--ghost";
      copy.textContent = "📋 Copy";
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(ta.value); copy.textContent = "✓ Copied"; }
        catch (_) { ta.focus(); ta.select(); copy.textContent = "Press Ctrl+C"; }
        setTimeout(() => { copy.textContent = "📋 Copy"; }, 2000);
      });
      acts.appendChild(copy);
      // Edit: the prompt the next drawing sends can be typed (the "next" box; on the "used" box Edit opens it)
      const mk = (text, cls, hint) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn " + cls;
        b.textContent = text;
        b.title = hint;
        b.hidden = true;
        acts.appendChild(b);
        return b;
      };
      mk("✏️ Edit", "btn--ghost v2-turn-prompt__edit", `Type the prompt the next drawing of ${charName}, ${label} sends`)
        .addEventListener("click", () => editV2TurnPrompt(box));
      mk("💾 Save", "btn--primary v2-turn-prompt__save", "Keep this prompt: the next drawing sends it as written")
        .addEventListener("click", () => saveV2TurnPrompt(box, ta.value));
      mk("Cancel", "btn--ghost v2-turn-prompt__cancel", "Keep the prompt as it was")
        .addEventListener("click", () => { delete box.dataset.editing; fillV2TurnPrompt(box); });
      mk("↺ Use Studio's prompt", "btn--ghost v2-turn-prompt__auto", "Forget the typed prompt: Studio works it out from the description again")
        .addEventListener("click", () => saveV2TurnPrompt(box, ""));
      // a turned view: the camera move, fixed by the view, above the words the box holds
      const move = document.createElement("p");
      move.className = "ref-prompt-window__msg v2-turn-prompt__move";
      move.hidden = true;
      wrap.append(head, move, ta, acts);
      return wrap;
    };
    const note = document.createElement("div");
    note.className = "ref-prompt-window__msg";
    box.append(part("v2-turn-prompt__used", "📝 Drawn with this prompt"), part("v2-turn-prompt__next", "📝 Prompt"), note);
    container.appendChild(box);
    fillV2TurnPrompt(box);
  }

  function editV2TurnPrompt(box) {
    const next = box.querySelector(".v2-turn-prompt__next");
    const used = box.querySelector(".v2-turn-prompt__used");
    const ta = next.querySelector("textarea");
    if (next.hidden) ta.value = used.querySelector("textarea").value;   // the same text as drawn: start from it
    box.dataset.editing = "1";
    next.hidden = false;
    next.querySelector(".ref-prompt-window__title").textContent = "📝 Prompt the next drawing sends (typed)";
    ta.readOnly = false;
    ta.rows = Math.max(6, Math.min(16, ta.value.split("\n").length + 2));
    box.querySelectorAll(".v2-turn-prompt__edit").forEach(b => { b.hidden = true; });
    next.querySelector(".v2-turn-prompt__save").hidden = false;
    next.querySelector(".v2-turn-prompt__cancel").hidden = false;
    box.querySelector(".ref-prompt-window__msg").textContent =
      "Sent as written. A paragraph starting \"Negative:\" is the negative prompt.";
    ta.focus();
  }

  async function saveV2TurnPrompt(box, text) {
    const [name, outfit, key] = JSON.parse(box.dataset.turnPrompt);
    const note = box.querySelector(".ref-prompt-window__msg");
    const what = `the ${key.replace(/_/g, " ")} prompt of ${t11Name(name)}`;
    box.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      await callApi("/api/v2_turnaround_prompt_save", { project: v2TurnState.project, character: name, outfit_id: outfit,
                                                        picture: key, text: String(text || "").trim() });
      delete box.dataset.editing;
      setV2TurnStatus(text.trim() ? `Saved ${what}. Draw the picture again to use it.`
                                  : `${what[0].toUpperCase()}${what.slice(1)} is Studio's own again.`);
      await loadV2TurnPrompts();
    } catch (err) {
      note.textContent = `Could not save ${what}: ${err.message || err}`;
    } finally {
      box.querySelectorAll("button").forEach(b => { b.disabled = false; });
    }
  }

  function fillV2TurnPrompt(box) {
    const [name, outfit, key] = JSON.parse(box.dataset.turnPrompt);
    const used = box.querySelector(".v2-turn-prompt__used");
    const next = box.querySelector(".v2-turn-prompt__next");
    const note = box.querySelector(".ref-prompt-window__msg");
    if (box.dataset.editing) return;                       // a prompt being typed is not written over by a reload
    const mine = _v2TurnPrompts.project === v2TurnState.project;
    const row = mine ? ((_v2TurnPrompts.characters[name] || {})[outfit] || {})[key] : null;
    used.hidden = !(row && row.used);
    next.hidden = !(row && row.next) || Boolean(row.used && row.used.text === row.next.text && !row.hand);
    next.querySelector("textarea").readOnly = true;
    box.querySelectorAll(".v2-turn-prompt__save, .v2-turn-prompt__cancel").forEach(b => { b.hidden = true; });
    // Edit on the box that shows the prompt the next drawing sends ("next", or "used" when they are the same)
    used.querySelector(".v2-turn-prompt__edit").hidden = !(row && row.editable) || !next.hidden;
    next.querySelector(".v2-turn-prompt__edit").hidden = !(row && row.editable);
    used.querySelector(".v2-turn-prompt__auto").hidden = true;
    next.querySelector(".v2-turn-prompt__auto").hidden = !(row && row.hand);
    note.textContent = row ? (row.note || "") : (mine && _v2TurnPrompts.error ? _v2TurnPrompts.error : "Loading the prompt…");
    if (!used.hidden) {
      used.querySelector("textarea").value = row.used.text;
      used.querySelector(".ref-prompt-window__title").textContent = row.used.saved_file ? "📝 Saved prompt of this picture" : "📝 Drawn with this prompt";
      used.querySelector(".ref-prompt-window__meta").textContent = [row.used.model, row.used.when].filter(Boolean).join(" · ");
    }
    if (!next.hidden) {
      next.querySelector("textarea").value = row.next.text;
      const move = next.querySelector(".v2-turn-prompt__move");
      move.textContent = row.next.head ? `${row.next.head}\nThe Angles app turns that picture; the words below go with the move.` : "";
      move.hidden = !row.next.head;
      move.style.whiteSpace = "pre-line";
      next.querySelector("textarea").rows = row.hand ? Math.max(5, Math.min(12, Math.ceil(row.next.text.length / 90))) : 5;
      next.querySelector(".ref-prompt-window__title").textContent = row.hand
        ? (row.used && row.used.text === row.next.text ? "📝 Your typed prompt (this picture was drawn with it)" : "📝 Your typed prompt: the next drawing sends it")
        : (row.used ? "📝 Next time it will use" : "📝 Prompt it will use");
    }
  }

  async function loadV2TurnPrompts() {
    const slug = v2TurnState.project;
    if (!slug) return;
    const run = ++_v2TurnPromptsRun;
    let got;
    try {
      const res = await rawCallApi(`/api/v2_turnaround_prompts?project=${encodeURIComponent(slug)}&engine=${encodeURIComponent(_currentV2VisualEngine())}`);
      got = { project: slug, characters: (res && res.characters) || {} };
    } catch (e) {
      got = { project: slug, characters: {}, error: "Could not load the prompt: " + (e.message || e) };
    }
    if (run !== _v2TurnPromptsRun) return;                 // a newer load is on its way
    _v2TurnPrompts = got;
    document.querySelectorAll("#v2TurnList .v2-turn-prompt").forEach(fillV2TurnPrompt);
  }

  // Step 12 reads as a model sheet: each outfit's four views stand on one studio backdrop (the strip), each view's
  // buttons and prompts in the column under it, then the sheets drawn from the views. Styles: static/css/step11.css.
  // The 360-degree turnaround: eight views 45 degrees apart, in two strips (right side to the back, then the left side
  // back round to the front). The first strip is the four views every character needs.
  const T11_VIEWS = [
    ["front", "Front", "front view"],
    ["three_quarter", "3/4", "3/4 view"],
    ["profile", "Profile", "profile"],
    ["back", "Back", "back view"],
  ];
  const T11_RING = [
    ["front", "Front 0°", "front view"],
    ["three_quarter", "3/4 45°", "3/4 view"],
    ["profile", "Side 90°", "side view"],
    ["back_three_quarter", "Rear 3/4 135°", "rear 3/4 view"],
    ["back", "Back 180°", "back view"],
    ["back_three_quarter_left", "Rear 3/4 225°", "rear 3/4 view (left)"],
    ["profile_left", "Side 270°", "side view (left)"],
    ["three_quarter_left", "3/4 315°", "3/4 view (left)"],
  ];
  // the view each one is turned from (the front is drawn from the description)
  // drawn from the front picture with their angle stated; the rear 3/4 views are turned 45 degrees from the side views
  const T11_DRAWN = ["three_quarter", "profile", "back", "three_quarter_left", "profile_left"];
  const T11_RING_FROM = {
    three_quarter: "front", profile: "three_quarter", back_three_quarter: "profile", back: "front",   // the back is drawn from the front at 180 degrees
    three_quarter_left: "front", profile_left: "three_quarter_left", back_three_quarter_left: "profile_left",
  };

  function t11El(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function t11Button(label, cls, title) {
    const b = t11El("button", "btn " + cls, label);
    b.type = "button";
    if (title) b.title = title;
    return b;
  }

  // A description shown on the sheet with an Edit button: Edit swaps it for a text box with Save and Cancel. Save sends
  // body(text) to /api/v2_turnaround_text_save and reloads the page (an outfit made the same as another joins it).
  function t11EditableText(tag, cls, text, what, title, body) {
    const wrap = t11El("div", "t11-editable " + cls);
    const shown = t11El(tag, "t11-editable-text", text || "No description yet.");
    const btnEdit = t11Button("Edit", "btn--ghost t11-edit", title);
    btnEdit.setAttribute("aria-label", `Edit ${what}`);
    wrap.append(shown, btnEdit);
    btnEdit.addEventListener("click", () => {
      const box = t11El("textarea", "t11-edit-box");
      box.value = text || "";
      box.rows = 3;
      box.setAttribute("aria-label", what);
      const btnSave = t11Button("Save", "btn--primary", `Save ${what}`);
      const btnCancel = t11Button("Cancel", "btn--ghost", "Keep it as it was");
      const row = t11El("div", "t11-edit-actions");
      row.append(btnSave, btnCancel);
      wrap.replaceChildren(box, row);
      box.focus();
      btnCancel.addEventListener("click", () => wrap.replaceChildren(shown, btnEdit));
      btnSave.addEventListener("click", async () => {
        const val = box.value.trim();
        if (!val) { box.focus(); return; }
        btnSave.disabled = true;
        setV2TurnStatus(`Saving ${what}…`);
        try {
          await callApi("/api/v2_turnaround_text_save", body(val));
          setV2TurnStatus(`Saved ${what}. Draw its pictures again to use it.`);
          await loadV2Turnarounds();
        } catch (err) {
          btnSave.disabled = false;
          setV2TurnStatus(`Could not save ${what}: ${err.message || err}`);
        }
      });
    });
    return wrap;
  }

  // "JUDAH" / "judah" -> "Judah"; a name already in mixed case stays as written
  function t11Name(name) {
    const s = String(name || "");
    if (s !== s.toUpperCase() && s !== s.toLowerCase()) return s;
    return s.toLowerCase().replace(/(^|[\s\-'])(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
  }

  // "S001-S002,S011-S9999" -> "Scenes S001–S002 and S011 onward"
  function t11Scenes(scenes) {
    const raw = String(scenes || "").trim();
    if (!raw || /^all scenes$/i.test(raw)) return "Every scene";
    const parts = raw.split(/\s*,\s*/).filter(Boolean).map(p => {
      const [a, b] = p.split(/\s*-\s*/);
      if (!b || a === b) return a;
      return /^S?9{3,}$/i.test(b) ? `${a} onward` : `${a}–${b}`;
    });
    const joined = parts.length > 1 ? parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1] : parts[0];
    return "Scenes " + joined;
  }

  function t11Zoomable(img, url) {
    img.tabIndex = 0;
    img.setAttribute("role", "link");
    const open = () => window.open(url, "_blank", "noopener");
    img.addEventListener("click", open);
    img.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  }

  // The element that scrolls the page around `el`: a panel can scroll instead of the window.
  function t11Scroller(el) {
    for (let p = el && el.parentElement; p; p = p.parentElement) {
      const oy = getComputedStyle(p).overflowY;
      if ((oy === "auto" || oy === "scroll") && p.scrollHeight > p.clientHeight) return p;
    }
    return document.scrollingElement || document.documentElement;
  }

  function renderV2Turnarounds() {
    const list = $("v2TurnList");
    const summary = $("v2TurnSummary");
    const badge = $("v2TurnBadge");
    if (!list) return;
    // The page kept still while it is drawn again: the scroll of the element that really scrolls, and the list's
    // height held until its pictures have loaded (they start 0 px high, the page shrank and jumped up).
    const scroller = t11Scroller(list);
    const savedY = scroller.scrollTop || 0;
    const prevH = list.offsetHeight;
    if (prevH > 0) list.style.minHeight = prevH + "px";
    list.innerHTML = "";

    const chars = [...(v2TurnState.characters || [])].sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" })
    );
    const outfitsOf = (c) => (c.outfits && c.outfits.length)
      ? c.outfits
      : [{ id: "default", scenes: "All Scenes", location: "", wardrobe: c.desc || "", views: c.views || {} }];
    let totalViews = 0, doneViews = 0, totalOutfits = 0;
    chars.forEach(c => {
      outfitsOf(c).forEach(of => {
        totalOutfits++;
        totalViews += 4;
        doneViews += T11_VIEWS.filter(([v]) => of.views && of.views[v] && of.views[v].has_image).length;
      });
    });
    if (summary) {
      summary.textContent = chars.length
        ? `${chars.length} ${chars.length === 1 ? "character" : "characters"}, ${totalOutfits} ${totalOutfits === 1 ? "outfit" : "outfits"}. `
          + `${doneViews} of ${totalViews} views drawn. Style: ${v2TurnState.look}.`
        : "No characters yet. Run Step 09 (Continuity) or Step 11 (Cast) first, then press Sync descriptions.";
    }
    if (badge) badge.textContent = doneViews > 0 ? `${doneViews}/${totalViews} views` : `${chars.length} characters`;

    chars.forEach(c => {
      const outfits = outfitsOf(c);
      const display = t11Name(c.name);
      const card = t11El("article", "t11-character");
      card.setAttribute("aria-label", display);

      // Who this is: name, identity control, facts in one sentence line, the description
      const head = t11El("header", "t11-head");
      head.appendChild(t11El("h3", "t11-name", display));

      const ident = c.identity || {};
      const idWrap = t11El("label", "t11-identity");
      const idSel = document.createElement("select");
      idSel.title = "Link costume or scene variants so they share one face and reference picture, or keep this character separate.";
      const optAuto = t11El("option", "", `Identity: automatic (${t11Name(ident.canonical_label || c.name)})`);
      optAuto.value = "";
      idSel.appendChild(optAuto);
      const optSelf = t11El("option", "", "Keep as a separate character");
      optSelf.value = "__self__";
      idSel.appendChild(optSelf);
      chars.forEach(other => {
        if (!other.name || other.name.toLowerCase() === c.name.toLowerCase()) return;
        const opt = t11El("option", "", `Same character as ${t11Name(other.name)}`);
        opt.value = other.name;
        idSel.appendChild(opt);
      });
      idSel.value = ident.override || "";
      idSel.setAttribute("aria-label", `Identity of ${display}`);
      idSel.addEventListener("change", async () => {
        try {
          await callApi("/api/v2_character_identity_link", {
            project: v2TurnState.project,
            character: c.name,
            target_base: idSel.value,
          });
          await loadV2Turnarounds();
          setV2TurnStatus(`Identity of ${display} updated.`);
        } catch (err) {
          setV2TurnStatus(`Could not update the identity of ${display}: ` + (err.message || err), true);
        }
      });
      idWrap.appendChild(idSel);
      head.appendChild(idWrap);

      const facts = [];
      if (ident.linked_variants && ident.linked_variants.length) {
        if (ident.has_canonical_ref && ident.ref_source_name) {
          facts.push(`Same character as ${t11Name(ident.canonical_label)}; costume changes are drawn from ${t11Name(ident.ref_source_name)}'s picture.`);
        } else {
          facts.push(`Same character as ${ident.linked_variants.map(t11Name).join(", ")}; the first front view drawn becomes the reference for all of them.`);
        }
      } else if (ident.is_twin) {
        facts.push(`Twin of ${(ident.twin_with || []).map(t11Name).join(", ")}.`);
      } else {
        facts.push("Drawn to look different from the rest of the cast.");
      }
      if (c.style_override) {
        const stObj = V2_STYLE_RECIPES[c.style_override];
        facts.push(`Own style: ${stObj ? stObj.label : c.style_override}.`);
      }
      if (Array.isArray(c.aliases) && c.aliases.length) facts.push(`Also called ${c.aliases.join(", ")}.`);
      head.appendChild(t11El("p", "t11-facts", facts.join(" ")));
      head.appendChild(t11EditableText("p", "t11-desc", c.desc || "", `${display}'s description`,
        `Edit ${display}'s description (saved to Step 11 Cast)`, (text) => ({ project: v2TurnState.project, character: c.name, text })));
      card.appendChild(head);

      outfits.forEach((of, ofIdx) => {
        const outfitId = of.id || "default";
        const ofName = outfits.length > 1 ? `Outfit ${ofIdx + 1}` : "Outfit";
        const where = t11Scenes(of.scenes) + (of.location ? `, ${of.location}` : "");
        const sec = t11El("section", "t11-outfit");
        sec.setAttribute("aria-label", `${display}, ${ofName}`);

        const ofHead = t11El("div", "t11-outfit-head");
        ofHead.appendChild(t11El("h4", "t11-outfit-title", `${ofName}: ${where}`));
        if (of.id && of.id !== "default") {
          ofHead.appendChild(t11EditableText("span", "t11-outfit-wardrobe", of.wardrobe || "", `${display}'s ${ofName.toLowerCase()}`,
            `Edit ${ofName.toLowerCase()} of ${display} (kept for its scenes ${t11Scenes(of.scenes)})`,
            (text) => ({ project: v2TurnState.project, character: c.name, outfit_index: ofIdx, text })));
        } else if (of.wardrobe && of.wardrobe !== c.desc) {
          ofHead.appendChild(t11El("span", "t11-outfit-wardrobe", of.wardrobe));
        } else if (!of.wardrobe && !c.desc) {
          ofHead.appendChild(t11El("span", "t11-outfit-wardrobe", "No wardrobe set in Step 09 yet."));
        }
        if (of.id && of.id !== "default") {
          const btnDelOf = t11Button("Delete outfit", "btn--ghost t11-danger",
            `Delete this outfit of ${display} (also removes it from Steps 09 and 11)`);
          btnDelOf.addEventListener("click", async () => {
            const ok = await showInstallApprovalModal(
              `Delete ${ofName.toLowerCase()} of ${display}?`,
              `This removes the outfit "${(of.wardrobe || "").slice(0, 80)}" from Step 12 and Step 11 (Cast), and deletes its turnaround pictures.\n\nClick OK to delete, or Cancel to keep it.`
            );
            if (!ok) return;
            setV2TurnStatus(`Deleting ${ofName.toLowerCase()} of ${display}…`);
            try {
              await callApi("/api/v2_wardrobe_state_delete", {
                project: v2TurnState.project,
                character: c.name,
                outfit_index: ofIdx,
              });
              await loadV2Turnarounds();
              setV2TurnStatus(`Deleted ${ofName.toLowerCase()} of ${display} (Step 09 updated too).`);
            } catch (err) {
              setV2TurnStatus(`Could not delete ${ofName.toLowerCase()} of ${display}: ` + (err.message || err), true);
            }
          });
          ofHead.appendChild(btnDelOf);
        }
        sec.appendChild(ofHead);

        // Two strips of four (0-135 degrees, then 180-315): backdrop, then picture and controls of each view in turn
        const strips = [t11El("div", "t11-sheet"), t11El("div", "t11-sheet t11-sheet--far")];
        strips.forEach((st) => st.appendChild(t11El("div", "t11-backdrop")));
        const ringDone = T11_RING.filter(([v]) => of.views && of.views[v] && of.views[v].has_image).length;
        const btnRing = t11Button(ringDone >= T11_RING.length ? "Full 360° drawn" : `Draw the missing views (${ringDone} of 8)`,
          "btn--secondary t11-ring",
          `Draw each missing view of ${display} in turn, each turned 45 degrees from the one before (Angles app)`);
        btnRing.disabled = ringDone >= T11_RING.length || !(of.views && of.views.front && of.views.front.has_image);
        if (!(of.views && of.views.front && of.views.front.has_image)) btnRing.title = `Draw the front of ${display} first.`;
        btnRing.addEventListener("click", async () => {
          btnRing.disabled = true;
          // in turning order: each view after the one it is turned from (the left side goes 315, 270, then 225)
          // the back before the rear 3/4: a four-legged animal's rear 3/4 is turned from its back
          const order = ["front", "three_quarter", "profile", "back", "back_three_quarter",
            "three_quarter_left", "profile_left", "back_three_quarter_left"];
          const offAngle = [];                            // a back the vision check did not see from directly behind
          for (const vk of order) {
            const vname = (T11_RING.find((x) => x[0] === vk) || [, , vk])[2];
            if (vk === "front" || (of.views[vk] && of.views[vk].has_image)) continue;
            setV2TurnStatus(`Drawing the ${vname} of ${display} (${ofName.toLowerCase()}), ${T11_DRAWN.includes(vk) ? "drawn" : "turned"} from the ${(T11_RING.find((x) => x[0] === T11_RING_FROM[vk]) || [, , ""])[2]}…`);
            try {
              const res = await callApi("/api/v2_turnaround_render", {
                project: v2TurnState.project, character: c.name, outfit_id: outfitId, view: vk,
                desc: c.desc, wardrobe: of.wardrobe || "", look: v2TurnState.look, engine: _currentV2VisualEngine(),
              });
              of.views[vk] = { has_image: true, image_url: res.image_url + "?t=" + Date.now() };
              for (const extra of res.also_saved || []) of.views[extra] = { has_image: true, image_url: "" };
              if (/NOT seen from directly behind/.test(res.model || "")) offAngle.push(vname);
            } catch (err) {
              setV2TurnStatus(`Stopped at the ${vname} of ${display}: ` + (err.message || err), true);
              renderV2Turnarounds();
              return;
            }
          }
          setV2TurnStatus(offAngle.length
            ? `Drew the full 360° turnaround of ${display} (${ofName.toLowerCase()}), but the ${offAngle.join(", ")} is not seen from directly behind after 3 tries: draw it again or upload one.`
            : `Drew the full 360° turnaround of ${display} (${ofName.toLowerCase()}).`, offAngle.length > 0);
          renderV2Turnarounds();
        });
        ofHead.insertBefore(btnRing, ofHead.querySelector(".t11-danger"));
        const hasOutfitFront = Boolean(of.views && of.views.front && of.views.front.has_image);
        const hasBaseFront = Boolean(outfits[0] && outfits[0].views && outfits[0].views.front && outfits[0].views.front.has_image);
        const hasFrontRef = hasOutfitFront || hasBaseFront;

        T11_RING.forEach(([vk, vlabel, vname], ringIdx) => {
          const col = ringIdx % 4;
          const sheet = strips[Math.floor(ringIdx / 4)];
          const vinfo = (of.views && of.views[vk]) || {};
          const fromView = T11_RING_FROM[vk];
          // the views past the side are turned from their neighbour, which must be drawn first
          const fromInfo = fromView && !T11_DRAWN.includes(vk) ? (of.views && of.views[fromView]) || {} : null;
          const needsFront = (vk !== "front" && !hasFrontRef) || Boolean(fromInfo && !fromInfo.has_image);
          const what = `the ${vname} of ${display} (${ofName.toLowerCase()})`;

          const frame = t11El("figure", "t11-frame");
          frame.style.gridColumn = String(col + 1);
          if (vinfo.has_image && vinfo.image_url) {
            const img = document.createElement("img");
            img.src = vinfo.image_url;
            img.alt = `${display}, ${ofName.toLowerCase()}, ${vname}`;
            img.loading = "lazy";
            t11Zoomable(img, vinfo.image_url);
            frame.appendChild(img);
          } else {
            frame.classList.add("t11-frame--empty");
            const fromLabel = fromInfo && hasFrontRef ? (T11_RING.find((x) => x[0] === fromView) || [, "front"])[1] : "Front";
            frame.appendChild(t11El("span", "", needsFront
              ? `Draw the ${fromLabel} view first. This view is that one turned 45°.` : "Not drawn yet"));
          }
          sheet.appendChild(frame);

          const box = t11El("div", "t11-view");
          box.style.gridColumn = String(col + 1);
          box.appendChild(t11El("span", "t11-caption", vlabel));

          const row = t11El("div", "t11-actions");
          // the button names the view to draw first: "Draw 270° first" (the 225° view is the 270° one turned 45°)
          const firstLabel = fromInfo && hasFrontRef
            ? `Draw ${((T11_RING.find((x) => x[0] === fromView) || [, ""])[1].match(/\d+°/) || ["that view"])[0]} first`
            : "Draw the front first";
          const btnGen = t11Button(
            vinfo.has_image ? "Draw again" : (needsFront ? firstLabel : "Draw"),
            (vinfo.has_image ? "btn--secondary" : "btn--primary") + " t11-draw"
          );
          if (needsFront) {
            btnGen.disabled = true;
            btnGen.title = fromInfo && hasFrontRef
              ? `The ${vname} is the ${(T11_RING.find((x) => x[0] === fromView) || [, , ""])[2]} turned 45 degrees. Draw that first.`
              : `The ${vname} is drawn from the front view. Draw or upload the front of ${display} first.`;
          } else if (vk !== "front") {
            btnGen.title = `Drawn from the front view of ${display}, so face, clothing and proportions match.`;
          }
          btnGen.addEventListener("click", async () => {
            const stopBusy = startBusyFeedback(btnGen, [box, frame], `Drawing ${what}…`);
            const refHint = vk !== "front"
              ? " from the front view"
              : (ident.has_canonical_ref && ident.ref_source_name ? ` from ${t11Name(ident.ref_source_name)}'s picture` : "");
            setV2TurnStatus(`Drawing ${what}${refHint}…`);
            try {
              const res = await callApi("/api/v2_turnaround_render", {
                project: v2TurnState.project,
                character: c.name,
                outfit_id: outfitId,
                view: vk,
                desc: c.desc,
                wardrobe: of.wardrobe || "",
                look: v2TurnState.look,
                fresh_seed: Boolean(vinfo.has_image),
                engine: _currentV2VisualEngine(),
              });
              of.views[vk] = { has_image: true, image_url: res.image_url + "?t=" + Date.now() };
              if (vk === "front") {
                await loadV2Turnarounds();
              } else {
                renderV2Turnarounds();
              }
              const cc = res.character_control || {};
              const model = res.model || "local";
              let refTag = res.model ? ` with ${res.model}` : "";
              if (cc.reference_reason === "same_character_costume_change" && cc.reference_source) {
                refTag = `, drawn from ${t11Name(cc.reference_source)}'s picture with ${model}`;
              } else if (cc.reference_reason === "front_view_angle_rotation") {
                refTag = `, drawn from the front view with ${model}`;
              } else if (cc.reference_reason === "explicit_twin" && cc.reference_source) {
                refTag = `, drawn from twin ${t11Name(cc.reference_source)} with ${model}`;
              } else if (cc.distinctness && cc.distinctness.diversified_retry) {
                refTag = `, redrawn with ${model} to look different from the rest of the cast`;
              }
              setV2TurnStatus(`Drew ${what}${refTag}.`, /NOT seen from directly behind/.test(model));
            } catch (err) {
              setV2TurnStatus(`Could not draw ${what}: ` + (err.message || err), true);
            } finally {
              stopBusy();
            }
          });

          const upIn = document.createElement("input");
          upIn.type = "file";
          upIn.accept = "image/*";
          upIn.hidden = true;
          const btnUp = t11Button("Upload", "btn--ghost", `Use your own picture as ${what}`);
          btnUp.addEventListener("click", () => upIn.click());
          upIn.addEventListener("change", () => {
            const f = upIn.files && upIn.files[0];
            if (!f) return;
            const reader = new FileReader();
            reader.onload = async () => {
              const stopBusy = startBusyFeedback(btnUp, [box, frame], `Uploading ${f.name}…`);
              try {
                const res = await callApi("/api/v2_turnaround_render", {
                  project: v2TurnState.project,
                  character: c.name,
                  outfit_id: outfitId,
                  view: vk,
                  image_base64: reader.result,
                });
                of.views[vk] = { has_image: true, image_url: res.image_url + "?t=" + Date.now() };
                renderV2Turnarounds();
                if (res.reference_prompt && window.studioRefPrompt) window.studioRefPrompt.show(res.reference_prompt);
                setV2TurnStatus(`Uploaded ${what}. Writing its prompt from the picture.`);
              } catch (err) {
                setV2TurnStatus(`Could not upload ${what}: ` + (err.message || err), true);
              } finally {
                stopBusy();
              }
            };
            reader.readAsDataURL(f);
          });
          row.append(btnGen, btnUp);

          if (vinfo.has_image) {
            const btnDelPic = t11Button("Delete", "btn--ghost t11-danger",
              `Delete ${what} so it is not used as a reference`);
            btnDelPic.addEventListener("click", async () => {
              const ok = await showInstallApprovalModal(
                `Delete ${what}?`,
                `The picture will no longer be used as a reference for turnarounds or keyframes.\n\nClick OK to delete, or Cancel to keep it.`
              );
              if (!ok) return;
              try {
                await callApi("/api/v2_turnaround_delete", {
                  project: v2TurnState.project,
                  character: c.name,
                  outfit_id: outfitId,
                  view: vk,
                });
                of.views[vk] = { has_image: false, image_url: "" };
                renderV2Turnarounds();
                setV2TurnStatus(`Deleted ${what}.`);
              } catch (err) {
                setV2TurnStatus(`Could not delete ${what}: ` + (err.message || err), true);
              }
            });
            row.appendChild(btnDelPic);
          }
          row.appendChild(upIn);
          box.appendChild(row);

          // Restyle the front view into another look (FLUX.2-klein-4B with the front as reference)
          if (vk === "front" && vinfo.has_image) {
            const restyleRow = t11El("div", "t11-restyle");
            const restyleSel = document.createElement("select");
            restyleSel.setAttribute("aria-label", `Style to restyle the front of ${display} into`);
            populateStyleSelect(restyleSel, c.style_override || v2TurnState.look || "claymation", null);
            const btnRestyle = t11Button("Restyle", "btn--secondary",
              "Redraw this front view in the chosen style, keeping the character and pose.");
            btnRestyle.addEventListener("click", async () => {
              const targetStyle = restyleSel.value;
              if (!targetStyle) return;
              const styleLbl = (V2_STYLE_RECIPES[targetStyle] || {}).label || targetStyle;
              const stopBusy = startBusyFeedback(btnRestyle, [box, frame], `Restyling ${display} as ${styleLbl}…`);
              setV2TurnStatus(`Restyling the front of ${display} (${ofName.toLowerCase()}) as ${styleLbl}…`);
              try {
                const res = await callApi("/api/v2_turnaround_restyle", {
                  project: v2TurnState.project,
                  character: c.name,
                  outfit_id: outfitId,
                  style_id: targetStyle,
                  desc: c.desc,
                  wardrobe: of.wardrobe || "",
                });
                of.views[vk] = { has_image: true, image_url: res.image_url + "?t=" + Date.now() };
                await loadV2Turnarounds();
                setV2TurnStatus(`Restyled ${display} as ${res.style_name || styleLbl} with ${res.model || "local"}.`);
              } catch (err) {
                setV2TurnStatus(`Could not restyle ${display}: ` + (err.message || err), true);
              } finally {
                stopBusy();
              }
            });
            restyleRow.append(restyleSel, btnRestyle);
            box.appendChild(restyleRow);
          }

          mountV2TurnPrompt(box, c.name, outfitId, vk, vlabel);
          mountRefPrompt(box, 12, `${c.name} (${vk.replace(/_/g, " ")}${of.id && of.id !== "default" ? ", " + of.id : ""})`, null);
          attachInlineDebugPane({
            card: box,
            mediaUrl: "/api/v2_turnaround_render",
            getBody: () => ({
              project: v2TurnState.project,
              character: c.name,
              outfit_id: outfitId,
              view: vk,
              desc: c.desc,
              wardrobe: of.wardrobe || "",
              look: v2TurnState.look,
              fresh_seed: Boolean(vinfo.has_image),
              engine: _currentV2VisualEngine(),
            }),
            onReload: () => loadV2Turnarounds(),
          });
          sheet.appendChild(box);
        });
        strips.forEach((st) => sec.appendChild(st));

        // Sheets drawn from the views
        const sheets = t11El("div", "t11-sheets");
        const frontOk = hasOutfitFront;
        [["canvas", "/api/v2_turnaround_views", "All views in one picture", "the views", "The 3/4, profile and back drawn together from the front view. Fills only views not drawn yet; drawn views are kept."],
         ["expressions", "/api/v2_expression_sheet", "Expression sheet", "the expression sheet", "Faces from Step 11, drawn from the front view."]
        ].forEach(([key, api, title, what, note]) => {
          const item = t11El("div", "t11-sheet-item");
          item.appendChild(t11El("h5", "", title));
          item.appendChild(t11El("p", "", note));
          const info = of[key] || {};
          if (info.has_image && info.image_url) {
            const im = document.createElement("img");
            im.src = info.image_url + "?t=" + Date.now();
            im.alt = `${display}, ${ofName.toLowerCase()}, ${title.toLowerCase()}`;
            im.loading = "lazy";
            t11Zoomable(im, info.image_url);
            item.appendChild(im);
          }
          const ctrls = t11El("div", "t11-sheet-ctrls");
          const b = t11Button(info.has_image ? "Draw again" : "Draw", "btn--primary",     // as the 3-panel sheet's
            frontOk ? `Draw ${what} of ${display} in one picture from the front view` : "Draw the front view first");
          b.disabled = !frontOk;
          b.addEventListener("click", async () => {
            const stopBusy = startBusyFeedback(b, item, `Drawing ${what} of ${display}…`);
            try {
              const res = await callApi(api, { project: v2TurnState.project, character: c.name, outfit_id: outfitId,
                                               engine: _currentV2VisualEngine() });
              setV2TurnStatus(res.status === "ok" ? `Drew ${what} of ${display} (${res.figures} figures).`
                                                  : `${display}: ${res.message || what + " not finished"}`, res.status !== "ok");
              await loadV2Turnarounds();
            } catch (err) {
              setV2TurnStatus(`Could not draw ${what} of ${display}: ` + (err.message || err), true);
            } finally {
              stopBusy();
            }
          });
          ctrls.appendChild(b);
          if (info.has_image && info.image_url) {           // Download and Delete, as on the 3-panel sheet
            const dl = t11El("a", "btn btn--ghost", "Download");
            dl.href = info.image_url;
            dl.download = `${c.slug || "character"}_${outfitId}_${key === "canvas" ? "views" : "expressions"}.png`;
            ctrls.appendChild(dl);
            const del = t11Button("Delete", "btn--ghost t11-danger", `Delete ${what} of ${display}`);
            del.addEventListener("click", async () => {
              if (!confirm(`Delete ${what} of ${display} (${ofName.toLowerCase()})?`)) return;
              del.disabled = true;
              try {
                await callApi("/api/v2_turnaround_delete", { project: v2TurnState.project, character: c.name,
                                                             outfit_id: outfitId, view: key === "canvas" ? "views" : "expressions" });
                of[key] = { has_image: false, image_url: "" };
                renderV2Turnarounds();
                setV2TurnStatus(`Deleted ${what} of ${display}.`);
              } catch (err) {
                setV2TurnStatus(`Could not delete ${what} of ${display}: ` + (err.message || err), true);
                del.disabled = false;
              }
            });
            ctrls.appendChild(del);
          }
          item.appendChild(ctrls);
          mountV2TurnPrompt(item, c.name, outfitId, key, title);
          sheets.appendChild(item);
        });

        // 3-panel sheet: close-up portrait, full body front, full body back (4:3)
        const shItem = t11El("div", "t11-sheet-item");
        shItem.appendChild(t11El("h5", "", "3-panel sheet"));
        shItem.appendChild(t11El("p", "", "Close-up portrait, full body front and full body back, 4:3."));
        const shInfo = of.sheet || {};
        if (shInfo.has_image && shInfo.image_url) {
          const shImg = document.createElement("img");
          shImg.src = shInfo.image_url + "?t=" + Date.now();
          shImg.alt = `${display}, ${ofName.toLowerCase()}, 3-panel sheet`;
          shImg.loading = "lazy";
          t11Zoomable(shImg, shInfo.image_url);
          shItem.appendChild(shImg);
        }
        const shCtrls = t11El("div", "t11-sheet-ctrls");
        const shModeSel = document.createElement("select");
        shModeSel.setAttribute("aria-label", `Style of the 3-panel sheet of ${display}`);
        [
          ["auto", "Style: the character's or the book's"],
          ["realistic", "Style: realistic photo (human actor)"],
          ["2d", "Style: 2D cartoon (1940s cel)"],
        ].forEach(([mv, ml]) => {
          const o = t11El("option", "", ml);
          o.value = mv;
          shModeSel.appendChild(o);
        });
        const btnSheet = t11Button(shInfo.has_image ? "Draw again" : "Draw", "btn--primary");
        btnSheet.addEventListener("click", async () => {
          const stopBusy = startBusyFeedback(btnSheet, shItem, `Drawing the 3-panel sheet of ${display}…`);
          setV2TurnStatus(`Drawing the 3-panel sheet of ${display} (portrait, front, back)…`);
          try {
            const res = await callApi("/api/v2_turnaround_sheet", {
              project: v2TurnState.project,
              character: c.name,
              outfit_id: outfitId,
              sheet_mode: shModeSel.value,
              desc: c.desc,
              wardrobe: of.wardrobe || "",
              look: v2TurnState.look,
              engine: _currentV2VisualEngine(),
            });
            of.sheet = { has_image: true, image_url: res.sheet_url + "?t=" + Date.now() };
            if (window.loadPCastRefs) window.loadPCastRefs();
            renderV2Turnarounds();
            setV2TurnStatus(`Drew the 3-panel sheet of ${display} (${res.style_id}, ${res.model || "local"}).`);
          } catch (err) {
            setV2TurnStatus(`Could not draw the 3-panel sheet of ${display}: ` + (err.message || err), true);
          } finally {
            stopBusy();
          }
        });
        shCtrls.append(shModeSel, btnSheet);
        if (shInfo.has_image && shInfo.image_url) {
          const dlLink = t11El("a", "btn btn--ghost", "Download");
          dlLink.href = shInfo.image_url;
          dlLink.download = `${c.slug || "character"}_sheet.png`;
          shCtrls.appendChild(dlLink);

          const btnDelSheet = t11Button("Delete", "btn--ghost t11-danger", `Delete the 3-panel sheet of ${display}`);
          btnDelSheet.addEventListener("click", async () => {
            if (!confirm(`Delete the 3-panel sheet of ${display} (${ofName.toLowerCase()})?`)) return;
            btnDelSheet.disabled = true;
            try {
              await callApi("/api/v2_turnaround_delete", {
                project: v2TurnState.project,
                character: c.name,
                outfit_id: outfitId,
                view: "sheet",
              });
              of.sheet = { has_image: false, image_url: "" };
              if (window.loadPCastRefs) window.loadPCastRefs();
              renderV2Turnarounds();
              setV2TurnStatus(`Deleted the 3-panel sheet of ${display}.`);
            } catch (err) {
              setV2TurnStatus(`Could not delete the 3-panel sheet of ${display}: ` + (err.message || err), true);
              btnDelSheet.disabled = false;
            }
          });
          shCtrls.appendChild(btnDelSheet);
        }
        shItem.appendChild(shCtrls);
        mountV2TurnPrompt(shItem, c.name, outfitId, "sheet", "3-panel sheet");
        sheets.appendChild(shItem);
        sec.appendChild(sheets);

        card.appendChild(sec);
      });

      list.appendChild(card);
    });

    loadV2TurnPrompts();
    scroller.scrollTop = savedY;
    requestAnimationFrame(() => { scroller.scrollTop = savedY; });
    const pending = [...list.querySelectorAll("img")].filter((im) => !im.complete);
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      list.style.minHeight = "";
      scroller.scrollTop = savedY;
    };
    if (!pending.length) {
      requestAnimationFrame(release);
    } else {
      let left = pending.length;
      pending.forEach((im) => {
        const done = () => { if (--left <= 0) release(); };
        im.addEventListener("load", done, { once: true });
        im.addEventListener("error", done, { once: true });
      });
      setTimeout(release, 5000);                 // a lazy picture far down may never load: let go anyway
    }
  }

  // Checks the cast when Step 12 opens. It fills the count on Resolve Decisions and never opens that window by itself.
  async function runV2Step10AutoAppearanceAudit(slug) {
    if (!slug) return;
    const outEl = $("v2EarlyAuditOut12");
    try {
      const res = await _v2AuditWithLog(outEl, "Step 12 appearance audit", (runId) => callApi("/api/v2_early_prompt_audit", {
        project: slug,
        step: 12,
        use_llm: false,
        auto_apply: false,
        record_sync: false,
        audit_run: runId,
      }));
      window._v2EarlyAuditCache = window._v2EarlyAuditCache || {};
      window._v2EarlyAuditCache[`${slug}:12`] = res;
      updateResolveBtnCount(12, res);
      const pending = _v2GetPendingDecisions(res);
      if (outEl) {
        if (pending.length > 0) {
          renderV2EarlyAuditPanel(12, outEl, res);
        } else {
          outEl.classList.add("hidden");
        }
      }
    } catch (e) {
      // Non-fatal: Step 12 still renders turnarounds even if audit call fails
    }
  }

  async function loadV2Turnarounds(opts = {}) {
    const slug = ($("proj")?.value || "").trim();
    if (!slug) return;
    try {
      await loadV2CharacterTypes();
      const data = await callApi(`/api/v2_turnarounds?project=${encodeURIComponent(slug)}`);
      v2TurnState = { project: slug, look: data.look || "pixar_3d", characters: data.characters || [] };
      renderV2Turnarounds();
      if (!opts.skipAutoAudit) {
        await runV2Step10AutoAppearanceAudit(slug);
      }
    } catch (e) {
      setV2TurnStatus("Could not load turnarounds: " + (e.message || e), true);
    }
  }

  function initV2Turnarounds() {
    const btnSync = $("bV2TurnSyncDescs");
    if (btnSync) {
      btnSync.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        if (!slug) {
          setV2TurnStatus("Select a book in Step 01 first.", true);
          return;
        }
        btnSync.disabled = true;
        setV2TurnStatus("Syncing character descriptions from Steps 08–09…");
        try {
          const res = await callApi("/api/v2_turnarounds_sync_descriptions", { project: slug });
          await loadV2Turnarounds();
          const n = Number(res?.updated || 0);
          setV2TurnStatus(
            n > 0
              ? `✓ Updated ${n} character description(s) from Steps 08–09 (${(res.characters || []).join(", ")}).`
              : "✓ All Step 12 character descriptions are already up to date."
          );
        } catch (err) {
          setV2TurnStatus("Could not sync descriptions: " + (err.message || err), true);
        } finally {
          btnSync.disabled = false;
        }
      });
    }
    const btnRel = $("bV2TurnReload");
    if (btnRel) btnRel.addEventListener("click", () => loadV2Turnarounds());
    const selProj = $("proj");
    if (selProj) selProj.addEventListener("change", () => { if (currentStep === 12) loadV2Turnarounds(); });

    // Wire Step 19 Two-Pass Hybrid Video Prompt Exporter
    const btnHybVid = $("bV2HybridPromptsGen");
    if (btnHybVid) {
      btnHybVid.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        const stEl = $("v2HybridVidStatus");
        if (!slug) { if (stEl) stEl.textContent = "Select a book in Step 01 first."; return; }
        btnHybVid.disabled = true;
        if (stEl) stEl.textContent = "Building Pass 1 (Real Plate with Gaps) + Pass 2 (Bring 2D Cast In) video prompts…";
        try {
          const res = await callApi("/api/v2_hybrid_video_prompts", {
            project: slug,
            scene_id: ($("v2HybridVidScene")?.value || "").trim(),
            gap_notes: ($("v2HybridVidGaps")?.value || "").trim(),
          });
          if ($("v2HybridP1Text")) $("v2HybridP1Text").value = res.pass1_prompt || "";
          if ($("v2HybridP2Text")) $("v2HybridP2Text").value = res.pass2_prompt || "";
          if ($("v2HybridPromptsOut")) $("v2HybridPromptsOut").style.display = "grid";
          if (stEl) stEl.textContent = `✓ Generated Two-Pass prompts for ${res.scene_id} (Live: ${(res.live_cast || []).join(", ")} · 2D: ${(res.cartoon_cast || []).join(", ")})`;
        } catch (err) {
          if (stEl) stEl.textContent = "Error: " + (err.message || err);
        } finally {
          btnHybVid.disabled = false;
        }
      });
    }
    const wireCopy = (btnId, taId) => {
      const b = $(btnId);
      if (!b) return;
      b.addEventListener("click", () => {
        const txt = $(taId)?.value || "";
        if (!txt) return;
        navigator.clipboard?.writeText(txt).catch(() => {});
        const prev = b.textContent;
        b.textContent = "✓ Copied!";
        setTimeout(() => { b.textContent = prev; }, 1200);
      });
    };
    wireCopy("bV2CopyHybridP1", "v2HybridP1Text");
    wireCopy("bV2CopyHybridP2", "v2HybridP2Text");
    wireCopy("bV2BeatPromptCopy", "v2BeatPromptOut");

    const btnBeatPrompt = $("bV2BeatPromptGen");
    if (btnBeatPrompt) {
      btnBeatPrompt.addEventListener("click", async () => {
        const slug = ($("proj")?.value || activeProject || "").trim();
        const stEl = $("v2LocalVideoStatus");
        if (!slug) { if (stEl) stEl.textContent = "Select a book in Step 01 first."; return; }
        btnBeatPrompt.disabled = true;
        if (stEl) stEl.textContent = "Building timed 0.0–Xs beat-by-beat motion prompt…";
        try {
          const res = await callApi("/api/v2_beat_motion_prompt", {
            project: slug,
            shot_id: ($("v2LocalVideoShotSelect")?.value || "").trim(),
            duration: parseFloat($("v2LocalVideoDuration")?.value || "6"),
          });
          if ($("v2BeatPromptOut")) $("v2BeatPromptOut").value = res.prompt || "";
          if ($("v2BeatPromptWrap")) $("v2BeatPromptWrap").style.display = "block";
          if ($("v2OmniPrompt") && res.prompt) $("v2OmniPrompt").value = res.prompt;
          if (stEl) stEl.textContent = `✓ Built ${res.duration}s beat-by-beat prompt for ${res.shot_id} (${res.style_name}).`;
        } catch (err) {
          if (stEl) stEl.textContent = "Beat prompt error: " + (err.message || err);
        } finally {
          btnBeatPrompt.disabled = false;
        }
      });
    }
  }

  // ===== STEPS 20-23: POLISH, TIMELINE, AUDIO MIX, PREMIERE & EXPORT =====
  let v2PostState = null;

  // Step 20 two-shot speaker targeting: one selector per speaking shot, saved per shot (polish.speaker_targets).
  async function loadV2LipsyncTargets(slug) {
    const box = $("v2LipsyncTargets");
    if (!box || !slug) return;
    let res;
    try {
      res = await callApi("/api/v2_lipsync_targets", { project: slug });
    } catch (e) {
      box.textContent = "Could not load speaking shots: " + (e.message || e);
      return;
    }
    const shots = (res && res.shots) || [];
    box.textContent = "";
    if (!shots.length) {
      box.textContent = "No speaking shots yet (needs a Step 19 clip and a Step 16 dialogue line).";
      return;
    }
    const sides = [["auto", "Auto"], ["left", "Speaker on left"], ["center", "Speaker in center"], ["right", "Speaker on right"], ["full", "Full frame (largest face)"]];
    shots.forEach(sh => {
      const row = document.createElement("label");
      row.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap";
      const lbl = document.createElement("span");
      lbl.style.cssText = "min-width:170px;color:" + (sh.is_two_shot ? "#fbbf24" : "#94a3b8");
      lbl.textContent = `${sh.shot_id} · ${sh.speaker || "?"}` + (sh.is_two_shot ? " (two-shot)" : "");
      const sel = document.createElement("select");
      sel.setAttribute("aria-label", `Speaker position for ${sh.shot_id}`);
      sel.style.cssText = "padding:3px 6px;background:var(--c-sunk);color:var(--c-strong);border:1px solid var(--c-line);border-radius:4px;font-size:11px";
      sides.forEach(([v, t]) => {
        const o = document.createElement("option");
        o.value = v;
        o.textContent = v === "auto" ? `Auto${sh.inferred_side ? ` (${sh.inferred_side})` : " (largest face)"}` : t;
        sel.appendChild(o);
      });
      sel.value = sh.box ? "auto" : (sh.side || "auto");
      const note = document.createElement("span");
      note.style.cssText = "color:var(--c-faint)";
      if (sh.box) note.textContent = "custom face box saved";
      sel.addEventListener("change", async () => {
        try {
          await callApi("/api/v2_lipsync_targets", { project: slug, shot_id: sh.shot_id, side: sel.value });
          note.style.color = "var(--c-ok)";
          note.textContent = "✓ saved";
        } catch (err) {
          note.style.color = "var(--c-red)";
          note.textContent = "Could not save: " + (err.message || err);
        }
      });
      row.appendChild(lbl);
      row.appendChild(sel);
      row.appendChild(note);
      box.appendChild(row);
    });
  }

  async function loadV2PostProd() {
    const slug = ($("proj")?.value || "").trim();
    if (!slug) return;
    loadV2LipsyncTargets(slug);
    if (window.loadMarketingHooks) window.loadMarketingHooks(slug);      // Step 23
    try {
      const data = await callApi(`/api/v2_postprod?project=${encodeURIComponent(slug)}`);
      v2PostState = data;
      const c = data.counts || {};

      // Step 20: Polish
      if ($("v2PolishBadge")) $("v2PolishBadge").textContent = `${c.videos || 0} Clips · ${c.dialogue_wavs || 0} Dialogue WAVs`;
      if ($("v2PolishLipDesc")) $("v2PolishLipDesc").textContent = `${c.dialogue_wavs || 0} rendered dialogue lines and ${c.videos || 0} video clips ready for synchronization in "${data.title}".`;
      if ($("v2PolishLipMode") && data.polish) {
        const defaultLip = v2SelectedHardware === "computer" ? "auto" : "gemini_native";
        $("v2PolishLipMode").value = data.polish.lipsync_mode || defaultLip;
      }
      const lsBadge = $("v2LipsyncEngineBadge");
      if (lsBadge && data.polish && data.polish.lipsync_engines) {
        const le = data.polish.lipsync_engines;
        const doneN = (data.polish.lipsync_done || []).length;
        if (le.latentsync) {
          lsBadge.className = "status-badge status-badge--synced";
          lsBadge.textContent = doneN ? `✓ LatentSync Ready (${doneN} synced)` : "✓ LatentSync 1.6 Ready";
        } else if (le.latentsync_missing_ckpt) {
          lsBadge.className = "status-badge status-badge--drift";
          lsBadge.textContent = "⚠ LatentSync checkpoint missing (latentsync_unet.pt)";
        } else if (le.liveportrait || le.wav2lip) {
          lsBadge.className = "status-badge status-badge--synced";
          lsBadge.textContent = le.liveportrait ? "✓ LivePortrait Ready" : "✓ Wav2Lip Ready";
        } else {
          lsBadge.className = "status-badge";
          lsBadge.textContent = "Install LatentSync in .local_ai/LatentSync";
        }
      }
      if ($("v2PolishUpscale") && data.polish) $("v2PolishUpscale").value = data.polish.upscale_target || "1080p";
      if (data.polish && window.studioEngines) window.studioEngines.pick($("v2UpscaleEngine"), data.polish.upscale_engine || "none");
      const upN = ((data.polish || {}).upscaled || []).length;
      if ($("v2PolishUpDesc")) $("v2PolishUpDesc").textContent = `Choose the final resolution, then an upscaler for the detail. ${upN ? `${upN} of ${c.videos || 0} clips are done.` : "No clip is done yet."}`;
      if ($("v2PolishDeflicker") && data.polish) $("v2PolishDeflicker").checked = Boolean(data.polish.deflicker);

      // Step 21: Timeline
      const tl = data.timeline || {};
      if ($("v2TlBadge")) $("v2TlBadge").textContent = `${(tl.scenes || []).length} Scenes · ${c.total_shots || 0} Shots`;
      if ($("v2TlSummary")) $("v2TlSummary").textContent = `"${data.title}" · ${c.total_shots || 0} shots (~${c.total_seconds || 0}s) · ${c.videos || 0} video clips · ${c.keyframes || 0} keyframes · ${c.dialogue_wavs || 0} dialogue tracks`;
      const xs = data.export_settings || {};             // the film's settings (File, Film Settings)
      const xfade = $("v2TlCrossfade");
      if (xfade) {
        const v = Number(xs.crossfade ?? tl.crossfade_sec ?? 0);
        let o = [...xfade.options].find((x) => Number(x.value) === v);
        if (!o) { o = new Option(`Crossfade: ${v}s`, String(v)); xfade.add(o); }
        xfade.value = o.value;
      }
      for (const [id, k] of [["v2ExpBurnCaptions", "burn_captions"], ["v2ExpSilenceCut", "silence_cut"], ["v2ExpFillerCut", "filler_cut"], ["v2ExpAutoReframe", "auto_reframe"]]) {
        if ($(id) && k in xs) $(id).checked = Boolean(xs[k]);
      }
      if ($("v2ExpCaptionStyle") && xs.caption_style) $("v2ExpCaptionStyle").value = xs.caption_style;
      const tracksEl = $("v2TlTracks");
      if (tracksEl) {
        tracksEl.innerHTML = "";
        const makeTrack = (label, color, items) => {
          const r = document.createElement("div");
          r.style.cssText = "background:var(--c-field);padding:8px 12px;border-radius:4px;display:flex;align-items:center;gap:12px";
          const l = document.createElement("span");
          l.style.cssText = `font-weight:700;color:${color};min-width:110px;font-size:11px`;
          l.textContent = label;
          const bar = document.createElement("div");
          bar.style.cssText = "flex:1;background:var(--c-line-soft);min-height:26px;border-radius:4px;display:flex;gap:2px;overflow-x:auto;padding:2px";
          items.forEach(([txt, bg, flex]) => {
            const seg = document.createElement("div");
            seg.style.cssText = `flex:${flex};min-width:54px;background:${bg};padding:4px 6px;font-size:10px;color:#fff;border-radius:3px;white-space:normal;word-break:break-word;line-height:1.25`;
            seg.textContent = txt;
            seg.title = txt;
            bar.appendChild(seg);
          });
          r.appendChild(l);
          r.appendChild(bar);
          tracksEl.appendChild(r);
        };
        const scSegs = (tl.scenes || []).length
          ? tl.scenes.map((s, i) => [`${s.id} (${s.shots}sh · ${s.seconds}s)`, i % 2 === 0 ? "#2563eb" : "#1d4ed8", Math.max(1, s.seconds)])
          : [["No shots yet (generate in Step 14)", "#334155", 1]];
        makeTrack("TRACK 1: VIDEO", "#f59e0b", scSegs);
        makeTrack("TRACK 2: DIALOGUE", "#10b981", [[`${c.dialogue_wavs || 0} rendered spoken dialogue WAV tracks`, c.dialogue_wavs ? "#059669" : "#334155", 1]]);
        makeTrack("TRACK 3: SCORE/SFX", "#a78bfa", [[`Foley: ${c.has_foley ? "Ready" : "Not rendered"} · Score: ${c.has_score ? "Ready" : "Not rendered"}`, (c.has_foley || c.has_score) ? "#7c3aed" : "#334155", 1]]);
      }

      // Step 22: Audio Mix
      const mx = data.mix || {};
      if ($("v2MixBadge")) $("v2MixBadge").textContent = mx.master_audio_url ? "✓ Master Mixed" : "Ready to Mix";
      if ($("v2MixDlgDesc")) $("v2MixDlgDesc").textContent = `${c.dialogue_wavs || 0} rendered dialogue WAV(s) found.`;
      if ($("v2MixFolDesc")) {
        const scFol = c.scene_foley || [];
        $("v2MixFolDesc").textContent = c.has_foley
          ? (scFol.length ? `✓ Foley ready: per-scene SFX for ${scFol.join(", ")} (mixed under those scenes' shots)` : "✓ Foley master WAV ready.")
          : "Not rendered yet (Step 17).";
        if ((c.clip_sounds || []).length) $("v2MixFolDesc").textContent += ` Pika's own sound is used for ${c.clip_sounds.join(", ")}.`;
      }
      if ($("v2MixScoDesc")) $("v2MixScoDesc").textContent = c.has_score ? "✓ Score master WAV ready." : "Not rendered yet (Step 17).";
      if ($("v2MixDlgRange")) { $("v2MixDlgRange").value = String(mx.dialogue_db ?? 0); if ($("v2MixDlgLbl")) $("v2MixDlgLbl").textContent = `Volume: ${mx.dialogue_db ?? 0} dB`; }
      if ($("v2MixFolRange")) { $("v2MixFolRange").value = String(mx.foley_db ?? -3); if ($("v2MixFolLbl")) $("v2MixFolLbl").textContent = `Volume: ${mx.foley_db ?? -3} dB`; }
      if ($("v2MixScoRange")) { $("v2MixScoRange").value = String(mx.score_db ?? -6); if ($("v2MixScoLbl")) $("v2MixScoLbl").textContent = `Volume: ${mx.score_db ?? -6} dB`; }
      if ($("v2MixDucking")) $("v2MixDucking").checked = Boolean(mx.ducking ?? true);
      _renderV2SoundPlayer("v2MixPlayerWrap", mx.master_audio_url || "", "Not mixed yet — click 🎚️ Mix & Preview Master Audio");

      // Step 23: Premiere & Export
      const ex = data.exports || {};
      if ($("v2ExpBadge")) $("v2ExpBadge").textContent = ex.preview_video_url ? "✓ Video Ready" : `"${data.title}"`;
      const th = $("v2TheaterContent");
      if (th) {
        th.innerHTML = "";
        if (ex.preview_video_url) {
          const vid = document.createElement("video");
          vid.controls = true;
          vid.src = ex.preview_video_url + "?t=" + Date.now();
          vid.style.cssText = "width:100%;height:100%;max-height:480px;background:#000";
          th.appendChild(vid);
        } else {
          const p = document.createElement("p");
          p.style.cssText = "color:var(--c-text);font-weight:600;margin:0;font-size:1.1rem";
          p.textContent = `${data.title} (Director's Cut)`;
          const sm = document.createElement("small");
          sm.style.cssText = "color:var(--c-muted);margin-top:6px";
          sm.textContent = `${c.videos || 0} video clip(s), ${c.keyframes || 0} keyframe(s), ${c.dialogue_wavs || 0} dialogue line(s) — click "🎬 Build & Download MP4" below to assemble your preview.`;
          th.appendChild(p);
          th.appendChild(sm);
        }
      }
    } catch (e) {
      if ($("v2ExpStatus")) $("v2ExpStatus").textContent = "Could not load post-production state: " + (e.message || e);
    }
  }

  function initV2PostProd() {
    const getSlug = () => ($("proj")?.value || "").trim();

    // Step 20 Run Real Local Lip-Sync
    const btnRunLip = $("bV2RunLipsync");
    if (btnRunLip) {
      btnRunLip.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const mode = $("v2PolishLipMode")?.value || "auto";
        const st = $("v2PolishStatus");
        const stopBusy = startBusyFeedback(btnRunLip, btnRunLip.closest(".deliverable-card"), `Running ${mode} lip-sync…`);
        if (st) { st.style.color = "var(--c-ok)"; st.textContent = `Running ${mode} lip-sync on speaking shots…`; }
        try {
          const res = typeof window.runRenderJob === "function"
            ? await window.runRenderJob("/api/v2_lipsync_run", { project: slug, mode }, {
                onProgress: (prog) => {
                  if (st && prog && prog.label) st.textContent = `🎤 ${prog.label} (${prog.step || 1}/${prog.total || "?"})…`;
                },
              })
            : await callApi("/api/v2_lipsync_run", { project: slug, mode });
          const nOk = (res && res.synced || []).length;
          const failedArr = (res && res.failed) || [];
          const nFail = failedArr.length;
          const firstErr = failedArr.length ? String(failedArr[0].error || failedArr[0].shot_id || "unknown error") : "";
          if (st) {
            if (nOk === 0 && nFail > 0) {
              st.style.color = "var(--c-red)";
              st.textContent = `❌ Lip-sync failed (0 synced, ${nFail} failed): ${firstErr}`;
            } else if (nFail > 0) {
              st.style.color = "var(--c-tungsten)";
              st.textContent = `⚠ Lip-sync partial (${res.mode || mode}): ${nOk} synced, ${nFail} failed — ${firstErr}`;
            } else {
              st.style.color = "var(--c-ok)";
              st.textContent = `✓ Lip-sync complete (${res.mode || mode}): ${nOk} speaking shot(s) synced.`;
            }
          }
          await loadV2PostProd();
        } catch (err) {
          if (err && err.name === "RenderCancelled") {
            if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = "⏹ Lip-sync cancelled."; }
            return;
          }
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Lip-sync error: " + (err.message || err); }
        } finally {
          stopBusy();
        }
      });
    }

    // Step 20 Upscale: every rendered clip with the picked engine, as a background job
    const btnUp = $("bV2RunUpscale"), selUp = $("v2UpscaleEngine");
    if (btnUp && selUp && window.studioEngines) {
      window.studioEngines.setUp(selUp, "upscale", [btnUp], $("v2PolishStatus"));
      btnUp.addEventListener("click", async () => {
        const slug = getSlug(), st = $("v2PolishStatus");
        if (!slug || !st) return;
        const say = (text, color = "#34d399") => { st.style.color = color; st.textContent = text; };
        const target = $("v2PolishUpscale")?.value || "none", deflicker = Boolean($("v2PolishDeflicker")?.checked);
        if (selUp.value === "none" && target === "none" && !deflicker) { say("Nothing to do: no upscaler, the clips' own size and no de-flickering are picked.", "#fbbf24"); return; }
        const stopBusy = startBusyFeedback(btnUp, btnUp.closest(".deliverable-card"), "Upscaling the clips…");
        try {
          const res = await window.runRenderJob("/api/v2_upscale_run", { project: slug, engine: selUp.value, target, deflicker },
            { onProgress: p => say(`🔍 ${p.label || "Upscaling"}${p.total ? ` (${p.step || 1}/${p.total})` : ""}…`) });
          const bad = res.failed || [], done = (res.upscaled || []).length;
          if (bad.length) say(`⚠ ${done} clip(s) done, ${bad.length} failed: ${bad[0].shot_id}: ${bad[0].error}`, "#fbbf24");
          else say(done ? `✓ ${done} clip(s) done${res.skipped ? `, ${res.skipped} already were` : ""}. The originals are in videos/pre_upscale/.` : "✓ Every clip already has these settings.");
          await loadV2PostProd();
        } catch (err) {
          if (err && err.name === "RenderCancelled") say("⏹ Upscaling cancelled.", "#fbbf24"); else say("Upscaling error: " + (err.message || err), "#f87171");
        } finally { stopBusy(); }
      });
    }

    // Step 20 Save
    const btnPolish = $("bV2PolishSave");
    if (btnPolish) {
      btnPolish.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2PolishStatus");
        try {
          await callApi("/api/v2_postprod_save", {
            project: slug,
            polish: {
              lipsync_mode: $("v2PolishLipMode")?.value || "gemini_native",
              upscale_target: $("v2PolishUpscale")?.value || "1080p",
              upscale_engine: $("v2UpscaleEngine")?.value || "none",
              deflicker: Boolean($("v2PolishDeflicker")?.checked),
            },
          });
          if (st) { st.style.color = "var(--c-ok)"; st.textContent = "✓ Saved Step 20 Lip-Sync & Upscaling settings."; }
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Error: " + (err.message || err); }
        }
      });
    }

    // Step 22 live slider labels
    [
      ["v2MixDlgRange", "v2MixDlgLbl"],
      ["v2MixFolRange", "v2MixFolLbl"],
      ["v2MixScoRange", "v2MixScoLbl"],
    ].forEach(([rid, lid]) => {
      const r = $(rid), l = $(lid);
      if (r && l) r.addEventListener("input", () => { l.textContent = `Volume: ${r.value} dB`; });
    });

    const btnMix = $("bV2MixRender");
    if (btnMix) {
      btnMix.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2MixStatus");
        const stopBusy = startBusyFeedback(btnMix, $("v2MixCard"), "Mixing Dialogue, Foley & Score stems…");
        if (st) { st.style.color = "var(--c-ok)"; st.textContent = "Mixing stems into master_mix.wav…"; }
        try {
          const res = await callApi("/api/v2_audio_mix_render", {
            project: slug,
            dialogue_db: parseFloat($("v2MixDlgRange")?.value || "0"),
            foley_db: parseFloat($("v2MixFolRange")?.value || "-3"),
            score_db: parseFloat($("v2MixScoRange")?.value || "-6"),
            ducking: Boolean($("v2MixDucking")?.checked),
            normalize_lufs: Boolean($("v2MixLufsNorm")?.checked),
          });
          const aud = _renderV2SoundPlayer("v2MixPlayerWrap", res.audio_url, "");
          const lufsTag = res.lufs_master && res.lufs_master.normalized && res.lufs_master.after_lufs != null
            ? ` · ${Number(res.lufs_master.after_lufs).toFixed(1)} LUFS`
            : "";
          if ($("v2MixBadge")) $("v2MixBadge").textContent = `✓ Mixed (${res.duration_sec || 0}s${lufsTag})`;
          if (st) st.textContent = `✓ Mixed master audio (${res.duration_sec || 0}s${lufsTag})!`;
          if (aud) aud.play().catch(() => {});
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Mix failed: " + (err.message || err); }
        } finally {
          stopBusy();
        }
      });
    }

    const btnLufsNorm = $("bV2MixLufsBtn");
    if (btnLufsNorm) {
      btnLufsNorm.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2MixStatus");
        btnLufsNorm.disabled = true;
        if (st) { st.style.color = "var(--c-ok)"; st.textContent = "Measuring loudness & normalizing master_mix.wav to -14 LUFS (48 kHz)…"; }
        try {
          const res = await callApi("/api/v2_lufs_normalize", { project: slug, target_lufs: -14.0 });
          _renderV2SoundPlayer("v2MixPlayerWrap", res.audio_url, "");
          const bL = res.before_lufs != null ? Number(res.before_lufs).toFixed(1) : "?";
          const aL = res.after_lufs != null ? Number(res.after_lufs).toFixed(1) : "-14.0";
          if (st) st.textContent = `✓ Normalized master audio: ${bL} LUFS ➔ ${aL} LUFS (48 kHz peak-limited).`;
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "LUFS normalize failed: " + (err.message || err); }
        } finally {
          btnLufsNorm.disabled = false;
        }
      });
    }

    // The export choices are settings of the film: saved when changed, so Make Full Film uses them too
    for (const [id, key] of [["v2TlCrossfade", "export.crossfade"], ["v2ExpBurnCaptions", "export.captions"], ["v2ExpCaptionStyle", "export.caption_style"],
      ["v2ExpSilenceCut", "export.cut_silence"], ["v2ExpFillerCut", "export.cut_fillers"], ["v2ExpAutoReframe", "export.reframe"]]) {
      const f = $(id);
      if (f) f.addEventListener("change", () => {
        const slug = getSlug();
        if (!slug) return;
        callApi("/api/film_settings", { project: slug, key, value: f.type === "checkbox" ? f.checked : key === "export.crossfade" ? Number(f.value) : f.value })
          .catch((err) => { const st = $("v2ExpStatus"); if (st) { st.style.color = "var(--c-red)"; st.textContent = "Not saved: " + (err.message || err); } });
      });
    }

    // Export helper for Steps 21 & 23
    const triggerExport = async (target, btn, statusId) => {
      const slug = getSlug();
      if (!slug) return;
      const st = $(statusId);
      const runtime = $("v2TlRuntime")?.value || "ffmpeg";
      const silenceCut = Boolean($("v2ExpSilenceCut")?.checked);
      const autoReframe = Boolean($("v2ExpAutoReframe")?.checked);
      const burnCaptions = Boolean($("v2ExpBurnCaptions")?.checked);
      const fillerCut = Boolean($("v2ExpFillerCut")?.checked);
      const captionStyle = $("v2ExpCaptionStyle")?.value || "safe";
      const stopBusy = startBusyFeedback(btn, null, `Building ${target} (${runtime})…`);
      if (st) { st.style.color = "var(--c-ok)"; st.textContent = `Building ${target} for "${slug}" (runtime: ${runtime})…`; }
      try {
        const body = {
          project: slug,
          target,
          runtime,
          crossfade: parseFloat($("v2TlCrossfade")?.value || "0"),
          silence_cut: silenceCut,
          auto_reframe: autoReframe,
          burn_captions: burnCaptions,
          filler_cut: fillerCut,
          caption_style: captionStyle,
        };
        const isFilm = target === "master_mp4" || target === "shorts_9x16";      // minutes of work: a background job that can be stopped
        const res = isFilm && window.runRenderJob
          ? await window.runRenderJob("/api/v2_export_make", body, { onProgress: p => { if (st && p.label) st.textContent = `🎬 ${p.label}${p.total ? ` (${p.step || 1}/${p.total})` : ""}…`; } })
          : await callApi("/api/v2_export_make", body);
        const capTag = res.captions_burned ? ` · 💬 ${res.captions_burned} caption cue(s) burned in (${res.caption_style || "safe"})` : "";
        const fillTag = res.fillers_removed ? ` · 🧹 ${res.fillers_removed} filler/retake cut(s)` : "";
        if (st) st.textContent = `✓ Ready: ${target}${capTag}${fillTag}`;
        if (res.video_url) await loadV2PostProd();
        if (res.download_url) window.open(res.download_url, "_blank");
      } catch (err) {
        if (err && err.name === "RenderCancelled") { if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = "⏹ Stopped. The film made before is still there."; } return; }
        if (st) { st.style.color = "var(--c-red)"; st.textContent = "Export failed: " + (err.message || err); }
      } finally {
        stopBusy();
      }
    };

    const btnTlQa = $("bV2TlQaCheck");
    if (btnTlQa) {
      btnTlQa.addEventListener("click", async () => {
        const slug = getSlug();
        const st = $("v2TlStatus");
        if (!slug) return;
        const runtime = $("v2TlRuntime")?.value || "ffmpeg";
        if (st) { st.style.color = "var(--c-ok)"; st.textContent = `Running Pre-Render QA Check (runtime: ${runtime})…`; }
        try {
          const tlScenes = (v2PostState && v2PostState.timeline && v2PostState.timeline.scenes) || [];
          const scenesPayload = tlScenes.length
            ? tlScenes.map((s, idx) => ({
                id: s.id || `S${idx + 1}`,
                visual_source: (v2PostState?.counts?.videos || 0) > 0 ? "ai_video" : "static_image",
                motion: idx % 2 === 0 ? "pan_left" : "zoom_in",
                duration_seconds: Number(s.seconds) || 4,
              }))
            : [{ id: "S001", visual_source: "ai_video", motion: "pan_left", duration_seconds: 4 }];
          const qa = await callApi("/api/qa/check", { scenes: scenesPayload, render_runtime: runtime });
          const verdict = (qa.verdict || "pass").toUpperCase();
          const avg = qa.average !== undefined ? ` (avg score: ${qa.average}/5)` : "";
          if (st) {
            st.style.color = verdict === "FAIL" ? "var(--c-red)" : "var(--c-ok)";
            st.textContent = `🛡️ Pre-Render QA Verdict: ${verdict}${avg} · Runtime: ${runtime}`;
          }
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Pre-Render QA failed: " + (err.message || err); }
        }
      });
    }

    const bindExp = (id, target, stId) => {
      const b = $(id);
      if (b) b.addEventListener("click", () => triggerExport(target, b, stId));
    };
    bindExp("bV2TlAssemble", "master_mp4", "v2TlStatus");
    bindExp("bV2TlEdl", "edl", "v2TlStatus");
    bindExp("bV2ExpMasterMp4", "master_mp4", "v2ExpStatus");
    bindExp("bV2ExpShorts", "shorts_9x16", "v2ExpStatus");
    bindExp("bV2ExpFountain", "fountain", "v2ExpStatus");
    bindExp("bV2ExpPitchPptx", "pitch_pptx", "v2ExpStatus");
    bindExp("bV2ExpProdXlsx", "prod_xlsx", "v2ExpStatus");
    bindExp("bV2ExpKdenlive", "kdenlive", "v2ExpStatus");
    bindExp("bV2ExpOtio", "otio", "v2ExpStatus");
    bindExp("bV2ExpEdl", "edl", "v2ExpStatus");
    bindExp("bV2ExpStems", "stems_zip", "v2ExpStatus");

    const loadExtTools = async () => {
      const box = $("v2ExtToolsList");
      if (!box) return;
      try {
        const data = await callApi("/api/external_tools");
        box.innerHTML = "";
        (data.tools || []).forEach((t) => {
          const chip = document.createElement("span");
          chip.style.cssText = t.installed
            ? "display:inline-flex;align-items:center;gap:6px;padding:3px 8px;border-radius:999px;background:#064e3b;color:#a7f3d0;border:1px solid #047857"
            : "display:inline-flex;align-items:center;gap:6px;padding:3px 8px;border-radius:999px;background:#1e293b;color:#94a3b8;border:1px solid #334155";
          chip.title = `${t.integration}${t.path ? " · " + t.path : ""}`;
          chip.textContent = `${t.installed ? "✓" : "○"} ${t.name}`;
          if (t.gui) {          // a window to open (not a command-line-only install such as HandBrakeCLI)
            const btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = "Open";
            btn.style.cssText = "margin-left:2px;padding:1px 6px;font-size:10px;border-radius:4px;border:1px solid var(--c-ok);background:var(--c-ok-bg);color:var(--c-ok);cursor:pointer";
            btn.addEventListener("click", async () => {
              try {
                await callApi("/api/external_tools/launch", { tool: t.id, project: _activeBookSlug() });
              } catch (err) {
                const st = $("v2ExpStatus");
                if (st) { st.style.color = "var(--c-red)"; st.textContent = `Could not launch ${t.name}: ${err.message || err}`; }
              }
            });
            chip.appendChild(btn);
          }
          box.appendChild(chip);
        });
      } catch (err) {
        box.textContent = "Could not load external tools: " + (err.message || err);
      }
    };
    const btnRefreshExt = $("bV2RefreshExtTools");
    if (btnRefreshExt) btnRefreshExt.addEventListener("click", loadExtTools);
    loadExtTools();

    // GitHub Update Checker, Popup Modal, and Notification ON/OFF Toggle
    const ghModal = $("v2GhUpdateModal");
    const ghList = $("v2GhUpdateList");
    const ghBadge = $("v2GhUpdateBadge");
    const ghMsg = $("v2GhUpdateMsg");
    const ghInlineSt = $("v2GhUpdateInlineStatus");
    const chkInlineNotif = $("chkGhUpdateNotif");
    const chkModalNotif = $("chkGhUpdateModalNotif");
    let ghLastItems = [];

    let ghNotifEnabled = chkInlineNotif ? chkInlineNotif.checked : (chkModalNotif ? chkModalNotif.checked : true);
    const syncNotifCheckboxes = (enabled) => {
      ghNotifEnabled = Boolean(enabled);
      if (chkInlineNotif) chkInlineNotif.checked = ghNotifEnabled;
      if (chkModalNotif) chkModalNotif.checked = ghNotifEnabled;
      const mbBtn = $("mbToggleUpdateNotif");
      const mbLbl = $("mbUpdateNotifLabel");
      if (mbBtn) mbBtn.setAttribute("aria-pressed", ghNotifEnabled ? "true" : "false");
      if (mbLbl) mbLbl.textContent = ghNotifEnabled ? "✓ Update Notifications" : "Update Notifications";
    };

    const setGhNotifPref = async (enabled) => {
      syncNotifCheckboxes(enabled);
      try {
        await callApi("/api/github_updates/prefs", { notifications_enabled: Boolean(enabled) });
        if (ghInlineSt) {
          ghInlineSt.style.color = "var(--c-muted)";
          ghInlineSt.textContent = enabled
            ? "🔔 GitHub update notifications turned ON."
            : "🔕 GitHub update notifications turned OFF (you can still click Check GitHub Updates anytime).";
        }
      } catch (err) {
        if (ghInlineSt) { ghInlineSt.style.color = "var(--c-red)"; ghInlineSt.textContent = "Failed to save notification setting: " + (err.message || err); }
      }
    };
    window.isV2UpdateNotificationsEnabled = () => ghNotifEnabled;
    window.setV2UpdateNotificationsEnabled = setGhNotifPref;

    const closeGhModal = () => {
      if (ghModal) ghModal.classList.remove("open");
    };

    const renderGhUpdateModal = (updates) => {
      if (!ghModal || !ghList) return;
      ghList.innerHTML = "";
      if (ghBadge) ghBadge.textContent = `${updates.length} update${updates.length === 1 ? "" : "s"}`;
      if (ghMsg) ghMsg.textContent = "";

      if (!updates.length) {
        const empty = document.createElement("div");
        empty.style.cssText = "padding:10px;border-radius:8px;background:var(--c-field);border:1px solid var(--c-line-soft);font-size:12.5px;color:var(--c-ok)";
        empty.textContent = "✓ All tracked GitHub repositories and tools are up to date.";
        ghList.appendChild(empty);
        return;
      }

      const refreshRemainingModal = (statusText) => {
        const remaining = ghList.querySelectorAll(".v2-gh-update-row").length;
        if (ghBadge) ghBadge.textContent = `${remaining} update${remaining === 1 ? "" : "s"}`;
        if (ghInlineSt && statusText) {
          ghInlineSt.style.color = "var(--c-ok)";
          ghInlineSt.textContent = statusText;
        }
        if (remaining === 0) {
          closeGhModal();
        }
      };

      updates.forEach((it) => {
        const row = document.createElement("div");
        row.className = "v2-gh-update-row";
        row.dataset.ghItemId = it.id;
        row.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:10px 12px;border-radius:8px;background:var(--c-field);border:1px solid var(--c-line)";

        const info = document.createElement("div");
        info.style.cssText = "display:flex;flex-direction:column;gap:3px;min-width:220px;flex:1";
        const title = document.createElement("div");
        title.style.cssText = "font-size:13px;font-weight:700;color:var(--c-strong)";
        title.textContent = `There is an update for ${it.name}`;
        const meta = document.createElement("div");
        meta.style.cssText = "font-size:11.5px;color:var(--c-muted)";
        meta.textContent = `${it.repo} · Installed: ${it.installed_version || "unknown"} → Latest: ${it.latest_version || "new"}`;
        info.appendChild(title);
        info.appendChild(meta);

        const actions = document.createElement("div");
        actions.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap";

        const btnUpd = document.createElement("button");
        btnUpd.type = "button";
        btnUpd.className = "btn btn--primary";
        btnUpd.style.cssText = "padding:5px 11px;font-size:12px";
        btnUpd.textContent = it.can_auto_update ? "⬇ Update" : "↗ Open Release";
        btnUpd.addEventListener("click", async () => {
          if (!it.can_auto_update) {
            if (it.release_url) window.open(it.release_url, "_blank", "noopener");
            if (it.latest_version) {
              try {
                await callApi("/api/github_updates/prefs", { dismiss_id: it.id, dismiss_version: it.latest_version });
              } catch (_) { /* ignore */ }
            }
            row.remove();
            refreshRemainingModal(`↗ Opened release page for ${it.name}.`);
            return;
          }
          btnUpd.disabled = true;
          btnUpd.textContent = "⏳ Updating…";
          if (ghMsg) { ghMsg.style.color = "var(--c-blue)"; ghMsg.textContent = `Updating ${it.name}…`; }
          try {
            const res = await callApi("/api/github_updates/apply", { id: it.id });
            if (res.ok) {
              const doneMsg = res.message || `Updated ${it.name}.`;
              if (ghMsg) { ghMsg.style.color = "var(--c-ok)"; ghMsg.textContent = doneMsg; }
              row.remove();
              loadExtTools();
              refreshRemainingModal(`✓ ${doneMsg}`);
            } else {
              btnUpd.disabled = false;
              btnUpd.textContent = "Retry";
              if (res.release_url && res.manual) window.open(res.release_url, "_blank", "noopener");
              if (ghMsg) { ghMsg.style.color = "var(--c-tungsten)"; ghMsg.textContent = res.error || res.message || `Update for ${it.name} requires manual download.`; }
            }
          } catch (err) {
            btnUpd.disabled = false;
            btnUpd.textContent = "Retry";
            if (ghMsg) { ghMsg.style.color = "var(--c-red)"; ghMsg.textContent = `Update failed for ${it.name}: ${err.message || err}`; }
          }
        });

        const btnSkip = document.createElement("button");
        btnSkip.type = "button";
        btnSkip.className = "btn btn--ghost";
        btnSkip.style.cssText = "padding:5px 10px;font-size:12px";
        btnSkip.textContent = "Don't Update";
        btnSkip.addEventListener("click", async () => {
          btnSkip.disabled = true;
          try {
            if (it.latest_version) {
              await callApi("/api/github_updates/prefs", { dismiss_id: it.id, dismiss_version: it.latest_version });
            }
            row.remove();
            const skipMsg = `Skipped update for ${it.name} (${it.latest_version || "latest"}).`;
            if (ghMsg) { ghMsg.style.color = "var(--c-muted)"; ghMsg.textContent = skipMsg; }
            refreshRemainingModal(skipMsg);
          } catch (err) {
            btnSkip.disabled = false;
            if (ghMsg) { ghMsg.style.color = "var(--c-red)"; ghMsg.textContent = "Could not dismiss: " + (err.message || err); }
          }
        });

        actions.appendChild(btnUpd);
        actions.appendChild(btnSkip);
        row.appendChild(info);
        row.appendChild(actions);
        ghList.appendChild(row);
      });
    };

    const checkGhUpdates = async ({ force = false, showEvenIfUpToDate = false } = {}) => {
      if (ghInlineSt && force) {
        ghInlineSt.style.color = "var(--c-blue)";
        ghInlineSt.textContent = "Checking installed GitHub repositories & tools for updates…";
      }
      try {
        const res = await callApi(`/api/github_updates${force ? "?force=1" : ""}`);
        syncNotifCheckboxes(res.notifications_enabled);
        ghLastItems = res.items || [];
        const available = ghLastItems.filter((it) => it.update_available);
        const toNotify = ghLastItems.filter((it) => it.notify);
        if (ghInlineSt) {
          ghInlineSt.style.color = available.length ? "var(--c-tungsten)" : "var(--c-ok)";
          ghInlineSt.textContent = available.length
            ? `🔄 ${available.length} GitHub update(s) available across ${ghLastItems.length} tracked item(s).`
            : `✓ Checked ${ghLastItems.length} GitHub item(s) — everything is up to date.`;
        }
        const modalItems = showEvenIfUpToDate ? available : toNotify;
        if ((showEvenIfUpToDate || (res.notifications_enabled && toNotify.length > 0)) && ghModal) {
          renderGhUpdateModal(modalItems);
          ghModal.classList.add("open");
        }
      } catch (err) {
        if (ghInlineSt && force) {
          ghInlineSt.style.color = "var(--c-red)";
          ghInlineSt.textContent = "GitHub update check failed: " + (err.message || err);
        }
      }
    };

    if (chkInlineNotif) chkInlineNotif.addEventListener("change", () => setGhNotifPref(chkInlineNotif.checked));
    if (chkModalNotif) chkModalNotif.addEventListener("change", () => setGhNotifPref(chkModalNotif.checked));
    if ($("bV2GhUpdateClose")) $("bV2GhUpdateClose").addEventListener("click", closeGhModal);
    if ($("bV2GhUpdateLater")) $("bV2GhUpdateLater").addEventListener("click", closeGhModal);
    if (ghModal) {
      ghModal.addEventListener("click", (e) => {
        if (e.target === ghModal) closeGhModal();
      });
    }
    if ($("bV2GhUpdateAll")) {
      $("bV2GhUpdateAll").addEventListener("click", async () => {
        const btnAll = $("bV2GhUpdateAll");
        const targets = ghLastItems.filter((it) => it.update_available && it.can_auto_update);
        if (!targets.length) {
          if (ghMsg) { ghMsg.style.color = "var(--c-muted)"; ghMsg.textContent = "No auto-updatable items pending."; }
          return;
        }
        btnAll.disabled = true;
        btnAll.textContent = "⏳ Updating All…";
        let okCount = 0;
        for (const it of targets) {
          if (ghMsg) { ghMsg.style.color = "var(--c-blue)"; ghMsg.textContent = `Updating ${it.name}…`; }
          try {
            const r = await callApi("/api/github_updates/apply", { id: it.id });
            if (r.ok) {
              okCount += 1;
              const rowEl = ghList && ghList.querySelector(`.v2-gh-update-row[data-gh-item-id="${it.id}"]`);
              if (rowEl) rowEl.remove();
            }
          } catch (_) { /* continue remaining items */ }
        }
        btnAll.disabled = false;
        btnAll.textContent = "⬇ Update All";
        const left = ghList ? ghList.querySelectorAll(".v2-gh-update-row").length : 0;
        if (ghBadge) ghBadge.textContent = `${left} update${left === 1 ? "" : "s"}`;
        const summaryMsg = `✓ Updated ${okCount} of ${targets.length} item(s).`;
        if (ghMsg) { ghMsg.style.color = "var(--c-ok)"; ghMsg.textContent = summaryMsg; }
        if (ghInlineSt) { ghInlineSt.style.color = "var(--c-ok)"; ghInlineSt.textContent = summaryMsg; }
        loadExtTools();
        if (left === 0) closeGhModal();
      });
    }
    if ($("bV2CheckGhUpdates")) {
      $("bV2CheckGhUpdates").addEventListener("click", () => checkGhUpdates({ force: true, showEvenIfUpToDate: true }));
    }
    window.checkV2AppUpdates = () => checkGhUpdates({ force: true, showEvenIfUpToDate: true });
    // Non-blocking startup update check (pops up only when notifications are ON and an update exists)
    setTimeout(() => checkGhUpdates({ force: false, showEvenIfUpToDate: false }), 1800);

    const btnExpAud = $("bV2ExpAudio");
    if (btnExpAud) {
      btnExpAud.addEventListener("click", () => {
        const url = v2PostState && v2PostState.exports && v2PostState.exports.master_audio_url;
        if (url) {
          window.open(url, "_blank");
        } else {
          const st = $("v2ExpStatus");
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Mix your master audio in Step 22 first."; }
        }
      });
    }

    const renderCapPreview = (cues, srtUrl, infoLine) => {
      const st = $("v2CaptionsStatus");
      const box = $("v2CaptionsPreview");
      if (st) {
        st.style.color = "var(--c-ok)";
        st.innerHTML = `${esc(infoLine)} ${srtUrl ? `· <a href="${esc(srtUrl)}" target="_blank" rel="noopener" style="color:var(--c-violet);text-decoration:underline">⬇ Download safe_captions.srt</a>` : ""}`;
      }
      if (box) {
        box.style.display = "block";
        box.textContent = (cues || []).slice(0, 40).map(c =>
          `[${Number(c.start).toFixed(2)}s–${Number(c.end).toFixed(2)}s · ${c.font_px || 56}px] ${c.text}`
        ).join("\n") || "(No caption cues generated yet)";
      }
    };

    const btnBuildCaps = $("bV2BuildCaptions");
    if (btnBuildCaps) {
      btnBuildCaps.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2CaptionsStatus");
        btnBuildCaps.disabled = true;
        if (st) { st.style.color = "var(--c-text)"; st.textContent = "Building Audio-First Clock & frame-snapped Reels safe-zone captions…"; }
        try {
          const res = await callApi("/api/v2_audio_first_clock", { project: slug, fps: 24, use_whisper: true });
          renderCapPreview(
            res.cues || [],
            res.srt_url,
            `✓ Built ${res.cue_count || 0} safe-zone caption cue(s) via ${res.engine || "clock"} (drift: ${res.sync_drift_ms ?? 0} ms · min ${res.min_caption_px || 56} px)`
          );
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Caption build failed: " + (err.message || err); }
        } finally {
          btnBuildCaps.disabled = false;
        }
      });
    }

    const btnCapFix = $("bV2CapFix");
    if (btnCapFix) {
      btnCapFix.addEventListener("click", async () => {
        const slug = getSlug();
        const findW = ($("v2CapFind")?.value || "").trim();
        const repW = ($("v2CapReplace")?.value || "").trim();
        const st = $("v2CaptionsStatus");
        if (!slug || !findW) {
          if (st) { st.style.color = "var(--c-tungsten)"; st.textContent = "Enter a word to find (e.g. Cloud) and its replacement (e.g. Claude)."; }
          return;
        }
        btnCapFix.disabled = true;
        try {
          const res = await callApi("/api/v2_caption_proofread", { project: slug, find: findW, replace: repW });
          renderCapPreview(
            res.cues || [],
            res.srt_url,
            `✓ Proofread applied: replaced "${findW}" ➔ "${repW}" in ${res.changed_cues || 0} cue(s) & updated safe_captions.srt`
          );
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Proofread failed: " + (err.message || err); }
        } finally {
          btnCapFix.disabled = false;
        }
      });
    }

    // Adder #1: Reference-Video -> Editing Style Guide Analyzer (Step 21)
    let pendingRefVidData = { base64: "", filename: "" };
    const refFileIn = $("v2RefVidFile");
    if (refFileIn) {
      refFileIn.addEventListener("change", () => {
        const f = refFileIn.files && refFileIn.files[0];
        if (!f) return;
        const st = $("v2RefVidStatus");
        if (st) { st.style.color = "var(--c-text)"; st.textContent = `Loaded reference file: ${f.name} (${(f.size / 1048576).toFixed(1)} MB) — click Analyze.`; }
        const rd = new FileReader();
        rd.onload = () => { pendingRefVidData = { base64: String(rd.result || ""), filename: f.name }; };
        rd.readAsDataURL(f);
      });
    }
    const btnRefAnalyze = $("bV2RefVidAnalyze");
    if (btnRefAnalyze) {
      btnRefAnalyze.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2RefVidStatus");
        const guideEl = $("v2RefVidGuide");
        const swEl = $("v2RefVidSwatches");
        btnRefAnalyze.disabled = true;
        if (st) { st.style.color = "var(--c-text)"; st.textContent = "Analyzing reference video cut rhythm, color palette & pacing…"; }
        try {
          const res = await callApi("/api/v2_editing_style_analyze", {
            project: slug,
            video_base64: pendingRefVidData.base64,
            filename: pendingRefVidData.filename,
            url: ($("v2RefVidUrl")?.value || "").trim(),
            use_whisper: Boolean($("v2RefVidWhisper")?.checked),
          });
          if (window.studioRefPrompt) window.studioRefPrompt.mountAll($("v2RefVidPrompts"), { step: 21 });   // the video's prompt is being written
          if ($("v2TlCrossfade") && res.recommended_crossfade != null) {
            $("v2TlCrossfade").value = String(res.recommended_crossfade);
          }
          if (st) {
            st.style.color = "var(--c-ok)";
            st.innerHTML = `✓ ${esc(res.pacing_label || "Style Guide Ready")} · Avg shot: ${res.avg_shot_seconds}s · Recommended crossfade: ${res.recommended_crossfade}s · <a href="${esc(res.guide_url || "#")}" target="_blank" rel="noopener" style="color:var(--c-blue);text-decoration:underline">Open Editing Style Guide.md</a>`;
          }
          if (swEl) {
            swEl.innerHTML = (res.palette || []).map(hx =>
              `<span style="display:inline-flex;align-items:center;gap:4px;padding:2px 6px;border-radius:4px;background:var(--c-sunk);border:1px solid var(--c-line);font-size:10px;color:var(--c-text)"><span style="width:12px;height:12px;border-radius:2px;background:${esc(hx)};display:inline-block"></span>${esc(hx)}</span>`
            ).join("");
          }
          if (guideEl && res.guide_markdown) {
            guideEl.style.display = "block";
            guideEl.textContent = res.guide_markdown;
          }
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Reference analysis failed: " + (err.message || err); }
        } finally {
          btnRefAnalyze.disabled = false;
        }
      });
    }

    // Adder #2: Dialogue & Narration Humanizer (Steps 08 & 16)
    const runHumanizer = async (btn, statusEl, dialogueOnly, reloadFn) => {
      const slug = getSlug();
      if (!slug) return;
      btn.disabled = true;
      if (statusEl) { statusEl.style.color = "var(--c-text)"; statusEl.textContent = "Humanizing AI clichés & smoothing spoken cadence…"; }
      try {
        const res = await callApi("/api/v2_humanize_script", { project: slug, apply: true, dialogue_only: dialogueOnly });
        if (statusEl) {
          statusEl.style.color = "var(--c-ok)";
          statusEl.textContent = res.lines_changed
            ? `✓ Humanized ${res.lines_changed} line(s) across ${res.scenes_scanned} scene(s).`
            : `✓ Scanned ${res.lines_scanned} line(s) — already sounded natural & human!`;
        }
        if (res.lines_changed && typeof reloadFn === "function") reloadFn();
      } catch (err) {
        if (statusEl) { statusEl.style.color = "var(--c-red)"; statusEl.textContent = "Humanizer failed: " + (err.message || err); }
      } finally {
        btn.disabled = false;
      }
    };
    const btnSpHum = $("bV2SpHumanize");
    if (btnSpHum) btnSpHum.addEventListener("click", () => runHumanizer(btnSpHum, $("v2SpHumanizeStatus"), false, () => { if (typeof loadV2Screenplay === "function") loadV2Screenplay(); }));
    const btnDlgHum = $("bV2DlgHumanize");
    if (btnDlgHum) btnDlgHum.addEventListener("click", () => runHumanizer(btnDlgHum, $("v2DialogueSummary"), true, () => { if (typeof loadV2Dialogue === "function") loadV2Dialogue(); }));

    // Adder #4: Code-Drawn Title Cards & Explainers (Step 21)
    const btnCdRender = $("bV2CdRender");
    if (btnCdRender) {
      btnCdRender.addEventListener("click", async () => {
        const slug = getSlug();
        if (!slug) return;
        const st = $("v2CdStatus");
        const prev = $("v2CdPreview");
        btnCdRender.disabled = true;
        if (st) { st.style.color = "var(--c-text)"; st.textContent = "Rendering deterministic code-drawn MP4…"; }
        try {
          const rawB = ($("v2CdBullets")?.value || "").trim();
          const bullets = rawB ? rawB.split("|").map(s => s.trim()).filter(Boolean) : [];
          const res = await callApi("/api/v2_code_drawn_render", {
            project: slug,
            template_id: $("v2CdTemplate")?.value || "cinema_title_card",
            title: ($("v2CdTitle")?.value || "").trim(),
            subtitle: ($("v2CdSubtitle")?.value || "").trim(),
            bullets,
            aspect: $("v2CdAspect")?.value || "16:9",
            duration: 4.0,
            fps: 30,
          });
          if (st) {
            st.style.color = "var(--c-ok)";
            st.innerHTML = `✓ Rendered ${esc(res.template_id)} (${res.aspect}, ${res.fps} fps) · <a href="${esc(res.download_url)}" target="_blank" rel="noopener" style="color:var(--c-tungsten-soft);text-decoration:underline">⬇ Download MP4</a>`;
          }
          if (prev && res.video_url) {
            prev.innerHTML = `<video controls playsinline src="${esc(res.video_url)}?t=${Date.now()}" style="max-width:420px;width:100%;border-radius:8px;border:1px solid var(--c-line)"></video>`;
          }
        } catch (err) {
          if (st) { st.style.color = "var(--c-red)"; st.textContent = "Render failed: " + (err.message || err); }
        } finally {
          btnCdRender.disabled = false;
        }
      });
    }

    const selProj = $("proj");
    if (selProj) {
      selProj.addEventListener("change", () => {
        if (currentStep >= 20 && currentStep <= 23) loadV2PostProd();
      if (currentStep === 21 && window.studioRefPrompt) window.studioRefPrompt.mountAll($("v2RefVidPrompts"), { step: 21 });
      });
    }
  }

  // ===== SPLASH SCREEN =====
  function hideSplashScreen() {
    const splash = $("splashScreen");
    if (splash && !splash.classList.contains("hidden")) {
      splash.classList.add("hidden");
      // Remove from DOM after transition to free memory
      setTimeout(() => { try { splash.remove(); } catch (_) {} }, 500);
    }
  }

  // ===== INITIALIZATION & BINDING =====
  window.addEventListener("DOMContentLoaded", () => {
    // Failsafe: never allow an init exception to trap the user on the splash screen
    setTimeout(hideSplashScreen, 3500);
    // Pipeline mode is the default: hide all classic panels below
    document.body.classList.remove("mode-unified");
    document.body.classList.add("mode-pipeline");

    initDirectStoryInput();
    initWorkbenchToggle();
    initV2Coverage();
    initV2Scope();
    initV2StoryBreakdown();
    initV2Screenplay();
    initV2Continuity();
    initV2Cast();
    initV2Styles();
    initV2Turnarounds();
    initV2Locations();
    initV2ShotList();
    initV2VoiceCast();
    initV2Dialogue();
    initV2SoundDesign();
    initV2Keyframes();
    initV2PostProd();
    initV2GeminiOmni();

    // Bind step pills in 6-phase bar & universal 🔄 Sync buttons on every step (01-23)
    enableHorizontalWheelScroll($("pipelinePhasesBar"));
    enableHorizontalWheelScroll($("workbenchPhasesBar"));
    initUniversalStepSyncButtons();
    initAllFreeLocalEngineFrames();
    document.querySelectorAll("#pipelinePhasesBar .step-pill[data-step]").forEach(pill => {
      pill.addEventListener("click", () => {
        const stepNum = parseInt(pill.dataset.step, 10);
        if (Number.isFinite(stepNum)) activateStep(stepNum);
      });
    });

    // Bind next/prev buttons in all step action docks (Approve & Next moves the step's changes to the later steps)
    document.querySelectorAll(".btn-step-next").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        handleV2ApproveNextClick();
      });
    });

    document.querySelectorAll(".btn-step-prev").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        activateStep(currentStep - 1);
      });
    });

    // Bind Re-sync storyline button
    document.querySelectorAll(".btn-resync-storyline").forEach(btn => {
      btn.addEventListener("click", triggerSelectiveStorylineRedo);
    });

    // Bind Audio Redo buttons
    document.querySelectorAll(".btn-audio-dialect").forEach(btn => {
      btn.addEventListener("click", () => {
        const dialect = btn.dataset.dialect || "british";
        triggerAudioRedo("dialogue", dialect);
      });
    });

    // Restore saved step if available
    let savedStep = 1;
    try {
      savedStep = parseInt(localStorage.getItem("studio_v2_active_step") || "1", 10) || 1;
      const scheme = localStorage.getItem("studio_v2_step_scheme");
      if (scheme !== "2" && scheme !== "3") {   // scheme 1 -> 2: Props became Step 09, old Steps 09-22 moved up one
        if (savedStep >= 9 && savedStep <= 22) savedStep += 1;
      }
      if (scheme !== "3") {                     // scheme 2 -> 3: Style (07) and Hardware (14) became Steps 02 and 03
        const to3 = { 2: 4, 3: 5, 4: 6, 5: 7, 6: 8, 7: 2, 8: 9, 9: 10, 10: 11, 11: 12, 12: 13, 13: 14, 14: 3 };
        savedStep = to3[savedStep] || savedStep;
        try {
          const old = JSON.parse(localStorage.getItem("studio_v2_step_overrides") || "{}");
          const moved = {};
          for (const [k, v] of Object.entries(old)) moved[String(to3[Number(k)] || k)] = v;
          localStorage.setItem("studio_v2_step_overrides", JSON.stringify(moved));
        } catch (_) {}
        localStorage.setItem("studio_v2_step_scheme", "3");
      }
    } catch (e) {}
    activateStep(savedStep);

    const selProjSync = $("proj");
    if (selProjSync) {
      selProjSync.addEventListener("change", () => loadV2WorkflowSync());
    }

    initKaggleHardwareSync();
    initV2DebugMediaTile();
    setTimeout(() => {
      checkStepStorylineDrift();
      loadV2WorkflowSync();
      loadV2Coverage();
      loadV2Scope();
      loadV2GeminiStatus();
      if (currentStep === 7) loadV2StoryBreakdown();
      if (currentStep === 8) loadV2Screenplay();
      if (currentStep === 9) loadV2Continuity();
      if (currentStep === 10) loadV2PropsBackdrops();
      if (currentStep === 11) loadV2Cast();
      if (currentStep === 12) loadV2Turnarounds();
      if (currentStep === 13) loadV2Locations();
      if (currentStep === 14) loadV2ShotList();
      if (currentStep === 15) loadV2VoiceCast();
      if (currentStep === 16) loadV2Dialogue();
      if (currentStep === 17) loadV2SoundDesign();
      if (currentStep === 18) loadV2Keyframes();
      if (currentStep >= 20 && currentStep <= 23) loadV2PostProd();
      if (currentStep === 21 && window.studioRefPrompt) window.studioRefPrompt.mountAll($("v2RefVidPrompts"), { step: 21 });

      // Hide splash screen after app initialization
      hideSplashScreen();
    }, 1200);
  });

  // Export methods for global access
  window.StudioV2 = {
    activateStep,
    loadV2Coverage,
    loadV2Scope,
    loadV2StoryBreakdown,
    loadV2Screenplay,
    loadV2Continuity,
    loadV2Cast,
    loadV2Turnarounds,
    loadV2Locations,
    loadV2ShotList,
    loadV2VoiceCast,
    loadV2Dialogue,
    loadV2SoundDesign,
    loadV2Keyframes,
    loadV2PostProd,
    loadV2GeminiStatus,
    triggerAudioRedo,
    triggerSelectiveStorylineRedo,
    checkStepStorylineDrift,
  };
})();
