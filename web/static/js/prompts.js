// studio/prompts.js - chapter shot counts, job helpers, Movies tab, presets, Create Anything tab, regression test, book import
// Classic script: shares globals with the other studio/*.js files; load order is set in index.html.
// ---------- per-chapter shot counts (saved in the book's overrides.json) ----------
let CHS = [];
function autoShots(words) {
  const w = parseInt($("wps").value, 10) || ($("narration").value === "verbatim" ? 25 : 60);
  const lo = Math.max(1, parseInt($("minshots").value, 10) || 1), hi = Math.max(lo, parseInt($("maxshots").value, 10) || 12);
  return Math.max(lo, Math.min(hi, Math.ceil(words / Math.max(w, 1))));
}
function renderChShots() {
  const box = $("chShotsBody");
  if (!CHS.length) { box.textContent = "No chapters yet: read the book first."; return; }
  const t = document.createElement("table"); t.style.width = "100%";
  t.innerHTML = "<thead><tr><th style='text-align:left'>Ch</th><th style='text-align:left'>Title</th><th style='text-align:left'>Words</th><th style='text-align:left'>Auto</th><th style='text-align:left'>Shots</th></tr></thead>";
  const tb = document.createElement("tbody");
  for (const c of CHS) {
    const tr = document.createElement("tr"), td = (txt, left) => { const e = document.createElement("td"); e.textContent = txt; if (left) e.style.textAlign = "left"; tr.appendChild(e); return e; };
    td(c.n, true); td(c.title, true); td(c.words, true); const a = td(autoShots(c.words), true); a.className = "chAuto"; a.dataset.words = c.words;
    const cell = document.createElement("td"), inp = document.createElement("input");
    inp.type = "number"; inp.min = 1; inp.max = 500; inp.style.width = "70px"; inp.autocomplete = "off"; inp.dataset.n = c.n; inp.className = "chShotIn";
    inp.value = c.shots || ""; inp.placeholder = "auto"; cell.appendChild(inp); tr.appendChild(cell); tb.appendChild(tr);
  }
  t.querySelectorAll("th").forEach(h => { h.style.position = "sticky"; h.style.top = "0"; h.style.background = "var(--surface, var(--bg))"; h.style.zIndex = "1"; });   // header stays put while the chapters scroll
  t.appendChild(tb); box.replaceChildren(t);
}
function refreshAutoShots() { document.querySelectorAll("#chShotsBody .chAuto").forEach(e => { e.textContent = autoShots(+e.dataset.words); }); }
async function loadChShots() {
  const p = $("proj").value; $("chShotsMsg").textContent = "";
  if (!p || (cur() && (cur().legacy || !cur().chapters))) { CHS = []; renderChShots(); return; }
  try { CHS = (await api("/api/chapter_shots?project=" + encodeURIComponent(p))).chapters; } catch (e) { CHS = []; $("chShotsMsg").textContent = e.message; }
  renderChShots();
}
async function saveChShots(clear) {
  const shots = {};
  for (const c of CHS) shots[c.n] = "";
  if (!clear) document.querySelectorAll("#chShotsBody .chShotIn").forEach(i => { shots[i.dataset.n] = i.value.trim(); });
  try { CHS = (await api("/api/chapter_shots", { project: $("proj").value, shots })).chapters; renderChShots(); $("chShotsMsg").textContent = clear ? "Cleared; all chapters are automatic." : "Saved."; }
  catch (e) { $("chShotsMsg").textContent = e.message; }
}
$("chShots").addEventListener("toggle", () => { if ($("chShots").open) loadChShots(); });
$("proj").addEventListener("change", () => { if ($("chShots").open) loadChShots(); else $("chShotsBody").textContent = ""; });
for (const id of ["wps", "minshots", "maxshots", "narration"]) $(id).addEventListener("input", refreshAutoShots);
$("bChShotsSave").onclick = () => saveChShots(false);
$("bChShotsClear").onclick = () => saveChShots(true);


// ---------- single prompts (text to video / text to image) ----------
const num = id => $(id).value.trim();
// What a Create Anything run makes comes from the Models tab: every ticked video model makes videos, every ticked image model makes images.
function promptTargets() {
  const on = n => [...document.querySelectorAll(`input[name=${n}]:checked`)].filter(e => !e.disabled).map(e => e.value);
  // image-to-video models (…_i2v, wan21_i2v_14b) animate a picture: they are not text-to-video targets
  return [...on("vmodel").filter(m => !/(^|_)i2v(_|$)/.test(m)).map(model => ({ kind: "video", model })), ...on("imodel").map(model => ({ kind: "image", model }))];
}
function promptOptions(t = promptTargets()[0] || { kind: "video", model: "" }) {
  // the Visual Style frame's style goes as style_id (its words are added to each prompt by the planner); "look" is only the
  // Look option under Advanced. The style used to be sent as a look, and every style that is not one of the 6 looks was
  // refused ("unknown look").
  const pickedStyle = ($("pStyleSel") && $("pStyleSel").value) ? $("pStyleSel").value.trim() : "";
  const lookVal = $("pLook").checked ? (radio("look") || "") : "";
  return {
    mode: "prompts", set: $("pset").value.trim().toLowerCase(), kind: t.kind, model: t.model, prompts: $("ptext").value,
    opts: { width: num("pw"), height: num("ph"), frames: num("pframes"), steps: num("psteps"), guidance: num("pguid"), seed: num("pseed"),
            variations: num("pvar") || 1, negative: $("pneg").value },
    look: lookVal, style_id: pickedStyle,
    service: radio("svc"), gpu: $("gpu").value, kaggle_user: $("kuser").value, batch: $("batch").value,
    engine: $("engine").value, claude_model: $("cmodel").value, keep_going: false,
  };
}

// ---------- shared job helpers (Characters, Create Anything and Movies all use these) ----------
const sleepMs = ms => new Promise(resolve => setTimeout(resolve, ms));

// Follow the server's single job log until it stops. log(line) is called for each new non-empty line. Returns every line.
async function followJob(log, intervalMs = 3000) {
  let cursor = 0, errors = 0;
  const all = [];
  for (;;) {
    let j;
    try {
      j = await api(`/api/log?since=${cursor}`);
      errors = 0;
    } catch (e) {
      log(`  ⚠ Could not read the job log: ${e.message}`, true);
      if (++errors >= 20) return all;
      await sleepMs(intervalMs);
      continue;
    }
    j.lines.forEach(l => { all.push(l); if (l.trim()) log(`  ${l}`); });
    cursor = j.next;
    if (!j.running) return all;
    await sleepMs(intervalMs);
  }
}

// owner/slug of every Kaggle notebook the run script pushed ("== kernel pushed: https://www.kaggle.com/code/OWNER/SLUG")
function kaggleRefsFromLines(lines) {
  const refs = [];
  for (const l of lines) {
    const m = l.match(/kernel pushed:\s*https:\/\/www\.kaggle\.com\/code\/([^\s/]+\/[^\s/]+)/);
    if (m && !refs.includes(m[1])) refs.push(m[1]);
  }
  return refs;
}

// Copy a finished notebook's output into projects/<project>/ (the server's fetch job wants the slug WITHOUT the owner).
async function fetchIntoProject(ref, project, log) {
  log(`📥 Copying results of ${ref} into ${projPath(project)}/ ...`);
  try {
    await api("/api/fetch", { slug: ref.split("/").pop(), project, wait: true });
  } catch (e) {
    log(`  ⚠ Fetch failed: ${e.message}`, true);
    return false;
  }
  await followJob(log, 5000);
  return true;
}

// ---------- Movies tab: make the movie from the imported book ----------
function updateMSummary() {
  if (!ST) return;
  const p = cur();
  const steps = ["s_keyframes", "s_video", "s_audio", "s_merge", "s_mix"].filter(id => $(id) && $(id).checked)
    .map(id => { const sp = $(id).closest("label").querySelector("span"); return (sp.firstChild ? sp.firstChild.textContent : sp.textContent).trim().replace(/\s+/g, " "); });   // the label without its <small> help line
  const picked = selectedMovies(p);
  const clips = picked.reduce((a, m) => a + (m.clips || 0), 0), secs = picked.reduce((a, m) => a + (m.est_seconds || 0), 0);
  const planned = p && p.movies ? (p.movies[radio("gran")] || []).length : 0;
  const size = picked.length ? `${picked.length} movie(s), ${clips} clips, about ${(secs / 60).toFixed(1)} min of film`
             : planned ? "no movies picked yet" : "no movies planned yet (build the CSVs first)";
  $("mSummary").textContent = (p ? `Book: ${p.slug} · ${size}` : "No book selected") + " · " + (steps.length ? "steps: " + steps.join(", ") : "no steps ticked (choose them in Video and Audio above)");
}

// The planned movies the Which Movies card points at: the ticked ones, the first N, or all. Movies that do not exist yet are not counted.
function selectedMovies(p) {
  if (!p || !p.movies) return [];
  const list = p.movies[radio("gran")] || [], sel = radio("msel");
  if (sel === "all") return list;
  if (sel === "first") return list.slice(0, Math.max(0, parseInt($("mfirst").value, 10) || 0));
  const ids = new Set(checked("movie"));
  return list.filter(m => ids.has(String(m.id)));
}

