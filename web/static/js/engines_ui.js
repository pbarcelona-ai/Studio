// studio/engines_ui.js - the extra engines (scripts/studio_app/engines.py) in a pull-down: every one is listed, and one that is
// not installed yet gets an Install button under the pull-down. Used by Create Anything and the Pipeline. Classic script;
// "studio:engine-installed" on document tells every pull-down that an engine is ready.
(function () {
  "use strict";

  let known = {};                          // id -> { id, kind, label, ready, gb, note }
  let loading = null;

  function load(force) {
    if (!loading || force) {
      loading = api("/api/engines").then((r) => { known = Object.fromEntries((r.engines || []).map((e) => [e.id, e])); return known; })
        .catch((e) => { loading = null; throw e; });
    }
    return loading;
  }

  // The engines of one kind as options at the end of `select` (its own options stay). Labels are refreshed after an install.
  async function addOptions(select, kind) {
    await load();
    const was = select.value;
    Object.values(known).filter((e) => e.kind === kind).forEach((e) => {
      const old = [...select.options].find((o) => o.value === e.id);
      if (old) old.textContent = e.label; else select.append(new Option(e.label, e.id));
    });
    select.value = was;
  }

  // An Install button for the engine idOf() names: shown while it is not installed; the go buttons are off meanwhile.
  function installButton(idOf, goButtons, say) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn--secondary engine-install";
    btn.hidden = true;
    let busy = false;
    const sync = () => {
      const e = known[idOf()], missing = Boolean(e && !e.ready);
      btn.hidden = !missing;
      if (missing && !busy) btn.textContent = `⬇ Install ${e.label.split(" - ")[0]} (about ${e.gb} GB, once only)`;
      btn.disabled = busy;
      goButtons.filter(Boolean).forEach((b) => {
        if (missing) { b.disabled = true; b.dataset.needsEngine = "1"; } else if (b.dataset.needsEngine) { delete b.dataset.needsEngine; b.disabled = false; }
      });
    };
    document.addEventListener("studio:engine-installed", sync);
    btn.addEventListener("click", async (ev) => {
      ev.stopPropagation();                // not a click on the card it sits on
      const e = known[idOf()];
      if (!e || busy) return;
      busy = true; sync();
      try {
        await runRenderJob("/api/engine_install", { engine: e.id }, { onProgress: (p) => { btn.textContent = `⏳ ${p.label || "Installing"}…`; } });
        await load(true);
        say(`✓ ${e.label.split(" - ")[0]} is installed.`);
        document.dispatchEvent(new CustomEvent("studio:engine-installed", { detail: { engine: e.id } }));
      } catch (err) { say(`✗ Could not install it: ${err.message}`); } finally { busy = false; sync(); }
    });
    load().then(sync).catch(() => { /* the pull-down still works; a render says what is missing */ });
    return { btn, sync };
  }

  function installer(select, goButtons = [], statusEl = null) {
    const { btn, sync } = installButton(() => select.value, goButtons, (text) => { if (statusEl) statusEl.textContent = text; });
    select.insertAdjacentElement("afterend", btn);
    select.addEventListener("change", sync);
    return sync;
  }

  // A pull-down of the Pipeline: its own first option(s), then every engine of the kind, with the Install button
  function setUp(select, kind, goButtons, statusEl) {
    if (!select) return;
    const fill = () => addOptions(select, kind).then(() => {       // a saved pick that came before the list did
      if (select.dataset.want && select.value !== select.dataset.want) { select.value = select.dataset.want; select.dispatchEvent(new Event("change")); }
    }).catch(() => { /* its own options stay */ });
    select.addEventListener("change", () => { select.dataset.want = select.value; });
    installer(select, goButtons, statusEl);
    document.addEventListener("studio:engine-installed", fill);
    fill();
  }
  // The saved pick of such a pull-down; one that is not in the list yet is picked when the list comes
  function pick(select, value) {
    if (!select || !value) return;
    select.value = value;
    if (select.value !== value) select.selectedIndex = 0;
    select.dispatchEvent(new Event("change"));
    select.dataset.want = value;
  }

  window.studioEngines = { load, addOptions, installer, installButton, setUp, pick, get: (id) => known[id] };
})();
