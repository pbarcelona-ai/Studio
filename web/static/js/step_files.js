/* Each pipeline step's own folder: <project>/steps/<NN>_<id>/{prompts,pictures,videos} (scripts/studio_app/step_files.py).
 *
 * - Every step header gets a "📁 Step folder" button that shows that folder in Explorer / Finder.
 * - Every Open / Import button of a step (a file input inside the step's panel) first offers the files saved in that
 *   step's folder (prompts for a text input, pictures for an image input, videos for a video input), with
 *   "Browse computer…" for anything else. When the folder has nothing of that kind, the computer's picker opens directly.
 * - window.studioStepFiles.saveMedia() saves a picture or video into the step's folder (media_save_as.js uses it).
 * Prompts are written to the step's prompts/ folder by the server whenever a step saves one.
 */
(function () {
  "use strict";

  const KIND_NAMES = { prompts: "prompts", pictures: "pictures", videos: "videos" };

  function projectSlug() {
    const sel = document.getElementById("proj");
    return ((sel && sel.value) || "").trim();
  }

  function stepOf(el) {
    const panel = el && el.closest ? el.closest("section.step-panel[data-step]") : null;
    const n = panel ? Number(panel.dataset.step) : 0;
    return Number.isInteger(n) && n > 0 ? n : 0;
  }

  function token() {
    const meta = document.querySelector('meta[name="studio-token"]');
    const t = (meta && meta.getAttribute("content")) || "";
    return t && t !== "__TOKEN__" ? t : "";
  }

  async function call(url, body) {
    if (typeof window.api === "function") return window.api(url, body);
    const headers = { "Content-Type": "application/json" };
    if (token()) headers["X-Studio-Token"] = token();
    const r = await fetch(url, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  }

  function kindsFor(accept) {
    const a = String(accept || "").toLowerCase();
    const kinds = [];
    if (/image|\.png|\.jpe?g|\.webp/.test(a)) kinds.push("pictures");
    if (/video|\.mp4|\.webm|\.mov/.test(a)) kinds.push("videos");
    if (/text\/plain|\.txt\b/.test(a)) kinds.push("prompts");
    return kinds;
  }

  function stepLabel(step) {
    const panel = document.querySelector(`section.step-panel[data-step="${step}"]`);
    const h = panel && panel.querySelector("h2");
    return (h && h.textContent.trim()) || `Step ${String(step).padStart(2, "0")}`;
  }

  // ---- a short message in the corner, with an optional "Show folder" button
  function toast(text, step, kind, isError) {
    let box = document.getElementById("stepFilesToast");
    if (!box) {
      box = document.createElement("div");
      box.id = "stepFilesToast";
      box.className = "step-files-toast";
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      document.body.appendChild(box);
    }
    box.textContent = "";
    box.classList.toggle("step-files-toast--error", !!isError);
    const msg = document.createElement("span");
    msg.textContent = text;
    box.appendChild(msg);
    if (step) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--ghost";
      b.textContent = "📁 Show folder";
      b.addEventListener("click", () => openFolder(step, kind));
      box.appendChild(b);
    }
    box.hidden = false;
    clearTimeout(box._t);
    box._t = setTimeout(() => { box.hidden = true; }, 8000);
  }

  async function openFolder(step, kind) {
    const slug = projectSlug();
    if (!slug) { toast("Pick a project first.", 0, "", true); return; }
    try {
      const res = await call("/api/step_folder_open", { project: slug, step, kind: kind || "" });
      if (!res.opened) toast(`This computer cannot show folders. The folder is: ${res.folder}`, 0, "", false);
    } catch (err) {
      toast("Could not open the folder: " + (err.message || err), 0, "", true);
    }
  }

  // ---- the "📁 Step folder" button in every step header
  function addFolderButtons() {
    document.querySelectorAll("section.step-panel[data-step] > .step-zone-header").forEach((hdr) => {
      if (hdr.querySelector(":scope > .step-folder-btn")) return;
      const step = stepOf(hdr);
      if (!step) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn--ghost step-folder-btn";
      b.textContent = "📁 Step folder";
      b.title = "Show this step's folder in Explorer: the prompts, pictures and videos saved in this step";
      b.setAttribute("aria-label", `Show the folder of ${stepLabel(step)}`);
      b.addEventListener("click", () => openFolder(step, ""));
      const wrap = hdr.querySelector(":scope > .step-title-wrap");
      if (wrap && wrap.nextSibling) hdr.insertBefore(b, wrap.nextSibling);
      else hdr.appendChild(b);
    });
  }

  // ---- Open / Import: offer the step folder's files first
  let bypass = null;

  async function fileFromFolder(slug, step, kind, f) {
    if (kind === "prompts") {
      const res = await call(`/api/step_prompt?project=${encodeURIComponent(slug)}&step=${step}&name=${encodeURIComponent(f.name)}`);
      return new File([res.text || ""], f.name, { type: "text/plain" });
    }
    const headers = token() ? { "X-Studio-Token": token() } : {};
    const r = await fetch(f.url, { headers });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const blob = await r.blob();
    return new File([blob], f.name, { type: blob.type });
  }

  function useFile(input, file) {
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function browseComputer(input) {
    bypass = input;
    input.click();
  }

  async function openChooser(input, step, slug, kinds) {
    let lists;
    try {
      lists = await Promise.all(kinds.map((k) => call(`/api/step_files?project=${encodeURIComponent(slug)}&step=${step}&kind=${k}`)));
    } catch (_e) {
      browseComputer(input);
      return;
    }
    if (!lists.some((l) => l.files && l.files.length)) { browseComputer(input); return; }

    const dlg = document.createElement("dialog");
    dlg.className = "step-files-dialog";
    const closeDlg = () => {                     // also where <dialog>.close() is missing
      if (typeof dlg.close === "function" && dlg.open) dlg.close();
      dlg.remove();
    };
    dlg.setAttribute("aria-labelledby", "stepFilesDlgTitle");
    const h = document.createElement("h2");
    h.id = "stepFilesDlgTitle";
    h.textContent = `Open from ${stepLabel(step)}`;
    dlg.appendChild(h);
    lists.forEach((l) => {
      if (!l.files || !l.files.length) return;
      const sec = document.createElement("section");
      const h3 = document.createElement("h3");
      h3.textContent = `${KIND_NAMES[l.kind]} — ${l.folder}`;
      sec.appendChild(h3);
      const ul = document.createElement("ul");
      ul.className = "step-files-list";
      l.files.forEach((f) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn btn--ghost step-files-item";
        if (l.kind === "pictures" && f.url) {
          const img = document.createElement("img");
          img.src = f.url;
          img.alt = "";
          img.loading = "lazy";
          img.dataset.noSaveAs = "1";
          b.appendChild(img);
        }
        const nm = document.createElement("span");
        nm.textContent = f.name;
        b.appendChild(nm);
        b.addEventListener("click", async () => {
          b.disabled = true;
          try {
            useFile(input, await fileFromFolder(slug, step, l.kind, f));
            closeDlg();
          } catch (err) {
            b.disabled = false;
            toast(`Could not open ${f.name}: ` + (err.message || err), 0, "", true);
          }
        });
        li.appendChild(b);
        ul.appendChild(li);
      });
      sec.appendChild(ul);
      dlg.appendChild(sec);
    });
    const actions = document.createElement("div");
    actions.className = "card-head__actions step-files-actions";
    const bFolder = document.createElement("button");
    bFolder.type = "button";
    bFolder.className = "btn btn--ghost";
    bFolder.textContent = "📁 Show folder";
    bFolder.addEventListener("click", () => openFolder(step, kinds.length === 1 ? kinds[0] : ""));
    const bBrowse = document.createElement("button");
    bBrowse.type = "button";
    bBrowse.className = "btn btn--secondary";
    bBrowse.textContent = "💻 Browse computer…";
    bBrowse.addEventListener("click", () => { closeDlg(); browseComputer(input); });
    const bCancel = document.createElement("button");
    bCancel.type = "button";
    bCancel.className = "btn btn--ghost";
    bCancel.textContent = "Cancel";
    bCancel.addEventListener("click", closeDlg);
    actions.append(bFolder, bBrowse, bCancel);
    dlg.appendChild(actions);
    dlg.addEventListener("close", () => dlg.remove());        // Esc
    document.body.appendChild(dlg);
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  }

  document.addEventListener("click", (e) => {
    const input = e.target;
    if (!(input instanceof HTMLInputElement) || input.type !== "file") return;
    if (bypass === input) { bypass = null; return; }
    const step = stepOf(input);
    const slug = projectSlug();
    const kinds = kindsFor(input.accept);
    if (!step || !slug || !kinds.length) return;
    e.preventDefault();                 // instead of the computer's picker: this step's folder first
    openChooser(input, step, slug, kinds);
  }, true);

  // ---- Save a picture or video into the step's folder
  function blobToDataUrl(blob) {
    return new Promise((resolve, reject) => {
      const rd = new FileReader();
      rd.onload = () => resolve(String(rd.result || ""));
      rd.onerror = () => reject(new Error("could not read the picture"));
      rd.readAsDataURL(blob);
    });
  }

  /** Save the media element's picture or video as <step folder>/pictures|videos/<name>. Returns the saved path, or "" when cancelled. */
  async function saveMedia(el, url, suggestedName) {
    const step = stepOf(el);
    const slug = projectSlug();
    if (!step || !slug) return null;              // not in a step: the caller saves anywhere instead
    const isVideo = el.tagName === "VIDEO";
    const where = `${stepLabel(step).replace(/^Step (\d+):.*/, "Step $1")}'s ${isVideo ? "videos" : "pictures"} folder`;
    const name = window.prompt(`Save in ${where} as:`, suggestedName);
    if (name === null) return "";
    const body = { project: slug, step, name: name.replace(/\.[a-z0-9]{2,4}$/i, "").trim() };
    const u = new URL(url, window.location.href);
    if (u.origin === window.location.origin && u.pathname.startsWith(`/file/${slug}/`)) {
      body.url = u.pathname;
    } else {
      const headers = u.origin === window.location.origin && token() ? { "X-Studio-Token": token() } : {};
      const r = await fetch(url, { headers });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      body.data = await blobToDataUrl(await r.blob());
    }
    const res = await call("/api/step_media_save", body);
    toast(`Saved to ${res.saved}`, step, res.kind, false);
    return res.saved;
  }

  window.studioStepFiles = { saveMedia, openFolder, stepOf, kindsFor, call, toast, stepLabel };

  function init() {
    addFolderButtons();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
