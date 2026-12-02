// studio/media_live.js - pictures and clips made locally show up in Studio without a reload.
// Polls GET /api/media_changes (server: studio_app/media_watch.py) every few seconds while the page is visible.
// - A picture or clip already on the page (<img>, <video>, <source> pointing at /file/<project>/<path> or
//   /thumb/<project>/<path>) is reloaded in place with ?v=<change number>, so the browser fetches the new file.
//   A playing video is not interrupted: it reloads when it is paused or ends, at the same position.
// - Files not on the page yet (a new render) are announced with a "studio:media-changed" event (detail: project,
//   changed, deleted, unseen); studio_v2.js reloads the open step for them.
// Opt an element out with data-media-live="off". Uses $ and api from core.js at run time only.
(function () {
  const POLL_MS = 2500, ERROR_MS = 10000;
  let slug = "", epoch = "", cursor = "", timer = null;

  function currentProject() {
    if (typeof window.studioActiveProject === "function") {
      try { const s = window.studioActiveProject(); if (s) return String(s); } catch (e) {}
    }
    const sel = document.getElementById("proj");
    return sel && sel.value ? String(sel.value).trim() : "";
  }

  // "/file/<slug>/<path>" or "/thumb/<slug>/<path>" of a media element's src, decoded; "" for anything else
  function mediaPath(src) {
    if (!src || src.startsWith("data:") || src.startsWith("blob:")) return "";
    try {
      const u = new URL(src, window.location.origin);
      if (u.origin !== window.location.origin) return "";
      return decodeURIComponent(u.pathname);
    } catch (e) { return ""; }
  }

  function withVersion(src, v) {
    const u = new URL(src, window.location.origin);
    u.searchParams.set("v", String(v));
    return u.pathname + u.search + u.hash;
  }

  function reloadVideo(video) {
    const at = video.currentTime || 0;
    video.load();
    if (at > 0) video.addEventListener("loadedmetadata", () => { try { video.currentTime = Math.min(at, video.duration || at); } catch (e) {} }, { once: true });
  }

  function refreshElement(el, v) {
    if (el.tagName === "SOURCE") {
      el.src = withVersion(el.getAttribute("src"), v);
      const video = el.parentElement;
      if (video && video.tagName === "VIDEO") whenIdle(video, () => reloadVideo(video));
      return;
    }
    if (el.tagName === "VIDEO") {
      whenIdle(el, () => { el.src = withVersion(el.getAttribute("src"), v); reloadVideo(el); });
      return;
    }
    el.src = withVersion(el.getAttribute("src"), v);
  }

  // run now if the video is not playing, otherwise when it pauses or ends (only the newest update is kept)
  function whenIdle(video, fn) {
    if (video.paused || video.ended) { fn(); return; }
    if (video._mediaLivePending) {
      video.removeEventListener("pause", video._mediaLivePending);
      video.removeEventListener("ended", video._mediaLivePending);
    }
    const run = () => { video.removeEventListener("pause", run); video.removeEventListener("ended", run); video._mediaLivePending = null; fn(); };
    video._mediaLivePending = run;
    video.addEventListener("pause", run);
    video.addEventListener("ended", run);
  }

  function apply(project, res) {
    const byPath = new Map();
    (res.changed || []).forEach(c => {
      byPath.set(`/file/${project}/${c.path}`, c);
      byPath.set(`/thumb/${project}/${c.path}`, c);
    });
    const seen = new Set();
    if (byPath.size) {
      document.querySelectorAll("img[src], video[src], source[src]").forEach(el => {
        if (el.dataset.mediaLive === "off") return;
        const c = byPath.get(mediaPath(el.getAttribute("src")));
        if (!c) return;
        refreshElement(el, c.v);
        seen.add(c.path);
      });
    }
    const unseen = (res.changed || []).filter(c => !seen.has(c.path));
    if ((res.changed || []).length || (res.deleted || []).length) {
      document.dispatchEvent(new CustomEvent("studio:media-changed", {
        detail: { project, changed: res.changed || [], deleted: res.deleted || [], unseen }
      }));
    }
  }

  async function poll() {
    timer = null;
    let wait = POLL_MS;
    const project = currentProject();
    if (!project || document.hidden || typeof api !== "function") { schedule(wait); return; }
    if (project !== slug) { slug = project; cursor = ""; epoch = ""; }
    try {
      const q = `project=${encodeURIComponent(project)}&since=${encodeURIComponent(cursor)}&epoch=${encodeURIComponent(epoch)}`;
      const res = await api(`/api/media_changes?${q}`);
      if (project === slug) {
        const fresh = res.epoch !== epoch || cursor === "";
        epoch = res.epoch; cursor = String(res.cursor);
        if (!fresh) apply(project, res);
        if (res.more) wait = 200;
      }
    } catch (e) { wait = ERROR_MS; }
    schedule(wait);
  }

  function schedule(ms) {
    if (!timer) timer = setTimeout(poll, ms);
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) { clearTimeout(timer); timer = null; schedule(100); }
  });
  window.studioMediaLive = { pollNow: () => { clearTimeout(timer); timer = null; return poll(); } };
  schedule(1500);
})();
