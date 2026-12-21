// studio/home.js - the Home page shown after the splash screen (modelled on a creative-suite start page).
// Classic script: uses the shared globals ST (core.js, the /api/status answer), activateWorkspaceTab (shell.js) and window.StudioV2.
// The page is a full-screen layer over the Studio: the Studio keeps loading underneath, and the layer goes away when the user
// picks Pipeline, Create Anything, a quick action or a project to resume. View > Home (or the 🏠 header button) brings it back.
(function () {
  "use strict";

  const LAST_PROJECT_KEY = "studio_home_last_project";
  const el = (id) => document.getElementById(id);

  // ---------- show / hide ----------
  // While Home is open the Studio underneath is inert, so Tab and screen readers stay on the Home page. Dialogs are left out:
  // one opened over Home (File > Data Folders at the first start) was inert too, and ignored every click (2026-12-20).
  function studioSiblings() {
    const home = el("homePage");
    return [...document.body.children].filter((n) =>
      n !== home && n.id !== "splashScreen" && n.id !== "toast-container" && !/^(SCRIPT|STYLE|LINK|TEMPLATE|DIALOG)$/.test(n.tagName));
  }

  function showHome() {
    const home = el("homePage");
    if (!home) return;
    home.hidden = false;
    document.body.classList.add("home-open");
    studioSiblings().forEach((n) => n.setAttribute("inert", ""));
    renderProjects();
    const h = el("homeTitle");
    if (h) h.focus({ preventScroll: true });
  }

  function hideHome() {
    const home = el("homePage");
    if (!home || home.hidden) return;
    home.hidden = true;
    document.body.classList.remove("home-open");
    studioSiblings().forEach((n) => n.removeAttribute("inert"));
  }

  // ---------- navigation targets ----------
  function goWorkspace(ws) {
    hideHome();
    if (typeof activateWorkspaceTab === "function") activateWorkspaceTab(ws, true);
  }

  function goStep(stepNum) {
    hideHome();
    if (typeof activateWorkspaceTab === "function") activateWorkspaceTab("film-studio", true);
    if (window.StudioV2 && typeof window.StudioV2.activateStep === "function") {
      window.StudioV2.activateStep(stepNum);
    } else {
      const pill = document.querySelector(`#pipelinePhasesBar .step-pill[data-step="${stepNum}"]`);
      if (pill) pill.click();
    }
    window.scrollTo({ top: 0 });
  }

  function savedStep() {
    try { return parseInt(localStorage.getItem("studio_v2_active_step") || "1", 10) || 1; } catch (e) { return 1; }
  }

  function goCreateAnything(promptText) {
    const text = String(promptText || "").trim();
    goWorkspace("create-anything");
    if (!text) return;
    // The Text to Image frame at the top of Create Anything; the batch Prompts box when the frames are not there
    if (window.studioCreateAnything && window.studioCreateAnything.setPrompt(text)) return;
    const box = el("ptext");
    if (box) {
      // Add it as a new line: prompts already typed there (perhaps not saved yet) are kept
      const prev = box.value.replace(/\s+$/, "");
      box.value = prev ? `${prev}\n${text}` : text;
      box.dispatchEvent(new Event("input", { bubbles: true }));
      box.focus();
    }
  }

  function resumeProject(slug) {
    const sel = el("proj");
    if (!sel || ![...sel.options].some((o) => o.value === slug)) {
      // Said on the Home page itself: a toast would be under the Home layer
      const status = el("homeProjStatus");
      if (status) status.textContent = `Project "${slug}" is not in the Studio's project list yet. Press Refresh, then try again.`;
      return;
    }
    if (sel.value !== slug) {
      sel.value = slug;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }
    try { localStorage.setItem(LAST_PROJECT_KEY, slug); } catch (e) { /* private window */ }
    goStep(savedStep());
  }

  // ---------- Resume Project grid ----------
  // Projects already in projects/ (the books in books/ that were never started are left out: there is nothing to resume).
  function projectList() {
    const list = (typeof ST !== "undefined" && ST && Array.isArray(ST.projects)) ? ST.projects : null;
    return list ? list.filter((p) => p && p.slug && !p.not_started) : null;
  }

  function hueFor(slug) {
    let h = 0;
    for (const ch of slug) h = (h * 31 + ch.charCodeAt(0)) % 360;
    return h;
  }

  function initials(slug) {
    const parts = slug.split(/[-_\s]+/).filter(Boolean);
    return ((parts[0] || "?")[0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
  }

  function prettyName(slug) {
    return slug.replace(/[-_]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function metaLine(p) {
    const bits = [];
    if (p.chapters) bits.push(`${p.chapters} chapter${p.chapters === 1 ? "" : "s"}`);
    const nChars = Array.isArray(p.characters) ? p.characters.length : 0;
    if (nChars) bits.push(`${nChars} character${nChars === 1 ? "" : "s"}`);
    const films = p.have && p.have.films ? p.have.films : 0;
    if (films) bits.push(`${films} film${films === 1 ? "" : "s"}`);
    if (!bits.length) bits.push(p.legacy ? "Imported project" : "Just started");
    return bits.join(" · ");
  }

  function stageBadge(p) {
    if (p.have && p.have.films) return ["Film ready", "done"];
    if (p.built) return ["Shots built", "mid"];
    if (p.scripts) return ["Scripted", "mid"];
    return ["In progress", "new"];
  }

  function projectCard(p, isLast) {
    const card = document.createElement("article");
    card.className = "home-proj";
    card.style.setProperty("--h", String(hueFor(p.slug)));

    const thumb = document.createElement("div");
    thumb.className = "home-proj__thumb";
    thumb.setAttribute("aria-hidden", "true");
    thumb.textContent = initials(p.slug);
    const [badgeText, badgeKind] = stageBadge(p);
    const badge = document.createElement("span");
    badge.className = `home-proj__badge home-proj__badge--${badgeKind}`;
    badge.textContent = badgeText;
    thumb.appendChild(badge);

    const body = document.createElement("div");
    body.className = "home-proj__body";
    const title = document.createElement("h3");
    title.className = "home-proj__title";
    title.textContent = prettyName(p.slug);
    title.title = p.slug;
    const meta = document.createElement("p");
    meta.className = "home-proj__meta";
    meta.textContent = (isLast ? "Last opened · " : "") + metaLine(p);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "home-btn home-btn--ghost home-proj__resume";
    btn.textContent = "Resume";
    btn.setAttribute("aria-label", `Resume project ${p.slug}`);
    btn.addEventListener("click", () => resumeProject(p.slug));
    body.append(title, meta, btn);

    // The whole card opens the project too; the button is the keyboard / screen reader target.
    thumb.addEventListener("click", () => resumeProject(p.slug));
    card.append(thumb, body);
    return card;
  }

  function renderProjects() {
    const grid = el("homeProjGrid");
    const status = el("homeProjStatus");
    if (!grid || !status) return;
    const all = projectList();
    if (all === null) {
      status.textContent = "Loading your projects…";
      grid.replaceChildren();
      return;
    }
    let last = "";
    try { last = localStorage.getItem(LAST_PROJECT_KEY) || ""; } catch (e) { /* private window */ }
    const q = ((el("homeProjSearch") || {}).value || "").trim().toLowerCase();
    const list = all
      .filter((p) => !q || p.slug.toLowerCase().includes(q) || prettyName(p.slug).toLowerCase().includes(q))
      .sort((a, b) => (b.slug === last) - (a.slug === last) || a.slug.localeCompare(b.slug));

    grid.replaceChildren(...list.map((p) => projectCard(p, p.slug === last)));
    if (!all.length) {
      status.textContent = "No projects yet. Press Pipeline to start your first film from a book or a story.";
    } else if (!list.length) {
      status.textContent = `No project matches "${q}".`;
    } else {
      status.textContent = `${list.length} project${list.length === 1 ? "" : "s"}`;
    }
  }

  // ST arrives with the first /api/status answer, and the project list changes when a project is made or imported:
  // follow the Step 01 project picker (#proj), which core.js refills on every status load.
  function watchProjects() {
    const sel = el("proj");
    if (sel && "MutationObserver" in window) {
      new MutationObserver(() => { if (!el("homePage").hidden) renderProjects(); }).observe(sel, { childList: true });
    }
    let tries = 0;
    const timer = setInterval(() => {
      tries += 1;
      if (projectList() !== null || tries > 120) {
        clearInterval(timer);
        renderProjects();
      }
    }, 250);
  }

  // ---------- wiring ----------
  function init() {
    const home = el("homePage");
    if (!home) return;

    el("homeBtnPipeline").addEventListener("click", () => goStep(1));
    el("homePromptForm").addEventListener("submit", (e) => {
      e.preventDefault();
      goCreateAnything(el("homePromptInput").value);
    });
    home.querySelectorAll("[data-home-chip]").forEach((chip) => {
      chip.addEventListener("click", () => {
        const input = el("homePromptInput");
        input.value = chip.dataset.homeChip;
        input.focus();
      });
    });
    home.querySelectorAll("[data-home-go]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const go = btn.dataset.homeGo;
        if (go === "pipeline") goStep(1);
        else if (go === "create-anything") goCreateAnything("");
        else goWorkspace(go);
      });
    });
    el("homeBtnStudio").addEventListener("click", hideHome);
    el("homeProjSearch").addEventListener("input", renderProjects);
    el("homeProjRefresh").addEventListener("click", () => {
      if (typeof loadStatus === "function") Promise.resolve(loadStatus()).then(renderProjects).catch(renderProjects);
      else renderProjects();
    });

    const headerHome = el("headerHomeBtn");
    if (headerHome) headerHome.addEventListener("click", showHome);

    window.studioHome = { show: showHome, hide: hideHome, refresh: renderProjects };
    watchProjects();
    showHome();   // the splash screen fades out on top of it
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
