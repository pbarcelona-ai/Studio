/* Universal "Save As…" button for every image and video across Pistachio's Studio
 * (props, characters, turnarounds, 3-panel sheets, static sets, keyframes, video clips,
 * Create Anything outputs, Blender guides, and Premiere/Gallery media).
 *
 * Inside a pipeline step it saves into that step's own folder, <project>/steps/<NN>_<id>/pictures or videos
 * (step_files.js); Shift+click, or media outside the steps, uses the native OS Save As dialog
 * (File System Access API: showSaveFilePicker) when available in Chrome/Edge, with a filename-prompt +
 * Blob download fallback.
 */
(function () {
  "use strict";

  const MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
  };

  const EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
  };

  function getMediaUrl(el) {
    if (!el) return "";
    if (el.tagName === "VIDEO") {
      const direct = el.currentSrc || el.getAttribute("src") || "";
      if (direct) return direct;
      const srcEl = el.querySelector("source[src]");
      return (srcEl && srcEl.getAttribute("src")) || "";
    }
    return el.currentSrc || el.getAttribute("src") || "";
  }

  // Create Anything: only what the user made there gets a button, not the Visual Style samples or the pictures picked as input
  const CREATE_PAGE = "#panel-prompts";
  const CREATE_RESULTS = ".ca-frame__result, .ca-audio__box, #pRefResult, #pGallery";

  function neverSaved(el) {
    if (el.dataset && el.dataset.noSaveAs === "1") return true;
    if (!el.closest) return false;
    // not on the Prompt Library's tiles: they are reduced samples of a prompt, not results to keep
    if (el.closest(".studio-save-as-btn, #studioMenuBar, .size-guide, #panel-library .pz-tile")) return true;
    // not in Step 02 (Art Direction & Style): its pictures are style samples to choose from, not results to keep
    if (el.closest('section.step-panel[data-step="2"]')) return true;
    // not on the centrepieces (the Step 18 contact sheet and the others): each picture opens the card below it, and the
    // card has the save
    if (el.closest(".cp-host")) return true;
    return Boolean(el.closest(CREATE_PAGE)) && !el.closest(CREATE_RESULTS);
  }

  function isEligibleMedia(el) {
    if (!el || (el.tagName !== "IMG" && el.tagName !== "VIDEO")) return false;
    if (neverSaved(el)) return false;
    const url = getMediaUrl(el).trim();
    if (!url || url === window.location.href) return false;
    if (url.startsWith("data:image/svg+xml")) return false;
    if (el.tagName === "IMG") {
      const rect = el.getBoundingClientRect();
      if (el.complete && el.naturalWidth > 0 && el.naturalWidth < 36 && el.naturalHeight < 36) return false;
      if (rect.width > 0 && rect.width < 36 && rect.height > 0 && rect.height < 36) return false;
    }
    return true;
  }

  function sanitizeBaseName(raw, fallback) {
    const cleaned = String(raw || "")
      .replace(/[<>:"/\\|?*\x00-\x1f]+/g, "_")
      .replace(/\s+/g, "_")
      .replace(/_+/g, "_")
      .replace(/^[_.\-]+|[_.\-]+$/g, "")
      .slice(0, 90);
    return cleaned || fallback;
  }

  function suggestFilename(el, url, blobType) {
    const isVideo = el.tagName === "VIDEO" || String(blobType || "").startsWith("video/");
    let ext = MIME_EXT[String(blobType || "").toLowerCase().split(";")[0].trim()] || "";

    let urlBase = "";
    try {
      if (!url.startsWith("data:") && !url.startsWith("blob:")) {
        const u = new URL(url, window.location.href);
        const seg = decodeURIComponent((u.pathname.split("/").pop() || "").trim());
        if (seg && seg !== "file" && seg !== "download") {
          const dot = seg.lastIndexOf(".");
          if (dot > 0 && dot < seg.length - 1) {
            const urlExt = seg.slice(dot).toLowerCase();
            if (EXT_MIME[urlExt]) {
              if (!ext) ext = urlExt;
              urlBase = seg.slice(0, dot);
            } else {
              urlBase = seg;
            }
          } else {
            urlBase = seg;
          }
        }
      }
    } catch (_e) {
      // Ignore malformed URLs and fall back to alt/title
    }

    if (!ext) ext = isVideo ? ".mp4" : ".png";
    const altBase = sanitizeBaseName(el.getAttribute("alt") || el.getAttribute("title") || "", "");
    const base = sanitizeBaseName(urlBase || altBase, isVideo ? "studio_video" : "studio_image");
    return base.toLowerCase().endsWith(ext) ? base : base + ext;
  }

  function getStudioToken() {
    const meta = document.querySelector('meta[name="studio-token"]');
    return (meta && meta.getAttribute("content")) || "";
  }

  async function fetchMediaBlob(url) {
    const fetchOpts = {};
    try {
      const parsed = new URL(url, window.location.href);
      if (parsed.origin === window.location.origin && !url.startsWith("data:") && !url.startsWith("blob:")) {
        const tok = getStudioToken();
        if (tok) fetchOpts.headers = { "X-Studio-Token": tok };
      }
    } catch (_e) {
      // data: or blob: URL
    }
    const resp = await fetch(url, fetchOpts);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return await resp.blob();
  }

  function triggerBlobDownload(blob, filename) {
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      a.remove();
      URL.revokeObjectURL(objUrl);
    }, 1500);
  }

  // The suggested name in a step folder: what the picture shows ("Panther front view"), else the file's own name
  function stepFolderName(el, url) {
    const described = (el.getAttribute("alt") || el.getAttribute("title") || "").trim();
    return described || suggestFilename(el, url, "").replace(/\.[^.]+$/, "");
  }

  async function saveMediaAs(el, btn, ev) {
    const url = getMediaUrl(el).trim();
    if (!url) return;
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = btn.classList.contains("studio-save-as-btn--compact") ? "⏳" : "⏳ Saving…";
    const sf = window.studioStepFiles;
    if (!(ev && ev.shiftKey) && sf && sf.stepOf(el)) {
      // in a step: into that step's pictures/ or videos/ folder
      try {
        const saved = await sf.saveMedia(el, url, stepFolderName(el, url));
        if (saved !== null) {
          btn.textContent = saved ? (btn.classList.contains("studio-save-as-btn--compact") ? "✓" : "✓ Saved") : origText;
          setTimeout(() => { btn.textContent = origText; btn.disabled = false; }, saved ? 1600 : 0);
          return;
        }
      } catch (err) {
        btn.textContent = btn.classList.contains("studio-save-as-btn--compact") ? "!" : "Save failed";
        setTimeout(() => { btn.textContent = origText; btn.disabled = false; }, 2000);
        if (window.console && window.console.warn) window.console.warn("[media_save_as] Could not save into the step folder:", err);
        return;
      }
    }
    try {
      const blob = await fetchMediaBlob(url);
      const suggested = suggestFilename(el, url, blob.type);
      const dot = suggested.lastIndexOf(".");
      const ext = dot > 0 ? suggested.slice(dot).toLowerCase() : (el.tagName === "VIDEO" ? ".mp4" : ".png");
      const mime = EXT_MIME[ext] || blob.type || (el.tagName === "VIDEO" ? "video/mp4" : "image/png");
      const isVideo = mime.startsWith("video/");

      if (typeof window.showSaveFilePicker === "function") {
        try {
          const handle = await window.showSaveFilePicker({
            suggestedName: suggested,
            types: [
              {
                description: isVideo ? "Video File" : "Image File",
                accept: { [mime]: [ext] },
              },
            ],
          });
          const writable = await handle.createWritable();
          await writable.write(blob);
          await writable.close();
          btn.textContent = btn.classList.contains("studio-save-as-btn--compact") ? "✓" : "✓ Saved";
          setTimeout(() => {
            btn.textContent = origText;
            btn.disabled = false;
          }, 1600);
          return;
        } catch (err) {
          if (err && err.name === "AbortError") {
            btn.textContent = origText;
            btn.disabled = false;
            return;
          }
          // Fall through to filename prompt + Blob download if picker is unavailable/blocked
        }
      }

      const chosen = window.prompt("Save As filename:", suggested);
      if (chosen === null) {
        btn.textContent = origText;
        btn.disabled = false;
        return;
      }
      let finalName = sanitizeBaseName(chosen.replace(/\.[^.]+$/, ""), "studio_media");
      const chosenDot = chosen.lastIndexOf(".");
      const chosenExt = chosenDot > 0 ? chosen.slice(chosenDot).toLowerCase() : "";
      finalName += EXT_MIME[chosenExt] ? chosenExt : ext;
      triggerBlobDownload(blob, finalName);
      btn.textContent = btn.classList.contains("studio-save-as-btn--compact") ? "✓" : "✓ Saved";
      setTimeout(() => {
        btn.textContent = origText;
        btn.disabled = false;
      }, 1600);
    } catch (err) {
      btn.textContent = btn.classList.contains("studio-save-as-btn--compact") ? "!" : "Save failed";
      setTimeout(() => {
        btn.textContent = origText;
        btn.disabled = false;
      }, 2000);
      if (window.console && window.console.warn) {
        window.console.warn("[media_save_as] Could not save media:", err);
      }
    }
  }

  function updateButtonVisualState(el, btn, host) {
    const hidden =
      el.style.display === "none" ||
      el.hidden ||
      el.classList.contains("hidden") ||
      !isEligibleMedia(el);
    if (host && host.classList.contains("studio-media-save-host--wrapped")) {
      host.style.display = hidden && (el.style.display === "none" || el.hidden || el.classList.contains("hidden")) ? "none" : "";
    }
    btn.style.display = hidden ? "none" : "";
    // the button sits in a strip beside the picture, not on it: the host keeps room for it only while it shows
    if (host) host.classList.toggle("studio-media-save-host--side", !hidden);
    if (!hidden) {
      btn.classList.add("studio-save-as-btn--compact");
      if (!btn.disabled) btn.textContent = "💾";
    }
  }

  function ensureHost(el) {
    const parent = el.parentElement;
    if (!parent) return null;

    if (parent.classList.contains("studio-media-save-host")) {
      return parent;
    }

    // Reuse parent directly when it is already a dedicated single-media container
    // (e.g., thumbnail box with [img] or [img, label-span], or video theater container).
    const mediaSiblings = parent.querySelectorAll(":scope > img, :scope > video").length;
    const nonMediaChildren = [...parent.children].filter(
      (ch) => ch !== el && !ch.classList.contains("studio-save-as-btn")
    );
    const onlySimpleOverlays = nonMediaChildren.every(
      (ch) => ch.tagName === "SPAN" || ch.tagName === "SMALL" || ch.tagName === "FIGCAPTION"
    );
    const parentPos = window.getComputedStyle(parent).position;
    // the parent is the picture's frame only when the picture fills it; otherwise (a picture in a line of text, a small
    // picture in a wide card) the save beside it would land at the far edge of the parent
    const cs = window.getComputedStyle(parent);
    const inner = parent.clientWidth - (parseFloat(cs.paddingLeft) || 0) - (parseFloat(cs.paddingRight) || 0);
    const w = el.getBoundingClientRect().width;
    const fills = w > 0 ? w >= inner - 2 : !/px$/.test((el.style.width || "").trim());
    const isDedicatedBox =
      fills &&
      mediaSiblings === 1 &&
      (nonMediaChildren.length === 0 || (onlySimpleOverlays && parentPos !== "static"));

    if (isDedicatedBox && parent.tagName !== "BODY" && parent.tagName !== "MAIN" && parent.tagName !== "SECTION") {
      parent.classList.add("studio-media-save-host");
      if (parentPos === "static") parent.style.position = "relative";
      return parent;
    }

    // Otherwise wrap the media element cleanly in an inline/block host matching its layout
    const wrap = document.createElement("span");
    wrap.className = "studio-media-save-host studio-media-save-host--wrapped";
    const wStyle = (el.style.width || "").trim();
    if (wStyle === "100%" || el.tagName === "VIDEO") {
      wrap.classList.add("studio-media-save-host--block");
    } else if (wStyle) {
      wrap.style.width = wStyle;
      el.style.width = "100%";
      if (el.style.flexShrink) {
        wrap.style.flexShrink = el.style.flexShrink;
      }
    }
    if (el.style.display === "none") {
      wrap.style.display = "none";
    }
    parent.insertBefore(wrap, el);
    wrap.appendChild(el);
    return wrap;
  }

  function attachSaveAs(el) {
    if (!el || (el.tagName !== "IMG" && el.tagName !== "VIDEO")) return;
    if (neverSaved(el)) return;

    const existingId = el.dataset.saveAsAttached;
    if (existingId) {
      const host = el.parentElement;
      const btn = host && host.querySelector(":scope > .studio-save-as-btn");
      if (btn) updateButtonVisualState(el, btn, host);
      return;
    }

    if (!isEligibleMedia(el)) {
      // Wait for load/src change if currently empty or hidden
      if (!el.dataset.saveAsWatchLoad) {
        el.dataset.saveAsWatchLoad = "1";
        el.addEventListener("load", () => attachSaveAs(el));
        el.addEventListener("loadedmetadata", () => attachSaveAs(el));
      }
      return;
    }

    const host = ensureHost(el);
    if (!host) return;
    let btn = host.querySelector(":scope > .studio-save-as-btn");
    if (!btn) {
      btn = document.createElement("button");
      btn.type = "button";
      btn.className = "studio-save-as-btn";
      btn.title = (el.tagName === "VIDEO" ? "Save video" : "Save image")
        + (el.closest && el.closest("section.step-panel[data-step]") ? " into this step's folder (Shift+click: save anywhere)" : " as…");
      btn.setAttribute("aria-label", btn.title);
      btn.textContent = "💾";
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        saveMediaAs(el, btn, e);
      });
      host.appendChild(btn);
    }

    el.dataset.saveAsAttached = "1";
    updateButtonVisualState(el, btn, host);
    if (!el.dataset.saveAsWatchLoad) {
      el.dataset.saveAsWatchLoad = "1";
      el.addEventListener("load", () => updateButtonVisualState(el, btn, host));
      el.addEventListener("loadedmetadata", () => updateButtonVisualState(el, btn, host));
    }
  }

  function scanTree(root) {
    if (!root || root.nodeType !== 1) return;
    if (root.tagName === "IMG" || root.tagName === "VIDEO") {
      attachSaveAs(root);
      return;
    }
    const list = root.querySelectorAll("img, video");
    for (let i = 0; i < list.length; i++) {
      attachSaveAs(list[i]);
    }
  }

  let scheduled = false;
  function scheduleFullScan() {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      scanTree(document.body);
    });
  }

  function init() {
    scanTree(document.body);
    const mo = new MutationObserver((mutations) => {
      for (let i = 0; i < mutations.length; i++) {
        const m = mutations[i];
        if (m.type === "attributes") {
          if (m.target && (m.target.tagName === "IMG" || m.target.tagName === "VIDEO")) {
            attachSaveAs(m.target);
          } else if (m.target && m.target.tagName === "SOURCE" && m.target.parentElement) {
            attachSaveAs(m.target.parentElement);
          }
        } else if (m.addedNodes && m.addedNodes.length) {
          for (let j = 0; j < m.addedNodes.length; j++) {
            const node = m.addedNodes[j];
            if (node && node.nodeType === 1) {
              if (node.classList && (node.classList.contains("studio-save-as-btn") || node.classList.contains("studio-media-save-host--wrapped"))) {
                continue;
              }
              scanTree(node);
            }
          }
        }
      }
    });
    mo.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["src", "style", "class", "hidden"],
    });
    window.addEventListener("resize", scheduleFullScan);
    window.studioSaveMediaAs = saveMediaAs;
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
