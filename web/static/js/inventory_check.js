// The downloaded models, checked by Studio at start and every minute while it runs (scripts/studio_app/inventory_check.py).
// This page asks for the check's "version": the first answer, and every new version after (a model downloaded or deleted),
// has every section of Models & Hardware read the inventory again: Downloaded models and the Video & Audio Models frames
// ("studio:inventory-checked", models_downloaded.js) and Suggested Models (models.js refreshSuggestions). When models were
// added or removed it says so and asks the user to restart Studio; the dialog closes with its OK button.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const ASK_EVERY_MS = 2000;          // until Studio's first check of this start is done
  const WATCH_EVERY_MS = 30000;       // after it: Studio reads the models again every minute
  let version = null;

  function fill(boxId, names) {
    const box = $(boxId); if (!box) return;
    const ul = box.querySelector("ul");
    ul.textContent = "";
    (names || []).forEach((n) => { const li = document.createElement("li"); li.textContent = n; ul.append(li); });
    box.hidden = !(names && names.length);
  }

  function show(res) {
    const dlg = $("invCheckDlg"); if (!dlg) return;
    fill("invCheckAdded", res.added);
    fill("invCheckRemoved", res.removed);
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    $("invCheckOk").focus();
  }

  function closeDlg() {
    const dlg = $("invCheckDlg"); if (!dlg) return;
    if (dlg.open) { if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open"); }
  }

  function refreshAll(res) {
    document.dispatchEvent(new CustomEvent("studio:inventory-checked", { detail: res }));     // Downloaded models + the frames
    if (typeof refreshSuggestions === "function") refreshSuggestions();                       // Suggested Models (models.js)
  }

  async function ask() {
    let res;
    try { res = await api("/api/models/inventory_check"); } catch (e) { res = null; }
    if (!res) { setTimeout(ask, WATCH_EVERY_MS); return; }         // Studio busy or restarting: ask again later
    if (!res.checked) { setTimeout(ask, ASK_EVERY_MS); return; }
    const v = Number(res.version || 0);
    if (version === null || v !== version) {
      version = v;
      refreshAll(res);
      if (res.changed) show(res);
    }
    setTimeout(ask, WATCH_EVERY_MS);
  }

  function init() {
    const ok = $("invCheckOk");
    if (ok) ok.addEventListener("click", (ev) => {
      ev.preventDefault();
      closeDlg();
      api("/api/models/inventory_check/ok", {}).catch(() => {});     // not shown again until the next change (other tabs, reloads)
    });
    ask();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