// ---------- quality presets: tick the models for a quick test, a standard run or the best this GPU allows ----------
// Each list is tried in order; the first model that is not greyed out (blocked for this service and GPU) is used.
const QUALITY_PRESETS = {
  draft: { label: "Quick test", video: ["ltx_video", "wan"], narration: ["kokoro"], sfx: [], music: ["musicgen"] },
  standard: { label: "Standard", video: ["wan22_ti2v_5b", "wan", "ltx_video"], narration: ["qwen3_tts", "kokoro"], sfx: [], music: ["musicgen"] },
  best: { label: "Best", video: ["wan22_t2v_a14b_lightning", "hunyuan_video_15", "wan22_ti2v_5b", "wan"], narration: ["chatterbox_turbo", "qwen3_tts", "kokoro"], sfx: ["mmaudio"], music: ["musicgen"] },
};
function applyPreset(name) {
  const pr = QUALITY_PRESETS[name]; if (!pr || !ST) return;
  const boxes = sel => [...document.querySelectorAll(sel)];
  const usable = (all, wanted) => wanted.map(v => all.find(b => b.value === v)).find(b => b && !b.disabled);
  const vids = boxes("input[name=vmodel]"), auds = boxes("input[name=audio]");
  const roleOf = k => (ST.audio_models[k] || {}).role;
  const pickV = usable(vids, pr.video);
  const pickA = ["narration", "sfx", "music"].map(r => usable(auds.filter(b => roleOf(b.value) === r), pr[r])).filter(Boolean);
  const want = new Set([pickV, ...pickA].filter(Boolean));
  for (const b of [...vids, ...auds]) {
    const on = want.has(b);
    if (b.checked !== on) { b.checked = on; b.dispatchEvent(new Event("change", { bubbles: true })); }
  }
  document.querySelectorAll(".preset-btn").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.preset === name)));
  const names = [pickV, ...pickA].filter(Boolean).map(b => b.value);
  $("presetNote").textContent = pickV ? `${pr.label}: ${names.join(", ")}. Change any of these on the Models tab.`
                                      : `${pr.label}: no video model in this preset can run on the chosen service and GPU. Pick one on the Models tab.`;
  $("presetNote").className = pickV ? "warn" : "err";
  updateMSummary();
}
document.querySelectorAll(".preset-btn").forEach(b => b.addEventListener("click", () => applyPreset(b.dataset.preset)));
// Ticking a model by hand means no preset is in force any more.
document.addEventListener("change", e => {
  if (e.isTrusted && e.target.matches("input[name=vmodel], input[name=audio]")) document.querySelectorAll(".preset-btn").forEach(b => b.setAttribute("aria-pressed", "false"));
});

// ---------- volume sliders: show the number next to each one ----------
function showSliderValue(r) { const o = $(r.dataset.out); if (o) o.textContent = Number(r.value).toFixed(2); }
document.querySelectorAll("input[type=range][data-out]").forEach(r => { r.addEventListener("input", () => showSliderValue(r)); showSliderValue(r); });

// The summary follows the movie choices too (the movie checkboxes are redrawn, so listen on the panel).
$("panel-movies").addEventListener("change", e => { if (e.target.matches("input[name=movie], input[name=msel], input[name=gran]")) updateMSummary(); });
$("mfirst").addEventListener("input", updateMSummary);

// ---------- Create Anything tab ----------
function appendLog(box, msg, isErr = false) {
  if (box.dataset.empty !== "0") { box.textContent = ""; box.dataset.empty = "0"; }
  const line = document.createElement("div");
  if (isErr) line.className = "err";
  line.textContent = msg;
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}
const pLog = (msg, isErr) => appendLog($("pLog"), msg, isErr);

function pStatus(text, cls = "warn") {
  $("pStatus").textContent = text;
  $("pStatus").className = cls;
}

function updatePRunsOn() {
  const svc = radio("svc") || "kaggle";
  const who = svc === "kaggle" ? ` · ${$("kuser").value.trim() || "(enter your Kaggle username in the Models tab)"}` : "";
  $("pRunsOn").textContent = `Runs on ${svc === "huggingface" ? "Hugging Face" : svc === "computer" ? "this computer" : svc} · ${$("gpu").value || "(pick a GPU)"}${who}. Change this in the Models tab.`;
}

let pStopped = false;
async function pGenerate() {
  const base = promptOptions();
  if (!/^[a-z0-9_]{2,40}$/.test(base.set)) { pStatus("Name the prompt set: 2-40 lowercase letters, digits or underscores.", "err"); $("pset").focus(); return; }
  if (!base.prompts.trim()) { pStatus("Type at least one prompt.", "err"); $("ptext").focus(); return; }
  const targets = promptTargets();
  if (!targets.length) { pStatus("Tick a video or image model on the Models tab first.", "err"); return; }
  $("pGenerate").disabled = true; pStopped = false;
  $("pLog").textContent = ""; $("pLog").dataset.empty = "0";
  updatePRunsOn();
  let downloaded = false;
  for (const [i, t] of targets.entries()) {
    const o = promptOptions(t);
    if (targets.length > 1) pLog(`${i ? "\n" : ""}== ${i + 1}/${targets.length}: ${t.kind} with ${t.model}`);
    pStatus(`Planning ${t.model}...`);
    try {
      const plan = await api("/api/plan", o);        // the server answers 400 with the reason (unknown model, GPU not allowed, no Kaggle user...)
      pLog(`✓ Plan: ${plan.steps.length} step(s)`);
      plan.steps.forEach(s => pLog(`  ${s.label}`));
      (plan.warnings || []).forEach(w => pLog(w, true));      // a prompt longer than this model reads: said, never cut quietly
    } catch (e) {
      pLog(`✗ ${t.model}: ${e.message}`, true); pStatus(e.message, "err"); $("pGenerate").disabled = false; return;
    }
    try {
      await api("/api/run", o);
    } catch (e) {
      pLog(`✗ Could not start ${t.model}: ${e.message}`, true); pStatus(e.message, "err"); $("pGenerate").disabled = false; return;
    }
    $("pStop").disabled = false;
    pStatus(`Running ${t.model}... (a Kaggle run takes minutes; the log below updates as it goes)`);
    const lines = await followJob(pLog);
    $("pStop").disabled = true;
    downloaded = lines.some(l => l.includes("✅") && l.includes("files now in"));
    const refs = o.service === "kaggle" ? kaggleRefsFromLines(lines) : [];
    if (!downloaded && refs.length && !pStopped) {
      // The run script stopped before it fetched results (error, stop, lost connection): ask Kaggle directly.
      pLog("⚠ The run ended before results were downloaded. Checking Kaggle directly...", true);
      for (const ref of refs) {
        if ((await waitForKaggleAndDownload(ref, 90, pLog)) === "COMPLETE") await fetchIntoProject(ref, o.set, pLog);
      }
    }
    if (pStopped) { pLog("Stopped; the remaining models were skipped."); break; }
  }
  pStatus(downloaded ? "Done." : "Finished. See the log above.", downloaded ? "chip done" : "warn");
  $("pGenerate").disabled = false;
  await loadStatus(true);
  loadPGallery();
}

async function pStop() {
  pStopped = true;
  try { await api("/api/stop", {}); pLog("Stop requested..."); } catch (e) { pLog(`✗ ${e.message}`, true); }
}

// ---------- Create Anything: Multi-Reference Cast Sheets / Sets + Visual Style Instant Image / Video ----------
let pUploadedRefDataUrl = "";
let pCastRefsList = [];
let pRefStackItems = []; // [{ kind: "rel"|"b64", label, rel_path, dataUrl, url }]

function renderPRefStack() {
  const stackEl = $("pRefStack");
  const lbl = $("pRefLabel");
  const btnClear = $("bPRefClear");
  const img = $("pRefPreview");
  if (stackEl) {
    stackEl.textContent = "";
    pRefStackItems.forEach((item, idx) => {
      const chip = document.createElement("div");
      chip.style.cssText = "display:inline-flex;align-items:center;gap:6px;padding:3px 7px;background:var(--c-sunk);border:1px solid var(--c-tungsten);border-radius:6px;font-size:11px;color:var(--c-tungsten-soft);";
      if (item.url) {
        const th = document.createElement("img");
        th.src = item.url;
        th.alt = item.label;
        th.style.cssText = "width:34px;height:34px;object-fit:cover;border-radius:4px;cursor:zoom-in;";
        th.onclick = () => window.open(item.url, "_blank");
        chip.appendChild(th);
      }
      const sp = document.createElement("span");
      sp.textContent = item.label;
      chip.appendChild(sp);
      const rm = document.createElement("button");
      rm.type = "button";
      rm.textContent = "✕";
      rm.style.cssText = "padding:1px 5px;font-size:10px;color:var(--c-red);";
      rm.onclick = () => {
        pRefStackItems.splice(idx, 1);
        renderPRefStack();
      };
      chip.appendChild(rm);
      stackEl.appendChild(chip);
    });
  }
  const hasAny = pRefStackItems.length > 0 || Boolean(pUploadedRefDataUrl) || Boolean($("pCastRef") && $("pCastRef").value);
  if (btnClear) btnClear.disabled = !hasAny;
  if (img) {
    if (pRefStackItems.length > 0) {
      img.style.display = "none";
    }
  }
  if (lbl) {
    if (pRefStackItems.length > 0) {
      lbl.textContent = `${pRefStackItems.length} reference image(s) stacked (Multi-Ref Hybrid active!)`;
    } else if (!pUploadedRefDataUrl && !($("pCastRef") && $("pCastRef").value)) {
      lbl.textContent = "Pick 1 or multiple cast sheets/sets from Steps 11–13 or upload reference photo(s).";
    }
  }
}

function updatePRefPreview(url, labelText) {
  const img = $("pRefPreview");
  const lbl = $("pRefLabel");
  const btnClear = $("bPRefClear");
  if (img) {
    if (url && pRefStackItems.length === 0) {
      img.src = url;
      img.style.display = "block";
      img.onclick = () => window.open(url, "_blank");
    } else {
      img.src = "";
      img.style.display = "none";
      img.onclick = null;
    }
  }
  if (lbl) lbl.textContent = labelText || "Pick 1 or multiple cast sheets/sets from Steps 11–13 or upload reference photo(s).";
  if (btnClear) btnClear.disabled = !(url || pRefStackItems.length > 0);
}

