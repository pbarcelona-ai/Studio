// Runs web/static/js/media_live.js alone in jsdom with a fake api(): checks that on-page pictures and clips are
// reloaded with ?v=, that a playing video waits until it is paused, and that new files are announced.
// Prints one JSON line for tests/test_media_live.py.
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "web", "static", "js", "media_live.js"), "utf8");
const dom = new JSDOM(`<!doctype html><body>
  <select id="proj"><option value="demo" selected>demo</option></select>
  <img id="full" src="/file/demo/images/shot%201.png?t=tok">
  <img id="thumb" src="/thumb/demo/images/shot%201.png?t=tok&v=3">
  <img id="other" src="/file/demo/images/other.png">
  <img id="off" data-media-live="off" src="/file/demo/images/shot%201.png">
  <video id="vid" src="/file/demo/videos/S1.mp4"></video>
  <video id="playing"><source id="srcEl" src="/file/demo/videos/S2.mp4"></video>
</body>`, { url: "http://127.0.0.1:8000/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
const out = { errors: [], calls: [], events: [] };
w.HTMLMediaElement.prototype.load = function () { this._loads = (this._loads || 0) + 1; };
const playing = w.document.getElementById("playing");
Object.defineProperty(playing, "paused", { get: () => !playing._isPlaying });
playing._isPlaying = true;

const replies = [
  { epoch: "E1", cursor: 7, changed: [], deleted: [], more: false },          // first call: baseline only
  { epoch: "E1", cursor: 10, more: false, deleted: ["old.png"], changed: [
    { path: "images/shot 1.png", url: "/file/demo/images/shot 1.png", v: 8, kind: "image" },
    { path: "videos/S1.mp4", url: "/file/demo/videos/S1.mp4", v: 9, kind: "video" },
    { path: "videos/S2.mp4", url: "/file/demo/videos/S2.mp4", v: 10, kind: "video" },
    { path: "images/new.png", url: "/file/demo/images/new.png", v: 10, kind: "image" }] },
];
w.api = async (url) => { out.calls.push(url); return replies.shift() || { epoch: "E1", cursor: 10, changed: [], deleted: [], more: false }; };
w.document.addEventListener("studio:media-changed", e => out.events.push(e.detail));
w.addEventListener("error", e => out.errors.push(String(e.message)));

(async () => {
  try {
    w.eval(src);
    await w.studioMediaLive.pollNow();
    await w.studioMediaLive.pollNow();
    const $ = id => w.document.getElementById(id);
    out.full = $("full").getAttribute("src");
    out.thumb = $("thumb").getAttribute("src");
    out.other = $("other").getAttribute("src");
    out.off = $("off").getAttribute("src");
    out.vid = $("vid").getAttribute("src");
    out.vidLoads = $("vid")._loads || 0;
    out.playingSrc = $("srcEl").getAttribute("src");
    out.playingLoadsBeforePause = playing._loads || 0;
    playing._isPlaying = false;
    playing.dispatchEvent(new w.Event("pause"));
    out.playingLoadsAfterPause = playing._loads || 0;
    out.eventCount = out.events.length;
    out.unseen = out.events.length ? out.events[0].unseen.map(c => c.path) : [];
    out.deleted = out.events.length ? out.events[0].deleted : [];
    out.secondQuery = out.calls[1] || "";
    w.close();
  } catch (e) { out.errors.push(String(e && e.stack || e)); }
  console.log(JSON.stringify(out));
})();
