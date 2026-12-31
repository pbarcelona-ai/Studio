"use strict";
/* Step 13's Room layout (scripts/set3d.py, POST /api/v2_set3d, upload POST /api/set3d_upload).
   A set's room in true size: its width, depth and height, its doors and windows, and where the furniture stands;
   or a model the user imports (OBJ, FBX, glTF, STL, PLY, or an SVG floor plan). Blender builds it and shows it from
   above and from the front wall. Every length is typed in any unit ("3.5 m", "11 ft 6 in"); only one exact number. */
window.V2RoomLayout = (() => {
  const el = (tag, props, ...kids) => {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k.includes("-")) n.setAttribute(k, v); else n[k] = v; });
    n.append(...kids);
    return n;
  };
  const project = () => ((document.getElementById("proj") || {}).value || "").trim();
  const token = () => { const m = document.querySelector('meta[name="studio-token"]'); return (m && m.getAttribute("content")) || ""; };
  async function post(url, body, raw) {
    const r = await window.fetch(url, { method: "POST", headers: raw ? { "X-Studio-Token": token() }
      : { "Content-Type": "application/json", "X-Studio-Token": token() }, body: raw || JSON.stringify(body) });
    let j = {};
    try { j = await r.json(); } catch (_) { j = {}; }
    if (!r.ok) throw new Error(j.error || r.statusText || `HTTP ${r.status}`);
    return j;
  }
  const m = (v) => (v || v === 0) && v !== "" ? `${+Number(v).toFixed(3)} m` : "";
  const WALL_WORDS = { back: "Back wall", left: "Left wall", right: "Right wall", front: "Front wall (camera side)" };
  const FACE_WORDS = { front: "the front (camera side)", right: "the right wall", back: "the back wall", left: "the left wall" };

  async function open(name) {
    const slug = project();
    if (!slug) { alert("Pick a project first."); return; }
    const api = (body) => post("/api/v2_set3d", Object.assign({ project: slug, name }, body));
    const dlg = el("dialog", { className: "step-files-dialog room-layout" });
    const h = el("h2", { id: "roomLayoutTitle", textContent: `Room layout: ${name}` });
    dlg.setAttribute("aria-labelledby", h.id);
    const intro = el("p", { className: "room-layout__intro", textContent: "Measure the room as it is: its inside width "
      + "(left wall to right wall), depth (front wall to back wall) and height. Type any unit (3.5 m, 350 cm, 11 ft 6 in); "
      + "only one exact number is taken. Left and right are as seen from the front wall, where the camera usually stands." });
    const say = el("p", { className: "room-layout__say" });
    say.setAttribute("role", "status");
    const body = el("div", { className: "room-layout__body" });
    const close = el("button", { type: "button", className: "btn btn--primary", textContent: "Close" });
    close.addEventListener("click", () => dlg.close());
    // the status line sits in the footer pinned to the window's bottom: seen wherever the window is scrolled
    dlg.append(h, intro, body, el("div", { className: "room-layout__buttons" }, say, close));
    dlg.addEventListener("close", () => dlg.remove());
    document.body.appendChild(dlg);
    dlg.showModal();

    let st = null;
    // a refusal names the box ("The room's width: ..."): the empty boxes it needs are outlined in red
    const markEmpty = () => body.querySelectorAll(".room-layout__room input:not([disabled])").forEach(i => {
      const empty = !i.value.trim();
      i.classList.toggle("is-missing", empty);
      i.setAttribute("aria-invalid", empty ? "true" : "false");
    });
    const run = async (req, done) => {
      say.textContent = "Working…";
      say.classList.remove("is-error");
      try { st = await api(req); say.textContent = st.note || done || "Saved."; draw(); if (st.working) follow(); }
      catch (e) { say.textContent = "Not done: " + (e.message || e); say.classList.add("is-error"); markEmpty(); }
    };
    // Blender's window opens; nothing in the layout changes, so the window is not drawn again (a form being filled in stays)
    const openIn = async (req, done) => {
      say.textContent = "Opening Blender…";
      try { await api(Object.assign({ action: "open" }, req)); say.textContent = done; }
      catch (e) { say.textContent = "Blender did not open: " + (e.message || e); }
    };
    async function follow() {
      const t0 = Date.now();
      for (;;) {
        say.textContent = `Blender is building the set (${Math.round((Date.now() - t0) / 1000)} s so far)…`;
        await new Promise(res => setTimeout(res, 2000));
        if (!dlg.open) return;
        try { st = await api({}); } catch (e) { say.textContent = "Could not ask how the build goes: " + (e.message || e); return; }
        if (!st.working) {
          say.textContent = st.work_error ? "Blender could not build it: " + st.work_error : "Built. Check the plan and the view below.";
          draw();
          return;
        }
      }
    }

    const field = (label, input) => el("label", { className: "room-layout__field" }, el("span", { textContent: label }), input);
    // an example is shown as "such as 5 m" (grey, slanted), so an empty box never looks filled in
    const txt = (value, label, ph) => el("input", { type: "text", value: value ?? "", "aria-label": label,
      placeholder: ph ? (/^such as|^or /.test(ph) ? ph : "such as " + ph) : "", spellcheck: false, autocomplete: "off", className: "room-layout__len" });
    const pick = (options, value, label) => {
      const s = el("select", { "aria-label": label });
      Object.entries(options).forEach(([v, t]) => s.append(el("option", { value: v, textContent: t, selected: v === value })));
      return s;
    };

    function draw() {
      body.textContent = "";
      const lay = st.layout || {};
      const model = lay.model || null;
      const room = lay.room || st.start_room || {};
      const isPlan = model && model.ext === ".svg";

      // the room
      const rw = txt(room.w ? m(room.w) : "", "Room width", "5 m"), rd = txt(room.d ? m(room.d) : "", "Room depth", "4 m"),
        rh = txt(room.h ? m(room.h) : "", "Room height", "2.6 m");
      if (model && !isPlan) [rw, rd, rh].forEach(i => { i.disabled = true; i.title = "The imported model's size"; });
      if (isPlan) [rw, rd].forEach(i => { i.disabled = true; i.title = "The floor plan's size"; });
      const roomBox = el("fieldset", { className: "room-layout__room" }, el("legend", { textContent: "The room (inside)" }),
        field("Width", rw), field("Depth", rd), field(isPlan ? "Wall height" : "Height", rh));
      if (!lay.room && st.start_room && st.start_room.w) roomBox.append(el("p", { className: "room-layout__hint", textContent: "From the Sizes table (Step 08)." }));
      if (model) roomBox.append(el("p", { className: "room-layout__hint", textContent: `From the imported ${model.file}.` }));

      // doors and windows
      const opRows = [];
      const opBox = el("fieldset", { className: "room-layout__ops" }, el("legend", { textContent: "Doors and windows" }));
      const opTable = el("div", { className: "room-layout__rows" });
      const addOp = (o) => {
        o = o || {};
        const kind = pick({ door: "Door", window: "Window", opening: "Opening (no door)" }, o.kind || "door", "Kind");
        const wall = pick(WALL_WORDS, o.wall || "back", "Wall");
        const fl = txt(o.from_left !== undefined ? m(o.from_left) : "", "From the wall's left end", "1 m");
        const w = txt(o.width ? m(o.width) : "", "Width", "0.9 m");
        const hh = txt(o.height ? m(o.height) : "", "Height", "2.1 m");
        const sill = txt(o.sill ? m(o.sill) : "", "Sill (window: height above the floor)", "0.9 m");
        const rm = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove", "aria-label": "Remove this door or window" });
        const row = el("div", { className: "room-layout__row" }, kind, wall, field("From the wall's left end", fl), field("Width", w),
          field("Height", hh), field("Sill", sill), rm);
        const rec = { row, get: () => ({ kind: kind.value, wall: wall.value, from_left: fl.value, width: w.value, height: hh.value, sill: sill.value }) };
        rm.addEventListener("click", () => { row.remove(); opRows.splice(opRows.indexOf(rec), 1); });
        opRows.push(rec); opTable.append(row);
      };
      (lay.openings || []).forEach(addOp);
      const addOpBtn = el("button", { type: "button", className: "btn btn--ghost", textContent: "Add a door or window" });
      addOpBtn.addEventListener("click", () => addOp({}));
      opBox.append(el("p", { className: "room-layout__hint", textContent: "Stand inside the room facing that wall: its left end is on your left." }), opTable, addOpBtn);

      // furniture
      const itRows = [];
      const itBox = el("fieldset", { className: "room-layout__items" }, el("legend", { textContent: "Furniture" }));
      const dl = el("datalist", { id: "roomLayoutSizes" });
      (st.sizes || []).forEach(s => dl.append(el("option", { value: s.name })));
      const itTable = el("div", { className: "room-layout__rows" });
      const addIt = (it) => {
        it = it || {};
        const nm = el("input", { type: "text", value: it.name || "", "aria-label": "Name", placeholder: "the sofa", autocomplete: "off" });
        nm.setAttribute("list", dl.id);
        const kind = pick(Object.fromEntries((st.kinds || []).map(k => [k, k])), it.kind || "furniture", "Kind");
        const fl = txt(it.from_left !== undefined ? m(it.from_left) : "", "From the left wall", "1 m");
        const fb = txt(it.from_back !== undefined ? m(it.from_back) : "", "From the back wall", "0");
        const faces = pick(Object.fromEntries((st.faces || []).map(f => [f, "Faces " + FACE_WORDS[f]])), it.faces || "front", "Faces");
        const own = it.size || {};
        const shown = it.shown || {};
        const sz = ["w", "d", "h"].map(a => txt(own[a] ? m(own[a]) : "", { w: "Width", d: "Depth", h: "Height" }[a], shown[a] ? m(shown[a]) : ""));
        const from = el("small", { textContent: it.size_from === "sizes" ? "Size from the Sizes table" : it.size_from === "typical" ? "A typical size (type one, or set it in the Sizes table)" : it.size_from === "layout" ? "Size typed here" : "" });
        const rm = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove", "aria-label": "Remove this piece of furniture" });
        const row = el("div", { className: "room-layout__row" }, field("Name", nm), kind, field("From the left wall", fl), field("From the back wall", fb),
          faces, field("Width", sz[0]), field("Depth", sz[1]), field("Height", sz[2]), from, rm);
        const rec = { row, get: () => {
          const o = { name: nm.value, kind: kind.value, from_left: fl.value, from_back: fb.value, faces: faces.value };
          if (sz.some(i => i.value.trim())) o.size = { w: sz[0].value, d: sz[1].value, h: sz[2].value };
          return o;
        } };
        rm.addEventListener("click", () => { row.remove(); itRows.splice(itRows.indexOf(rec), 1); });
        itRows.push(rec); itTable.append(row);
      };
      (lay.items || []).forEach(addIt);
      const addItBtn = el("button", { type: "button", className: "btn btn--ghost", textContent: "Add a piece of furniture" });
      addItBtn.addEventListener("click", () => addIt({}));
      itBox.append(el("p", { className: "room-layout__hint", textContent: "Measure from the left wall and from the back wall to the "
        + "nearest edge of the piece. Its size comes from the Sizes table (Step 08) unless you type one here; leave a size empty to keep the table's." }),
        dl, itTable, addItBtn);

      // save and build
      const save = el("button", { type: "button", className: "btn btn--secondary", textContent: "Save the layout" });
      const gather = () => ({ action: "save", room: { w: rw.value, d: rd.value, h: rh.value },
        openings: opRows.map(r => r.get()), items: itRows.map(r => r.get()) });
      save.addEventListener("click", () => run(gather(), "Layout saved."));
      const build = el("button", { type: "button", className: "btn btn--primary", textContent: "Save and build 3D" });
      build.disabled = !!st.working;
      build.addEventListener("click", async () => {
        say.textContent = "Saving…";
        say.classList.remove("is-error");
        try { st = await api(gather()); } catch (e) { say.textContent = "Not saved: " + (e.message || e); say.classList.add("is-error"); markEmpty(); return; }
        run({ action: "build" });
      });
      const acts = el("div", { className: "room-layout__acts" }, save, build);

      // what was built
      const b = st.built || {};
      const shown = el("section", { className: "room-layout__built" }, el("h3", { textContent: "Built in Blender" }));
      if (b.plan || b.view) {
        if (b.stale) shown.append(el("p", { className: "room-layout__hint", textContent: "The layout changed since this was built: build it again." }));
        const pics = el("div", { className: "room-layout__pics" });
        if (b.plan) pics.append(el("figure", {}, el("img", { src: b.plan, alt: `${name} seen from above`, loading: "lazy" }), el("figcaption", { textContent: "From above (the front wall at the bottom)" })));
        if (b.view) pics.append(el("figure", {}, el("img", { src: b.view, alt: `${name} seen from the front wall`, loading: "lazy" }), el("figcaption", { textContent: "From the front wall, at eye height" })));
        shown.append(pics);
        if (b.glb) shown.append(el("p", {}, el("a", { href: b.glb, textContent: "Download the 3D model (room.glb, true metres)" })));
        const openB = el("button", { type: "button", className: "btn btn--secondary", textContent: "Open in Blender" });
        openB.title = "Open Blender's window with this set as built (room.blend), to look round it or change it";
        openB.addEventListener("click", () => openIn({}, "Blender is opening in its own window."));
        shown.append(openB);
      } else shown.append(el("p", { className: "room-layout__hint", textContent: "Nothing built yet. Save the room, then Save and build 3D." }));

      // import
      const imp = el("fieldset", { className: "room-layout__import" }, el("legend", { textContent: "Or import a model or a floor plan" }));
      const file = el("input", { type: "file", accept: (st.model_exts || []).join(","), "aria-label": "Model or floor plan file" });
      const impSay = el("div", { className: "room-layout__impsay" });
      const page = el("input", { type: "number", min: 1, step: 1, value: 1, className: "room-layout__num", "aria-label": "Page of a PDF" });
      imp.append(el("p", { className: "room-layout__hint", textContent: "OBJ, FBX, glTF/GLB, STL or PLY models; or a floor plan as an "
        + "SVG, a JPG, WebP or PNG picture, or a PDF (the top of the drawing is the back wall). A picture's dark lines become "
        + "the walls; a PDF from a drawing program keeps its exact lines. DXF and IFC files need free Blender add-ons that are not installed yet." }),
        file, field("Page of a PDF", page), impSay);
      file.addEventListener("change", async () => {
        const f = file.files && file.files[0];
        if (!f) return;
        impSay.textContent = `Uploading ${f.name}…`;
        try {
          const up = await post(`/api/set3d_upload?project=${encodeURIComponent(slug)}&set=${encodeURIComponent(name)}&filename=${encodeURIComponent(f.name)}`, null, f);
          impSay.textContent = /\.(jpe?g|webp|png|pdf)$/i.test(up.file) ? "Making the plan's lines, then Blender reads them…" : "Blender is reading it…";
          const ms = await api({ action: "measure", file: up.file, page: page.value });
          impSay.textContent = "";
          if (ms.converted) impSay.append(el("p", { className: "room-layout__hint", textContent: ms.converted.how === "vector"
            ? `The PDF's own lines were kept (${ms.converted.paths} lines and shapes).`
            : `The plan was traced from the picture (${ms.converted.paths} wall shape${ms.converted.paths === 1 ? "" : "s"}; small marks and letters left out).` }));
          impSay.append(scaleForm(ms.measure));
        } catch (e) { impSay.textContent = "Could not import it: " + (e.message || e); }
      });

      const clear = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove this set's layout" });
      clear.addEventListener("click", () => { if (confirm(`Remove ${name}'s room layout, its imported files and what was built from them?`)) run({ action: "clear" }, "Layout removed."); });

      body.append(roomBox);
      if (!model) body.append(opBox);
      body.append(itBox, acts, shown, imp, clear);
    }

    // how an imported file becomes true size: its own units, a unit picked, or its real width
    function scaleForm(ms) {
      const raw = ms.raw || {};
      const wrap = el("div", { className: "room-layout__scale" });
      wrap.append(el("p", { textContent: `${ms.file} reads ${+raw.w.toFixed(3)} × ${+raw.d.toFixed(3)} × ${+raw.h.toFixed(3)} in its own units (width × depth × height).` }));
      const units = { own: "As the file says (metres)", m: "metres", cm: "centimetres", mm: "millimetres", in: "inches", ft: "feet" };
      if (!ms.own_units) delete units.own;
      const unit = pick(units, ms.unit, "Its units");
      const width = el("input", { type: "text", placeholder: "or its real width, such as 8 m", "aria-label": "Its real width", className: "room-layout__len" });
      const height = el("input", { type: "text", placeholder: "2.6 m", "aria-label": "How tall the walls stand", className: "room-layout__len" });
      const out = el("p", { className: "room-layout__hint" });
      const K = { own: 1, m: 1, cm: 0.01, mm: 0.001, in: 0.0254, ft: 0.3048 };
      const show = () => {
        if (ms.plan || width.value.trim()) { out.textContent = "The size follows the width you type."; return; }
        const k = K[unit.value] || 1;
        out.textContent = `At that unit the set is ${m(raw.w * k)} wide, ${m(raw.d * k)} deep and ${m(raw.h * k)} tall.`;
      };
      unit.addEventListener("change", show); width.addEventListener("input", show); show();
      if (!ms.plan) wrap.append(field("Its units", unit));
      wrap.append(field(ms.plan ? "The drawn plan's real width" : "Or its real width", width));
      if (ms.plan) wrap.append(field("How tall the walls stand", height));
      const go = el("button", { type: "button", className: "btn btn--primary", textContent: "Use this model and build 3D" });
      go.addEventListener("click", () => run({ action: "import", file: ms.file, unit: ms.plan ? "" : unit.value, width: width.value, height: height.value }));
      wrap.append(out, go);
      if (ms.plan) {
        const openB = el("button", { type: "button", className: "btn btn--secondary", textContent: "Open this plan in Blender" });
        openB.title = "Open Blender's window with the plan in it, scaled to the width typed, its walls as tall as typed";
        openB.addEventListener("click", () => openIn({ file: ms.file, width: width.value, height: height.value },
          "Blender is opening in its own window with the plan (saved beside it as a .blend)."));
        wrap.append(openB);
      }
      return wrap;
    }

    say.textContent = "Loading…";
    try { st = await api({}); say.textContent = ""; draw(); if (st.working) follow(); }
    catch (e) { say.textContent = "Could not load the layout: " + (e.message || e); }
  }

  document.addEventListener("click", (e) => {
    const b = e.target && e.target.closest ? e.target.closest(".v2-room-layout") : null;
    if (b && b.dataset.set) open(b.dataset.set);
  });
  return { open };
})();