async function loadPCastRefs() {
  const sel = $("pCastRef");
  if (!sel) return;
  const slug = ($("proj") && $("proj").value) ? $("proj").value.trim() : "";
  const prev = sel.value;
  sel.textContent = "";
  const optNone = document.createElement("option");
  optNone.value = "";
  optNone.textContent = slug ? `None (text prompt only)` : `None (select a book to see cast refs)`;
  sel.appendChild(optNone);
  pCastRefsList = [];
  if (!slug) return;
  try {
    const data = await api(`/api/v2_cast_references?project=${encodeURIComponent(slug)}`);
    pCastRefsList = (data && Array.isArray(data.references)) ? data.references : [];
    pCastRefsList.forEach(ref => {
      const opt = document.createElement("option");
      opt.value = ref.rel_path;
      opt.dataset.url = ref.url;
      opt.textContent = ref.label || ref.character;
      sel.appendChild(opt);
    });
    if (prev && pCastRefsList.some(r => r.rel_path === prev)) {
      sel.value = prev;
    }
  } catch (e) {}
}
window.loadPCastRefs = loadPCastRefs;

let pStylesCatalog = [];
let pStyleCategories = [];
let pStyleActiveCat = "All";

function updatePStylePreview() {
  const sel = $("pStyleSel");
  const box = $("pStylePreviewBox");
  const img = $("pStylePreviewImg");
  const title = $("pStylePreviewTitle");
  const cat = $("pStylePreviewCat");
  const desc = $("pStylePreviewDesc");
  const sid = sel ? sel.value.trim() : "";
  const style = sid ? pStylesCatalog.find(s => s.id === sid) : null;

  document.querySelectorAll("#pStyleGrid .p-style-card").forEach(card => {
    const isSel = (card.dataset.styleId || "") === sid;
    card.classList.toggle("is-selected", isSel);
    card.setAttribute("aria-checked", String(isSel));
  });

  if (!box) return;
  if (!style) {
    box.style.display = "none";
    return;
  }
  box.style.display = "flex";
  if (img) {
    if (style.sample_url) {
      img.style.display = "block";
      img.src = style.sample_url;
      img.alt = `${style.name || style.label || style.id} preview`;
      img.onclick = () => window.open(style.sample_url, "_blank");
    } else {
      img.style.display = "none";
      img.src = "";
      img.onclick = null;
    }
  }
  if (title) title.textContent = `${style.icon ? style.icon + " " : ""}${style.name || style.label || style.id}${style.custom ? " ★" : ""}`;
  if (cat) cat.textContent = style.category || "Style";
  if (desc) desc.textContent = style.summary || style.positives || "";
}

function selectPStyle(styleId, fromTopBar = false) {
  const sel = $("pStyleSel");
  if (sel) sel.value = styleId || "";
  updatePStylePreview();
  if (!fromTopBar) syncTopLookFromPStyle(styleId);
}

// The Workbench's top look bar and this Visual Style menu are one choice: picking either moves the other
// (models.js lookChanged calls selectPStyle(id, true) the other way). Only the look radios / "more" menu are set here;
// the Global Parameters are left alone (byPerson false), as a Create Anything style is not a book's look.
function syncTopLookFromPStyle(styleId) {
  if (!styleId) return;
  const radioEl = document.querySelector(`input[name=look][value="${CSS.escape(styleId)}"]`);
  const more = $("lookMoreSelect");
  const inMore = more && [...more.options].some(o => o.value === styleId);
  if (!radioEl && !inMore) return;
  const current = (document.querySelector("input[name=look]:checked") || {}).value || (more ? more.value : "");
  if (current === styleId) return;
  document.querySelectorAll("input[name=look]").forEach(r => { r.checked = r.value === styleId; });
  if (more) more.value = radioEl ? "" : styleId;
  if (typeof lookChanged === "function") lookChanged(false, styleId);
}

function renderPStyleGallery() {
  const catsEl = $("pStyleCats");
  const gridEl = $("pStyleGrid");
  const searchEl = $("pStyleSearch");
  const btnToggle = $("bPStyleGalleryToggle");
  if (btnToggle && pStylesCatalog.length) {
    const isOpen = $("pStyleGalleryPanel") && $("pStyleGalleryPanel").style.display !== "none";
    btnToggle.textContent = isOpen
      ? `🎨 Hide Style Gallery (${pStylesCatalog.length})`
      : `🎨 Style Gallery (${pStylesCatalog.length})`;
  }
  if (!gridEl) return;

  const q = (searchEl ? searchEl.value : "").trim().toLowerCase();
  const catCounts = new Map();
  pStylesCatalog.forEach(s => {
    const c = s.category || "Custom";
    catCounts.set(c, (catCounts.get(c) || 0) + 1);
  });
  const catList = [
    "All",
    ...pStyleCategories.filter(c => catCounts.has(c)),
    ...[...catCounts.keys()].filter(c => !pStyleCategories.includes(c)),
  ];

  if (catsEl) {
    catsEl.textContent = "";
    catList.forEach(cat => {
      const b = document.createElement("button");
      b.type = "button";
      const active = pStyleActiveCat === cat;
      b.className = "btn " + (active ? "btn--primary" : "btn--ghost");
      b.style.cssText = "padding:3px 10px;font-size:11px;border-radius:999px;";
      const cnt = cat === "All" ? pStylesCatalog.length : (catCounts.get(cat) || 0);
      b.textContent = `${cat} (${cnt})`;
      b.addEventListener("click", () => {
        pStyleActiveCat = cat;
        renderPStyleGallery();
      });
      catsEl.appendChild(b);
    });
  }

  const curSid = ($("pStyleSel") && $("pStyleSel").value) ? $("pStyleSel").value.trim() : "";
  const filtered = pStylesCatalog.filter(s => {
    if (pStyleActiveCat !== "All" && (s.category || "Custom") !== pStyleActiveCat) return false;
    if (!q) return true;
    const hay = `${s.name || ""} ${s.label || ""} ${s.id || ""} ${s.category || ""} ${s.summary || ""} ${s.positives || ""}`.toLowerCase();
    return hay.includes(q);
  });

  gridEl.textContent = "";

  // "None" reset tile when viewing All without a search filter
  if (pStyleActiveCat === "All" && !q) {
    const noneBtn = document.createElement("button");
    noneBtn.type = "button";
    noneBtn.className = "p-style-card" + (!curSid ? " is-selected" : "");
    noneBtn.dataset.styleId = "";
    noneBtn.setAttribute("role", "radio");
    noneBtn.setAttribute("aria-checked", String(!curSid));
    const nt = document.createElement("span");
    nt.className = "deliverable-title";
    nt.textContent = "✏️ None (Prompt Only)";
    const np = document.createElement("p");
    np.className = "deliverable-desc";
    np.textContent = "Use your exact prompt wording without adding a preset visual style.";
    noneBtn.appendChild(nt);
    noneBtn.appendChild(np);
    noneBtn.addEventListener("click", () => selectPStyle(""));
    gridEl.appendChild(noneBtn);
  }

  if (!filtered.length) {
    const empty = document.createElement("div");
    empty.style.cssText = "grid-column:1/-1;color:var(--c-muted);font-size:12px;padding:10px;";
    empty.textContent = "No visual styles match that filter.";
    gridEl.appendChild(empty);
    return;
  }

  filtered.forEach(s => {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSel = curSid === s.id;
    btn.className = "p-style-card" + (isSel ? " is-selected" : "");
    btn.dataset.styleId = s.id;
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", String(isSel));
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
    btn.addEventListener("click", () => selectPStyle(s.id));
    gridEl.appendChild(btn);
  });
}

