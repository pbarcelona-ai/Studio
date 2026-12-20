// lora_studio.js - the LoRA Learning panel: opened from the "LoRA" pills under Steps 10, 11, 12, 13 and 18 of the
// pipeline bar. Lists the step's pictures (each checked by the server: size, sheets, blank, blur, near-copies), lets the
// user pick or auto-pick them, starts the training and follows it (a % for every phase and the log).
// Server: scripts/studio_app/lora_routes.py. Classic script; uses api() from core.js.
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const LABEL = { props: "Props", turnarounds: "Turnarounds", sets: "Sets", keyframes: "Keyframes" };   // the cast is in the turnarounds
  const GOOD_MIN = 15;            // pictures per subject below which a LoRA learns the look poorly
  const st = { source: "turnarounds", images: [], selected: new Set(), subject: "", job: null, timer: null, ready: null, checked: false };

  const project = () => ($("proj") && $("proj").value) || "";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const slugify = s => String(s || "").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);

  // ---- the workflow guide: what the user does, what Studio does, and a % for each step
  const FLOW = [
    { id: "source", title: "Choose where the pictures come from",
      you: "Click the LoRA pill under Props, Cast, Turnaround, Sets or Keyframes in the pipeline bar (or a button above).",
      studio: "Lists every picture that step made for this project." },
    { id: "check", title: "Check the pictures",
      you: "Nothing: this runs by itself.",
      studio: "Checks each picture: too small, several views in one sheet, almost blank, blurry, or a near-copy of another. Pictures that pass are ticked." },
    { id: "choose", title: "Choose the pictures",
      you: "Pick a subject (one character, or All for a series LoRA with a trigger word per character). Untick any picture that is off-model; tick any you want in.",
      studio: `Counts the ticks. ${GOOD_MIN}-40 good pictures per subject is the aim.` },
    { id: "prepare", title: "Name it and start",
      you: "Check the name, then click Train (or Auto to check, pick and train in one click).",
      studio: "Copies the pictures and writes a caption for each, with the subject's trigger word." },
    { id: "cache", title: "Cache the pictures and captions",
      you: "Nothing: watch the log.",
      studio: "Encodes every picture (VAE) and caption (text encoder) once, so training reads them fast." },
    { id: "train", title: "Train",
      you: "Nothing: training takes a few hours.",
      studio: "Trains the LoRA on the GPU and saves a checkpoint every 250 steps.",
      warn: "Note: You can leave this page; it keeps going while training. Don't reboot the computer or stop the server. Avoid consuming the GPU usage." },
    { id: "use", title: "Use it",
      you: "Put the trigger word in your prompts (shown below) with the LoRA loaded.",
      studio: "Copies the finished LoRA to models/loras/, where ComfyUI finds it." },
  ];

  function renderFlow() {
    const ol = $("loraFlow");
    if (!ol) return;
    const job = st.job;
    const ph = id => ((job && job.phases) || []).find(p => p.id === id) || { pct: 0, state: "waiting" };
    const sel = st.selected.size;
    const pct = {
      source: st.images.length || st.checked ? 100 : 0,
      check: st.checked ? 100 : 0,
      choose: Math.min(100, Math.round(100 * sel / GOOD_MIN)),
      prepare: job ? ph("prepare").pct : 0,
      cache: job ? Math.round((ph("latents").pct + ph("text").pct) / 2) : 0,
      train: job ? ph("train").pct : 0,
      use: job && job.state === "done" ? 100 : 0,
    };
    const note = {
      check: st.checked ? `${st.images.filter(i => i.ok).length} of ${st.images.length} passed` : "",
      choose: `${sel} selected`,
      train: job && job.steps ? `${job.steps} steps` : "",
      use: job && job.lora ? job.lora : "",
    };
    ol.innerHTML = FLOW.map(f => {
      const p = Math.max(0, Math.min(100, Number(pct[f.id]) || 0));
      const state = p >= 100 ? "done" : p > 0 ? "running" : "waiting";
      return `<li class="lora-flow__step is-${state}">
        <div class="lora-flow__head"><strong>${esc(f.title)}</strong><span class="lora-flow__pct">${p.toFixed(p % 1 ? 1 : 0)}%</span></div>
        <progress max="100" value="${p}" aria-label="${esc(f.title)}: ${p}%"></progress>
        <p><b>You:</b> ${esc(f.you)}</p><p><b>Studio:</b> ${esc(f.studio)}</p>
        ${f.warn ? `<p class="lora-flow__warn" role="note">${esc(f.warn)}</p>` : ""}
        ${note[f.id] ? `<p class="lora-flow__note">${esc(note[f.id])}</p>` : ""}</li>`;
    }).join("");
    const badge = $("loraBadge");
    if (badge) {
      if (job && job.state === "running") badge.textContent = `Training ${job.name}: ${job.pct}%`;
      else if (job && job.state === "done") badge.textContent = `${job.name} is ready`;
      else if (job && (job.state === "failed" || job.state === "stopped")) badge.textContent = `${job.name} ${job.state}`;
      else badge.textContent = st.checked ? `${sel} pictures selected` : "Not started";
    }
    const running = job && job.state === "running";
    $("loraStop").classList.toggle("hidden", !running);
    $("loraTrain").disabled = !!running;
    $("loraAuto").disabled = !!running;
  }

  // ---- pictures
  const visible = () => st.images.filter(i => !st.subject || i.subjects.includes(st.subject));

  function renderGrid() {
    const g = $("loraGrid");
    const items = visible();
    if (!items.length) {
      g.innerHTML = `<p class="lora-empty">No ${esc(LABEL[st.source])} pictures in this project yet. Make them in their step first, then come back.</p>`;
    } else {
      g.innerHTML = items.map(i => {
        const on = st.selected.has(i.id);
        const thumb = i.url.replace(/^\/file\//, "/thumb/");
        return `<label class="lora-card ${i.ok ? "" : "is-flagged"} ${on ? "is-on" : ""}" title="${esc(i.flags.join("; ") || "passed the checks")}">
          <input type="checkbox" data-id="${esc(i.id)}" ${on ? "checked" : ""}>
          <img src="${esc(thumb)}" data-full="${esc(i.url)}" alt="${esc(i.file)}" loading="lazy" width="160" height="160">
          <span class="lora-card__name">${esc(i.file)}</span>
          <span class="lora-card__meta">${esc(i.subjects.join(", "))}${i.view ? " · " + esc(i.view) : ""} · ${i.w}x${i.h}</span>
          ${i.flags.length ? `<span class="lora-card__flag">${esc(i.flags[0])}</span>` : `<span class="lora-card__ok">passed</span>`}
        </label>`;
      }).join("");
      g.querySelectorAll("img").forEach(img => img.addEventListener("error", () => {
        if (img.src.indexOf("/thumb/") >= 0) img.src = img.dataset.full;
      }, { once: true }));
    }
    $("loraSelCount").textContent = `${st.selected.size} selected`;
    renderFlow();
  }

  function fillSubjects(subjects, triggers) {
    const s = $("loraSubject");
    s.innerHTML = `<option value="">All (${subjects.length})</option>` +
      subjects.map(n => `<option value="${esc(n)}">${esc(n)}${triggers[n] ? " (trigger " + esc(triggers[n]) + ")" : ""}</option>`).join("");
    if (st.subject && subjects.includes(st.subject)) s.value = st.subject; else st.subject = "";
  }

  function defaultName() {
    const n = $("loraName");
    if (!n.dataset.touched) n.value = slugify(`${st.source}_${st.subject || "all"}`);
  }

  function log(lines) {
    const pre = $("loraLog");
    const copy = pre.querySelector(".copy-btn");        // shell.js puts a Copy to clipboard button in every <pre>: keep it
    pre.textContent = (Array.isArray(lines) ? lines : [String(lines)]).join("\n");
    if (copy) pre.appendChild(copy);
    pre.scrollTop = pre.scrollHeight;
  }

  async function loadImages() {
    const p = project();
    st.images = []; st.selected.clear(); st.checked = false;
    $("loraSourceLabel").textContent = LABEL[st.source];
    document.querySelectorAll("[data-lora-tab]").forEach(b => b.classList.toggle("is-active", b.dataset.loraTab === st.source));
    if (!p) { $("loraGrid").innerHTML = `<p class="lora-empty">Pick a project first (Step 01).</p>`; renderFlow(); return; }
    $("loraGrid").innerHTML = `<p class="lora-empty">Checking the ${esc(LABEL[st.source])} pictures…</p>`;
    renderFlow();
    try {
      const d = await api(`/api/lora/images?project=${encodeURIComponent(p)}&source=${encodeURIComponent(st.source)}`);
      st.images = d.images || [];
      st.checked = true;
      fillSubjects(d.subjects || [], d.triggers || {});
      st.images.filter(i => i.ok).forEach(i => st.selected.add(i.id));
      defaultName();
      renderGrid();
    } catch (e) {
      $("loraGrid").innerHTML = `<p class="lora-empty">Could not list the pictures: ${esc(e.message)}</p>`;
    }
  }

  async function loadReady() {
    try {
      const r = st.ready = await api("/api/lora/ready");
      const gpu = r.gpu_free_mb == null ? "GPU memory unknown" : `${(r.gpu_free_mb / 1024).toFixed(1)} GB of GPU memory free, training needs about ${(r.needs_gpu_mb / 1024).toFixed(0)} GB`;
      $("loraReady").textContent = r.ready
        ? `Base model: ${r.model}. ${gpu}.${r.gpu_ok ? "" : " The GPU looks busy: training waits until you free it, or tick Start anyway."}`
        : `Training cannot start on this computer yet. Missing: ${r.missing.join("; ")}`;
      $("loraReady").classList.toggle("is-warn", !r.ready || !r.gpu_ok);
    } catch (e) { $("loraReady").textContent = `Could not check the trainer: ${e.message}`; }
  }

  // ---- jobs
  async function loadJobs() {
    const p = project();
    if (!p) return;
    try {
      const d = await api(`/api/lora/jobs?project=${encodeURIComponent(p)}`);
      const jobs = d.jobs || [];
      $("loraJobs").innerHTML = jobs.length ? `<h3>This project's LoRAs</h3><ul>${jobs.map(j =>
        `<li><button type="button" class="btn btn--secondary" data-lora-job="${esc(j.name)}">${esc(j.name)}</button>
         ${esc(LABEL[j.source] || j.source)}, ${j.images} pictures, ${j.steps} steps: <b>${esc(j.state)}</b> ${j.pct}%
         ${j.triggers ? " · triggers " + esc(Object.values(j.triggers).join(", ")) : ""}${j.lora ? " · " + esc(j.lora) : ""}${j.error ? " · " + esc(j.error) : ""}</li>`).join("")}</ul>` : "";
      const running = jobs.find(j => j.state === "running");
      if (running && (!st.job || st.job.name !== running.name)) follow(running.name);
    } catch (e) { /* the list is a convenience; the page works without it */ }
  }

  async function follow(name) {
    clearTimeout(st.timer);
    const p = project();
    try {
      st.job = await api(`/api/lora/status?project=${encodeURIComponent(p)}&name=${encodeURIComponent(name)}`);
      const j = st.job;
      const head = [`# ${j.name}: ${j.state}${j.phase ? ", " + j.phase : ""}, ${j.pct}% overall`,
        j.triggers ? `# trigger words: ${Object.entries(j.triggers).map(([k, v]) => `${k} = ${v}`).join(", ")}` : "",
        j.checkpoints && j.checkpoints.length ? `# checkpoints: ${j.checkpoints.join(", ")}` : "",
        j.error ? `# ${j.error}` : ""].filter(Boolean);
      log(head.concat(j.log || []));
      renderFlow();
      if (j.state === "running") st.timer = setTimeout(() => follow(name), 3000);
      else loadJobs();
    } catch (e) { log(`Could not read the training status: ${e.message}`); }
  }

  async function train(auto) {
    const p = project();
    if (!p) return log("Pick a project first (Step 01).");
    if (auto) {
      await loadImages();
      visible().forEach(i => { if (i.ok) st.selected.add(i.id); else st.selected.delete(i.id); });
      st.images.filter(i => !visible().includes(i)).forEach(i => st.selected.delete(i.id));
      renderGrid();
    }
    const ids = [...st.selected];
    if (!ids.length) return log("No pictures are selected: tick some, or click Pick the pictures that passed.");
    const name = slugify($("loraName").value) || slugify(`${st.source}_${st.subject || "all"}`);
    $("loraName").value = name;
    if (ids.length < GOOD_MIN && !confirm(`Only ${ids.length} pictures are selected; ${GOOD_MIN} or more per subject train a steadier look. Train anyway?`)) return;
    log(`Starting ${name} on ${ids.length} pictures…`);
    try {
      st.job = await api("/api/lora/train", { project: p, source: st.source, name, images: ids,
        steps: Number($("loraSteps").value) || 0, force: $("loraForce").checked });
      follow(name);
    } catch (e) { log(`Training did not start: ${e.message}`); renderFlow(); }
  }

  // ---- open / close
  function open(source) {
    st.source = LABEL[source] ? source : "turnarounds";
    document.body.classList.add("lora-open");
    $("panel-lora").setAttribute("aria-hidden", "false");
    document.querySelectorAll(".lora-branch").forEach(b => b.classList.toggle("active", b.dataset.loraSource === st.source));
    window.scrollTo({ top: 0, behavior: "smooth" });
    loadReady(); loadImages(); loadJobs();
  }

  function bind() {
    if (!$("panel-lora")) return;
    document.querySelectorAll(".lora-branch").forEach(b => b.addEventListener("click", () => open(b.dataset.loraSource)));
    document.querySelectorAll("[data-lora-tab]").forEach(b => b.addEventListener("click", () => open(b.dataset.loraTab)));
    $("loraSubject").addEventListener("change", e => { st.subject = e.target.value; defaultName(); renderGrid(); });
    $("loraName").addEventListener("input", e => { e.target.dataset.touched = "1"; });
    $("loraGrid").addEventListener("change", e => {
      const id = e.target && e.target.dataset && e.target.dataset.id;
      if (!id) return;
      if (e.target.checked) st.selected.add(id); else st.selected.delete(id);
      e.target.closest(".lora-card").classList.toggle("is-on", e.target.checked);
      $("loraSelCount").textContent = `${st.selected.size} selected`;
      renderFlow();
    });
    $("loraPickOk").addEventListener("click", () => { visible().forEach(i => { if (i.ok) st.selected.add(i.id); else st.selected.delete(i.id); }); renderGrid(); });
    $("loraPickNone").addEventListener("click", () => { visible().forEach(i => st.selected.delete(i.id)); renderGrid(); });
    $("loraTrain").addEventListener("click", () => train(false));
    $("loraAuto").addEventListener("click", () => train(true));
    $("loraStop").addEventListener("click", async () => {
      if (!st.job || !confirm(`Stop training ${st.job.name}? The checkpoints saved so far are kept.`)) return;
      try { st.job = await api("/api/lora/stop", { project: project(), name: st.job.name }); follow(st.job.name); }
      catch (e) { log(`Could not stop it: ${e.message}`); }
    });
    $("loraJobs").addEventListener("click", e => { const n = e.target.dataset && e.target.dataset.loraJob; if (n) follow(n); });
    const proj = $("proj");
    if (proj) proj.addEventListener("change", () => { if (document.body.classList.contains("lora-open")) { st.job = null; open(st.source); } });
    renderFlow();
  }

  window.LoraStudio = { open };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind); else bind();
})();
