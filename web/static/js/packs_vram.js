// studio/packs_vram.js - Hugging Face Model Pack downloader, VRAM compatibility map (48 GB vs 8 GB Mac), 2 GB disk headroom guard, and HF token input.
(function (w, d) {
  "use strict";

  async function fetchJson(url, body, host) {
    const doc = (host && host.ownerDocument) || d;
    const win = (doc && doc.defaultView) || w;
    const token = (doc && doc.querySelector('meta[name="studio-token"]') || {}).content || "";
    const headers = { "Content-Type": "application/json" };
    if (token && token !== "__TOKEN__") headers["X-Studio-Token"] = token;
    const fetchFn = (win && win.fetch) ? win.fetch.bind(win) : fetch;
    const r = await fetchFn(url, body ? { method: "POST", headers, body: JSON.stringify(body) } : { method: "GET", headers });
    const j = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data: j };
  }

  // A pack downloads in the background (POST /api/packs/<id>/download answers at once); this follows it through
  // GET /api/packs until its files are all in, or the download stops with failures, then redraws the list.
  async function followPackDownload(packId, statusLine, dlBtn, host) {
    const doc = (host && host.ownerDocument) || d;
    const win = (doc && doc.defaultView) || w;
    const pause = (ms) => new Promise(res => (win.setTimeout || setTimeout)(res, ms));
    let idle = 0;
    for (;;) {
      await pause(3000);
      let r;
      try { r = await fetchJson("/api/packs", undefined, host); } catch (_e) { continue; }
      const payload = (r && r.data) || {};
      const list = Array.isArray(payload.packs) ? payload.packs : Object.values(payload.packs || {});
      const p = list.find(x => String(x.pack || x.id || "") === packId);
      if (!p) return;
      const job = (payload.downloads && payload.downloads.job) || null;
      if (p.installed) {
        statusLine.className = "ok";
        statusLine.textContent = `Downloaded ${packId}`;
        dlBtn.textContent = `✓ ${packId} Ready`;
        await initPacksVram(host);
        return;
      }
      if (p.downloading && job) {
        idle = 0;
        statusLine.className = "warn";
        statusLine.textContent = `Downloading ${packId}: ${Number(job.done_gb || 0).toFixed(1)} of ${Number(job.total_gb || p.missing_gb || 0).toFixed(1)} GB` +
          (job.file ? ` (now ${job.file}: ${Number(job.file_done_gb || 0).toFixed(1)} of ${Number(job.file_total_gb || 0).toFixed(1)} GB)` : "");
        continue;
      }
      if (++idle < 2) continue;                      // the background download may not have written its first progress yet
      const failed = (payload.downloads && payload.downloads.failed) || {};
      const reasons = Object.entries(failed)
        .filter(([k]) => k === `pack:${packId}` || (p.models || []).some(m => k.endsWith("/" + String(m.name || String(m.file || "").split("/").pop()))))
        .map(([k, v]) => `${k}: ${(v && v.reason) || "failed"}`);
      statusLine.className = "err";
      statusLine.textContent = reasons.length ? `Download stopped: ${reasons.join("; ")}` : `Download stopped with ${p.missing} file(s) still missing; press Download to resume.`;
      dlBtn.disabled = false;
      dlBtn.textContent = `Download ${packId}`;
      return;
    }
  }

  async function initPacksVram(container) {
    const host = container || (d && d.getElementById("packsVramHost"));
    if (!host) return;
    const doc = host.ownerDocument || d;
    host.textContent = "";

    const res = await fetchJson("/api/packs", undefined, host);
    const payload = res.data || {};
    const freeGb = Number(payload.free_gb ?? 100);
    const profile = payload.gpu_profile || { tier: "full_48g", vram_gb: 48.0, ram_gb: 64.0 };
    const packs = Array.isArray(payload.packs) ? payload.packs : Object.values(payload.packs || {});

    const header = doc.createElement("div");
    header.className = "packs-header direct-story-card";
    const hwInfo = doc.createElement("div");
    hwInfo.textContent = `Hardware Profile: ${profile.tier || "unknown"} · ${profile.vram_gb ?? 0} GB VRAM · ${profile.ram_gb ?? 0} GB RAM · Free Disk: ${freeGb} GB`;
    header.appendChild(hwInfo);

    // HF Token Bar (password-masked, never echoes token)
    const tokBar = doc.createElement("div");
    tokBar.className = "packs-token-bar row";
    const tokInput = doc.createElement("input");
    tokInput.type = "password";
    tokInput.placeholder = "Paste Hugging Face token (hf_...)";
    tokInput.autocomplete = "new-password";
    const saveTokBtn = doc.createElement("button");
    saveTokBtn.type = "button";
    saveTokBtn.className = "btn btn--primary";
    saveTokBtn.textContent = "Save Token";
    const tokStatus = doc.createElement("span");
    tokStatus.className = "warn";
    tokStatus.textContent = (payload.token && (payload.token.ok || payload.token.configured))
      ? `Token configured${payload.token.user ? " (" + payload.token.user + ")" : ""}`
      : "No HF token configured (required for gated packs)";

    saveTokBtn.addEventListener("click", async () => {
      const val = tokInput.value.trim();
      tokInput.value = "";
      if (!val) {
        tokStatus.textContent = "Paste a Hugging Face token (hf_...) first";
        return;
      }
      saveTokBtn.disabled = true;
      const prevTxt = saveTokBtn.textContent;
      saveTokBtn.textContent = "Saving…";
      try {
        const r = await fetchJson("/api/hf/token", { token: val }, host);
        tokStatus.textContent = r.ok ? `Verified HF user: ${(r.data && r.data.user) || "ok"}` : String((r.data && r.data.error) || "Invalid token");
      } catch (err) {
        tokStatus.textContent = String((err && err.message) || err || "Failed to save token");
      } finally {
        saveTokBtn.disabled = false;
        saveTokBtn.textContent = prevTxt;
      }
    });

    tokBar.appendChild(tokInput);
    tokBar.appendChild(saveTokBtn);
    tokBar.appendChild(tokStatus);
    header.appendChild(tokBar);
    host.appendChild(header);

    const list = doc.createElement("div");
    list.className = "packs-grid";

    packs.forEach(p => {
      const packId = String(p.pack || p.id || "");
      const dlGb = Number(p.download_gb ?? 0);
      const missingGb = Number(p.missing_gb ?? dlGb);
      const doneGb = Number(p.done_gb ?? (p.installed ? dlGb : 0));
      const minVram = Number(p.min_vram_gb ?? 0);
      const lowDisk = (freeGb - missingGb) < 2.0 && missingGb > 0;
      const vramOk = Number(profile.vram_gb || 0) === 0 || minVram <= Number(profile.vram_gb || 0);
      const pct = dlGb > 0 ? Math.min(100, Math.round((doneGb / dlGb) * 100)) : 100;

      const card = doc.createElement("div");
      card.className = "deliverable-card pack-card";
      card.dataset.packId = packId;

      const title = doc.createElement("strong");
      title.className = "deliverable-title";
      title.textContent = `${p.title || packId} (${packId})`;

      const vramLine = doc.createElement("div");
      vramLine.className = "warn";
      vramLine.textContent = `Requires ${minVram} GB VRAM · ${dlGb} GB download · ${pct}% installed`;

      const statusLine = doc.createElement("div");
      statusLine.className = vramOk ? "ok" : "err";
      statusLine.textContent = vramOk
        ? `Fits current ${profile.vram_gb ?? 48} GB GPU`
        : `Exceeds ${profile.vram_gb ?? 8} GB memory budget (requires ${minVram} GB VRAM)`;

      card.appendChild(title);
      card.appendChild(vramLine);
      card.appendChild(statusLine);

      if (lowDisk) {
        const diskWarn = doc.createElement("div");
        diskWarn.className = "err";
        diskWarn.textContent = `Insufficient disk space: 2 GB disk headroom required (${freeGb} GB free vs ${missingGb} GB needed)`;
        card.appendChild(diskWarn);
      }

      const btnRow = doc.createElement("div");
      btnRow.className = "packs-btn-row";

      const dlBtn = doc.createElement("button");
      dlBtn.type = "button";
      dlBtn.className = "btn btn--primary";
      dlBtn.textContent = p.installed && p.missing === 0 ? "✓ Installed" : `Download ${packId}`;
      dlBtn.disabled = Boolean(lowDisk || (p.installed && p.missing === 0));
      dlBtn.addEventListener("click", async () => {
        if (dlBtn.disabled) return;
        const origText = dlBtn.textContent;
        dlBtn.disabled = true;
        dlBtn.textContent = `Downloading ${packId}…`;
        statusLine.className = "warn";
        statusLine.textContent = `Starting download for ${packId}…`;
        try {
          const r = await fetchJson(`/api/packs/${encodeURIComponent(packId)}/download`, {}, host);
          if (r.ok && r.data && r.data.started === false) {
            statusLine.className = "warn";                 // another pack is downloading; one at a time
            statusLine.textContent = String(r.data.message || "Another download is running");
            dlBtn.disabled = false;
            dlBtn.textContent = origText;
          } else if (r.ok) {
            statusLine.className = "warn";
            statusLine.textContent = String((r.data && r.data.message) || `Downloading ${packId}…`);
            await followPackDownload(packId, statusLine, dlBtn, host);
          } else {
            statusLine.className = "err";
            statusLine.textContent = String((r.data && (r.data.error || r.data.message)) || `Download failed (${r.status})`);
            dlBtn.disabled = false;
            dlBtn.textContent = origText;
          }
        } catch (err) {
          statusLine.className = "err";
          statusLine.textContent = String((err && err.message) || err || "Download request failed");
          dlBtn.disabled = false;
          dlBtn.textContent = origText;
        }
      });
      btnRow.appendChild(dlBtn);
      if (p.downloading && !p.installed) {             // reopened while this pack downloads: show it and follow it
        dlBtn.disabled = true;
        dlBtn.textContent = `Downloading ${packId}…`;
        statusLine.className = "warn";
        statusLine.textContent = `Downloading ${packId}…`;
        followPackDownload(packId, statusLine, dlBtn, host);
      }

      if (doneGb > 0) {
        const delPackBtn = doc.createElement("button");
        delPackBtn.type = "button";
        delPackBtn.className = "btn btn--secondary";
        delPackBtn.textContent = "🗑️ Delete";
        delPackBtn.title = `Delete downloaded files for ${packId} to free disk space`;
        delPackBtn.addEventListener("click", async () => {
          delPackBtn.disabled = true;
          delPackBtn.textContent = "Deleting…";
          try {
            const r = await fetchJson("/api/models/delete", { pack_id: packId }, host);
            if (r.ok) {
              await initPacksVram(host);
            } else {
              statusLine.className = "err";
              statusLine.textContent = String((r.data && r.data.error) || "Delete failed");
              delPackBtn.disabled = false;
              delPackBtn.textContent = "🗑️ Delete";
            }
          } catch (err) {
            statusLine.className = "err";
            statusLine.textContent = String((err && err.message) || err || "Delete failed");
            delPackBtn.disabled = false;
            delPackBtn.textContent = "🗑️ Delete";
          }
        });
        btnRow.appendChild(delPackBtn);
      }

      card.appendChild(btnRow);
      list.appendChild(card);
    });

    host.appendChild(list);

    // Downloaded & Unused Models Disk Cleanup Section
    const diskBox = doc.createElement("div");
    diskBox.className = "packs-header direct-story-card";
    diskBox.style.marginTop = "16px";
    const diskHead = doc.createElement("div");
    diskHead.style.cssText = "display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;";
    const diskTitle = doc.createElement("strong");
    diskTitle.textContent = "Downloaded & Unused Models on Disk";
    const diskBtns = doc.createElement("div");
    diskBtns.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;";
    const rescanBtn = doc.createElement("button");
    rescanBtn.type = "button";
    rescanBtn.className = "btn btn--secondary";
    rescanBtn.textContent = "↻ Rescan Disk";
    const delUnusedBtn = doc.createElement("button");
    delUnusedBtn.type = "button";
    delUnusedBtn.className = "btn btn--primary";
    delUnusedBtn.textContent = "🗑️ Delete All Unused";
    delUnusedBtn.disabled = true;
    diskBtns.appendChild(rescanBtn);
    diskBtns.appendChild(delUnusedBtn);
    diskHead.appendChild(diskTitle);
    diskHead.appendChild(diskBtns);

    const diskSummary = doc.createElement("div");
    diskSummary.className = "warn";
    diskSummary.textContent = "Scanning models folder…";
    const diskGrid = doc.createElement("div");
    diskGrid.className = "packs-grid";

    diskBox.appendChild(diskHead);
    diskBox.appendChild(diskSummary);
    diskBox.appendChild(diskGrid);
    host.appendChild(diskBox);

    async function renderDiskModels() {
      diskSummary.textContent = "Scanning models folder…";
      diskGrid.textContent = "";
      try {
        const dRes = await fetchJson("/api/models/disk", undefined, host);
        const info = dRes.data || {};
        const files = Array.isArray(info.files) ? info.files : [];
        const unusedCount = Number(info.unused_count || 0);
        const unusedGb = Number(info.unused_gb || 0);
        const totalGb = Number(info.total_gb || 0);
        diskSummary.textContent = files.length
          ? `${files.length} model file(s) on disk (${totalGb} GB total) · ${unusedCount} unused (${unusedGb} GB reclaimable) · ${info.free_gb ?? freeGb} GB free`
          : `No downloaded model files found in models/ (${info.free_gb ?? freeGb} GB free)`;
        delUnusedBtn.disabled = unusedCount === 0;
        delUnusedBtn.textContent = unusedCount > 0 ? `🗑️ Delete All Unused (${unusedGb} GB)` : "🗑️ No Unused Models";

        files.forEach(f => {
          const fc = doc.createElement("div");
          fc.className = "deliverable-card pack-card";
          const fn = doc.createElement("strong");
          fn.className = "deliverable-title";
          fn.textContent = f.name || f.rel_path;
          const fPath = doc.createElement("div");
          fPath.className = "warn";
          fPath.textContent = `${f.rel_path} · ${f.size_gb} GB` + ((f.packs && f.packs.length) ? ` · Packs: ${f.packs.join(", ")}` : "");
          const fStatus = doc.createElement("div");
          fStatus.className = f.unused ? "err" : "ok";
          fStatus.textContent = f.unused ? `⚠️ Unused: ${f.reason}` : `✓ In Use (${f.reason})`;
          const fDel = doc.createElement("button");
          fDel.type = "button";
          fDel.className = "btn btn--secondary";
          fDel.style.cssText = "margin-top:auto;width:100%;justify-content:center;text-align:center;";
          fDel.textContent = `🗑️ Delete (${f.size_gb} GB)`;
          fDel.addEventListener("click", async () => {
            fDel.disabled = true;
            fDel.textContent = "Deleting…";
            const r = await fetchJson("/api/models/delete", { paths: [f.rel_path] }, host);
            if (r.ok) {
              await initPacksVram(host);
            } else {
              fStatus.className = "err";
              fStatus.textContent = String((r.data && r.data.error) || "Delete failed");
              fDel.disabled = false;
              fDel.textContent = `🗑️ Delete (${f.size_gb} GB)`;
            }
          });
          fc.appendChild(fn);
          fc.appendChild(fPath);
          fc.appendChild(fStatus);
          fc.appendChild(fDel);
          diskGrid.appendChild(fc);
        });
      } catch (err) {
        diskSummary.textContent = String((err && err.message) || err || "Could not scan models folder");
      }
    }

    rescanBtn.addEventListener("click", () => renderDiskModels());
    delUnusedBtn.addEventListener("click", async () => {
      if (delUnusedBtn.disabled) return;
      delUnusedBtn.disabled = true;
      delUnusedBtn.textContent = "Deleting unused…";
      const r = await fetchJson("/api/models/delete", { delete_unused: true }, host);
      if (r.ok) {
        await initPacksVram(host);
      } else {
        diskSummary.textContent = String((r.data && r.data.error) || "Failed to delete unused models");
        await renderDiskModels();
      }
    });

    await renderDiskModels();
  }

  w.initPacksVram = initPacksVram;
  w.PacksVram = { render: initPacksVram };
})(typeof window !== "undefined" ? window : this, typeof document !== "undefined" ? document : (this && this.document));
