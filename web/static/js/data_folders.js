// File > Data Folders (scripts/studio_app/data_folders.py): the user chooses where Studio keeps projects and books.
// Opened by itself once, at the first use of Studio (saved or Not now, it does not open by itself again); File > Data
// Folders opens it any time after.
// Save switches Studio to the folders at once (nothing is moved) and closes the dialog.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let ST = null;

  function msg(text, cls = "") { const m = $("dfMsg"); m.textContent = text; m.className = cls; }

  async function open(auto) {
    const dlg = $("dataFoldersDlg"); if (!dlg) return;
    try { ST = await api("/api/data_folders"); } catch (e) { if (!auto) alert(e.message || e); return; }
    if (auto && !ST.ask) return;
    if (auto) api("/api/data_folders/asked", {}).catch(() => {});   // first use only: it does not open by itself again
    $("dfProjects").value = ST.saved.projects || (ST.chosen ? ST.in_use.projects : ST.suggested.projects);
    $("dfBooks").value = ST.saved.books || (ST.chosen ? ST.in_use.books : ST.suggested.books);
    $("dfNow").textContent = ST.chosen ? `In use now: projects ${ST.in_use.projects}; books ${ST.in_use.books}.` : "";
    $("dfIntro").hidden = false;
    msg("");
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
  }
  window.openDataFolders = () => open(false);

  async function browse(ev) {
    const b = ev.target.closest("button[data-browse]"); if (!b) return;
    const input = $(b.dataset.browse);
    b.disabled = true;
    msg(`Choose the folder in the "${b.dataset.browse === "dfBooks" ? "Books" : "Projects"} folder" window that opened (on top of this page; `
      + "if you do not see it, it is on the taskbar). You can also type the folder in the box.");
    try {
      const r = await api("/api/data_folders/browse", { start: input.value, title: b.dataset.browse === "dfBooks" ? "Books folder" : "Projects folder" });
      if (r.path) input.value = r.path;
      msg("");
    } catch (e) { msg(e.message || String(e), "err"); }
    finally { b.disabled = false; }
  }

  async function save(ev) {
    ev.preventDefault();
    $("dfSave").disabled = true;
    try {
      ST = await api("/api/data_folders", { projects: $("dfProjects").value.trim(), books: $("dfBooks").value.trim() });
      const dlg = $("dataFoldersDlg");
      if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open");
      if (typeof window.showToast === "function") window.showToast(`Studio now uses ${ST.in_use.projects} and ${ST.in_use.books}`, "success");
      if (!window.STUDIO_NO_RELOAD) setTimeout(() => location.reload(), 1500);   // the project and book lists come from the new folders
    } catch (e) { msg(e.message || String(e), "err"); }
    finally { $("dfSave").disabled = false; }
  }

  function init() {
    const dlg = $("dataFoldersDlg"); if (!dlg) return;
    $("dfForm").addEventListener("submit", save);
    $("dfForm").addEventListener("click", browse);
    $("dfCancel").addEventListener("click", () => { if (typeof dlg.close === "function") dlg.close(); else dlg.removeAttribute("open"); });
    setTimeout(() => open(true), 800);                      // first start: ask once
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
