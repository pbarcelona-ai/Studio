"use strict";
/* The size guide's two windows (scripts/studio_app/size_guide.py):
   - Step 13, Set scale: marks of known height on a set's picture, and the strip of free floor people stand on;
   - Step 18, Size guide: the shot's cast in the set's picture at their true sizes, to drag to another place.
   Sizes are worked out here as on the server: height * (foot - horizon) / camera height. */
window.V2SizeGuide = (() => {
  const CAMERA_M = 1.5, SEATED = 0.62, LYING = 0.35;             // the same numbers as size_guide.py
  const THINGS = [["Door", 6, 8], ["Sofa or armchair (top of the back)", 2, 9], ["Dining table", 2, 6], ["Kitchen counter", 3, 0],
    ["Dining chair (top of the back)", 3, 0], ["Coffee table or ottoman", 1, 5], ["Something else", 3, 0]];
  const clamp = (v) => Math.min(1, Math.max(0, v));

  function solve(marks) {
    const rows = marks.filter(m => m.foot - m.top > 0.01 && m.height_m > 0).map(m => [m.foot, (m.foot - m.top) / m.height_m]);
    if (!rows.length) return null;
    const my = rows.reduce((a, r) => a + r[0], 0) / rows.length, ms = rows.reduce((a, r) => a + r[1], 0) / rows.length;
    const spread = rows.reduce((a, r) => a + (r[0] - my) ** 2, 0);
    if (rows.length === 1 || spread < 0.0009) return { horizon: my - ms * CAMERA_M, camera_m: CAMERA_M };
    const slope = rows.reduce((a, r) => a + (r[0] - my) * (r[1] - ms), 0) / spread;
    return slope > 0 ? { horizon: my - ms / slope, camera_m: 1 / slope } : null;
  }
  const share = (sc, foot, m) => Math.max(0, m * (foot - sc.horizon) / sc.camera_m);

  function el(tag, props, ...kids) {
    const n = Object.assign(document.createElement(tag), props || {});
    n.append(...kids);
    return n;
  }

  // a window with a picture to work on: {dlg, stage, side, say, buttons}
  function frame(title, intro, url) {
    const dlg = el("dialog", { className: "step-files-dialog size-guide" });
    const h = el("h2", { textContent: title, id: "sizeGuideTitle" });
    dlg.setAttribute("aria-labelledby", h.id);
    const img = el("img", { src: url + "?t=" + Date.now(), alt: "The set's picture", draggable: false });
    const stage = el("div", { className: "size-guide__stage" }, img);
    const side = el("div", { className: "size-guide__side" });
    const say = el("p", { className: "size-guide__say" });
    say.setAttribute("role", "status");
    const buttons = el("div", { className: "size-guide__buttons" });
    dlg.append(h, el("p", { textContent: intro }), stage, side, say, buttons);
    dlg.addEventListener("close", () => dlg.remove());
    document.body.appendChild(dlg);
    return { dlg, stage, side, say, buttons, img };
  }
  const button = (text, cls, fn) => { const b = el("button", { type: "button", className: "btn " + cls, textContent: text }); b.addEventListener("click", fn); return b; };

  // drag with the mouse, a finger or the arrow keys; `move(dx, dy)` in shares of the picture
  function draggable(node, stage, move) {
    node.tabIndex = 0;
    node.addEventListener("pointerdown", (e) => {
      e.preventDefault(); node.focus(); node.setPointerCapture(e.pointerId);
      let x = e.clientX, y = e.clientY;
      const go = (ev) => { const r = stage.getBoundingClientRect(); move((ev.clientX - x) / r.width, (ev.clientY - y) / r.height); x = ev.clientX; y = ev.clientY; };
      const stop = () => { node.removeEventListener("pointermove", go); node.removeEventListener("pointerup", stop); node.removeEventListener("pointercancel", stop); };
      node.addEventListener("pointermove", go); node.addEventListener("pointerup", stop); node.addEventListener("pointercancel", stop);
    });
    node.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!d) return;
      e.preventDefault(); const k = e.shiftKey ? 0.02 : 0.004; move(d[0] * k, d[1] * k);
    });
  }

  async function setScale({ project, name, view, label, callApi, done }) {
    const info = await callApi("/api/v2_set_scale", { project, name, view_id: view });
    const ui = frame(`Set scale: ${name}${label ? " · " + label : ""}`,
      "Drag each orange line so it runs from the floor to the top of something whose height you know. Mark one thing near the camera and one far away. Then drag the green strip to open floor where people can stand.", info.image_url);
    const marks = info.marks.length ? info.marks.map(m => ({ ...m })) : [
      { label: "Door", x: 0.35, foot: 0.6, top: 0.3, height_m: 2.032 }, { label: "Sofa or armchair (top of the back)", x: 0.75, foot: 0.9, top: 0.6, height_m: 0.838 }];
    const floor = info.floor.map(p => [...p]);
    const layer = el("div", { className: "size-guide__layer" });
    ui.stage.appendChild(layer);
    const cast = [{ name: "Adult", m: 1.7, height: "5 feet 7 inches" }, ...info.cast];
    const who = el("select", {});
    cast.forEach((c, i) => who.add(new Option(`${c.name} (${c.height})`, String(i))));
    const pick = info.cast.findIndex(c => c.m > 0.9);
    who.value = String(pick < 0 ? 0 : pick + 1);
    who.addEventListener("change", draw);

    function draw() {
      const focus = document.activeElement?.dataset?.h;
      layer.textContent = "";
      const handle = (key, x, y, cls, text, move) => {
        const n = el("button", { type: "button", className: "size-guide__dot " + cls, title: text });
        n.setAttribute("aria-label", text + " (arrow keys move it)");
        n.dataset.h = key; n.style.left = x * 100 + "%"; n.style.top = y * 100 + "%";
        layer.appendChild(n);
        draggable(n, ui.stage, (dx, dy) => { move(dx, dy); place(); });
        return n;
      };
      const paint = [];
      marks.forEach((m, i) => {
        const line = el("div", { className: "size-guide__line" }), tag = el("span", { className: "size-guide__tag", textContent: m.label.split(" (")[0] });
        layer.append(line, tag);
        const top = handle(`t${i}`, 0, 0, "", `Top of ${m.label}`, (dx, dy) => { m.x = clamp(m.x + dx); m.top = clamp(m.top + dy); });
        const foot = handle(`f${i}`, 0, 0, "", `Where ${m.label} touches the floor`, (dx, dy) => { m.x = clamp(m.x + dx); m.foot = clamp(m.foot + dy); });
        paint.push(() => {
          line.style.cssText = `left:${m.x * 100}%;top:${Math.min(m.top, m.foot) * 100}%;height:${Math.abs(m.foot - m.top) * 100}%`;
          tag.style.cssText = `left:${m.x * 100}%;top:${m.top * 100}%`;
          top.style.left = foot.style.left = m.x * 100 + "%"; top.style.top = m.top * 100 + "%"; foot.style.top = m.foot * 100 + "%";
        });
      });
      const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), strip = document.createElementNS(NS, "line");
      svg.setAttribute("class", "size-guide__floor"); svg.appendChild(strip); layer.prepend(svg);
      const ends = floor.map((p, i) => handle(`g${i}`, 0, 0, "size-guide__dot--floor", `${i ? "Right" : "Left"} end of the free floor`,
        (dx, dy) => { p[0] = clamp(p[0] + dx); p[1] = clamp(p[1] + dy); }));
      const people = floor.concat([[0, 0]]).map(() => { const g = el("div", { className: "size-guide__ghost" }); layer.prepend(g); return g; });
      paint.push(() => {
        ends.forEach((n, i) => { n.style.left = floor[i][0] * 100 + "%"; n.style.top = floor[i][1] * 100 + "%"; });
        [["x1", 0, 0], ["y1", 0, 1], ["x2", 1, 0], ["y2", 1, 1]].forEach(([k, a, b]) => strip.setAttribute(k, floor[a][b] * 100 + "%"));
        const sc = solve(marks), m = cast[Number(who.value)].m;
        const at = [floor[0], floor[1], [(floor[0][0] + floor[1][0]) / 2, (floor[0][1] + floor[1][1]) / 2]];
        people.forEach((g, i) => {
          const h = sc ? share(sc, at[i][1], m) : 0;
          g.style.cssText = `left:${at[i][0] * 100}%;top:${(at[i][1] - h) * 100}%;height:${h * 100}%`;
        });
        ui.say.textContent = sc ? `The grey figures show how tall ${cast[Number(who.value)].name} is on the floor strip. If they look wrong beside the furniture, check the lines and the heights.`
          : "The nearer thing has to come out bigger for its height. Check the lines and the heights.";
      });
      function place() { paint.forEach(f => f()); }
      place();
      if (focus) layer.querySelector(`[data-h="${focus}"]`)?.focus();
    }

    function rows() {
      ui.side.textContent = "";
      marks.forEach((m, i) => {
        const kind = el("select", {});
        kind.setAttribute("aria-label", `What mark ${i + 1} is`);
        THINGS.forEach(t => kind.add(new Option(t[0], t[0])));
        if (!THINGS.some(t => t[0] === m.label)) kind.add(new Option(m.label, m.label));
        kind.value = m.label;
        const inches = Math.round(m.height_m / 0.0254);
        const ft = el("input", { type: "number", min: 0, max: 60, value: Math.floor(inches / 12) }), inch = el("input", { type: "number", min: 0, max: 11, value: inches % 12 });
        ft.setAttribute("aria-label", `Feet of mark ${i + 1}`); inch.setAttribute("aria-label", `Inches of mark ${i + 1}`);
        const read = () => { m.height_m = ((Number(ft.value) || 0) * 12 + (Number(inch.value) || 0)) * 0.0254; draw(); };
        ft.addEventListener("input", read); inch.addEventListener("input", read);
        kind.addEventListener("change", () => { const t = THINGS.find(x => x[0] === kind.value); m.label = kind.value; if (t) { ft.value = t[1]; inch.value = t[2]; } read(); });
        const row = el("div", { className: "size-guide__row" }, kind, ft, " ft ", inch, " in");
        if (marks.length > 1) row.append(button("Remove", "btn--ghost", () => { marks.splice(i, 1); rows(); draw(); }));
        ui.side.appendChild(row);
      });
      const more = el("div", { className: "size-guide__row" }, button("Add a mark", "btn--secondary", () => {
        marks.push({ label: "Something else", x: 0.5, foot: 0.75, top: 0.5, height_m: 0.914 }); rows(); draw(); }), el("label", {}, "Try it with ", who));
      ui.side.appendChild(more);
    }
    rows(); draw();
    if (info.older_picture) ui.say.textContent = "The set's picture has changed since these marks were made. Check them, then save.";
    const save = async (list) => {
      try {
        await callApi("/api/v2_set_scale", { project, name, view_id: view, marks: list, floor });
        ui.dlg.close();
        if (done) await done(list.length > 0);
      } catch (e) { ui.say.textContent = "Not saved: " + (e.message || e); }
    };
    ui.buttons.append(button("Cancel", "btn--ghost", () => ui.dlg.close()));
    if (info.marks.length) ui.buttons.append(button("Remove the scale", "btn--ghost", () => save([])));
    ui.buttons.append(button("Save scale", "btn--primary", () => save(marks)));
    ui.dlg.showModal();
  }

  async function shotGuide({ project, scene, shot, callApi, done }) {
    const info = await callApi("/api/v2_size_guide", { project, shot_id: shot.id });
    // no guide for this shot: why, and (a picture with no scale yet) the set and view to set its scale on
    if (info.why && !info.figures.length) return { why: info.why, scaleAt: info.scale_at || null };
    const ui = frame(`Size guide: ${shot.id}`, "Everyone is at their true size for this set. Drag them to where they stand in this shot. They get smaller as they go farther away."
      + (info.closer ? " Studio then moves the camera in on the first one for this closer shot." : ""), info.image_url);
    const layer = el("div", { className: "size-guide__layer" });
    ui.stage.appendChild(layer);
    info.figures.forEach(f => {
      const pic = el("img", { src: f.url, alt: "", draggable: false });
      const n = el("button", { type: "button", className: "size-guide__figure", title: `${f.name}, ${f.height}` }, pic, el("span", { textContent: f.name }));
      n.setAttribute("aria-label", `${f.name}, ${f.height} tall (arrow keys move it)`);
      n.dataset.figure = f.name;
      const place = () => {
        const full = share(info.scale, f.y, f.stands_m), h = full * (f.pose === "sit" ? SEATED : String(f.pose).startsWith("lie") ? LYING : 1);
        const r = ui.img.naturalHeight / (ui.img.naturalWidth || 1);
        n.style.cssText = `left:${f.x * 100}%;top:${(f.y - h) * 100}%;height:${h * 100}%;width:${full * f.aspect * r * 100}%;z-index:${Math.round(f.y * 1000)}`;
        pic.style.height = (h ? full / h : 1) * 100 + "%";
      };
      draggable(n, ui.stage, (dx, dy) => { f.x = clamp(f.x + dx); f.y = Math.max(info.scale.horizon + 0.02, clamp(f.y + dy)); place(); });
      layer.appendChild(n);
      if (ui.img.complete && ui.img.naturalWidth) place(); else ui.img.addEventListener("load", place);
    });
    ui.side.append(...info.figures.map(f => el("div", { className: "size-guide__row", textContent: `${f.name}: ${f.height}`
      + (f.role === "prop" ? " (usual size)" : f.stated ? "" : " (a guess: write a height, such as \"2 feet tall\", in the Step 11 description)") })));
    const use = el("input", { type: "checkbox", checked: !info.off });
    ui.side.append(el("label", { className: "size-guide__row" }, use, "Use the size guide for this shot"));
    ui.say.textContent = info.why || "";
    const save = async (at) => {
      try {
        await callApi("/api/shot_edit", { project, scene, n: Number(shot.n), action: "edit", fields: { size_spots: !use.checked ? { off: true } : at ? { pic: info.pic, at } : null } });
        ui.dlg.close();
        if (done) await done();
      } catch (e) { ui.say.textContent = "Not saved: " + (e.message || e); }
    };
    ui.buttons.append(button("Cancel", "btn--ghost", () => ui.dlg.close()), button("Use Studio's places", "btn--ghost", () => save(null)),
      button("Save places", "btn--primary", () => save(Object.fromEntries(info.figures.map(f => [f.name, [f.x, f.y]])))));
    ui.dlg.showModal();
    return "";
  }
  return { setScale, shotGuide, solve, share };
})();
