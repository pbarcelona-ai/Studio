// studio/core.js - page basics: token, api(), $ helper, form helpers, autofill guard
// Classic script: shares globals with the other studio/*.js files; load order is set in index.html.
// The server puts the access token into <meta name="studio-token"> of index.html (the JS files themselves are static).
const TOKEN = (typeof document !== "undefined" && document.querySelector('meta[name="studio-token"]') || {}).content || "__TOKEN__";
const _EMPTY_EL = {
  value: "",
  textContent: "",
  innerHTML: "",
  checked: false,
  disabled: false,
  hidden: false,
  style: {},
  dataset: {},
  children: [],
  options: [],
  classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
  setAttribute() {},
  getAttribute() { return null; },
  removeAttribute() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() { return false; },
  appendChild() {},
  append() {},
  prepend() {},
  remove() {},
  focus() {},
  blur() {},
  click() {},
  close() {},
  scrollIntoView() {},
  querySelector() { return _EMPTY_EL; },
  querySelectorAll() { return []; },
  closest() { return _EMPTY_EL; },
};
const $ = id => (typeof document !== "undefined" && document && document.getElementById(id)) || _EMPTY_EL;
function escapeHtml(s) {
  return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
window.escapeHtml = escapeHtml;

// Check if running via file:// protocol (token not replaced by server)
if (TOKEN === "__TOKEN__" && window.location.protocol === "file:") {
  alert("⚠️ You are opening this page directly via file:// protocol.\n\nThis will NOT work correctly because:\n1. The authentication token is not set (it's a placeholder)\n2. API calls to the server will fail\n3. Model selection and job monitoring won't work\n\nPlease access the page through the server URL printed when you start studio.py:\n  http://localhost:8775/?t=YOUR_TOKEN\n\nThe token is stored in .studio_session.json");
}
const hdr = { "X-Studio-Token": TOKEN };
const api = async (path, body) => {
  const r = await fetch(path, { method: body ? "POST" : "GET", headers: { ...hdr, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json();
  // the conflict prompt (M12): a job is changing what this edit changes; the owner chooses which version to keep
  if (r.status === 409 && body && !body.force && String(j.error || "").startsWith("conflict:")) {
    if (confirm(j.error.slice(9).trim() + "\n\nOK: keep your change.  Cancel: keep the job's version.")) return api(path, { ...body, force: true });
    throw new Error("Kept the job's version; your change was not saved.");
  }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};

// A long render as a background job the page follows: POST `path` with async: true, then poll /api/v2_render_job about
// once a second, passing its progress ({phase, step, total, label, timing, progress}) to onProgress. Resolves with the
// render's result; rejects with an Error named "RenderCancelled" when it was cancelled, or with the render's error.
// opts.onStart(cancel) gets a function that stops the render (POST /api/v2_render_job_cancel).
async function runRenderJob(path, body, opts = {}) {
  const job = await api(path, { ...body, async: true });
  if (!job || !job.job_id) return job;                          // a server that answered at once
  const cancel = () => api("/api/v2_render_job_cancel", { id: job.job_id }).catch(() => {});
  if (opts.onStart) opts.onStart(cancel);
  for (;;) {
    await new Promise(res => setTimeout(res, opts.intervalMs || 1000));
    let rec;
    try { rec = ((await api(`/api/v2_render_job?id=${encodeURIComponent(job.job_id)}`)) || {}).job || {}; }
    catch (e) { if (/unknown render job/.test(e.message)) throw new Error("The render was lost (Studio restarted?)"); continue; }
    if (opts.onProgress && rec.progress) opts.onProgress(rec.progress, rec);
    if (rec.status === "done") return rec.result;
    if (rec.status === "cancelled") { const e = new Error("Cancelled"); e.name = "RenderCancelled"; throw e; }
    if (rec.status === "error") throw new Error(rec.error || "render failed");
  }
}
window.runRenderJob = runRenderJob;

// One line for a render's progress: "Denoising · Phase 1/2 High Noise: step 3/8 · 22.1s / 1m 05s (40%)".
function renderProgressText(p) {
  if (!p) return "";
  const what = p.label || ({ loading: "Loading the model", encoding: "Reading the prompt", generating: "Generating",
    decoding: "Decoding the frames", saving: "Saving", picture: "Making the start picture" }[p.phase] || p.phase || "Working");
  const step = p.step != null && p.total ? `: step ${p.step}/${p.total}` : "";
  const timing = p.timing ? ` · ${p.timing}` : "";
  const pct = typeof p.progress === "number" && p.progress > 0 ? ` (${Math.round(p.progress * 100)}%)` : "";
  return `${what}${step}${timing}${pct}`;
}
window.renderProgressText = renderProgressText;

// Delete previous notebooks before generating
async function deleteNotebooks() {
  try {
    // POST (an empty body is enough): the server only defines this route for POST, so a bodyless call became a GET and returned 404
    await api("/api/delete_notebooks", {});
  } catch (e) {
    console.warn("Could not delete notebooks:", e.message);
  }
}
const checked = name => (typeof document !== "undefined" && document) ? [...document.querySelectorAll(`input[name=${name}]:checked`)].map(e => e.value) : [];
const radio = name => ((typeof document !== "undefined" && document && document.querySelector(`input[name=${name}]:checked`)) || {}).value;

// ---------- keep the browsers' own autofill and suggestion lists out of our text boxes ----------
// Chrome ignores autocomplete="off" on boxes it takes for a name/address/login (an unknown value such as "nope" works there); Safari and Firefox
// honour "off" and may treat an unknown value as a hint. So the value depends on the browser.
function autofillValue(ua) { return /Chrome|CriOS|Chromium|Edg\//.test(ua) ? "nope" : "off"; }
document.querySelectorAll("[data-1p-ignore]").forEach(e => { e.setAttribute("autocomplete", autofillValue(navigator.userAgent)); e.setAttribute("autocorrect", "off"); });
// Our own suggestion list (a <datalist> is drawn by the browser, which mixes in its own entries).
function setupSuggest(input, getItems) {
  const box = document.createElement("div");
  box.className = "suggest hidden"; box.setAttribute("role", "listbox");
  input.parentNode.style.position = "relative"; input.parentNode.appendChild(box);
  input.setAttribute("aria-autocomplete", "list");
  let idx = -1;
  const list = () => { const v = input.value.trim().toLowerCase(); return getItems().filter(x => x !== v && x.includes(v)); };
  const paint = () => [...box.children].forEach((c, i) => c.classList.toggle("active", i === idx));
  const render = () => {
    const l = list(); idx = -1;
    box.textContent = "";
    l.forEach(x => { const d = document.createElement("div"); d.className = "suggest__item"; d.setAttribute("role", "option"); d.dataset.v = x; d.textContent = x; box.appendChild(d); });
    box.classList.toggle("hidden", !l.length);
  };
  const pick = v => { input.value = v; box.classList.add("hidden"); input.dispatchEvent(new Event("input", { bubbles: true })); input.dispatchEvent(new Event("change", { bubbles: true })); };
  input.addEventListener("input", render);
  input.addEventListener("focus", render);
  input.addEventListener("blur", () => setTimeout(() => box.classList.add("hidden"), 150));
  box.addEventListener("mousedown", e => { const it = e.target.closest("[data-v]"); if (it) { e.preventDefault(); pick(it.dataset.v); } });
  input.addEventListener("keydown", e => {
    const n = box.children.length;
    if (e.key === "ArrowDown" && n) { e.preventDefault(); box.classList.remove("hidden"); idx = (idx + 1) % n; paint(); }
    else if (e.key === "ArrowUp" && n) { e.preventDefault(); idx = (idx - 1 + n) % n; paint(); }
    else if (e.key === "Enter" && idx >= 0 && !box.classList.contains("hidden")) { e.preventDefault(); pick(box.children[idx].dataset.v); }
    else if (e.key === "Escape") box.classList.add("hidden");
  });
}
let ST = null, since = 0, building = false, loaded = false;
const CHAR_SHEET_VIEWS = ["front view, facing the camera, neutral plain background", "side profile view, neutral plain background", "seen from behind, neutral plain background",
                          "full body, standing, front view, neutral plain background", "extreme close-up portrait, face filling the frame, detailed eyes"];
let charGenReference = {};   // what Generate Character asks the server to start from
const charSlug = name => name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "book";   // as character_tokens.slugify on the server
const FIT_SYNCS = ["stretch", "gentle"];   // sync modes where a shot lasts as long as its narration
const stagesToText = stages => (stages || []).map(s => `${s.label} | ${s.chapters} | ${s.token}`).join("\n");
const textToStages = text => text.split("\n").map(l => l.trim()).filter(Boolean).map(l => {
  const [label = "", chapters = "", ...rest] = l.split("|").map(x => x.trim());
  return { label, chapters, token: rest.join(" | ") };
});
const cur = () => ST ? ST.projects.find(p => p.slug === $("proj").value) : undefined;   // ST is null until the first /api/status answer

// "Run only this step" buttons (flow.js) set pendingOnly = {steps: ["write"], force: false}; the next run takes it (once) and runs just those steps.
let pendingOnly = null;
function takeOnly() { const o = pendingOnly; pendingOnly = null; return o; }
function onlySteps(o, only) {
  if (only && o.steps) { for (const k of Object.keys(o.steps)) o.steps[k] = only.steps.includes(k); if (only.force) o.force_write = true; }
  return o;
}

function options() {
  if (radio("mode") === "prompts") return promptOptions();
  const p = cur(), sel = radio("msel");
  return {
    project: $("proj").value, pdf: $("pdf").value, granularity: radio("gran"),
    video_models: checked("vmodel"), audio: checked("audio"), service: radio("svc"), gpu: $("gpu").value,
    kaggle_user: $("kuser").value, batch: $("batch").value, range_start: $("rs").value, range_end: $("re").value,
    sync: $("sync").value, aspect: $("aspect").value, chain: $("chain").checked, music_bed: $("musicBed").checked, music_scenes: $("musicScenes").checked, grade: $("fgrade").checked, credits: $("fcredits").checked, duck: $("duck").checked, loudnorm: $("loudnorm").checked, clip_seconds: $("clipsecs").value, scenes: $("b_scenes").checked,
    keep_going: $("keep").checked, vol: { narration: $("vn").value, sfx: $("vs").value, music: $("vm").value },
    narration: $("narration").value, engine: $("engine").value, force_write: $("b_force").checked, claude_model: $("cmodel").value, chapters: $("chs").value, words_per_shot: $("wps").value,
    min_shots: $("minshots").value, max_shots: $("maxshots").value, movie_minutes: $("mmin").value, workers: $("workers").value,
    enoch_chars: $("echars").value, look: radio("look") || "", keyframe_model: $("kfmodel").value, keyframe_refs: $("kfrefs").checked && !$("kfrefs").disabled, keyframe_series: $("kfseries").value,
    movies: sel === "ids" ? { mode: "ids", ids: checked("movie") } : sel === "first" ? { mode: "first", n: $("mfirst").value } : { mode: "all" },
    recompose: $("b_recompose").checked && !$("b_recompose").disabled, film_minutes: $("film_minutes").value, adapt_focus: $("adapt_focus").value, adapt_fit_only: $("adapt_fit_only").checked, force_screenplay: $("force_screenplay").checked,
    steps: { ingest: $("b_ingest").checked, adapt: $("b_adapt").checked, screenplay: $("b_screenplay").checked, continuity: $("b_continuity").checked, write: $("b_write").checked, build: $("b_build").checked,
             extract: $("s_extract").checked, keyframes: $("s_keyframes").checked, video: $("s_video").checked, audio: $("s_audio").checked, merge: $("s_merge").checked, mix: $("s_mix").checked },
  };
}

function fillGpus() {
  if (!ST || typeof document === "undefined" || !document) return;
  const legacyOn = Boolean(ST.legacy_cloud);
  document.querySelectorAll('input[name="svc"]').forEach(inp => {
    const isCloud = inp.value === "kaggle" || inp.value === "colab" || inp.value === "huggingface";
    if (!isCloud) return;
    const grp = inp.closest(".svc-group");
    if (grp) grp.classList.toggle("hidden", !legacyOn);
    const lbl = inp.closest("label");
    if (lbl) lbl.classList.toggle("hidden", !legacyOn);
  });
  const paidList = $("paidProviders");
  if (paidList) {
    const paidGrp = paidList.closest(".svc-group");
    if (paidGrp) paidGrp.classList.toggle("hidden", !legacyOn);
    paidList.classList.toggle("hidden", !legacyOn);
  }
  let svc = radio("svc");
  if ((ST.gpus && !ST.gpus[svc] && ST.gpus.computer) || (!legacyOn && svc !== "computer")) {
    svc = "computer";
    const compRadio = document.querySelector('input[name="svc"][value="computer"]');
    if (compRadio) compRadio.checked = true;
  }
  const gb = (ST.gpu_blockers || {})[svc] || {};
  const gpus = (ST.gpus && (ST.gpus[svc] || ST.gpus.computer)) || [];
  $("gpu").innerHTML = gpus.map(([v, t]) => `<option value="${v}" ${gb[v] ? "disabled" : ""} title="${(gb[v] || "").replace(/"/g, "&quot;")}">${t}${gb[v] ? " - unavailable" : ""}</option>`).join("");
  const firstOk = [...$("gpu").options].find(o => !o.disabled) || $("gpu").options[0]; if (firstOk) $("gpu").value = firstOk.value;
  $("userbox").style.display = svc === "kaggle" ? "" : "none";
  $("gpuhint").textContent = svc === "kaggle" ? "Only the T4 is free for everyone; the others may be refused." : svc === "huggingface" ? "Hugging Face picks the GPU (ZeroGPU). Set HF_TOKEN in the environment to use your own account's daily quota."
    : svc === "computer" ? (ST.computer_why ? "Unavailable here: " + ST.computer_why : "Runs on the GPU listed above with scripts/run_local_model.py. The first run of each kind of model sets up its Python environment (a few GB, a few minutes).") : "Anything above T4 needs a paid Colab plan.";
  $("batchhint").textContent = svc === "kaggle" ? "Kaggle: 0-60 works; each run waits in Kaggle's queue." : svc === "huggingface" ? "Hugging Face: keep it small (3-5); the free daily GPU quota is a few minutes."
    : svc === "computer" ? "This computer: any size; a smaller batch just means the model loads more often." : "Colab: keep it small (5-10); the VM can vanish mid-run.";
  $("batch").value = svc === "kaggle" ? 40 : svc === "huggingface" ? 3 : svc === "computer" ? 20 : 5;
  if (typeof updatePRunsOn === "function") updatePRunsOn();
  if (typeof fillUpscalers === "function") fillUpscalers();
  if (typeof refreshSuggestions === "function" && ST.looks) refreshSuggestions();
  $("autoClean").checked = ST.auto_cleanup !== false;
}

// Models, grouped by family: [[title, [model, ...]], ...]. Models the server did not group go into "Other".
function groupModels(groups, all) {
  const placed = new Set(), out = [];
  for (const [title, ms] of groups || []) {
    const here = ms.filter(m => all.includes(m));
    here.forEach(m => placed.add(m));
    if (here.length) out.push([title, here]);
  }
  const rest = all.filter(m => !placed.has(m));
  if (rest.length) out.push(["Other", rest]);
  return out;
}
// The line under a model on the Models tab: its note without the leading "Experimental" (shown as a tag instead), cut at the end of the first
// real sentence. A short opener such as "Adult content." keeps the sentence after it.
function blurb(note) {
  if (!note) return "";
  const exp = /^Experimental/.test(note);
  let t = note.replace(/^Experimental\.\s*/, "").replace(/^Experimental, adult content, no filter\.\s*/, "Adult content. ").replace(/^Experimental, adult content possible\.\s*/, "Adult content possible. ");
  const sent = t.split(/(?<=\.)\s/);
  t = sent[0].length < 24 && sent[1] ? sent[0] + " " + sent[1] : sent[0];
  return (exp ? "experimental · " : "") + t;
}
const ADVANCED_NOTE = /experimental|not run on a gpu/i;   // hidden from the model lists until Show experimental is checked; a ticked one always shows
const ADULT_NOTE = /\b(?:adult|uncensored|nsfw)\b/i;      // hidden until Show adult-content models is enabled & confirmed
function modelGroupsHtml(name, groups, all) {
  return groupModels(groups, all).map(([title, ms]) => {
    const grpAdult = ADULT_NOTE.test(title || "");
    return `<div class="model-group"><h3 class="model-group__title">${title}</h3><div class="model-list">` +
      ms.map(m => {
        const note = MODEL_NOTES[m] || "";
        const isAdult = grpAdult || ADULT_NOTE.test(note) || /_uc$|nsfw/i.test(m);
        const isAdv = !isAdult && (ADVANCED_NOTE.test(note) || /_lora$/.test(m));
        const attrs = (isAdult ? " data-adult" : "") + (isAdv ? " data-advanced" : "");
        return `<label class="opt"${attrs}><input type="checkbox" name="${name}" value="${m}" ${m === all[0] ? "checked" : ""}><span>${m}${note ? `<small>${blurb(note)}</small>` : ""}</span></label>`;
      }).join("") +
      `</div></div>`;
  }).join("");
}

// Keyframe image models: every image model, newest proven ones first (FLUX.2 klein passed the Kaggle T4 regression in 6 minutes).
const KEYFRAME_FIRST = ["flux2_klein_4b", "flux1_schnell", "z_image_turbo", "sdxl"];
function fillKeyframeModels() {
  const all = ST.image_models || [], first = KEYFRAME_FIRST.filter(m => all.includes(m));
  const order = [...first, ...all.filter(m => !first.includes(m) && !/^tpu_/.test(m))];     // TPU image models cannot share a run with a GPU video model
  $("kfmodel").innerHTML = order.map(m => `<option value="${m}">${m}</option>`).join("");
  syncKeyframeRefs();
  if (typeof markSuggested === "function" && SUGG) markSuggested();
}
// Only some image models take reference pictures; for the others the option is greyed out and not sent.
const REF_IMAGE_MODELS = ["flux2_klein_4b"];
function syncKeyframeRefs() {
  const ok = REF_IMAGE_MODELS.includes($("kfmodel").value);
  $("kfrefs").disabled = !ok;
  $("kfseries").disabled = !ok || !$("kfrefs").checked;
  $("kfrefsNote").textContent = ok ? "Each character's reference picture (Characters tab) keeps their face and costume the same in every still."
                                   : `${$("kfmodel").value} cannot take reference pictures; choose ${REF_IMAGE_MODELS.join(" or ")} to use them.`;
}
$("kfmodel").addEventListener("change", syncKeyframeRefs);
$("kfrefs").addEventListener("change", () => { $("kfseries").disabled = !$("kfrefs").checked || $("kfrefs").disabled; });
// The series list, with the chosen book's own series picked when it has one (a new book gets a series named after it).
async function fillKeyframeSeries() {
  const p = cur(), sel = $("kfseries"), keep = sel.value;
  try {
    const { series } = await api("/api/characters?action=list_series");
    sel.innerHTML = series.map(s => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("") || '<option value="">(no character series yet)</option>';
    const own = p && p.character_series;
    sel.value = series.includes(keep) ? keep : series.includes(own) ? own : (series[0] || "");
  } catch (e) { /* the option still works with the book's own series */ }
}

// Tick what the selected book needs next. Runs when you pick a book, after an upload and when a job ends.
function applyDefaults(p) {
  if (building || !p) return;
  const set = (id, v) => { $(id).checked = v; };
  document.querySelector('input[name=msel][value=first]').checked = true;      // a first run makes just movie 1
  $("mfirst").value = 1;
  set("b_force", false);
  if (p.legacy) {
    document.querySelector('input[name=gran][value=chapters]').checked = true;  // imported books: the cheap one-clip-per-chapter mode
    set("s_video", true); set("s_audio", true);
  } else {
    document.querySelector('input[name=gran][value=shots]').checked = true;     // new books: shots are allotted by chapter length
    const needIngest = p.not_started || !p.chapters;
    const needContinuity = needIngest || !p.continuity;
    const ad = p.adaptation || {};
    const toWrite = ad.exists ? ad.chapters : p.chapters;                         // chapters the film plan leaves out are never written
    const planning = ad.exists && (!ad.approved || ad.stale);                                    // shots wait for the approved screenplay
    const needWrite = !planning && (needContinuity || p.scripts < toWrite);
    const needBuild = !planning && (needWrite || !p.built);
    set("b_ingest", needIngest); set("b_adapt", false); set("b_screenplay", planning && ad.written < ad.total); set("b_continuity", needContinuity); set("b_write", needWrite); set("b_build", needBuild);
    set("s_video", !needBuild); set("s_audio", !needBuild);                      // generate only once the prompts exist
  }
  renderMovies();
}

function showBookFile() {
  const e = $("bookFile"); if (!e) return;
  const slug = $("proj").value;
  e.textContent = slug ? `projects/books/${slug}/${slug}.json` : "the book's own .json file";
}
function renderProject(applyDef) {
  showBookFile();
  const p = cur();
  document.querySelectorAll(".bookstep").forEach(e => e.classList.toggle("hidden", !!(p && p.legacy)));
  $("legacypanel").classList.toggle("hidden", !(p && p.legacy));
  $("enochbox").classList.toggle("hidden", !(p && p.slug === "enoch"));
  updateEmptyStates();
  if (typeof updateMSummary === "function") updateMSummary();
  if (!p) { $("chips").innerHTML = ""; $("movies").innerHTML = ""; $("have").innerHTML = ""; return; }
  const chip = (t, d) => `<span class="chip ${d ? "done" : ""}">${d ? "✓ " : ""}${t}</span>`;
  $("chips").innerHTML = p.legacy ? chip("imported book", true) + chip(`${p.movies.shots.length} movies planned`, p.movies.shots.length) :
    (p.not_started ? chip("not started: tick 'Read the book' below and run it", false) : chip("book file read", p.pdfs.length)) + chip(p.chapters ? `${p.chapters} chapters (split by ${p.split_method})` : "not split", p.chapters) +
    chip("continuity book", p.continuity) + chip(`${p.scripts} chapters scripted`, p.scripts) + chip("CSVs built", p.built);
  $("pdf").innerHTML = p.pdf_choices.map(c => `<option value="${c.value}">${c.label}</option>`).join("") || "<option value=''>(put a book file in the books folder)</option>";
  if (applyDef) applyDefaults(p);
  if (typeof loadChapters === "function") loadChapters(p);
  if (typeof loadAdaptation === "function") loadAdaptation(p);
  if (typeof window.loadCrewCard === "function") window.loadCrewCard(p);
  if (typeof window.loadSourcesCard === "function") window.loadSourcesCard(p);
  if (typeof window.loadReadIn === "function") window.loadReadIn(p);
  if (typeof window.loadBreakdown === "function") window.loadBreakdown(p);
  if (typeof window.loadLookDev === "function") window.loadLookDev(p);
  if (typeof window.loadPictures === "function") window.loadPictures(p);
  if (typeof window.loadLibrary === "function") window.loadLibrary(p);
  if (typeof window.loadSound === "function") window.loadSound(p);
  if (typeof window.loadEdit === "function") window.loadEdit(p);
  if (typeof window.loadClips === "function") window.loadClips(p);
  if (typeof window.loadCollab === "function") window.loadCollab(p);
  if (typeof window.loadMedia === "function") window.loadMedia(p);
  if (typeof window.loadSeries === "function") window.loadSeries(p);
  if (typeof loadExports === "function") loadExports(p);
  renderMovies();
  const rows = Object.entries(p.have).filter(([, n]) => n);
  $("have").innerHTML = "<tr><th>folder</th><th>files</th></tr>" + (rows.map(([k, n]) => `<tr><td>${k}</td><td>${n}</td></tr>`).join("") || "<tr><td>nothing yet</td><td></td></tr>");
}

function renderMovies() {
  const p = cur(); if (!p) return;
  const list = p.movies[radio("gran")] || [];
  const kept = new Set(checked("movie"));
  $("movies").innerHTML = list.length ? list.map(m => `<label class="opt"><input type="checkbox" name="movie" value="${m.id}" ${kept.has(String(m.id)) ? "checked" : ""}><span>Movie ${m.id}: ${m.first_chapter} to ${m.last_chapter}<small>rows ${m.rows[0]}-${m.rows[1]} · ${m.clips} clips · about ${(m.est_seconds / 60).toFixed(1)} min</small></span></label>`).join("") :
    `<span class="warn">No movies planned yet for this mode. Run "Build the CSV files and plan the movies", with "the first N" selected above.</span>`;
  if (window.sbFillMovies) window.sbFillMovies();
}

async function loadStatus(applyDef) {
  if (typeof document === "undefined" || !document) return;
  const prev = $("proj").value;
  ST = await api("/api/status");
  if (typeof document === "undefined" || !document) return;
  $("tools").innerHTML = Object.entries(ST.tools).map(([t, ok]) => `<span class="${ok ? "ok" : "bad"}">${ok ? "✓" : "✗"} ${t}</span>`).join("") +
    `<span class="warn">${ST.tools.claude ? "" : "Claude Code missing (the default prompt writer). "}${ST.legacy_cloud && !ST.tools.colab ? "Colab CLI missing. " : ""}${ST.legacy_cloud && !ST.tools.kaggle ? "Kaggle CLI missing. " : ""}${ST.tools.uv ? "" : "uv missing (needed to read books and merge)."}</span>`;
  $("proj").innerHTML = '<option value="">Pick one…</option>' + ST.projects.map(p => `<option value="${p.slug}">${p.slug}${p.legacy ? " (imported)" : p.not_started ? " (new, from books/)" : ""}</option>`).join("");
  $("libcount").textContent = `· ${ST.library.length} book file(s) in books/`;
  if (prev && [...$("proj").options].some(o => o.value === prev)) $("proj").value = prev;
  if (!$("models").children.length) {
    fillModels();
    initLocalLlm(); engineNote();
    $("vmodels").innerHTML = modelGroupsHtml("vmodel", ST.video_groups, ST.video_models);
    $("imodels").innerHTML = modelGroupsHtml("imodel", ST.image_groups, ST.image_models || []);
    renderAudioModels();
    fillKeyframeModels();
    fillKeyframeSeries();
    updatePromptModels();
    fillGpus();
    initLooks();
  }
  if (typeof syncAdultToggle === "function") syncAdultToggle();   // the adult switch as the server has it, once ST is here
  if (typeof fillPGenModels === "function") fillPGenModels();     // Create Anything's model pickers follow the model lists
  renderProject(applyDef || !loaded);
  loaded = true;
  setMode();
  applyConstraints();

  // Load global parameters for the current project
  const proj = $("proj").value;
  if (proj) {
    await loadGlobalParams(proj);
  }
}

async function preview(o) {
  $("msg").textContent = ""; $("msg").className = "warn";
  try {
    const { steps } = await api("/api/plan", o || options());
    $("plan").innerHTML = `<p class="warn">${steps.length} step(s), run in this order:</p>` + steps.map(s => `<div class="step"><b>${s.label}</b><code>${s.cmd.replace(/</g, "&lt;")}</code></div>`).join("");
    return true;
  } catch (e) { $("plan").innerHTML = ""; $("msg").textContent = e.message; $("msg").className = "err"; return false; }
}

async function run() {
  const o = onlySteps(options(), takeOnly());
  if (!(await preview(o))) return false;
  await deleteNotebooks();
  building = true;
  try { await api("/api/run", o); since = 0; $("log").textContent = ""; startLogStream(); return true; } catch (e) { $("msg").textContent = e.message; $("msg").className = "err"; return false; }
}

let _logEventSource = null;

function startLogStream() {
  if (typeof window.EventSource !== "function") {
    return pollOnce();
  }
  if (_logEventSource && !_logEventSource.closed) {
    try { _logEventSource.close(); } catch (_e) {}
  }
  let es;
  try {
    es = new window.EventSource(`/api/v1/events?since=${since}`);
  } catch (_e) {
    return pollOnce();
  }
  _logEventSource = es;

  es.addEventListener("log", ev => {
    let line;
    const raw = String(ev.data ?? "");
    const trimmed = raw.trim();
    if (trimmed.startsWith("{") || trimmed.startsWith("[") || trimmed.startsWith('"')) {
      try {
        line = JSON.parse(raw);
      } catch (_e) {
        return;
      }
    } else if (trimmed) {
      line = raw;
    } else {
      return;
    }
    if (typeof line !== "string") line = String(line ?? "");
    const l = $("log");
    if (l) {
      const stick = l.scrollTop + l.clientHeight >= l.scrollHeight - 20;
      l.textContent += (l.textContent ? "\n" : "") + line;
      if (stick) l.scrollTop = l.scrollHeight;
    }
    const ml = $("mLog");
    if (ml && l) {
      ml.textContent = l.textContent;
      ml.scrollTop = ml.scrollHeight;
    }
    if (ev.lastEventId) {
      const n = parseInt(ev.lastEventId, 10);
      if (Number.isFinite(n) && n > since) since = n;
    } else {
      since += 1;
    }
  });

  es.addEventListener("preview", ev => {
    let payload;
    try {
      payload = JSON.parse(ev.data);
    } catch (_e) {
      return;
    }
    if (!payload || typeof payload !== "object") return;
    const ct = payload.content_type;
    const b64 = payload.data_base64;
    if (typeof ct !== "string" || !ct.startsWith("image/") || typeof b64 !== "string" || !b64.trim()) return;
    const img = document.querySelector("#livePreview, #previewImg, img[data-live-preview], .live-preview img");
    if (img) {
      img.setAttribute("src", `data:${ct};base64,${b64}`);
      img.classList.remove("hidden");
    }
  });

  es.addEventListener("status", ev => {
    let st;
    try {
      st = JSON.parse(ev.data);
    } catch (_e) {
      return;
    }
    if (!st || typeof st !== "object") return;
    const running = Boolean(st.running);
    const step = String(st.step || "");
    if ($("cur")) $("cur").textContent = running ? "· " + step : "";
    if ($("bRun")) $("bRun").disabled = running;
    if ($("bStop")) $("bStop").disabled = !running;
    document.querySelectorAll(".fetchbtn").forEach(b => { b.disabled = running; });
    if (typeof jobRunning !== "undefined") jobRunning = running;
    if (typeof updateFilmSummary === "function") updateFilmSummary();
    if (!running) {
      building = false;
      try { es.close(); } catch (_e) {}
      es.closed = true;
    }
  });

  let sseErrors = 0;
  es.addEventListener("open", () => {
    sseErrors = 0;
  });

  es.onerror = () => {
    sseErrors += 1;
    // Allow native EventSource auto-reconnect (retry: 3000) for transient failures;
    // only close and fall back to bounded polling after repeated errors or permanent close.
    const closedState = (typeof window.EventSource === "function" && typeof window.EventSource.CLOSED === "number")
      ? window.EventSource.CLOSED
      : 2;
    if (es.readyState === closedState || sseErrors >= 4) {
      try { es.close(); } catch (_e) {}
      es.closed = true;
      if (building) setTimeout(pollOnce, 1500);
    }
  };
  return es;
}
window.startLogStream = startLogStream;

async function pollOnce() {
  try {
    const j = await api(`/api/log?since=${since}`);
    if (j.lines.length) { const l = $("log"); const stick = l.scrollTop + l.clientHeight >= l.scrollHeight - 20; l.textContent += (l.textContent ? "\n" : "") + j.lines.join("\n"); if (stick) l.scrollTop = l.scrollHeight; }
    since = j.next; $("cur").textContent = j.running ? "· " + j.current : "";
    { const ml = $("mLog"); if (ml) { ml.textContent = $("log").textContent; ml.scrollTop = ml.scrollHeight; } }   // same log, shown in the Make the Movie card
    $("bRun").disabled = j.running; $("bStop").disabled = !j.running;
    document.querySelectorAll(".fetchbtn").forEach(b => { b.disabled = j.running; });
    if (typeof jobRunning !== "undefined") jobRunning = j.running;
    if (typeof updateFilmSummary === "function") updateFilmSummary();
    if (j.running) setTimeout(pollOnce, 1500); else { building = false; loadStatus(true); if (typeof loadGallery === "function") loadGallery(); if (typeof runsLoaded !== "undefined" && runsLoaded && typeof loadRuns === "function") loadRuns(false); }
  } catch (e) { $("msg").textContent = "lost connection to studio.py"; $("msg").className = "err"; }
}

async function poll() {
  if (typeof window.EventSource === "function") {
    startLogStream();
    return;
  }
  return pollOnce();
}
window.poll = poll;

async function estimate() {
  const pre = $("estimate"); pre.classList.remove("hidden"); pre.textContent = "working…";
  try { pre.textContent = (await api("/api/estimate", options())).text; } catch (e) { pre.textContent = e.message; }
}
