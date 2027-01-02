"use strict";
/* Step 13's Room layout (scripts/set3d.py, POST /api/v2_set3d, upload POST /api/set3d_upload).
   A set's room in true size: its width, depth and height, its doors and windows, and where the furniture stands;
   or a model the user imports (OBJ, FBX, glTF, STL, PLY, or an SVG floor plan). Blender builds it and shows it from
   above and from the front wall. Every length is typed in any unit ("3.5 m", "11 ft 6 in"); only one exact number.
   Then the set's picture: points of the room clicked on it fit Blender's camera to it (scripts/set3d_finish.py), and
   the 3D views are drawn in the picture's look (Qwen-Image-Edit) and listed on the set's card. */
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
  // lengths are shown in Studio's units (units.js); a box filled from a stored length gives it back exactly unless changed
  const m = (v) => (v || v === 0) && v !== "" ? window.StudioUnits.len(v) : "";
  const val = (i) => window.StudioUnits.read(i);
  const EX = { "5 m": "16 ft", "4 m": "13 ft", "2.6 m": "8 ft 6 in", "1 m": "3 ft", "0.9 m": "3 ft", "2.1 m": "6 ft 10 in", "3.5 m": "11 ft 6 in" };
  const ex = (p) => EX[p] ? window.StudioUnits.example(p, EX[p]) : p;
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
    await window.StudioUnits.ready();
    // switching units rewrites the boxes not changed since they were filled; what the user typed stays as typed
    const unitPick = window.StudioUnits.picker(() => window.StudioUnits.refresh(body));
    dlg.append(h, intro, unitPick, body, el("div", { className: "room-layout__buttons" }, say, close));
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
    // what a background job is called while it runs, when it is done, and when it fails
    const JOBS = {
      build: ["Blender is building the set", "Built. Check the plan and the view below.", "Blender could not build it: "],
      import: ["Blender is building the set", "Built. Check the plan and the view below.", "Blender could not build it: "],
      fit: ["Blender is drawing the 3D room's edges over the picture", "Camera fitted. Check that the red edges lie on the room's edges in the picture.",
        "The camera was fitted, but its check picture was not drawn: "],
      finish: ["Drawing the views", "The views are drawn. They are on the set's card, for Step 18's shots.", "The views were not all drawn: "],
    };
    async function follow() {
      const t0 = Date.now();
      for (;;) {
        const job = JOBS[st.work_what] || JOBS.build;
        say.classList.remove("is-error");
        say.textContent = `${st.work_now || job[0]} (${Math.round((Date.now() - t0) / 1000)} s so far)…`;
        await new Promise(res => setTimeout(res, 2000));
        if (!dlg.open) return;
        try { st = await api({}); } catch (e) { say.textContent = "Could not ask how it goes: " + (e.message || e); return; }
        if (!st.working) {
          const done = JOBS[st.work_what] || JOBS.build;
          say.textContent = st.work_error ? done[2] + st.work_error : done[1];
          say.classList.toggle("is-error", !!st.work_error);
          draw();
          return;
        }
      }
    }
    let clicks = null;          // the points clicked on the set's picture: [{corner, x, y}] (x, y: parts of its width, height)

    const field = (label, input) => el("label", { className: "room-layout__field" }, el("span", { textContent: label }), input);
    // an example is shown as "such as 5 m" (grey, slanted), so an empty box never looks filled in
    const txt = (value, label, ph) => el("input", { type: "text", value: value ?? "", "aria-label": label,
      placeholder: ph ? (/^such as|^or /.test(ph) ? ph : "such as " + ph) : "", spellcheck: false, autocomplete: "off", className: "room-layout__len" });
    // a length box filled from a stored length in metres ("" for none)
    const box = (metres, label, ph) => {
      const i = txt("", label, ex(ph));
      if (metres !== "" && metres !== undefined && metres !== null) window.StudioUnits.fill(i, metres);
      return i;
    };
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
      const rw = box(room.w ? room.w : "", "Room width", "5 m"), rd = box(room.d ? room.d : "", "Room depth", "4 m"),
        rh = box(room.h ? room.h : "", "Room height", "2.6 m");
      if (model && !isPlan) [rw, rd, rh].forEach(i => { i.disabled = true; i.title = "The imported model's size"; });
      if (isPlan) [rw, rd].forEach(i => { i.disabled = true; i.title = "The floor plan's size"; });
      const roomBox = el("fieldset", { className: "room-layout__room" }, el("legend", { textContent: "The room (inside)" }),
        field("Width", rw), field("Depth", rd), field(isPlan ? "Wall height" : "Height", rh));
      // the ceiling: flat, or vaulted (two slopes from the walls' tops up to a ridge)
      const ceil = lay.ceiling || {};
      const cShape = pick({ flat: "Flat", vaulted: "Vaulted (sloping up to a ridge)" }, ceil.shape || "flat", "Ceiling");
      const cPeak = box(ceil.peak ? ceil.peak : "", "Height at the ridge", "4 m");
      cPeak.title = "The length from the floor up to the ceiling's highest line (the ridge); the walls' height is the Height above";
      const cRidge = pick(st.ridges || { left_right: "from the left wall to the right wall", front_back: "from the front wall to the back wall" },
        ceil.ridge || "left_right", "The ridge runs");
      const cMore = el("span", { className: "room-layout__ceil" }, field("Height at the ridge", cPeak), field("The ridge runs", cRidge));
      const showCeil = () => { cMore.hidden = cShape.value !== "vaulted"; };
      cShape.addEventListener("change", showCeil);
      showCeil();
      if (!model) roomBox.append(field("Ceiling", cShape), cMore);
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
        const fl = box(o.from_left !== undefined ? o.from_left : "", "Length from the wall's left end", "1 m");
        const w = box(o.width ? o.width : "", "Width", "0.9 m");
        const hh = box(o.height ? o.height : "", "Height", "2.1 m");
        const sill = box(o.sill ? o.sill : "", "Sill (window: length from the floor up to its bottom edge)", "0.9 m");
        const rm = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove", "aria-label": "Remove this door or window" });
        const row = el("div", { className: "room-layout__row" }, kind, wall, field("Length from the wall's left end", fl), field("Width", w),
          field("Height", hh), field("Sill", sill), rm);
        const rec = { row, get: () => ({ kind: kind.value, wall: wall.value, from_left: val(fl), width: val(w), height: val(hh), sill: val(sill) }) };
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
        const fl = box(it.from_left !== undefined ? it.from_left : "", "Length from the left wall", "1 m");
        const fb = box(it.from_back !== undefined ? it.from_back : "", "Length from the back wall", "0");
        const faces = pick(Object.fromEntries((st.faces || []).map(f => [f, "Faces " + FACE_WORDS[f]])), it.faces || "front", "Faces");
        const own = it.size || {};
        const shown = it.shown || {};
        const sz = ["w", "d", "h"].map(a => box(own[a] ? own[a] : "", { w: "Width", d: "Depth", h: "Height" }[a], shown[a] ? m(shown[a]) : ""));
        const up = box(it.above ? it.above : "", "Length from the floor up to its bottom", "0");
        const from = el("small", { textContent: it.size_from === "sizes" ? "Size from the Sizes table" : it.size_from === "typical" ? "A typical size (type one, or set it in the Sizes table)" : it.size_from === "layout" ? "Size typed here" : "" });
        const rm = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove", "aria-label": "Remove this piece of furniture" });
        const keep = el("button", { type: "button", className: "btn btn--ghost", textContent: "Keep as a helper" });
        keep.title = "Keep this piece (its name, kind, size and length above the floor) as a helper, for every project";
        const row = el("div", { className: "room-layout__row" }, field("Name", nm), kind, field("Length from the left wall", fl), field("Length from the back wall", fb),
          faces, field("Width", sz[0]), field("Depth", sz[1]), field("Height", sz[2]), field("Length above the floor", up), from, keep, rm);
        const rec = { row, first: fl, get: () => {
          const o = { name: nm.value, kind: kind.value, from_left: val(fl), from_back: val(fb), faces: faces.value, above: val(up) };
          if (sz.some(i => i.value.trim())) o.size = { w: val(sz[0]), d: val(sz[1]), h: val(sz[2]) };
          return o;
        } };
        keep.addEventListener("click", async () => {
          const o = rec.get();
          const size = o.size || { w: shown.w ? `${shown.w} m` : "", d: shown.d ? `${shown.d} m` : "", h: shown.h ? `${shown.h} m` : "" };
          say.classList.remove("is-error");
          try { st = Object.assign(st, await api({ action: "helper_keep", item: { name: o.name, kind: o.kind, size, above: o.above } }));
            say.textContent = st.note; drawHelpers(); }
          catch (e) { say.textContent = "Not kept: " + (e.message || e); say.classList.add("is-error"); }
        });
        rm.addEventListener("click", () => { row.remove(); itRows.splice(itRows.indexOf(rec), 1); });
        itRows.push(rec); itTable.append(row);
        return rec;
      };
      // helpers: common pieces at standard sizes, by room; one click adds the row, then the user says where it stands
      const helperBox = el("div", { className: "room-layout__helpers" });
      const drawHelpers = () => {
        helperBox.textContent = "";
        helperBox.append(el("p", { className: "room-layout__hint", textContent: "Add common furniture: open a group and click a piece. "
          + "It is added at a standard size you can change; then type the lengths from the left wall and the back wall. Keep as a helper on any piece adds your own." }));
        Object.entries(st.helpers || {}).forEach(([group, list]) => {
          const g = el("details", { className: "room-layout__helpgroup" }, el("summary", { textContent: `${group} (${list.length})` }));
          const chips = el("div", { className: "room-layout__chips" });
          list.forEach(hp => {
            const b = el("button", { type: "button", className: "btn btn--ghost room-layout__chip", textContent: hp.name });
            b.title = `${m(hp.w)} wide, ${m(hp.d)} deep, ${m(hp.h)} tall` + (hp.ceiling ? ", hanging from the ceiling" : hp.above ? `, its bottom ${m(hp.above)} above the floor` : "");
            b.addEventListener("click", () => {
              const roomH = metres(val(rh)) || parseFloat(room.h) || 0;     // the height as typed, else as saved
              let above = hp.above || 0;
              if (hp.ceiling) above = roomH ? Math.max(0, roomH - hp.h - (hp.drop || 0)) : "";
              const rec = addIt({ name: hp.name, kind: hp.kind || "furniture", size: { w: hp.w, d: hp.d, h: hp.h }, above, size_from: "layout" });
              rec.first.focus();
              say.classList.remove("is-error");
              say.textContent = `Added ${hp.name}: type its length from the left wall and from the back wall, then Save.`
                + (hp.ceiling && !roomH ? " Save the room's height first, so it can hang from the ceiling." : "");
            });
            chips.append(b);
            if (group === "Mine") {
              const x = el("button", { type: "button", className: "btn btn--ghost room-layout__chipx", textContent: "×", "aria-label": `Take the helper ${hp.name} away` });
              x.addEventListener("click", async () => {
                try { st = Object.assign(st, await api({ action: "helper_drop", helper: hp.name })); say.textContent = st.note; drawHelpers(); }
                catch (e) { say.textContent = "Not taken away: " + (e.message || e); }
              });
              chips.append(x);
            }
          });
          g.append(chips);
          helperBox.append(g);
        });
      };
      drawHelpers();
      (lay.items || []).forEach(addIt);
      const addItBtn = el("button", { type: "button", className: "btn btn--ghost", textContent: "Add a piece of furniture" });
      addItBtn.addEventListener("click", () => addIt({}));
      itBox.append(el("p", { className: "room-layout__hint", textContent: "Measure the length from the left wall and from the back wall to the "
        + "nearest edge of the piece. Its size comes from the Sizes table (Step 08) unless you type one here; leave a size empty to keep the table's." }),
        dl, helperBox, itTable, addItBtn);

      // an open-plan room: this set is its own room, or an area of another set's room
      const sh = st.shared || {};
      const hosts = Object.fromEntries([["", "Its own room (measured below)"],
        ...[...new Set([...(sh.others || []), ...(sh.part_of ? [sh.part_of] : [])])].map(n => [n, `Part of ${n}'s room (one open-plan room)`])]);
      const roomOf = pick(hosts, sh.part_of || "", "Which room this set is in");
      if ((sh.parts || []).length) roomOf.disabled = true;
      const ar = sh.area || {};
      const aFl = box(ar.from_left !== undefined ? ar.from_left : "", "Length from the room's left wall to the area", "0"),
        aFb = box(ar.from_back !== undefined ? ar.from_back : "", "Length from the room's back wall to the area", "0"),
        aW = box(ar.w ? ar.w : "", "Width of the area (a length)", "4 m"), aD = box(ar.d ? ar.d : "", "Depth of the area (a length)", "3.5 m");
      const areaLabel = el("p", { className: "room-layout__hint" });
      const sharedHint = el("p", { className: "room-layout__hint" });
      const goHost = el("button", { type: "button", className: "btn btn--secondary" });
      goHost.addEventListener("click", () => { const host = roomOf.value; dlg.close(); open(host); });
      // folded away unless this set uses it: a single room (a bedroom) never needs it
      const sharedBox = el("details", { className: "room-layout__shared" },
        el("summary", { textContent: "Open-plan room: is this set part of a bigger room with no walls between? (a kitchen, dining room "
          + "and living room in one) Leave this closed for a single room such as a bedroom." }),
        el("p", { className: "room-layout__hint", textContent: "Measure the whole open room once, in one of its sets, and make the others "
          + "part of it. Each set then has its own area of the room: its cameras stand in and look at that area, and a view that looks "
          + "across into another set's area is drawn with that set's picture." }),
        field("This set's room", roomOf), sharedHint, goHost, areaLabel,
        el("div", { className: "room-layout__row" }, field("Length from the left wall to the area", aFl), field("Length from the back wall to the area", aFb),
          field("Width of the area", aW), field("Depth of the area", aD)));
      sharedBox.open = !!(sh.part_of || (sh.parts || []).length || sh.area || sh.missing);
      if ((sh.parts || []).length) sharedHint.textContent = `${sh.parts.join(", ")} ${sh.parts.length === 1 ? "is a part" : "are parts"} of this room: `
        + "their areas are outlined on the plan once it is built.";
      if (sh.missing) sharedHint.textContent = `${sh.missing} has no room layout any more: measure its room again, or make this set its own room.`;
      const showRoom = () => {                       // called once every part below is made
        const host = roomOf.value;
        [roomBox, opBox, itBox, imp].forEach(x => { x.hidden = !!host; });
        goHost.hidden = !host;
        goHost.textContent = host ? `Open ${host}'s Room layout` : "";
        if (host && !sh.missing) sharedHint.textContent = `The room, its doors, windows and furniture are measured in ${host}'s Room layout.`;
        areaLabel.textContent = host ? "This set's area of the room, given as four lengths: from the room's left wall and from its back wall to the area's "
          + "nearest edges, then the area's width and depth (the room is "
          + (sh.part_of === host && sh.room && sh.room.w ? `${m(sh.room.w)} wide and ${m(sh.room.d)} deep).` : "as measured there).")
          : "Only for an open-plan room: this set's own area of it, as four lengths (as above). Leave them empty when the set is the whole room.";
      };
      roomOf.addEventListener("change", showRoom);

      // save and build
      const save = el("button", { type: "button", className: "btn btn--secondary", textContent: "Save the layout" });
      const area = () => ({ from_left: val(aFl), from_back: val(aFb), w: val(aW), d: val(aD) });
      const gather = () => roomOf.value ? { action: "save", part_of: roomOf.value, area: area() }
        : { action: "save", room: { w: val(rw), d: val(rd), h: val(rh) }, ceiling: { shape: cShape.value, peak: val(cPeak), ridge: cRidge.value }, openings: opRows.map(r => r.get()), items: itRows.map(r => r.get()), area: area() };
      const meant = () => !(roomOf.value && lay.room) || confirm(`${name} becomes part of ${roomOf.value}'s room: its own room, doors, `
        + "windows and furniture measured here are let go. Go on?");
      save.addEventListener("click", () => { if (meant()) run(gather(), "Layout saved."); });
      const build = el("button", { type: "button", className: "btn btn--primary", textContent: "Save and build 3D" });
      build.disabled = !!st.working;
      build.addEventListener("click", async () => {
        if (!meant()) return;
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

      const match = matchPart();

      const clear = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove this set's layout" });
      clear.addEventListener("click", () => { if (confirm(`Remove ${name}'s room layout, its imported files and what was built from them?`)) run({ action: "clear" }, "Layout removed."); });

      body.append(guide(), sharedBox, roomBox);
      if (!model) body.append(opBox);
      body.append(itBox, acts, shown, match, imp, clear);
      showRoom();
    }

    // a typed length in metres (3.5 m, 350 cm, 11 ft 6 in, a bare number is metres); 0 when it cannot be read
    function metres(text) {
      const t = String(text || "").trim().toLowerCase();
      if (/^\d+(\.\d+)?$/.test(t)) return parseFloat(t);
      const units = { mm: 0.001, cm: 0.01, m: 1, ft: 0.3048, "'": 0.3048, in: 0.0254, '"': 0.0254 };
      const re = /(\d+(?:\.\d+)?)\s*(mm|cm|m|ft|'|in|")/g;
      let total = 0, used = "", g;
      while ((g = re.exec(t))) { total += parseFloat(g[1]) * units[g[2]]; used += g[0]; }
      return used.replace(/\s/g, "") === t.replace(/\s/g, "") ? total : 0;
    }

    // the steps, on the page: one section for each kind of set, each closed until the user opens it
    function guide() {
      const section = (title, items) => el("details", { className: "room-layout__guide" }, el("summary", { textContent: title }),
        el("ol", {}, ...items.map(t => el("li", { textContent: t }))));
      const ways = "Picture the room from above: the back wall is at the top, the front wall (where the camera usually stands) at the "
        + "bottom, the left wall on the left. Every length is one exact number in any unit (3.5 m, 350 cm, 11 ft 6 in); against a wall is 0.";
      return el("div", { className: "room-layout__guides" },
        section("How to: a single room (a bedroom, an office, a bathroom)", [ways,
          "The room (inside): type its width (left wall to right wall), depth (front wall to back wall) and height (floor to ceiling; "
            + "for a vaulted ceiling, floor to the top of the walls). For a vaulted ceiling, pick Vaulted, type the height at the ridge "
            + "(floor to the ceiling's highest line) and pick which way the ridge runs. "
            + "If the Sizes table (Step 08) has the room, its size is filled in for you. Leave Open-plan room closed.",
          "Doors and windows: Add a door or window for each one. Pick its wall, then stand inside the room facing that wall and measure "
            + "the length from the wall's left end to the opening's left edge; then its width and height. A window also has its sill: "
            + "the length from the floor up to its bottom edge.",
          "Furniture: Add a piece of furniture for each bed, wardrobe, desk, chair and so on. Measure the length from the left wall and "
            + "from the back wall to the piece's nearest edges, and say which way it faces. For a piece that does not stand on the "
            + "floor (wall cabinets, a hanging light), give the length from the floor up to its bottom. Its size comes from the Sizes table, or type one.",
          "Press Save and build 3D. Check the picture from above (is everything where it is in the room?) and the view from the front wall.",
          "Match the set's picture: pick a point in the list (a corner of the room, of a door or window, or of a piece of furniture) and "
            + "click where it is on the set's picture; do this for at least 4 points, then Fit the camera. The red lines should lie on "
            + "the room's edges in the picture.",
          "Press Draw the views: each camera place of the room is drawn in the set picture's look and put on the set's card, for Step 18.",
        ]),
        section("How to: one open room shared by several sets (a kitchen, a dining room and a living room with no walls between)", [ways,
          "In one of them (say the living room) measure the whole open room as for a single room: its size, every door and window, and "
            + "all the furniture of every area. Open Open-plan room and type that set's own area, then Save and build 3D.",
          "In each of the others, open Open-plan room, pick \"Part of <that set>'s room\" and type the four lengths of its area: the length from "
            + "the room's left wall and from its back wall to the area's nearest edges, then its width and depth. Save and build 3D: the plan outlines every area.",
          "In each set, match its own picture and Draw the views. Views looking into another set's area are drawn with that set's picture.",
        ]),
        section("How to: from a model or a floor plan", [
          "Under Or import a model or a floor plan, choose the file: an OBJ, FBX, glTF/GLB, STL or PLY model, or a plan as an SVG, "
            + "a JPG, WebP or PNG picture, or a PDF.",
          "Say its units or type its real width (and, for a plan, how tall the walls stand), then Use this model and build 3D.",
          "Furniture can still be added on top of it; then match the set's picture and Draw the views as for a single room.",
        ]));
    }

    // the set's picture: points clicked on it fit the camera; then the 3D views drawn in its look
    function matchPart() {
      const mt = st.match || {};
      const fit = mt.fit || {};
      const known = Object.fromEntries((mt.points || []).map(p => [p.key, p.words]));
      if (clicks === null) clicks = (fit.points || []).filter(p => known[p.corner]).map(p => ({ corner: p.corner, x: p.x, y: p.y }));
      clicks = clicks.filter(p => known[p.corner]);
      const part = el("section", { className: "room-layout__match" }, el("h3", { textContent: "Match the set's picture" }));
      if (!mt.picture) {
        part.append(el("p", { className: "room-layout__hint", textContent: "This set has no picture yet. Make it on the set's card first: "
          + "the picture gives the 3D room its camera and its look." }));
        return part;
      }
      if (!(mt.points || []).length) {
        part.append(el("p", { className: "room-layout__hint", textContent: "Save the room's size first: the camera is fitted to it." }));
        return part;
      }
      part.append(el("p", { className: "room-layout__hint", textContent: `Pick a point in the list, then click exactly where it is in the picture. `
        + `Click at least ${mt.min_points || 4} points, spread over the picture and not all in a row: corners of the room, of its doors and `
        + "windows, and of its furniture all count. After each click the next point in the list is picked for you." }));
      const which = el("select", { "aria-label": "The point to click next", className: "room-layout__which" });
      (mt.points || []).forEach(p => which.append(el("option", { value: p.key, textContent: p.words })));
      const stage = el("div", { className: "room-layout__stage" });
      const img = el("img", { src: mt.picture, alt: `The set's picture of ${name}: click the point picked in the list`, draggable: false });
      stage.append(img);
      const list = el("ol", { className: "room-layout__clicks" });
      const fitB = el("button", { type: "button", className: "btn btn--primary", textContent: "Fit the camera" });
      const forget = el("button", { type: "button", className: "btn btn--ghost", textContent: "Clear the clicks" });
      const mark = () => {
        stage.querySelectorAll(".room-layout__dot").forEach(d => d.remove());
        list.textContent = "";
        clicks.forEach((p, i) => {
          const dot = el("span", { className: "room-layout__dot", textContent: String(i + 1), title: known[p.corner] });
          dot.style.left = `${p.x * 100}%`; dot.style.top = `${p.y * 100}%`;
          stage.append(dot);
          const rm = el("button", { type: "button", className: "btn btn--ghost", textContent: "Remove", "aria-label": `Remove click ${i + 1}` });
          rm.addEventListener("click", () => { clicks.splice(i, 1); mark(); });
          list.append(el("li", {}, el("span", { textContent: known[p.corner] }), rm));
        });
        fitB.disabled = clicks.length < (mt.min_points || 4) || !!st.working;
        fitB.title = fitB.disabled && !st.working ? `Click at least ${mt.min_points || 4} points first (${clicks.length} so far)` : "";
        forget.hidden = !clicks.length && !fit.camera;
      };
      img.addEventListener("click", (e) => {
        const r = img.getBoundingClientRect();
        const p = { corner: which.value, x: +((e.clientX - r.left) / r.width).toFixed(5), y: +((e.clientY - r.top) / r.height).toFixed(5) };
        const at = clicks.findIndex(c => c.corner === p.corner);
        if (at >= 0) clicks[at] = p; else clicks.push(p);
        const used = new Set(clicks.map(c => c.corner));
        const next = [...which.options].find((o, i) => i > which.selectedIndex && !used.has(o.value));
        if (next) which.value = next.value;
        say.classList.remove("is-error");
        say.textContent = `Clicked: ${known[p.corner]}.`;
        mark();
      });
      fitB.addEventListener("click", () => run({ action: "fit", points: clicks }));
      forget.addEventListener("click", () => {
        clicks = [];
        if (fit.camera) run({ action: "fit_clear" }, "The fitted camera was cleared."); else mark();
      });
      part.append(field("The point to click next", which), stage, list, el("div", { className: "room-layout__acts" }, fitB, forget));
      if (fit.stale && fit.camera) part.append(el("p", { className: "room-layout__hint", textContent: "The picture or the layout changed since "
        + "the camera was fitted: fit it again." }));
      if (fit.check) {
        part.append(el("figure", {}, el("img", { src: fit.check, alt: "The 3D room's edges in red over the set's picture", loading: "lazy" }),
          el("figcaption", { textContent: `The 3D room's edges (red) seen from the fitted camera (a ${fit.camera.lens} mm lens), over the picture. `
            + "They should lie on the room's edges; if they do not, check which point each click is, and the sizes in the layout." })));
      }
      mark();

      part.append(el("h3", { textContent: "Draw the 3D views in the picture's look" }), el("p", { className: "room-layout__hint", textContent:
        "Blender gives each view the room's exact shape; Qwen-Image-Edit (ComfyUI) draws it with the materials, colours and light of the "
        + "set's picture. The views are the 3D camera places (wide, reverse, corner, over the shoulder, from above); in an open-plan room "
        + "one looking across into each other set's area, drawn with that set's picture; and, with the camera fitted, the picture's "
        + "camera turned 45° left and right and moved closer. About half a minute a view; the first waits for the "
        + "model to load. They go on the set's card, where Step 18's shots can use them." }));
      const drawB = el("button", { type: "button", className: "btn btn--primary", textContent: (mt.drawn || []).length ? "Draw the views again" : "Draw the views" });
      drawB.disabled = !!st.working;
      drawB.addEventListener("click", () => run({ action: "finish" }, ""));
      part.append(drawB);
      if ((mt.drawn || []).length) {
        const pics = el("div", { className: "room-layout__pics" });
        mt.drawn.forEach(v => pics.append(el("figure", {}, el("img", { src: v.url, alt: `${name}: ${v.label}`, loading: "lazy" }),
          el("figcaption", { textContent: v.label.replace(/^3D /, "") + (v.old ? " (drawn from an older picture)" : "") }))));
        part.append(pics);
      }
      return part;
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
