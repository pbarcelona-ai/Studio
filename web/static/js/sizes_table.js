"use strict";
/* Step 08's Sizes table (scripts/sizes_table.py, POST /api/v2_sizes_table).
   Every character, prop and place with the box it fits in (width x depth x height). A number typed here overrides
   the screenplay's; the dimensions not typed follow in proportion and are shown greyed. Any unit can be typed
   ("5 ft 10 in", "180 cm", "1.8"); only one exact number is taken. Beside the table, a line-up at true scale. */
window.V2SizesTable = (() => {
  const AX = ["w", "d", "h"];
  const AXN = { w: "Width", d: "Depth", h: "Height" };
  const FROM = { script: "Screenplay", user: "You", relative: "You (follows)", reference: "Web", estimate: "Writer",
    typical: "Typical", checked: "Checked", fitted: "Fitted" };
  const KIND_HINT = { person: "height (or an age)", creature: "height", machine: "height", toy: "height",
    animal: "height at the shoulder, or length", vehicle: "length", furniture: "all three", prop: "all three",
    place: "floor size and height (or floors)", celestial: "diameter" };
  const LINEUP_KINDS = ["person", "animal", "toy", "creature", "machine", "vehicle", "furniture", "prop"];
  let feet = false;

  const el = (tag, props, ...kids) => {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k.includes("-")) n.setAttribute(k, v); else n[k] = v; });
    n.append(...kids);
    return n;
  };
  const project = () => ((document.getElementById("proj") || {}).value || "").trim();
  const token = () => { const m = document.querySelector('meta[name="studio-token"]'); return (m && m.getAttribute("content")) || ""; };
  // POST to Studio (window.fetch, so a locked step is asked about as everywhere on the page)
  async function post(url, body) {
    const r = await window.fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Studio-Token": token() },
      body: JSON.stringify(body) });
    let j = {};
    try { j = await r.json(); } catch (_) { j = {}; }
    if (!r.ok) throw new Error(j.error || r.statusText || `HTTP ${r.status}`);
    return j;
  }
  const api = (body) => post("/api/v2_sizes_table", body);

  function len(m) {
    m = Number(m) || 0;
    if (!m) return "";
    if (feet) {
      if (m >= 1609.34) return `${+(m / 1609.34).toFixed(2)} mi`;
      const inch = m / 0.0254;
      if (inch < 12) return `${+inch.toFixed(1)} in`;
      const ft = Math.floor(inch / 12), rest = +(inch - ft * 12).toFixed(1);
      return rest && rest < 12 ? `${ft} ft ${rest} in` : `${Math.round(inch / 12)} ft`;
    }
    if (m >= 1000) return `${+(m / 1000).toFixed(3)} km`;
    if (m < 1) return `${+(m * 100).toFixed(1)} cm`;
    return `${+m.toFixed(3)} m`;
  }
  function vol(v) {
    v = Number(v) || 0;
    if (!v) return "";
    if (feet) { const f = v / 0.0283168; return f >= 1e6 ? `${f.toExponential(2)} ft³` : `${+f.toFixed(f < 10 ? 2 : 0)} ft³`; }
    return v >= 1e6 ? `${v.toExponential(2)} m³` : v < 0.01 ? `${+(v * 1e6).toFixed(0)} cm³` : `${+v.toFixed(v < 10 ? 3 : 1)} m³`;
  }

  async function open() {
    const slug = project();
    if (!slug) { alert("Pick a project first."); return; }
    const dlg = el("dialog", { className: "step-files-dialog sizes-table" });
    const h = el("h2", { textContent: "Sizes", id: "sizesTableTitle" });
    dlg.setAttribute("aria-labelledby", h.id);
    const intro = el("p", { className: "sizes-table__intro", textContent: "The box each character, prop and place fits in. "
      + "Type a size in any unit (1.8 m, 180 cm, 5 ft 10 in) to override the screenplay's; the sizes you don't type follow "
      + "in proportion and are shown in grey. Only one exact number is taken." });
    const units = el("label", { className: "sizes-table__units" });
    const unitBox = el("input", { type: "checkbox", checked: feet });
    units.append(unitBox, " Show feet and inches");
    const say = el("p", { className: "sizes-table__say" }); say.setAttribute("role", "status");
    const body = el("div", { className: "sizes-table__body" });
    const close = el("button", { type: "button", className: "btn btn--primary", textContent: "Close" });
    close.addEventListener("click", () => dlg.close());
    // the status line sits in the footer pinned to the window's bottom: seen whatever part of the table is in view
    dlg.append(h, intro, units, body, el("div", { className: "sizes-table__buttons" }, say, close));
    dlg.addEventListener("close", () => dlg.remove());
    document.body.appendChild(dlg);
    dlg.showModal();

    let doc = null;
    const send = async (req, done) => {
      say.textContent = "Saving…";
      try {
        doc = await api(Object.assign({ project: slug }, req));
        say.textContent = done || "Saved.";
        draw();
      } catch (e) { say.textContent = "Not saved: " + (e.message || e); }
    };
    unitBox.addEventListener("change", () => { feet = unitBox.checked; draw(); });
    const audit = el("button", { type: "button", className: "btn btn--secondary", textContent: "Read sizes from the screenplay" });
    audit.title = "The local writer lists every character, prop and place and the sizes the screenplay gives. Your own sizes here are kept.";
    // reading runs on the server in the background (the local writer takes minutes); the window asks how it goes
    async function follow() {
      audit.disabled = true;
      const t0 = Date.now();
      try {
        for (;;) {
          const secs = Math.round((Date.now() - t0) / 1000);
          say.textContent = `Reading the screenplay with the local writer (${secs} s so far; it takes a few minutes)…`;
          await new Promise(res => setTimeout(res, 3000));
          if (!dlg.open) return;
          const d = await api({ project: slug });
          if (!d.reading) {
            doc = d; draw();
            say.textContent = d.read_error ? "Could not read the sizes: " + d.read_error
              : "Sizes read from the screenplay. Your own sizes are kept.";
            return;
          }
        }
      } catch (e) { say.textContent = "Could not read the sizes: " + (e.message || e); }
      finally { audit.disabled = false; }
    }
    audit.addEventListener("click", async () => {
      audit.disabled = true;
      try { await api({ project: slug, action: "read" }); follow(); }
      catch (e) { audit.disabled = false; say.textContent = "Could not read the sizes: " + (e.message || e); }
    });
    units.after(audit);

    function draw() {
      body.textContent = "";
      const items = (doc && doc.items) || [];
      if (!items.length) {
        body.append(el("p", { textContent: doc && doc.audited ? "The screenplay audit found nothing to size. Add an item below."
          : "No sizes yet. Press Read sizes from the screenplay, or add an item below." }));
      }
      const table = el("table", { className: "sizes-table__grid" });
      const head = el("tr");
      ["Item", "Kind", "Width", "Depth", "Height", "Volume", "From", "Check", ""].forEach((t, i) => {
        const th = el("th", { scope: "col", textContent: t });
        if (i === 8) th.append(el("span", { className: "visually-hidden", textContent: "More" }));
        head.append(th);
      });
      table.append(el("thead", {}, head));
      const tb = el("tbody");
      items.forEach(it => tb.append(...row(it, items)));
      table.append(tb);
      if (items.length) body.append(el("div", { className: "sizes-table__scroll" }, table));
      body.append(deletedList(), addForm(), lineup(items));
    }

    // the screenplay's items deleted from the table, each with a button to bring it back
    function deletedList() {
      const gone = (doc && doc.deleted) || [];
      const box = el("section", { className: "sizes-table__deleted" });
      if (!gone.length) return box;
      box.append(el("h3", { textContent: "Deleted items" }));
      const ul = el("ul");
      gone.forEach(n => {
        const back = el("button", { type: "button", className: "btn btn--ghost", textContent: "Bring back", "aria-label": `Bring back ${n}` });
        back.addEventListener("click", () => send({ action: "restore", name: n }, `${n} is back in the table.`));
        ul.append(el("li", {}, el("span", { textContent: n }), back));
      });
      box.append(ul);
      return box;
    }

    function row(it, items) {
      const tr = el("tr", { className: it.source === "user" || it.source === "relative" ? "is-user" : "" });
      const name = el("th", { scope: "row" }, el("span", { textContent: it.name }));
      if (it.what) name.append(el("small", { textContent: it.what }));
      const kind = el("select", { "aria-label": `Kind of ${it.name}` });
      (doc.kinds || []).forEach(k => kind.append(el("option", { value: k, textContent: k, selected: k === it.kind })));
      kind.addEventListener("change", () => send({ action: "set", name: it.name, kind: kind.value }, `${it.name} is a ${kind.value} now.`));
      tr.append(name, el("td", {}, kind, el("small", { textContent: "Type: " + (KIND_HINT[it.kind] || "all three") })));
      AX.forEach(a => {
        const typed = (it.typed || []).includes(a), filled = (it.filled || []).includes(a);
        const inp = el("input", { type: "text", value: len(it.size[a]), className: filled ? "is-filled" : typed ? "is-typed" : "",
          "aria-label": `${AXN[a]} of ${it.name}`, spellcheck: false, autocomplete: "off" });
        if (filled) inp.title = "Follows the sizes you typed, in proportion. Type a size to set it.";
        if ((it.main || []).includes(a)) inp.classList.add("is-main");
        const before = inp.value;
        const go = () => {
          const v = inp.value.trim();
          if (v === before) return;
          send({ action: "set", name: it.name, typed: { [a]: v } }, v ? `${it.name}: ${AXN[a].toLowerCase()} set.` : `${it.name}: ${AXN[a].toLowerCase()} follows again.`);
        };
        inp.addEventListener("change", go);
        inp.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); inp.blur(); } });
        tr.append(el("td", {}, inp));
      });
      tr.append(el("td", { className: "sizes-table__vol", textContent: vol(it.volume) }));
      tr.append(el("td", { textContent: FROM[it.source] || it.source || "" }));
      const fs = it.findings || [];
      const bad = fs.filter(f => f.severity === "error" || f.severity === "warning");
      const chk = el("td", { className: bad.length ? "sizes-table__bad" : "sizes-table__ok" });
      chk.append(el("span", { textContent: bad.length ? "⚠ " : fs.length ? "ℹ " : "✓", "aria-hidden": "true" }));
      chk.append(el("span", { className: fs.length ? "" : "visually-hidden", textContent: fs.length ? fs.map(f => f.issue).join(" ") : "Fits" }));
      tr.append(chk);
      const more = el("button", { type: "button", className: "btn btn--ghost", textContent: "More", "aria-expanded": "false" });
      const del = el("button", { type: "button", className: "btn btn--ghost sizes-table__del", textContent: "Delete",
        "aria-label": `Delete ${it.name}`, title: it.added ? "Delete this item and its sizes."
          : "Leave this item out of the sizes. Reading the screenplay again keeps it out; you can bring it back below." });
      del.addEventListener("click", () => {
        if (!confirm(`Delete ${it.name} from the sizes?`)) return;
        send({ action: "remove", name: it.name }, `${it.name} deleted.`);
      });
      tr.append(el("td", { className: "sizes-table__acts" }, more, del));
      const extra = el("tr", { className: "sizes-table__extra", hidden: true });
      const cell = el("td", { colSpan: 9 });
      extra.append(cell);
      more.addEventListener("click", () => {
        extra.hidden = !extra.hidden; more.setAttribute("aria-expanded", String(!extra.hidden));
        if (!extra.hidden && !cell.childNodes.length) cell.append(moreForm(it, items));
      });
      return [tr, extra];
    }

    function moreForm(it, items) {
      const r = it.row || {}, wrap = el("div", { className: "sizes-table__more" });
      const field = (label, input) => el("label", {}, label + " ", input);
      if (it.kind === "person") {
        const age = el("input", { type: "number", min: 0, max: 130, step: 1, value: r.age ?? "", className: "sizes-table__num" });
        age.addEventListener("change", () => send({ action: "set", name: it.name, age: age.value }, age.value ? `${it.name}'s height follows an age of ${age.value}.` : "Age taken away."));
        wrap.append(field("Age (gives the height when none is typed):", age));
      }
      if (it.kind === "place") {
        const fl = el("input", { type: "number", min: 1, max: 300, step: 1, value: r.floors ?? "", className: "sizes-table__num" });
        fl.addEventListener("change", () => send({ action: "set", name: it.name, floors: fl.value }, fl.value ? `${it.name} is ${fl.value} floors (${(doc.floor_m || 3) * fl.value} m) tall.` : "Floors taken away."));
        wrap.append(field(`Floors of a building (${doc.floor_m || 3} m each):`, fl));
      }
      const pre = el("select");
      pre.append(el("option", { value: "", textContent: "— none —" }));
      (doc.presets || []).forEach(p => pre.append(el("option", { value: p.label, selected: p.label === r.preset,
        textContent: `${p.label} (${len(p.size.w)} × ${len(p.size.d)} × ${len(p.size.h)})` })));
      pre.addEventListener("change", () => send({ action: "set", name: it.name, preset: pre.value }, pre.value ? `${it.name} takes the proportions of a ${pre.value}.` : "Preset taken away."));
      wrap.append(field("Like a:", pre));

      const rel = r.rel || {};
      const times = el("input", { type: "text", value: rel.times ?? "", className: "sizes-table__num", placeholder: "40", "aria-label": "Times" });
      const own = el("select", { "aria-label": `Which size of ${it.name}` });
      const axis = el("select", { "aria-label": "Which size of the other item" });
      AX.forEach(a => { own.append(el("option", { value: a, textContent: AXN[a].toLowerCase(), selected: a === (rel.own || "h") }));
        axis.append(el("option", { value: a, textContent: AXN[a].toLowerCase(), selected: a === (rel.axis || "h") })); });
      const of = el("select", { "aria-label": "The other item" });
      of.append(el("option", { value: "", textContent: "— no other item —" }));
      items.filter(o => o.name !== it.name).forEach(o => of.append(el("option", { value: o.name, textContent: o.name, selected: o.name === rel.of })));
      const save = el("button", { type: "button", className: "btn btn--secondary", textContent: "Save" });
      save.addEventListener("click", () => send({ action: "set", name: it.name,
        rel: of.value ? { of: of.value, times: times.value.trim(), axis: axis.value, own: own.value } : null },
        of.value ? `${it.name} now follows ${of.value}.` : `${it.name} no longer follows another item.`));
      wrap.append(el("div", { className: "sizes-table__rel" }, el("span", { textContent: "Its" }), own, el("span", { textContent: "is" }),
        times, el("span", { textContent: "times the" }), axis, el("span", { textContent: "of" }), of, save));

      const auto = it.auto || {};
      if (it.source === "user" || it.source === "relative" || Object.keys(r).length) {
        const reset = el("button", { type: "button", className: "btn btn--ghost", textContent: "Use the screenplay's size" });
        if (auto.w) reset.title = `${len(auto.w)} × ${len(auto.d)} × ${len(auto.h)}`;
        reset.addEventListener("click", () => send({ action: "reset", name: it.name }, `${it.name} has the screenplay's size again.`));
        wrap.append(reset);
      }
      return wrap;
    }

    function addForm() {
      const f = el("form", { className: "sizes-table__add" });
      const name = el("input", { type: "text", required: true, placeholder: "Name", "aria-label": "New item's name" });
      const kind = el("select", { "aria-label": "New item's kind" });
      ((doc && doc.kinds) || []).forEach(k => kind.append(el("option", { value: k, textContent: k, selected: k === "prop" })));
      const what = el("input", { type: "text", placeholder: "What it is (a red sports car)", "aria-label": "What the new item is" });
      f.append(el("h3", { textContent: "Add an item the screenplay doesn't name" }), name, kind, what,
        el("button", { type: "submit", className: "btn btn--secondary", textContent: "Add" }));
      f.addEventListener("submit", e => { e.preventDefault(); send({ action: "add", name: name.value, kind: kind.value, what: what.value }, `${name.value} added.`); });
      return f;
    }

    // the line-up: each figure and thing seen from the front (width x height) beside a 1.8 m person, to true scale
    function lineup(items) {
      const box = el("section", { className: "sizes-table__lineup" });
      box.append(el("h3", { textContent: "Line-up at true scale" }));
      const ref = { name: "1.8 m person", size: { w: 0.45, h: 1.8 }, ref: true };
      const all = items.filter(it => LINEUP_KINDS.includes(it.kind) && it.size.h > 0 && it.size.w > 0)
        .sort((a, b) => a.size.h - b.size.h);
      if (!all.length) { box.append(el("p", { textContent: "Nothing to line up yet." })); return box; }
      const row = [ref, ...all];
      const top = Math.max(...row.map(r => r.size.h)), H = 220, gap = 14;
      const px = (m) => m / top * H;
      let x = gap;
      const NS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(NS, "svg");
      const parts = [];
      row.forEach(r => {
        const w = Math.max(3, px(r.size.w)), hgt = Math.max(2, px(r.size.h));
        parts.push({ r, x, w, hgt });
        x += Math.max(w, 46) + gap;
      });
      svg.setAttribute("viewBox", `0 0 ${x} ${H + 44}`);
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", "Line-up: " + row.map(r => `${r.name} ${len(r.size.h)} tall`).join(", "));
      const base = document.createElementNS(NS, "line");
      Object.entries({ x1: 0, x2: x, y1: H + 6, y2: H + 6, class: "sizes-table__ground" }).forEach(([k, v]) => base.setAttribute(k, v));
      svg.append(base);
      parts.forEach(({ r, x: px0, w, hgt }) => {
        const rect = document.createElementNS(NS, "rect");
        Object.entries({ x: px0, y: H + 6 - hgt, width: w, height: hgt, rx: r.ref ? w / 2 : 2,
          class: r.ref ? "sizes-table__ref" : "sizes-table__thing" }).forEach(([k, v]) => rect.setAttribute(k, v));
        const t = document.createElementNS(NS, "title"); t.textContent = `${r.name}: ${len(r.size.w)} wide, ${len(r.size.h)} tall`;
        rect.append(t);
        const label = document.createElementNS(NS, "text");
        Object.entries({ x: px0, y: H + 22, class: "sizes-table__label" }).forEach(([k, v]) => label.setAttribute(k, v));
        label.textContent = r.name.length > 12 ? r.name.slice(0, 11) + "…" : r.name;
        const hl = document.createElementNS(NS, "text");
        Object.entries({ x: px0, y: H + 36, class: "sizes-table__label sizes-table__label--dim" }).forEach(([k, v]) => hl.setAttribute(k, v));
        hl.textContent = len(r.size.h);
        svg.append(rect, label, hl);
      });
      box.append(el("div", { className: "sizes-table__lineup-scroll" }, svg),
        el("p", { className: "sizes-table__note", textContent: "Places and planets are left out of the line-up. Hover a box for its size." }));
      return box;
    }

    say.textContent = "Loading…";
    try { doc = await api({ project: slug }); say.textContent = ""; draw(); if (doc.reading) follow(); }
    catch (e) { say.textContent = "Could not load the sizes: " + (e.message || e); }
  }

  document.addEventListener("click", (e) => {
    const b = e.target && e.target.closest ? e.target.closest("#bV2SizesTable") : null;
    if (b) open();
  });
  return { open, parseShown: len };
})();