async function loadPStyles() {
  const sel = $("pStyleSel");
  if (!sel) return;
  const prev = sel.value;
  try {
    const data = await api("/api/character_types");
    const styles = (data && Array.isArray(data.styles)) ? data.styles : [];
    const cats = (data && Array.isArray(data.style_categories)) ? data.style_categories : [];
    pStylesCatalog = styles;
    pStyleCategories = cats;
    sel.textContent = "";
    const optNone = document.createElement("option");
    optNone.value = "";
    optNone.textContent = "None (use prompt as written)";
    sel.appendChild(optNone);
    const byCat = new Map();
    styles.forEach(s => {
      const c = s.category || "Custom";
      if (!byCat.has(c)) byCat.set(c, []);
      byCat.get(c).push(s);
    });
    const order = cats.filter(c => byCat.has(c)).concat([...byCat.keys()].filter(c => !cats.includes(c)));
    order.forEach(cat => {
      const grp = document.createElement("optgroup");
      grp.label = cat;
      (byCat.get(cat) || []).forEach(s => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.icon ? s.icon + " " : ""}${s.name || s.label || s.id}${s.custom ? " ★" : ""}`;
        grp.appendChild(opt);
      });
      sel.appendChild(grp);
    });
    if (prev) sel.value = prev;
    renderPStyleGallery();
    updatePStylePreview();
  } catch (e) {}
}
window.loadPStyles = loadPStyles;

// The prompt lines of the Prompts box (blank lines ignored), as the run uses them.
function pPromptLines() {
  return ($("ptext")?.value || "").split(/\r?\n/).map(l => l.trim()).filter(Boolean);
}
let pRefBusy = false;
// Set by "Animate This Image": the next video render uses the reference picture itself as its first frame
// (use_ref_as_start_frame) instead of drawing a new start picture from the prompt.
let pAnimateFromRef = false;
function setPRefBusy(on) {
  pRefBusy = on;
  ["bPRefGenImg", "bPRefGenVid", "bCaT2iGo", "bCaT2vGo", "bCaI2iGo", "bCaI2vGo"].forEach(id => { if ($(id)) $(id).disabled = on; });
}

// The reference picture(s) attached on this tab (stack, upload or cast reference).
function pHasRefs() {
  return pRefStackItems.length > 0 || Boolean(pUploadedRefDataUrl) || Boolean($("pCastRef") && $("pCastRef").value.trim());
}

// The two model pickers of the Generate card: "" is the built-in FLUX.2 klein (video: klein picture animated by Wan); the
// others are the models of the Models tab that run on this computer (adult ones only with the adult switch on). Filled from
// the drawn model lists, so they follow the adult switch and the status; the pick is kept in this browser.
const P_GEN_PICKS = { image: ["pGenImgModel", "imodels", "imodel"], video: ["pGenVidModel", "vmodels", "vmodel"] };
function fillPGenModels() {
  // Adult models only when the server has them on AND the switch in the page is on (it is the one the person sees).
  const tgl = document.getElementById("adultToggle");
  const adultOn = Boolean(typeof ST !== "undefined" && ST && ST.adult_models && ST.adult_models.enabled) && (!tgl || tgl.checked);
  for (const [kind, [selId, boxId, name]] of Object.entries(P_GEN_PICKS)) {
    const sel = $(selId), box = $(boxId);
    if (!sel || !box) continue;
    const want = sel.value || localStorage.getItem(`studio.pgen.${kind}`) || "";
    const opts = [sel.options[0].outerHTML];
    box.querySelectorAll(`input[name=${name}]`).forEach(inp => {
      const m = inp.value, lab = inp.closest("label");
      if (/^tpu_|^pika_|(^|_)i2v(_|$)/.test(m)) return;                // Kaggle-TPU or online-only models, or picture-to-video
      const isAdultModel = (lab && lab.hasAttribute("data-adult")) || /_uc$|nsfw|uncensored/i.test(m);
      if (isAdultModel && !adultOn) return;
      const blurbTxt = (lab && lab.querySelector("small") ? lab.querySelector("small").textContent : "").trim();
      const tag = isAdultModel ? " (adult)" : lab && lab.hasAttribute("data-advanced") ? " (experimental)" : "";
      opts.push(`<option value="${escapeHtml(m)}">${escapeHtml(m + tag + (blurbTxt ? " — " + blurbTxt.slice(0, 70) : ""))}</option>`);
    });
    sel.innerHTML = opts.join("");
    sel.value = [...sel.options].some(o => o.value === want) ? want : "";
  }
  pGenModelNote();
}
function pGenModelNote() {
  const img = $("pGenImgModel")?.value || "", vid = $("pGenVidModel")?.value || "", el = $("pGenModelNote");
  if (!el) return;
  const picked = [img, vid].filter(Boolean);
  el.textContent = picked.length
    ? `The first picture or clip with ${picked.join(" / ")} installs that model on this computer (a few minutes, large models longer). Reference pictures need FLUX.2 klein: with one attached, klein is used.`
    : "";
}
for (const kind of Object.keys(P_GEN_PICKS)) {
  const sel = $(P_GEN_PICKS[kind][0]);
  if (sel) sel.addEventListener("change", () => { localStorage.setItem(`studio.pgen.${kind}`, sel.value); pGenModelNote(); });
}
window.fillPGenModels = fillPGenModels;

// The big buttons: the model picked above makes a picture (or clip) of every prompt line, on this computer. FLUX.2 klein
// (the first choice) makes it when nothing else is picked or when reference picture(s) are attached (it follows them).
async function runPRefGenerateAll(mode) {
  const picked = ($(P_GEN_PICKS[mode][0])?.value || "").trim();
  if (picked && !pHasRefs()) return runPTicked(mode, [{ kind: mode, model: picked }]);
  if (picked) pLog(`ℹ Reference picture(s) attached: FLUX.2 klein makes the ${mode === "video" ? "opening picture" : "picture"}, as it follows references (${picked} cannot take them).`);
  const lines = pPromptLines();
  if (!lines.length) return runPRefGenerate(mode, "");
  for (const [i, line] of lines.entries()) {
    const ok = await runPRefGenerate(mode, line, lines.length > 1 ? `${i + 1}/${lines.length}` : "");
    if (!ok) break;
  }
}

// "Delete" on a Create Anything result. url: "/file/<set>/<path>". The click is handled below for every result on the page.
function pDeleteButton(url) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn btn--danger p-del";
  btn.dataset.file = pFileOfUrl(url);
  btn.style.cssText = "padding:4px 10px;font-size:11.5px;align-self:flex-start;";
  btn.textContent = "🗑 Delete";
  btn.title = "Move this file to the Trash";
  return btn;
}
function pFileOfUrl(url) { return decodeURIComponent(String(url || "").split("?")[0].replace(/^\/file\//, "")); }

// The file goes to the Trash; everything on the page that shows it goes too. "studio:result-deleted" tells the frames, so a
// deleted picture or clip is no longer offered as the last picture or as the clip to mix into.
document.addEventListener("click", async ev => {
  const btn = ev.target && ev.target.closest ? ev.target.closest(".p-del") : null;
  if (!btn || btn.disabled) return;
  const file = btn.dataset.file;
  if (!file || !window.confirm(`Delete ${file.split("/").pop()}?\n\nIt moves to the Trash folder (.Trash in your user folder).`)) return;
  btn.disabled = true;
  const same = [...document.querySelectorAll(".p-del")].filter(b => b.dataset.file === file);
  const cards = same.map(b => b.closest(".p-result-card, .cell")).filter(Boolean);
  // a playing video keeps its file open, and Windows does not move an open file
  const videos = [...document.querySelectorAll("video[src], audio[src]")].filter(v => pFileOfUrl(v.getAttribute("src")) === file);
  const sources = videos.map(v => v.getAttribute("src"));
  videos.forEach(v => { v.pause(); v.removeAttribute("src"); v.load(); });
  try {
    await api("/api/clip_delete", { file });
    cards.forEach(c => c.remove());
    pLog(`🗑 Deleted ${file} (in the Trash)`);
    document.dispatchEvent(new CustomEvent("studio:result-deleted", { detail: { file } }));
  } catch (e) {
    videos.forEach((v, i) => { v.src = sources[i]; });
    pLog(`✗ Could not delete ${file}: ${e.message}`, true);
    window.alert(`Could not delete it: ${e.message}`);
  } finally { btn.disabled = false; }
});
document.addEventListener("studio:result-deleted", ev => {
  const rel = `projects/prompts/${ev.detail.file}`;
  if (!pRefStackItems.some(x => x.rel_path === rel)) return;
  pRefStackItems = pRefStackItems.filter(x => x.rel_path !== rel);
  renderPRefStack();
});

// A result card for a file made by a ticked model (newest first, up to 12 kept).
function pAddTickedCard(mode, url, model, prompt, resultBox) {
  const resultEl = resultBox || $("pRefResult");
  if (!resultEl) return;
  const card = document.createElement("div");
  card.className = "p-result-card";
  card.style.cssText = "display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start;padding:10px;background:var(--c-sunk);border:1px solid var(--c-line);border-radius:8px;margin-bottom:8px;";
  const media = document.createElement(mode === "video" ? "video" : "img");
  media.src = url + "?t=" + Date.now();
  if (mode === "video") { media.controls = true; media.loop = true; media.playsInline = true; }
  else media.alt = `Picture made by ${model}`;
  media.style.cssText = "max-width:420px;width:100%;border-radius:6px;border:1px solid var(--c-faint);";
  media.addEventListener("error", () => card.remove());           // a row the model did not make (it failed): no empty card
  card.appendChild(media);
  const meta = document.createElement("div");
  meta.style.cssText = "flex:1;min-width:180px;font-size:var(--text-xs);color:var(--c-text);display:flex;flex-direction:column;gap:6px;";
  const link = document.createElement("a");
  link.href = url; link.target = "_blank"; link.rel = "noopener noreferrer"; link.textContent = `↗ Open full ${mode}`; link.style.color = "var(--c-tungsten)";
  const info = document.createElement("div");
  info.textContent = `Model: ${model} (this computer)`;
  const said = document.createElement("div");
  said.textContent = prompt ? `Prompt: ${prompt}` : "";
  said.style.color = "var(--c-muted)";
  meta.append(link, info, said, pDeleteButton(url));
  card.appendChild(meta);
  resultEl.prepend(card);
  while (resultEl.children.length > 12) resultEl.lastElementChild.remove();
}

// Generate Image / Generate Video with the ticked models: the same run as "Run batch", always on this computer, then the
// results are shown here. Returns true when every model finished.
// A Create Anything frame's own prompt, seed and short video format on a run's options (runPTicked). The format gives a
// video model about the area of a 832x480 clip in that shape (multiples of 32, which the local video models take), unless
// Advanced sets a size.
function pApplyFrameUi(o, mode, lines, ui) {
  if (ui.lines) o.prompts = lines.join("\n");
  if ("seed" in ui) o.opts = { ...o.opts, seed: String(ui.seed || "").trim() };      // the frame's own Seed box
  // Length: the frame's own box, else the batch "Video length" unless Advanced sets a number of frames. The model's script
  // turns the seconds into frames at its own rate.
  if (mode === "video") {
    if (ui.duration) o.opts = { ...o.opts, seconds: ui.duration, frames: "" };
    else if (!o.opts.frames && $("pRefDur")) o.opts = { ...o.opts, seconds: Math.max(2, Math.min(12, parseInt($("pRefDur").value, 10) || 4)) };
  }
  if (mode === "video" && ui.aspect && !o.opts.width && !o.opts.height) {
    const [aw, ah] = ui.aspect.split(":").map(Number);
    if (aw > 0 && ah > 0) {
      const r = aw / ah, area = 832 * 480;
      o.opts = { ...o.opts, width: String(Math.round(Math.sqrt(area * r) / 32) * 32), height: String(Math.round(Math.sqrt(area / r) / 32) * 32) };
    }
  }
}

// A result made from a Prompt Library prompt goes into prompt_library/<that prompt>/ when the server lists the library
// (gallery.library): ask for the list as soon as a run ends, which also refreshes the tiles.
function pSaveToLibrary() {
  if (typeof window.loadPromptLibrary === "function") window.loadPromptLibrary();
}

// ui (optional, used by the Create Anything frames): { lines, statusEl, resultEl, promptEl } in place of the Prompts box and
// the Generate card's status / results; aspect ("9:16") and seed: the frame's own settings in place of the batch ones;
// onFile({ rel, url }): called for each file made (Text to Video hands the picture on to its video model).
async function runPTicked(mode, targets, ui = {}) {
  if (pRefBusy) return false;
  const statusEl = ui.statusEl || $("pRefStatus");
  const lines = ui.lines || pPromptLines();
  if (!lines.length) {
    if (statusEl) { statusEl.textContent = ui.promptEl ? "Type a prompt first." : "Type a prompt in the Prompts box above first."; statusEl.className = "err"; }
    const box = ui.promptEl || $("ptext");
    if (box) box.focus();
    return false;
  }
  // the set name as the planner accepts it (2-40 lowercase letters, digits, _): "My Set!" becomes my_set
  if ($("pset")) $("pset").value = ($("pset").value.trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "single_refs").padEnd(2, "_");
  setPRefBusy(true);
  const say = (text, cls = "warn") => { if (statusEl) { statusEl.textContent = text; statusEl.className = cls; } };
  let allOk = true;
  try {
    for (const [i, t] of targets.entries()) {
      const o = { ...promptOptions(t), service: "computer", gpu: "local" };     // the Generate buttons always run here
      pApplyFrameUi(o, mode, lines, ui);
      // pictures follow the Aspect Ratio beside the buttons unless Advanced sets a size (about the model's own picture area)
      if (mode === "image" && !o.opts.width && !o.opts.height) {
        const [aw, ah] = (ui.aspect || ($("pRefAspect")?.value) || "1:1").split(":").map(Number);
        const side = /turbo/.test(t.model) && /^sdxl/.test(t.model) ? 512 : 1024;
        if (aw > 0 && ah > 0) {
          const r = aw / ah;
          o.opts = { ...o.opts, width: String(Math.round(side * Math.sqrt(r) / 16) * 16), height: String(Math.round(side / Math.sqrt(r) / 16) * 16) };
        }
      }
      const tag = targets.length > 1 ? ` (${i + 1}/${targets.length})` : "";
      say(`⏳ ${t.model}${tag}: planning…`);
      pLog(`▶ Generate ${mode} with ${t.model} on this computer: ${lines.length} prompt line(s)`);
      let plan;
      try {
        plan = await api("/api/plan", o);
      } catch (e) {
        pLog(`✗ ${t.model}: ${e.message}`, true); say(`✗ ${t.model}: ${e.message}`, "err"); allOk = false; continue;
      }
      (plan.warnings || []).forEach(w => pLog(w, true));
      const rows = [];
      plan.steps.forEach(s => { const m = s.label.match(/rows (\d+)-(\d+)/); if (m) for (let n = +m[1]; n <= +m[2]; n++) rows.push(n); });
      try {
        await api("/api/run", o);
      } catch (e) {
        pLog(`✗ Could not start ${t.model}: ${e.message}`, true); say(`✗ ${e.message}`, "err"); allOk = false; continue;
      }
      $("pStop") && ($("pStop").disabled = false);
      say(`⏳ ${t.model}${tag}: running on this computer (its first run installs it: several minutes). The log below follows it.`);
      const out = await followJob(pLog);
      $("pStop") && ($("pStop").disabled = true);
      const made = out.some(l => /✅ \d+ file\(s\) now in/.test(l));          // run_local_model.py's last line when it made files
      if (!made) { allOk = false; say(`✗ ${t.model} made nothing: see the log below.`, "err"); continue; }
      const set = o.set;
      const per = rows.length && lines.length ? Math.max(1, Math.round(rows.length / lines.length)) : 1;   // variations per line
      rows.forEach((n, k) => {
        const file = mode === "video" ? `videos/${t.model}/shot-${String(n).padStart(4, "0")}.mp4`
                                      : `images/${t.model}/image-${String(n).padStart(4, "0")}.png`;
        pAddTickedCard(mode, `/file/${set}/${file}`, t.model, lines[Math.floor(k / per)] || "", ui.resultEl);
        if (typeof ui.onFile === "function") ui.onFile({ rel: `projects/prompts/${set}/${file}`, url: `/file/${set}/${file}` });
      });
      say(`✓ ${t.model} finished: saved in projects/prompts/${set}/${mode === "video" ? "videos" : "images"}/${t.model}/`, "chip done");
    }
  } finally {
    setPRefBusy(false);
    if (typeof loadPGallery === "function") loadPGallery();
    pSaveToLibrary();
  }
  return allOk;
}

// One picture or clip of one prompt line with the reference(s). Returns true when it was made.
// ui (optional, used by the Create Anything frames): { statusEl, resultEl, promptEl, progress: {row, bar, btn},
//   refs: { b64: [...dataUrls], rel: [...paths] } (in place of the Reference Picture(s) card; empty = from the prompt only),
//   startFrame: true (video: the first reference picture is the first frame), aspect: "9:16", duration: 6, seed: "" or
//   a number (a frame's own settings, in place of the batch Aspect Ratio / Video length / Seed boxes), engine: the
//   animating engine (Image to Video), onResult(res) }.
async function runPRefGenerate(mode, promptLine, countTag = "", ui = {}) {
  const statusEl = ui.statusEl || $("pRefStatus");
  const resultEl = ui.resultEl || $("pRefResult");
  const prompt = String(promptLine || (ui.promptEl ? "" : pPromptLines()[0]) || "").trim();
  if (!prompt) {
    if (statusEl) { statusEl.textContent = ui.promptEl ? "Type a prompt first." : "Type a prompt in the Prompts box above first."; statusEl.className = "err"; }
    const box = ui.promptEl || $("ptext");
    if (box) box.focus();
    return false;
  }
  if (pRefBusy) return false;          // one render at a time (the runs follow each other)
  const setFolder = ($("pset")?.value || "").trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_") || "single_refs";
  if ($("pset") && !$("pset").value.trim()) $("pset").value = setFolder;
  const castRefPath = ui.refs ? "" : ($("pCastRef")?.value || "").trim();
  const styleId = ($("pStyleSel")?.value || "").trim();
  const aspect = (ui.aspect || $("pRefAspect")?.value || "16:9").trim();     // ui.aspect: a frame's short video format
  const durationSec = Math.max(2, Math.min(12, parseInt(ui.duration || $("pRefDur")?.value || "4", 10) || 4));
  const negative = ($("pneg")?.value || "").trim();

  setPRefBusy(true);
  const refPaths = ui.refs ? [...(ui.refs.rel || [])] : pRefStackItems.filter(x => x.kind === "rel" && x.rel_path).map(x => x.rel_path);
  const b64List = ui.refs ? [...(ui.refs.b64 || [])] : pRefStackItems.filter(x => x.kind === "b64" && x.dataUrl).map(x => x.dataUrl);
  if (castRefPath && !refPaths.includes(castRefPath)) refPaths.push(castRefPath);
  if (!ui.refs && pUploadedRefDataUrl && !b64List.includes(pUploadedRefDataUrl)) b64List.push(pUploadedRefDataUrl);
  const totalRefs = refPaths.length + b64List.length;

  const startedAt = Date.now();
  const modeLbl = mode === "video" ? "video" : "image";
  const refTag = totalRefs > 1
    ? `combining ${totalRefs} hybrid references`
    : (totalRefs === 1 ? "using reference picture" : "from prompt");
  let lastProgress = null;                   // the video render's progress, from its background job
  const tick = () => {
    const sec = Math.floor((Date.now() - startedAt) / 1000);
    if (statusEl) {
      statusEl.className = "warn";
      statusEl.textContent = lastProgress
        ? `⏳ ${modeLbl}${countTag ? ` ${countTag}` : ""}: ${renderProgressText(lastProgress)} · ${sec}s elapsed`
        : `⏳ Generating ${modeLbl}${countTag ? ` ${countTag}` : ""} ${refTag}… (${sec}s elapsed): ${prompt.slice(0, 60)}`;
    }
  };
  tick();
  const timer = setInterval(tick, 1000);
  pLog(`▶ Create Anything ${modeLbl} render (${refTag}${styleId ? `, style=${styleId}` : ""}): ${prompt.slice(0, 120)}`);

  try {
    const payload = {
      set: setFolder,
      mode,
      prompt,
      negative_prompt: negative,
      style_id: styleId,
      aspect_ratio: aspect,
      duration: durationSec,
    };
    if (ui.formula) payload.prompt_formula = ui.formula;       // "t2v": the words of a Text to Video clip, also when its start picture is made first
    if (ui.engine) payload.engine = ui.engine;                 // a Create Anything frame's model pick (Image to Video)
    if (ui.model) payload.model = ui.model;                    // a picture model picked by name (FLUX.2 klein 9B, FLUX.1 Dev, FLUX 3 ...)
    const seedBox = String("seed" in ui ? ui.seed : ($("pseed")?.value || "")).trim();   // blank: a new seed each click
    if (/^\d+$/.test(seedBox)) payload.seed = parseInt(seedBox, 10);
    if (b64List.length) {
      payload.image_base64 = b64List[0];
      if (b64List.length > 1) payload.extra_images_base64 = b64List.slice(1);
    }
    if (refPaths.length) {
      payload.ref_paths = refPaths;
    }
    if (mode === "video" && (pAnimateFromRef || ui.startFrame) && totalRefs) payload.use_ref_as_start_frame = true;

    // A video takes minutes: it runs as a background job, so the steps show here and Cancel can stop it.
    const res = ui.pictureEngine
      ? await runRenderJob("/api/clip_picture", { set: setFolder, engine: ui.pictureEngine, prompt, aspect, seed: payload.seed || 0, style_id: styleId, negative,
          image_base64: b64List[0] || "", picture: refPaths[0] || "" }, { onProgress: prog => { lastProgress = prog; tick(); } })
      : mode === "video"
      ? await runRenderJob("/api/v2_single_prompt_render", payload, {
          onStart: cancel => pShowRenderProgress(cancel, ui.progress),
          onProgress: prog => { lastProgress = prog; pSetRenderProgress(prog, ui.progress); tick(); },
        })
      : await api("/api/v2_single_prompt_render", payload);
    clearInterval(timer);
    const elapsed = ((Date.now() - startedAt) / 1000).toFixed(1);
    const mediaUrl = res.video_url || res.image_url || res.url || "";
    const engineInfo = res.model || res.image_model || "local";
    if (statusEl) {
      statusEl.className = "chip done";
      statusEl.textContent = `✓ Generated ${modeLbl} in ${elapsed}s (${engineInfo}${res.used_reference ? ", reference locked" : ""}) — saved to projects/prompts/${setFolder}/`;
    }
    pLog(`✅ Saved ${mediaUrl} (${engineInfo}, ${elapsed}s)`);
    if (typeof ui.onResult === "function") { try { ui.onResult(res); } catch (e) { /* the frame's own extra, never the render */ } }
    (res.warnings || []).forEach(w => pLog(w, true));        // e.g. the prompt is longer than the video model reads

    if (resultEl) {
      // newest first; earlier results of this session stay below (up to 12)
      const card = document.createElement("div");
      card.className = "p-result-card";
      card.style.cssText = "display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start;padding:10px;background:var(--c-sunk);border:1px solid var(--c-line);border-radius:8px;";
      if (mode === "video" && mediaUrl) {
        const vid = document.createElement("video");
        vid.src = mediaUrl + "?t=" + Date.now();
        vid.controls = true;
        vid.autoplay = true;
        vid.loop = true;
        vid.playsInline = true;
        vid.style.cssText = "max-width:420px;width:100%;border-radius:6px;border:1px solid var(--c-faint);";
        card.appendChild(vid);
        if (res.start_frame_url) {
          const sf = document.createElement("img");
          sf.src = res.start_frame_url + "?t=" + Date.now();
          sf.alt = "Start frame";
          sf.title = "Generated start frame (click to open)";
          sf.style.cssText = "width:140px;border-radius:6px;border:1px solid var(--c-line);cursor:zoom-in;";
          sf.onclick = () => window.open(res.start_frame_url, "_blank");
          card.appendChild(sf);
        }
      } else if (mediaUrl) {
        const img = document.createElement("img");
        img.src = mediaUrl + "?t=" + Date.now();
        img.alt = "Generated image";
        img.style.cssText = "max-width:420px;width:100%;border-radius:6px;border:1px solid var(--c-faint);cursor:zoom-in;";
        img.onclick = () => window.open(mediaUrl, "_blank");
        card.appendChild(img);
      }
      const meta = document.createElement("div");
      meta.style.cssText = "flex:1;min-width:180px;font-size:var(--text-xs);color:var(--c-text);display:flex;flex-direction:column;gap:6px;";
      const link = document.createElement("a");
      link.href = mediaUrl;
      link.target = "_blank";
      link.textContent = `↗ Open full ${modeLbl}`;
      link.style.color = "var(--c-tungsten)";
      meta.appendChild(link);
      const info = document.createElement("div");
      info.textContent = `Engine: ${engineInfo}` + (res.style_id ? ` · Style: ${res.style_id}` : "") + (res.used_reference ? " · Reference: Active" : "");
      meta.appendChild(info);
      const said = document.createElement("div");
      said.textContent = `Prompt: ${prompt}`;
      said.style.color = "var(--c-muted)";
      meta.appendChild(said);
      if (mode === "image" && mediaUrl) {
        const relPath = res.rel_path || `projects/prompts/${setFolder}/images/${mediaUrl.split("/").pop().split("?")[0]}`;
        const actRow = document.createElement("div");
        actRow.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:4px;";
        const btnUseRef = document.createElement("button");
        btnUseRef.type = "button";
        btnUseRef.className = "btn btn--secondary";
        btnUseRef.style.cssText = "padding:4px 10px;font-size:11.5px;";
        btnUseRef.textContent = "📎 Use as Reference";
        btnUseRef.addEventListener("click", () => {
          if (!pRefStackItems.some(x => x.rel_path === relPath)) {
            pRefStackItems.push({ kind: "rel", label: relPath.split("/").pop(), rel_path: relPath, url: mediaUrl });
          }
          renderPRefStack();
          if (statusEl) {
            statusEl.className = "chip done";
            statusEl.textContent = `📎 Added ${relPath.split("/").pop()} as active Reference Image.`;
          }
        });
        const btnAnim = document.createElement("button");
        btnAnim.type = "button";
        btnAnim.className = "btn btn--primary";
        btnAnim.style.cssText = "padding:4px 10px;font-size:11.5px;";
        btnAnim.textContent = "🎬 Animate This Image";
        btnAnim.addEventListener("click", () => {
          pRefStackItems = [{ kind: "rel", label: relPath.split("/").pop(), rel_path: relPath, url: mediaUrl }];
          renderPRefStack();
          const pBox = $("ptext");
          if (pBox && !pBox.value.trim()) pBox.value = prompt;
          pAnimateFromRef = true;
          Promise.resolve(runPRefGenerateAll("video")).finally(() => { pAnimateFromRef = false; });
        });
        actRow.append(btnUseRef, btnAnim);
        meta.appendChild(actRow);
      }
      if (mediaUrl) meta.appendChild(pDeleteButton(mediaUrl));
      card.appendChild(meta);
      card.style.marginBottom = "8px";
      resultEl.prepend(card);
      while (resultEl.children.length > 12) resultEl.lastElementChild.remove();
    }
    if (typeof loadPGallery === "function") loadPGallery();
    pSaveToLibrary();
    return true;
  } catch (err) {
    clearInterval(timer);
    if (err && err.name === "RenderCancelled") {
      if (statusEl) { statusEl.className = "warn"; statusEl.textContent = `⏹ Cancelled the ${modeLbl}${countTag ? ` (${countTag})` : ""}; nothing was saved.`; }
      pLog(`⏹ Create Anything ${modeLbl} cancelled`);
      return false;                          // runPRefGenerateAll stops: the next prompt lines are not started
    }
    if (statusEl) { statusEl.className = "err"; statusEl.textContent = "✗ " + (err.message || err); }
    pLog(`✗ Create Anything ${modeLbl} render failed: ${err.message || err}`, true);
    return false;
  } finally {
    pHideRenderProgress(ui.progress);
    setPRefBusy(false);
  }
}

// The progress bar and Cancel button under the Generate buttons, while a video renders as a background job.
// ui (optional): { row, bar, btn } of a Create Anything frame in place of the Generate card's row.
let pRenderCancel = null;
function pProgressUi(ui) {
  return ui && ui.row ? ui : { row: $("pRefProgressRow"), bar: $("pRefProgress"), btn: $("bPRefCancel") };
}
function pShowRenderProgress(cancel, ui) {
  pRenderCancel = cancel;
  const { row, bar, btn } = pProgressUi(ui);
  if (bar) bar.value = 0;
  if (btn) { btn.disabled = false; btn.textContent = "⏹ Cancel"; }
  if (row) row.hidden = false;
}
function pSetRenderProgress(prog, ui) {
  const { bar } = pProgressUi(ui);
  if (bar && typeof prog.progress === "number") bar.value = Math.round(prog.progress * 100);
}
function pHideRenderProgress(ui) {
  pRenderCancel = null;
  const { row } = pProgressUi(ui);
  if (row) row.hidden = true;
}
// Cancel on the Generate card or on a frame: one render runs at a time, so each stops the one running.
function pCancelRender(btn) {
  if (!pRenderCancel) return;
  btn.disabled = true;
  btn.textContent = "Cancelling…";
  pLog("⏹ Cancel pressed: stopping the render");
  pRenderCancel();
}
if ($("bPRefCancel")) $("bPRefCancel").addEventListener("click", () => pCancelRender($("bPRefCancel")));

// ---------- the prompt set is the project of this tab: Save Prompt Set, Import Prompts, open a saved set ----------
let pSetSaved = [];        // [{set, saved, prompts}] from the server
function pSetMsg(text, cls = "warn") { const el = $("pSetStatus"); if (el) { el.textContent = text; el.className = cls; } }
function pSetName() { return ($("pset")?.value || "").trim().toLowerCase(); }

async function loadPSetList() {
  try {
    pSetSaved = (await api("/api/prompt_sets")).sets || [];
  } catch (e) { pSetSaved = []; }
  const dl = $("psetList");
  if (!dl) return;
  dl.replaceChildren(...pSetSaved.map(s => {
    const o = document.createElement("option");
    o.value = s.set;
    o.label = s.saved ? `${s.set} · ${s.prompts} prompt(s) · saved ${s.saved}` : s.set;
    return o;
  }));
}

// What Save keeps: the boxes of this tab and the references (uploaded pictures are sent once and become files of the set).
function collectPSet() {
  const refs = pRefStackItems.filter(x => x.kind === "rel" && x.rel_path).map(x => ({ rel_path: x.rel_path, label: x.label || "" }));
  const castSel = ($("pCastRef")?.value || "").trim();
  if (castSel && !refs.some(r => r.rel_path === castSel)) {
    const found = pCastRefsList.find(r => r.rel_path === castSel);
    refs.push({ rel_path: castSel, label: found ? found.label : castSel.split("/").pop() });
  }
  const uploads = pRefStackItems.filter(x => x.kind === "b64" && x.dataUrl).map(x => ({ data: x.dataUrl, label: x.label || "" }));
  if (pUploadedRefDataUrl) uploads.push({ data: pUploadedRefDataUrl, label: "upload" });
  return {
    data: {
      prompts: $("ptext")?.value || "", negative: $("pneg")?.value || "", idea: $("pidea")?.value || "",
      style_id: $("pStyleSel")?.value || "", aspect_ratio: $("pRefAspect")?.value || "16:9",
      duration: $("pRefDur")?.value || "4", seed: ($("pseed")?.value || "").trim(), refs,
    },
    uploads,
  };
}

async function applyPSet(data) {
  data = data || {};
  if ($("ptext")) $("ptext").value = data.prompts || "";
  if ($("pneg")) $("pneg").value = data.negative || "";
  if ($("pidea")) $("pidea").value = data.idea || "";
  if ($("pRefAspect") && data.aspect_ratio) $("pRefAspect").value = data.aspect_ratio;
  if ($("pRefDur") && data.duration) $("pRefDur").value = data.duration;
  if ($("pseed")) $("pseed").value = data.seed || "";
  pUploadedRefDataUrl = "";
  pRefStackItems = (data.refs || []).filter(r => r && r.rel_path).map(r => ({
    kind: "rel", rel_path: r.rel_path, label: r.label || r.rel_path.split("/").pop(), url: r.url ? r.url + "?t=" + Date.now() : "",
  }));
  if ($("pCastRef")) $("pCastRef").value = "";
  renderPRefStack();
  const sid = data.style_id || "";
  const sel = $("pStyleSel");
  if (sel && sid && ![...sel.options].some(o => o.value === sid) && typeof loadPStyles === "function") await loadPStyles();
  if (typeof selectPStyle === "function") selectPStyle(sid); else if (sel) sel.value = sid;
  ["ptext", "pneg"].forEach(id => { if ($(id)) $(id).dispatchEvent(new Event("input", { bubbles: true })); });
}

async function savePSet() {
  const name = pSetName();
  if (!/^[a-z0-9_]{2,40}$/.test(name)) { pSetMsg("Name the prompt set first: 2-40 lowercase letters, digits or underscores.", "err"); $("pset")?.focus(); return; }
  const { data, uploads } = collectPSet();
  pSetMsg("Saving…");
  try {
    const res = await api("/api/prompt_set_save", { set: name, data, uploads });
    // the uploaded pictures are files of the set now: keep them as such, so they are not sent again
    pRefStackItems = (res.data.refs || []).map(r => ({ kind: "rel", rel_path: r.rel_path, label: r.label, url: r.url ? r.url + "?t=" + Date.now() : "" }));
    pUploadedRefDataUrl = "";
    renderPRefStack();
    pSetMsg(`✓ Saved ${res.set} (${res.saved}) in ${res.folder}`, "chip done");
    loadPSetList();
  } catch (e) { pSetMsg("✗ " + e.message, "err"); }
}

async function openPSet(name, ask = true) {
  if (!/^[a-z0-9_]{2,40}$/.test(name)) return;
  let res;
  try { res = await api("/api/prompt_set?set=" + encodeURIComponent(name)); } catch (e) { pSetMsg("✗ " + e.message, "err"); return; }
  if (!res.saved) { pSetMsg(res.exists ? `${name}: no saved prompts yet. Save Prompt Set keeps your work here.` : `${name} is a new prompt set. Save Prompt Set creates it.`); return; }
  const hasWork = ($("ptext")?.value || "").trim();
  if (ask && hasWork && !window.confirm(`Open the saved prompt set "${name}"? It replaces the prompts, references and style in the boxes.`)) return;
  await applyPSet(res.data);
  pSetMsg(`Opened ${name} (saved ${res.saved}).`, "chip done");
}

// Import: a .txt adds its lines to the prompts; a saved prompt set (.json) opens with everything in it.
function importPFile(file) {
  const reader = new FileReader();
  reader.onload = async () => {
    const text = String(reader.result || "");
    const box = $("ptext");
    if (/\.json$/i.test(file.name)) {
      let j;
      try { j = JSON.parse(text); } catch (e) { pSetMsg(`✗ ${file.name} is not valid JSON.`, "err"); return; }
      if (j && j.data && typeof j.data === "object") {
        await applyPSet(j.data);
        if ($("pset") && !pSetName() && /^[a-z0-9_]{2,40}$/.test(String(j.set || ""))) $("pset").value = j.set;
        pSetMsg(`Imported the prompt set in ${file.name}. Save Prompt Set keeps it here.`, "chip done");
        return;
      }
      const list = Array.isArray(j) ? j : (j && Array.isArray(j.prompts) ? j.prompts : null);
      if (!list) { pSetMsg(`✗ ${file.name}: expected a saved prompt set, a list of prompts or {"prompts": [...]}.`, "err"); return; }
      const lines = list.map(x => String(typeof x === "string" ? x : (x && x.prompt) || "").trim()).filter(Boolean);
      if (box) box.value = (box.value.trim() ? box.value.trim() + "\n" : "") + lines.join("\n");
      pSetMsg(`Added ${lines.length} prompt(s) from ${file.name}.`, "chip done");
    } else {
      const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
      if (box) box.value = (box.value.trim() ? box.value.trim() + "\n" : "") + lines.join("\n");
      pSetMsg(`Added ${lines.length} prompt(s) from ${file.name}.`, "chip done");
    }
    if (box) box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  reader.readAsText(file);
}

(function initPSets() {
  const save = $("bPSetSave"), imp = $("bPImport"), file = $("pImportFile"), name = $("pset");
  if (save) save.addEventListener("click", savePSet);
  if (imp && file) {
    imp.addEventListener("click", () => file.click());
    file.addEventListener("change", () => { const f = (file.files || [])[0]; if (f) importPFile(f); file.value = ""; });
  }
  // picking a saved set from the list (or typing its name) opens it
  if (name) name.addEventListener("change", () => { const n = pSetName(); if (pSetSaved.some(s => s.set === n && s.saved)) openPSet(n); });
  loadPSetList();
})();

(function initPRefTools() {
  const selCast = $("pCastRef");
  const btnAddRef = $("bPRefAdd");
  const btnReload = $("bPCastRefReload");
  const btnUpload = $("bPRefUpload");
  const fileIn = $("pRefFile");
  const btnClear = $("bPRefClear");
  const btnGenImg = $("bPRefGenImg");
  const btnGenVid = $("bPRefGenVid");

  if (selCast) {
    selCast.addEventListener("change", () => {
      const val = selCast.value;
      if (val) {
        const found = pCastRefsList.find(r => r.rel_path === val);
        if (pRefStackItems.length === 0) {
          pUploadedRefDataUrl = "";
          if (fileIn) fileIn.value = "";
          updatePRefPreview(found ? (found.url + "?t=" + Date.now()) : "", found ? `Active reference: ${found.label}` : "");
        }
      } else if (!pUploadedRefDataUrl && pRefStackItems.length === 0) {
        updatePRefPreview("", "");
      }
    });
  }
  if (btnAddRef && selCast) {
    btnAddRef.addEventListener("click", () => {
      const val = selCast.value;
      if (!val) return;
      if (pRefStackItems.some(x => x.rel_path === val)) return;
      const found = pCastRefsList.find(r => r.rel_path === val);
      pRefStackItems.push({
        kind: "rel",
        rel_path: val,
        label: found ? found.label : val.split("/").pop(),
        url: found ? (found.url + "?t=" + Date.now()) : "",
      });
      selCast.value = "";
      renderPRefStack();
    });
  }
  if (btnReload) btnReload.addEventListener("click", () => loadPCastRefs());
  if (btnUpload && fileIn) {
    btnUpload.addEventListener("click", () => fileIn.click());
    fileIn.addEventListener("change", () => {
      const files = [...(fileIn.files || [])];
      if (!files.length) return;
      files.forEach(f => {
        const reader = new FileReader();
        reader.onload = () => {
          const dataUrl = String(reader.result || "");
          pRefStackItems.push({
            kind: "b64",
            dataUrl,
            label: f.name,
            url: dataUrl,
          });
          pUploadedRefDataUrl = "";
          renderPRefStack();
        };
        reader.readAsDataURL(f);
      });
      fileIn.value = "";
    });
  }
  if (btnClear) {
    btnClear.addEventListener("click", () => {
      pUploadedRefDataUrl = "";
      pRefStackItems = [];
      if (fileIn) fileIn.value = "";
      if (selCast) selCast.value = "";
      renderPRefStack();
      updatePRefPreview("", "");
    });
  }
  if (btnGenImg) btnGenImg.addEventListener("click", () => runPRefGenerateAll("image"));
  if (btnGenVid) btnGenVid.addEventListener("click", () => runPRefGenerateAll("video"));

  // Style Gallery controls inside Create Anything
  const selStyle = $("pStyleSel");
  const btnStyleToggle = $("bPStyleGalleryToggle");
  const galleryPanel = $("pStyleGalleryPanel");
  const styleSearch = $("pStyleSearch");
  const btnStyleClear = $("bPStyleClear");
  const btnStyleAppend = $("bPStyleAppend");
  if (selStyle) {
    selStyle.addEventListener("change", () => { updatePStylePreview(); syncTopLookFromPStyle(selStyle.value); });
  }
  if (btnStyleToggle && galleryPanel) {
    btnStyleToggle.addEventListener("click", () => {
      const open = galleryPanel.style.display === "none" || !galleryPanel.style.display;
      galleryPanel.style.display = open ? "block" : "none";
      if (open && !pStylesCatalog.length) {
        loadPStyles();
      } else {
        renderPStyleGallery();
      }
    });
  }
  if (styleSearch) {
    styleSearch.addEventListener("input", () => renderPStyleGallery());
  }
  if (btnStyleClear) {
    btnStyleClear.addEventListener("click", () => selectPStyle(""));
  }
  if (btnStyleAppend) {
    btnStyleAppend.addEventListener("click", () => {
      const sid = selStyle ? selStyle.value.trim() : "";
      const style = sid ? pStylesCatalog.find(s => s.id === sid) : null;
      if (!style) return;
      const ptext = $("ptext");
      if (ptext && style.positives) {
        const curText = ptext.value.trim();
        if (!curText) {
          ptext.value = style.positives;
        } else if (!curText.toLowerCase().includes(style.positives.slice(0, 32).toLowerCase())) {
          ptext.value = curText.split(/\r?\n/).map(line => line.trim() ? `${line.trim()}, ${style.positives}` : line).join("\n");
        }
        ptext.focus();
      }
      const pneg = $("pneg");
      if (pneg && style.negatives && !pneg.value.trim()) {
        pneg.value = style.negatives;
      }
      if ($("pRefStatus")) {
        $("pRefStatus").className = "chip done";
        $("pRefStatus").textContent = `✓ Inserted "${style.name || style.label || style.id}" keywords into prompt.`;
      }
    });
  }

  const projSel = $("proj");
  if (projSel) projSel.addEventListener("change", () => loadPCastRefs());
  document.querySelectorAll('#tab-prompts, [data-tab="prompts"], [data-target="panel-prompts"]').forEach(btn => {
    btn.addEventListener("click", () => { loadPCastRefs(); loadPStyles(); });
  });

  setTimeout(() => { loadPCastRefs(); loadPStyles(); }, 400);
})();

// ---------- Models tab: regression test (the Create Anything prompt on every model) ----------
let regStopped = false, regRunning = false;
const REG_STEPS_CAP = 6;                      // same cap as scripts/regress_kaggle.py: sizes stay at the defaults, only the steps are cut
function regLog(text, isErr = false) {
  const el = $("regLog"); el.textContent += text + "\n"; el.scrollTop = el.scrollHeight;
  if (isErr) el.dataset.err = "1";
}
function regSync() {
  $("regStart").disabled = !$("regOn").checked || regRunning;
  $("regStop").disabled = !regRunning || regStopped;
}
async function regStart() {
  if (regRunning || !$("regOn").checked) return;
  const base = promptOptions({ kind: "video", model: "" });
  if (!/^[a-z0-9_]{2,40}$/.test(base.set)) { $("regStatus").textContent = "Name the prompt set on the Create Anything tab first (2-40 lowercase letters, digits or underscores)."; return; }
  if (!base.prompts.trim()) { $("regStatus").textContent = "Type a prompt on the Create Anything tab first."; return; }
  const targets = [...(ST.image_models || []).filter(m => !m.startsWith("tpu_")).map(model => ({ kind: "image", model })),
                   ...(ST.video_models || []).filter(m => !m.startsWith("tpu_")).map(model => ({ kind: "video", model }))];
  regRunning = true; regStopped = false; $("regLog").textContent = ""; regSync();
  const results = [];
  for (const [i, t] of targets.entries()) {
    if (regStopped) { regLog("Stopped: no more requests were sent."); break; }
    $("regStatus").textContent = `${i + 1}/${targets.length}: ${t.model}`;
    const o = promptOptions(t);
    const d = ST.model_defaults[t.model] || {};
    if (!o.opts.steps && d.steps && !(d.locked || []).includes("steps")) o.opts.steps = String(Math.min(Number(d.steps), REG_STEPS_CAP));
    regLog(`== ${i + 1}/${targets.length}: ${t.kind} ${t.model}`);
    try { await api("/api/plan", o); } catch (e) { regLog(`  skipped: ${e.message}`); results.push([t.model, "skipped"]); continue; }
    try { await api("/api/run", o); } catch (e) { regLog(`  ✗ could not start: ${e.message}`, true); results.push([t.model, "not started"]); break; }
    const lines = await followJob(l => regLog(l));
    let done = lines.some(l => l.includes("✅") && l.includes("files now in"));
    const refs = o.service === "kaggle" ? kaggleRefsFromLines(lines) : [];
    if (!done && refs.length) {
      for (const ref of refs) {
        if ((await waitForKaggleAndDownload(ref, 90, regLog)) === "COMPLETE") { await fetchIntoProject(ref, o.set, regLog); done = true; }
      }
    }
    results.push([t.model, done ? "files downloaded" : "no files"]);
    regLog(`  ${done ? "✓" : "✗"} ${t.model}: ${done ? "files downloaded" : "no files came back"}`, !done);
  }
  regRunning = false; regSync();
  $("regStatus").textContent = `Finished: ${results.filter(r => r[1] === "files downloaded").length} of ${results.length} models made files.`;
  regLog("\nSummary:\n" + results.map(r => `  ${r[0]}: ${r[1]}`).join("\n"));
  await loadStatus(true);
  loadPGallery();
}
function regStop() {                          // deliberately does NOT call /api/stop: the running model finishes, nothing new is sent
  regStopped = true; regSync();
  $("regStatus").textContent = "Stopping after the model that is running...";
}
$("regOn").addEventListener("change", regSync);
$("regStart").addEventListener("click", regStart);
$("regStop").addEventListener("click", regStop);

// ---------- Import tab: upload (if needed), then read the book ----------
function updTextCount() { const n = $("impText").value.trim().split(/\s+/).filter(Boolean).length; $("impTextCount").textContent = n ? `${n.toLocaleString()} words pasted` : ""; }
$("impText").addEventListener("input", updTextCount);
const impLog = (msg, isErr) => appendLog($("importLog"), msg, isErr);
function impStatus(text, cls = "warn") { $("importStatus").textContent = text; $("importStatus").className = cls; }

// Saves the file chosen or text pasted in Read book to the books folder and makes it the chosen book. {uploaded: name or ""} or {error}.
async function uploadChosenBook(log, status) {
    let f = $("file").files[0];
    const pasted = $("impText").value.trim();
    if (!f && pasted) {                                           // pasted text becomes a small text book
      if (pasted.split(/\s+/).length < 5) return { error: "Paste at least a few words of text." };
      const nm = ($("impTitle").value.trim() || pasted.split(/\s+/).slice(0, 4).join(" ")).replace(/[^A-Za-z0-9._ -]/g, " ").replace(/\s+/g, " ").trim().slice(0, 50) || "pasted text";
      f = new File([pasted], nm + ".txt", { type: "text/plain" });
    } else if (f && pasted) { log("Both a file and pasted text were given; the file is used. Clear it to use the pasted text."); }
    let uploaded = "";
    if (f) {
      status("Uploading...");
      log(`Uploading ${f.name} (${(f.size / 1048576).toFixed(1)} MB) to the books folder...`);
      const r = await fetch(`/api/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", headers: { ...hdr, "Content-Type": f.type || "application/octet-stream" }, body: f });
      const j = await r.json();
      if (!r.ok) return { error: j.error || "upload failed" };
      log(`✓ Saved books/${j.filename}; the book is called "${j.project}"`);
      uploaded = j.filename;
      $("file").value = ""; if (pasted && f.type === "text/plain") { $("impText").value = ""; $("impTitle").value = ""; updTextCount(); }
      await loadStatus(); $("proj").value = j.project; renderProject(true);
    }
    return { uploaded };
}

// Results gallery (#pGallery, film.js renderGallery): "Use as Reference" / "Animate" on each Create Anything picture.
document.addEventListener("click", ev => {
  const btn = ev.target && ev.target.closest ? ev.target.closest("#pGallery .pgal-ref, #pGallery .pgal-anim") : null;
  if (!btn) return;
  const rel = btn.dataset.rel || "";
  const url = btn.dataset.url || "";
  if (!rel) return;
  const item = { kind: "rel", label: rel.split("/").pop(), rel_path: rel, url };
  const statusEl = $("pRefStatus");
  if (btn.classList.contains("pgal-ref")) {
    if (!pRefStackItems.some(x => x.rel_path === rel)) pRefStackItems.push(item);
    renderPRefStack();
    if (statusEl) { statusEl.className = "chip done"; statusEl.textContent = `📎 Added ${item.label} as active Reference Image.`; }
    return;
  }
  pRefStackItems = [item];
  renderPRefStack();
  const pBox = $("ptext");
  if (pBox && !pBox.value.trim() && btn.dataset.prompt) pBox.value = btn.dataset.prompt;
  pAnimateFromRef = true;
  Promise.resolve(runPRefGenerateAll("video")).finally(() => { pAnimateFromRef = false; });
});
