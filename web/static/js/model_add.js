// The Models & Hardware tab's "Add a model" card (scripts/studio_app/model_add.py).
//  1. Check: a Hugging Face link or an Ollama name -> what it makes, its size against this GPU, the steps that can use it.
//  2. A writer: pulled into Ollama (a GGUF on Hugging Face is pulled straight from there), with its progress.
//  3. A picture or video model: its ComfyUI workflow (Export (API)) is read, the inputs and files it found are shown to
//     confirm, and Save writes a model pack and an app. Then Download (the pack download every pack uses) and Test.
//  4. "Added here": what was added from this card, with Remove.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => (typeof escapeHtml === "function" ? escapeHtml(String(s ?? "")) : String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`));
  const gb = (n) => (n ? `${Math.round(n * 10) / 10} GB` : "");
  let INFO = null, WF = null, WF_TEXT = "";

  function say(html, cls = "") { $("amResult").innerHTML = html ? `<div class="am-box ${cls}">${html}</div>` : ""; }

  async function check(ev) {
    ev.preventDefault();
    const ref = $("amRef").value.trim();
    if (!ref) { say("Paste a Hugging Face link or an Ollama name first.", "warn"); return; }
    $("amCheck").disabled = true; say("Checking…");
    $("amWorkflow").hidden = true; $("amMap").textContent = ""; WF = null;
    try {
      INFO = await api(`/api/model_add/check?ref=${encodeURIComponent(ref)}`);
      render();
    } catch (e) { say(esc(e.message || e), "err"); }
    finally { $("amCheck").disabled = false; }
  }

  function render() {
    const i = INFO, rows = [];
    const fit = i.fits === false ? `<span class="err">does not fit this GPU (${gb(i.vram_gb)})</span>`
      : i.vram_gb && i.weights_gb ? `<span class="ok">fits this GPU (${gb(i.weights_gb)} of ${gb(i.vram_gb)})</span>` : "";
    rows.push(`<p><b>${esc(i.repo || i.name)}</b>${i.task ? ` makes <b>${esc(i.task.replace(/-/g, " "))}</b>` : ""}. ${fit}</p>`);
    if (i.steps) rows.push(`<p>Studio steps: ${esc(i.steps)}.</p>`);
    if (i.license || i.gated) rows.push(`<p>Licence: ${esc(i.license || "see its model card")}${i.gated ? " · gated: accept it on Hugging Face first" : ""}.</p>`);
    if (i.note) rows.push(`<p class="warn">${esc(i.note)}.</p>`);
    let act = "";
    const pullName = i.kind_ref === "ollama" ? i.name : i.ollama;
    if (i.kind === "text" && pullName && !i.installed) act = `<button type="button" class="btn btn--primary" id="amPull">Pull ${esc(pullName)} into Ollama</button>`;
    else if (i.installed) act = `<p class="ok">Already in Ollama: choose <b>${esc(i.name)} (this computer)</b> in a writing step's model list.</p>`;
    if (i.kind === "image" || i.kind === "video") $("amWorkflow").hidden = false;
    say(rows.join("") + act + `<div id="amPullState" aria-live="polite"></div>`);
    const b = $("amPull"); if (b) b.addEventListener("click", () => pull(pullName, b));
  }

  async function pull(name, btn) {
    btn.disabled = true;
    try { await api("/api/model_add/ollama_pull", { name }); } catch (e) { $("amPullState").innerHTML = `<p class="err">${esc(e.message || e)}</p>`; btn.disabled = false; return; }
    const tick = async () => {
      let s; try { s = await api("/api/model_add/ollama_pull"); } catch (e) { return; }
      const pct = s.total ? ` ${Math.floor(100 * s.completed / s.total)}% of ${gb(s.total / 1e9)}` : "";
      if (s.error) { $("amPullState").innerHTML = `<p class="err">Could not pull ${esc(s.name)}: ${esc(s.error)}</p>`; btn.disabled = false; return; }
      if (s.done) { $("amPullState").innerHTML = `<p class="ok">${esc(s.name)} is in Ollama: choose it in a writing step's model list.</p>`; loadAdded(); return; }
      $("amPullState").innerHTML = `<p><progress max="100" value="${s.total ? Math.floor(100 * s.completed / s.total) : 0}"></progress> ${esc(s.status)}${pct}</p>`;
      setTimeout(tick, 1500);
    };
    tick();
  }

  async function readWorkflow() {
    const f = $("amWfFile").files[0]; if (!f) return;
    WF_TEXT = await f.text();
    $("amMap").textContent = "Reading the workflow…";
    try {
      WF = await api("/api/model_add/workflow", { workflow: WF_TEXT, repo: INFO ? INFO.repo : "", repo_files: INFO ? INFO.files || [] : [] });
      renderMap();
    } catch (e) { $("amMap").innerHTML = `<p class="err">${esc(e.message || e)}</p>`; }
  }

  const ROLE_NAMES = { prompt: "Prompt", negative: "Leave out (negative)", seed: "Seed", width: "Width", height: "Height", image: "Reference picture / keyframe" };
  function renderMap() {
    const opt = (r, first) => `<option value="${esc(r.node + "." + r.field)}"${first ? " selected" : ""}>node ${esc(r.node)} · ${esc(r.title)} · ${esc(r.field)}</option>`;
    const roles = Object.entries(ROLE_NAMES).map(([role, label]) => {
      const c = WF.roles[role] || [];
      const pre = role === "negative" ? c.length > 0 : c.length > 0;
      return `<tr><th scope="row"><label for="amRole_${role}">${label}</label></th><td><select id="amRole_${role}" data-role="${role}">`
        + `<option value="none"${pre ? "" : " selected"}>none</option>${c.map((r, k) => opt(r, k === 0)).join("")}</select></td></tr>`;
    }).join("");
    const outs = WF.outputs.map((o, k) => `<option value="${esc(o.node)}"${k === 0 ? " selected" : ""}>node ${esc(o.node)} · ${esc(o.label)} (${o.type})</option>`).join("");
    const files = WF.files.map((f, k) => {
      const state = f.state === "here" ? `<span class="ok">already here</span>` : f.state === "download" ? `downloads ${gb(f.gb)} from ${esc(f.repo)}`
        : `<span class="err">not in this repo: give it as org/repo:path below</span>`;
      return `<li><label><input type="checkbox" class="am-file" data-k="${k}"${f.state === "download" ? " checked" : ""}${f.state === "missing" ? " disabled" : ""}> `
        + `${esc(f.name)} <small>(${esc(f.dir)})</small></label> · ${state}</li>`;
    }).join("");
    const kind = INFO && INFO.kind === "video" ? "video" : (WF.outputs[0] && WF.outputs[0].type === "video" ? "video" : "image");
    $("amMap").innerHTML = (WF.problems.length ? `<p class="err">${WF.problems.map(esc).join("<br>")}</p>` : "")
      + `<p>${WF.nodes} nodes. Check what Studio found:</p><table class="am-map"><tbody>${roles}`
      + `<tr><th scope="row"><label for="amOut">Result</label></th><td><select id="amOut">${outs}</select></td></tr></tbody></table>`
      + `<p>Model files the workflow loads:</p><ul class="am-files">${files || "<li>none found</li>"}</ul>`
      + `<label for="amExtra">Files from other repos, one per line (org/repo:path/file.safetensors folder)</label>`
      + `<textarea id="amExtra" rows="2" placeholder="Comfy-Org/flux2-klein:split_files/vae/flux2-vae.safetensors vae"></textarea>`
      + `<div class="am-row"><label for="amName">Name</label><input id="amName" type="text" value="${esc((INFO && (INFO.repo || "").split("/").pop()) || "")}">`
      + `<label for="amKind">Makes</label><select id="amKind"><option value="image"${kind === "image" ? " selected" : ""}>pictures (Steps 10-13, 18)</option>`
      + `<option value="video"${kind === "video" ? " selected" : ""}>video (Step 19)</option></select>`
      + `<label><input type="checkbox" id="amReplace"> Replace one added before</label>`
      + `<button type="button" class="btn btn--primary" id="amSave">Save as a model pack</button></div><div id="amSaved" aria-live="polite"></div>`;
    $("amSave").addEventListener("click", save);
  }

  async function save() {
    const roles = {};
    document.querySelectorAll("#amMap select[data-role]").forEach((s) => { roles[s.dataset.role] = s.value; });
    const files = [...document.querySelectorAll("#amMap input.am-file:checked")].map((c) => {
      const f = WF.files[+c.dataset.k]; return { repo: f.repo, file: f.file, dir: f.dir, name: f.path || f.name, gb: f.gb };
    });
    for (const line of $("amExtra").value.split("\n").map((l) => l.trim()).filter(Boolean)) {
      const m = line.match(/^([\w.-]+\/[\w.-]+):(\S+)\s+(\w+)$/);
      if (!m) { $("amSaved").innerHTML = `<p class="err">Not "org/repo:path folder": ${esc(line)}</p>`; return; }
      files.push({ repo: m[1], file: m[2], dir: m[3], name: m[2].split("/").pop(), gb: 0 });
    }
    $("amSave").disabled = true;
    try {
      const r = await api("/api/model_add/save", { name: $("amName").value.trim(), kind: $("amKind").value, repo: INFO ? INFO.repo : "",
        license: INFO ? INFO.license : "", gated: INFO ? INFO.gated : false, workflow: WF_TEXT, roles, files, output: $("amOut").value,
        replace: $("amReplace").checked });
      $("amSaved").innerHTML = `<p class="ok">Saved as model pack ${esc(r.pack)}. Download its files below, then choose `
        + `<b>${esc($("amName").value.trim())}</b> in a step's model list.</p>`;
      loadAdded();
    } catch (e) { $("amSaved").innerHTML = `<p class="err">${esc(e.message || e)}</p>`; }
    finally { $("amSave").disabled = false; }
  }

  async function loadAdded() {
    const host = $("amAdded"); if (!host) return;
    let d; try { d = await api("/api/model_add/list"); } catch (e) { host.textContent = e.message || e; return; }
    const packs = d.packs.map((p) => `<li><b>${esc(p.name)}</b> <small>${esc(p.repo)} · added ${esc(p.added)}</small> · `
      + (p.ready ? `<span class="ok">ready</span> <button type="button" class="btn btn--secondary" data-test="${esc(p.app)}">Test</button>`
                 : `<button type="button" class="btn btn--secondary" data-get="${esc(p.pack)}">Download (${gb(p.missing_gb)})</button>`)
      + ` <button type="button" class="btn btn--ghost" data-remove="${esc(p.pack)}" data-name="${esc(p.name)}">Remove</button><span class="am-out"></span></li>`).join("");
    const ol = d.ollama.map((n) => `<li>${esc(n)} <small>Ollama</small> <button type="button" class="btn btn--ghost" data-ollama="${esc(n)}">Remove</button><span class="am-out"></span></li>`).join("");
    host.innerHTML = `<ul class="am-added">${packs}${ol}</ul>` + (packs || ol ? "" : "<p>Nothing yet.</p>");
  }

  async function onAdded(ev) {
    const b = ev.target.closest("button"); if (!b) return;
    const out = b.parentElement.querySelector(".am-out");
    const done = (html) => { out.innerHTML = " " + html; };
    b.disabled = true;
    try {
      if (b.dataset.get) {
        const r = await api(`/api/packs/${encodeURIComponent(b.dataset.get)}/download`, {});
        done(esc(r.message || "Downloading: Local Model Packs below shows how far it is."));
      } else if (b.dataset.test) {
        done("Drawing a test picture…");
        const r = await api(`/api/apps/${encodeURIComponent(b.dataset.test)}/run`, { inputs: {} });
        const url = (r.outputs && r.outputs[0] && (r.outputs[0].url || r.outputs[0].path)) || r.output_path || "";
        done(url ? `<span class="ok">made</span> <small>${esc(url)}</small>` : "made");
      } else if (b.dataset.remove || b.dataset.ollama) {
        const what = b.dataset.name || b.dataset.ollama;
        if (!confirm(`Remove ${what}${b.dataset.ollama ? " from Ollama" : ""}?`)) { b.disabled = false; return; }
        const files = !!b.dataset.remove && confirm(`Also delete ${what}'s downloaded files that no other model uses? Cancel keeps the files.`);
        const r = await api("/api/model_add/remove", b.dataset.remove ? { kind: "pack", id: b.dataset.remove, delete_files: files } : { kind: "ollama", id: b.dataset.ollama });
        done(`removed${r.freed_gb ? ` (${gb(r.freed_gb)} freed)` : ""}`);
        setTimeout(loadAdded, 1200);
        return;
      }
    } catch (e) { done(`<span class="err">${esc(e.message || e)}</span>`); }
    b.disabled = false;
  }

  function init() {
    if (!$("addModelCard")) return;
    $("amForm").addEventListener("submit", check);
    $("amWfFile").addEventListener("change", readWorkflow);
    $("amAdded").addEventListener("click", onAdded);
    loadAdded();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
