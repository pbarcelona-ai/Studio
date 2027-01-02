"use strict";
/* Step 18's Shot setup window (scripts/shot_setup.py, POST /api/v2_shot_setup).
   A shot laid out in its set's measured 3D room before its keyframe is drawn: where everyone is (per scene), the camera,
   the one moment each character holds, which Step 12 picture of each character is used, and the model that draws.
   Studio fills everything in first from the shot list and the room; the user corrects what is wrong. Blender shows it in
   grey, the set is drawn from the camera in the set picture's look, everyone is put in at true size (the guide), and the
   keyframe is drawn from the guide and checked. */
window.V2ShotSetup = (() => {
  const el = (tag, props, ...kids) => {
    const n = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k.includes("-")) n.setAttribute(k, v); else n[k] = v; });
    n.append(...kids.filter(k => k !== null && k !== undefined));
    return n;
  };
  const project = () => ((document.getElementById("proj") || {}).value || "").trim();
  const token = () => { const m = document.querySelector('meta[name="studio-token"]'); return (m && m.getAttribute("content")) || ""; };
  async function post(url, body) {
    const r = await window.fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Studio-Token": token() },
      body: JSON.stringify(body) });
    let j = {};
    try { j = await r.json(); } catch (_) { j = {}; }
    if (!r.ok) throw new Error(j.error || r.statusText || `HTTP ${r.status}`);
    return j;
  }
  // lengths in Studio's units (units.js); a box filled from a stored length gives it back exactly unless changed
  const m = (v) => (v || v === 0) && v !== "" ? window.StudioUnits.len(v, 2) : "";
  const val = (i) => window.StudioUnits.read(i);
  const imperial = () => window.StudioUnits.get() === "imperial";
  const POSE_WORDS = { stand: "Standing", sit: "Sitting", lie_side: "Lying on the side", lie_back: "Lying on the back", lie_front: "Lying on the stomach", bend: "Bending at the waist",
    crouch: "Bending at the knees (crouching)", head_down: "Head down (eating, sniffing)" };
  // what a background job is called while it runs, when it is done, and when it fails
  const JOBS = {
    "Making the 3D preview": ["Blender is making the preview", "The preview is made. Check the camera and the places.", "No preview: "],
    "Drawing the set from this camera": ["Drawing the set from this camera", "The set is drawn from this camera.", "The set was not drawn: "],
    "Making the guide": ["Making the guide", "The guide is made: the set from this camera with everyone in place.", "No guide: "],
    "Drawing the keyframe": ["Drawing the keyframe", "The keyframe is drawn. Check it below.", "The keyframe was not drawn: "],
    "Fixing the keyframe with the edit model": ["The edit model is fixing the keyframe", "Fixed. Check it below.", "Not fixed: "],
    "Checking the keyframe": ["The vision model is checking the keyframe", "Checked. See below.", "Not checked: "],
    "Drawing the pose picture": ["The edit model is drawing the pose picture, then the vision model checks it (up to 3 tries)",
      "The pose picture is drawn. Check it under How each character is seen, then Keep it.", "No pose picture: "],
  };

  const JOBS_BY_ACTION = { preview: "Making the 3D preview", draw_set: "Drawing the set from this camera", guide: "Making the guide",
    draw: "Drawing the keyframe", fix: "Fixing the keyframe with the edit model", check: "Checking the keyframe",
    pose_make: "Drawing the pose picture" };

  async function open(shotId, onClose) {
    const slug = project();
    if (!slug) { alert("Pick a project first."); return; }
    const api = (body) => post("/api/v2_shot_setup", Object.assign({ project: slug, shot: shotId }, body));
    const dlg = el("dialog", { className: "step-files-dialog room-layout shot-setup" });
    const h = el("h2", { id: "shotSetupTitle", textContent: `Shot setup: ${shotId}` });
    dlg.setAttribute("aria-labelledby", h.id);
    const intro = el("p", { className: "room-layout__intro", textContent: "Lay the shot out in its set's 3D room before its "
      + "keyframe is drawn: where everyone is, the camera, the one moment each character holds, and which picture of each "
      + "character is used. Studio fills it all in first from the shot list and the room; change what is wrong." });
    const say = el("p", { className: "room-layout__say" });
    say.setAttribute("role", "status");
    const body = el("div", { className: "room-layout__body" });
    const close = el("button", { type: "button", className: "btn btn--primary", textContent: "Close" });
    close.addEventListener("click", () => dlg.close());
    await window.StudioUnits.ready();
    // switching units: drawn again in the new units when nothing typed is waiting to be saved, else only the boxes not
    // changed since they were filled are rewritten (what the user typed stays as typed)
    const unitPick = window.StudioUnits.picker((u) => {
      const typed = [...body.querySelectorAll("input[data-metres]")].some(i => String(i.value || "").trim() !== i.dataset.shown);
      const said = `Lengths are shown in ${u} units now.`;
      if (typed || !st || st.working) { window.StudioUnits.refresh(body); tell(said); } else run({}, said);
    });
    dlg.append(h, intro, unitPick, body, el("div", { className: "room-layout__buttons" }, say, close));
    dlg.addEventListener("close", () => { dlg.remove(); if (onClose) onClose(); });
    document.body.appendChild(dlg);
    dlg.showModal();

    let st = null;
    const opened = {};              // which sections the user opened, kept open when the window is drawn again
    // what the user picked or typed in Who and where and has not saved yet, by the box's label: the window is drawn again
    // when a job ends or the units change, and that must not put the boxes back to the saved places
    const held = {};
    const HELD = /: (?:pose|faces|on|holds|length from the left wall|length from the back wall)$/;
    const hold = (e) => {
      const label = e.target.getAttribute && e.target.getAttribute("aria-label");
      if (label && HELD.test(label)) held[label] = e.target.value;
    };
    body.addEventListener("change", hold);
    body.addEventListener("input", hold);
    const putBack = () => Object.entries(held).forEach(([label, v]) => {
      const box = [...body.querySelectorAll("select, input")].find(x => x.getAttribute("aria-label") === label);
      if (box && (box.tagName !== "SELECT" || [...box.options].some(o => o.value === v))) box.value = v;
    });
    const tell = (text, bad) => { say.textContent = text; say.classList.toggle("is-error", !!bad); };
    const run = async (req, done, then) => {
      tell("Working…");
      try {
        st = await api(req);
        if (req.action === "places_save" || req.action === "places_reset") Object.keys(held).forEach(k => delete held[k]);
        const job = JOBS[JOBS_BY_ACTION[req.action]];
        // a job that finished (or failed) before the first answer came back: say how it went, not "Saved."
        if (job && !st.working && JOBS_BY_ACTION[req.action] === st.work_what) {
          // the answer may have been put together just before the job ended: ask again, so the pictures say fresh
          try { st = await api({}); } catch (e) { /* the first answer is still shown */ }
          tell(st.work_error ? job[2] + st.work_error : job[1], !!st.work_error);
        } else {
          tell(st.note || done || "Saved.");
        }
        draw();
        if (st.working) await follow();
        if (then) await then();
      } catch (e) { tell("Not done: " + (e.message || e), true); }
    };
    async function follow() {
      const t0 = Date.now();
      for (;;) {
        const job = JOBS[st.work_what] || [st.work_what || "Working", "Done.", "Failed: "];
        tell(`${st.work_now || job[0]} (${Math.round((Date.now() - t0) / 1000)} s so far)…`);
        await new Promise(res => setTimeout(res, 2000));
        if (!dlg.open) return;
        try { st = await api({}); } catch (e) { tell("Could not ask how it goes: " + (e.message || e), true); return; }
        if (!st.working) {
          tell(st.work_error ? job[2] + st.work_error : job[1], !!st.work_error);
          draw();
          return;
        }
      }
    }

    const field = (label, input) => el("label", { className: "room-layout__field" }, el("span", { textContent: label }), input);
    const txt = (value, label, ph) => el("input", { type: "text", value: value ?? "", "aria-label": label,
      placeholder: ph ? "such as " + ph : "", spellcheck: false, autocomplete: "off", className: "room-layout__len" });
    const pick = (options, value, label) => {
      const s = el("select", { "aria-label": label });
      options.forEach(([v, t]) => s.append(el("option", { value: v, textContent: t, selected: v === value })));
      return s;
    };
    const btn = (text, fn, kind, title) => {
      const b = el("button", { type: "button", className: `btn ${kind || "btn--ghost"}`, textContent: text });
      if (title) b.title = title;
      b.addEventListener("click", fn);
      return b;
    };
    const section = (key, title, first, ...kids) => {
      const d = el("details", { className: "room-layout__guide shot-setup__part" }, el("summary", { textContent: title }), ...kids);
      d.open = key in opened ? opened[key] : first;
      d.addEventListener("toggle", () => { opened[key] = d.open; });
      return d;
    };
    const steps = (items) => el("ol", {}, ...items.map(t => el("li", { textContent: t })));
    const pic = (url, caption, alt) => url ? el("figure", {}, el("img", { src: url, alt: alt || caption, loading: "lazy" }),
      el("figcaption", { textContent: caption })) : null;

    function guides() {
      return el("div", { className: "room-layout__guides" },
        section("how_make", "How to: make a keyframe", false, steps([
          "Set and camera: pick where the camera stands (one of the room's camera places), who it is aimed at and how close "
            + "(the framing). Turn, move and zoom it until the grey preview shows the shot.",
          "Who and where: check each character's and prop's place in the room: the length from the left wall and from the "
            + "back wall to the middle of where it stands (or click on the plan), which way it faces, standing, sitting or "
            + "lying, and what it is on. This is kept for the whole scene, so everyone stays put from shot to shot.",
          "The moment: a still picture holds one moment. Pick it for each character (the shot's start is picked first, as the "
            + "video step animates from the keyframe), or type your own.",
          "How each character is seen: Studio picks the Step 12 picture that matches how the camera sees the character "
            + "(front, three-quarter, side, back, or the face for a close-up). Pick another if it is wrong.",
          "Pictures and prompt: press Make the guide. The set is drawn from this camera in the set picture's look and "
            + "everyone is put in at the size the camera sees them. Read the prompt: fix anything shown in red.",
          "Draw and check: press Draw the keyframe. Each check says what passed and what to change. Draw again for another "
            + "try, Fix with the edit model for a wrong face or an extra person, or Keep it when it is right.",
        ])),
        section("how_fix", "How to: fix a wrong keyframe", false, steps([
          "Wrong face or clothes: under How each character is seen, pick a closer view (the front or the face), then Draw "
            + "again. Still wrong: Fix with the edit model.",
          "An extra person, or somebody twice: read the prompt for a name said twice or a character described in words, "
            + "then Draw again; or Fix with the edit model.",
          "Wrong size: check the character's height (Step 11 card or the Sizes table in Step 08) and what they stand or sit "
            + "on under Who and where, then Make the guide and Draw again.",
          "Wrong place: change the place under Who and where (or click on the plan), Make the guide, Draw again.",
          "Wrong pose or two poses at once: pick one moment under The moment, or type it, then Draw again.",
          "Wrong camera: change it under Set and camera and check the grey preview before drawing.",
        ])),
        section("how_other", "How to: a shot with nobody in it, or through a window or screen", false, steps([
          "Nobody in the shot: leave Who and where empty; pick the camera and draw. The keyframe is the empty set from that camera.",
          "Through a window or a screen: aim the camera at nobody and frame the window or screen (turn and move the camera); "
            + "say what fills it under The moment of the character watching, or in the shot list's action in Step 14.",
        ])));
    }

    function cameraPart() {
      const c = st.camera || {};
      const base = pick((st.cameras || []).map(x => [x.key, x.label]), c.base, "Where the camera stands");
      const aim = pick([["", "Nobody (the camera place as it is)"], ...(st.places || []).filter(p => p.kind === "character")
        .map(p => [p.name, p.name])], c.aim || "", "Aimed at");
      const framing = pick((st.framings || []).map(x => [x.key, x.label]), (c.framing || "MS"), "Framing");
      const send = (change) => run({ action: "camera_save", camera: Object.assign({}, c, { base: base.value, aim: aim.value,
        framing: framing.value }, change) }, "Camera saved.", () => run({ action: "preview" }));
      [base, aim, framing].forEach(s => s.addEventListener("change", () => send({})));
      const num = (k, d) => +((+c[k] || 0) + d).toFixed(4);
      const near = imperial() ? 0.3048 : 0.25, lift = imperial() ? 0.1524 : 0.2;     // 1 ft and 6 in, or 0.25 m and 0.2 m
      const moves = el("div", { className: "room-layout__acts shot-setup__moves" },
        btn("⟲ Turn left", () => send({ turn: num("turn", -15) }), "", "Turn the camera 15° round what it looks at"),
        btn("Turn right ⟳", () => send({ turn: num("turn", 15) }), "", "Turn the camera 15° round what it looks at"),
        btn("Closer", () => send({ closer: num("closer", near) }), "", `Move the camera ${m(near)} towards what it looks at`),
        btn("Back", () => send({ closer: num("closer", -near) }), "", `Move the camera ${m(near)} away`),
        btn("Higher", () => send({ up: num("up", lift) }), "", `Raise the camera ${m(lift)}`),
        btn("Lower", () => send({ up: num("up", -lift) }), "", `Lower the camera ${m(lift)}`),
        btn("Wider lens", () => send({ zoom: +((+c.zoom || 1) / 1.2).toFixed(3) }), "", "See more of the room"),
        btn("Narrower lens", () => send({ zoom: +((+c.zoom || 1) * 1.2).toFixed(3) }), "", "See less of the room, bigger"),
        btn("Back to the shot list's camera", () => run({ action: "camera_reset" }, "", () => run({ action: "preview" }))));
      const pv = st.pictures || {};
      const pics = el("div", { className: "room-layout__pics" },
        pic(pv.preview && pv.preview.url, pv.preview && pv.preview.fresh ? "The grey 3D preview from this camera (everyone as a "
          + "coloured block)" : "The grey 3D preview: out of date, press Make the preview", "The room in grey from the camera"),
        st.plan_url ? el("figure", {}, planStage(), el("figcaption", { textContent: "From above: the camera (black triangle) "
          + "and where everyone is (the coloured dots). Pick a row under Who and where, then click here to put it there." })) : null);
      return section("camera", "Set and camera", true,
        el("p", { className: "room-layout__hint", textContent: `Set: ${st.set}. ${c.guessed ? "The camera is Studio's first guess from "
          + "the shot list's words; change it here." : "The camera is yours."} Now: ${st.camera_label}, lens ${st.lens} mm.` }),
        el("div", { className: "room-layout__row" }, field("Where the camera stands", base), field("Aimed at", aim), field("Framing", framing)),
        moves,
        el("div", { className: "room-layout__acts" }, btn("Make the preview", () => run({ action: "preview" }), "btn--secondary")),
        pics);
    }

    let placing = "";                  // the row whose place a click on the plan sets
    let rows = [];
    function planStage() {
      const img = el("img", { src: st.plan_url, alt: "The room from above with the camera and everyone's places" });
      const stage = el("div", { className: "room-layout__stage" }, img);
      stage.addEventListener("click", (ev) => {
        if (!placing) { tell("First pick a row under Who and where (its Put on the plan button), then click on the plan.", true); return; }
        const r = img.getBoundingClientRect();
        const W = img.naturalWidth, H = img.naturalHeight, room = st.room;
        const px = (ev.clientX - r.left) / r.width * W, py = (ev.clientY - r.top) / r.height * H;
        const mpp = Math.max(room.w + 0.6, (room.d + 0.6) * W / H) / W;
        const x = (px - W / 2) * mpp, y = (H / 2 - py) * mpp;
        const fl = x + room.w / 2, fb = room.d / 2 - y;
        if (fl < 0 || fl > room.w || fb < 0 || fb > room.d) { tell("That is outside the room: click inside its walls.", true); return; }
        const row = rows.find(x => x.name === placing);
        if (row) {                                                   // typed, as if by hand: read as shown
          row.fl.value = m(fl); row.fb.value = m(fb);
          held[row.fl.getAttribute("aria-label")] = row.fl.value; held[row.fb.getAttribute("aria-label")] = row.fb.value;
        }
        tell(`${placing}: ${m(fl)} from the left wall, ${m(fb)} from the back wall. Press Save the places to keep it.`);
      });
      return stage;
    }

    function placesPart() {
      rows = [];
      const list = el("div", { className: "room-layout__rows" });
      const guessed = (st.places || []).some(p => p.guessed);
      (st.places || []).forEach(p => {
        const fl = window.StudioUnits.fill(txt("", `${p.name}: length from the left wall`, imperial() ? "8 ft" : "2.5 m"), p.from_left);
        const fb = window.StudioUnits.fill(txt("", `${p.name}: length from the back wall`, imperial() ? "5 ft" : "1.5 m"), p.from_back);
        const faces = pick((st.facings || []).map(x => [x.key, x.label]), p.faces, `${p.name}: faces`);
        const pose = pick((p.poses || st.poses || []).map(x => [x, POSE_WORDS[x] || x]), p.pose, `${p.name}: pose`);
        const on = pick([["", "The floor"], ...(st.furniture || []).map(n => [n, n])], p.on || "", `${p.name}: on`);
        const holds = txt(p.holds || "", `${p.name}: holds`, "a toy rocket");
        const put = btn("Put on the plan", () => { placing = p.name; tell(`Click on the plan (above) where ${p.name} is.`); });
        rows.push({ name: p.name, fl, fb, faces, pose, on, holds });
        [faces, pose, on].forEach(s => s.addEventListener("change", () => tell(`${p.name}: not saved yet. Press Save the places to keep it.`)));
        list.append(el("div", { className: "room-layout__row" },
          el("strong", { textContent: `${p.name}${p.kind === "prop" ? " (prop)" : ""}`, className: "shot-setup__who" }),
          field("Length from the left wall (to its middle)", fl), field("Length from the back wall (to its middle)", fb),
          field("Faces", faces), field("Pose", pose), field("On", on), field("Holds", holds), put,
          el("small", { textContent: `${m(p.height_m)} tall${p.guessed ? "; first guess" : ""}` })));
      });
      const save = btn("Save the places", () => {
        const places = {};
        rows.forEach(r => { places[r.name] = { from_left: val(r.fl), from_back: val(r.fb), faces: r.faces.value, pose: r.pose.value,
          on: r.on.value, holds: r.holds.value }; });
        run({ action: "places_save", places }, "", () => run({ action: "preview" }));
      }, "btn--secondary");
      return section("places", "Who and where (for the whole scene)", guessed,
        el("p", { className: "room-layout__hint", textContent: (st.places || []).length
          ? `Where each one is in ${st.set}, kept for every shot of scene ${st.scene}. ` + (guessed ? "Rows marked first guess come "
            + "from the shot list and the furniture: check them." : "")
          : "Nobody is in this shot: the keyframe is the set from the camera." }),
        list,
        (st.places || []).length ? el("div", { className: "room-layout__acts" }, save,
          btn("Back to Studio's first guesses", () => run({ action: "places_reset" }, "", () => run({ action: "preview" })))) : null);
    }

    function momentPart() {
      const boxes = {};
      const wrap = el("div", { className: "room-layout__rows" });
      Object.entries(st.moments || {}).forEach(([name, mo]) => {
        const group = el("fieldset", { className: "shot-setup__moment" }, el("legend", { textContent: name }));
        const own = txt(mo.choices.includes(mo.chosen) ? "" : mo.chosen, `${name}: my own moment`, `${name} sits on the sofa, looking at the window`);
        own.classList.add("shot-setup__own");
        const radios = [];
        mo.choices.forEach((c, i) => {
          const r = el("input", { type: "radio", name: `mo_${name}`, value: c, checked: c === mo.chosen, id: `mo_${name}_${i}` });
          radios.push(r);
          group.append(el("label", { className: "shot-setup__choice", htmlFor: r.id }, r, el("span", { textContent: " " + c })));
        });
        const ownR = el("input", { type: "radio", name: `mo_${name}`, value: "__own", checked: !mo.choices.includes(mo.chosen), id: `mo_${name}_own` });
        group.append(el("label", { className: "shot-setup__choice", htmlFor: ownR.id }, ownR, el("span", { textContent: " My own: " }), own));
        ["focus", "input"].forEach(ev => own.addEventListener(ev, () => { ownR.checked = true; }));
        boxes[name] = () => ownR.checked ? own.value : (radios.find(r => r.checked) || {}).value || "";
        wrap.append(group);
      });
      const names = Object.keys(st.moments || {});
      return section("moment", "The moment", names.some(n => st.moments[n].guessed),
        el("p", { className: "room-layout__hint", textContent: names.length ? "A still picture holds one moment. The shot list's "
          + "moments for each character are below; the first (the shot's start) is picked for you, as the video step animates "
          + "from the keyframe." : "Nobody is in this shot." }),
        wrap,
        names.length ? el("div", { className: "room-layout__acts" }, btn("Save the moment", () => {
          const moments = {};
          names.forEach(n => { moments[n] = boxes[n](); });
          run({ action: "moment_save", moments });
        }, "btn--secondary")) : null);
    }

    function viewsPart() {
      const wrap = el("div", { className: "shot-setup__views" });
      const sels = {};
      Object.entries(st.views || {}).forEach(([name, v]) => {
        const words = st.views_words || {};
        const s = pick([["", `Chosen by the camera (${words[v.auto] || v.auto})`], ...v.options.map(o => [o, words[o] || o])],
          v.user ? v.view : "", `${name}: which picture`);
        sels[name] = s;
        const img = el("img", { src: (v.urls || {})[v.view] || "", alt: `${name}, ${words[v.view] || v.view}`, className: "shot-setup__thumb" });
        s.addEventListener("change", () => {
          img.src = (v.urls || {})[s.value || v.auto] || img.src;
          const views = {};
          Object.entries(sels).forEach(([n, x]) => { views[n] = x.value; });
          run({ action: "views_save", views }, `${name}: ${s.options[s.selectedIndex].text}, saved.`);
        });
        wrap.append(el("figure", {}, img, field(name, s)));
      });
      const names = Object.keys(st.views || {});
      // a character who sits or lies: their pose picture, drawn once from the front picture and kept for every such shot
      const poses = el("div", { className: "shot-setup__poses" }, ...Object.entries(st.pose_pictures || {}).map(([name, pz]) => {
        const ck = pz.check || {};
        const say = !pz.url ? `${name} is ${pz.label} here but has no picture of that yet: the guide shows the standing picture `
            + "cut off. Make one (the edit model draws it from the front picture, about a minute)."
          : pz.kept ? `Kept: the guide shows ${name} ${pz.label}.`
          : (ck.ran ? (ck.passed ? `The check passed${ck.tries > 1 ? ` on try ${ck.tries}` : ""}: the same character, in the pose, whole. `
            : `${ck.tries > 1 ? `None of ${ck.tries} tries passed the check; the last one: ` : ""}${ck.why} `) : "Not checked yet. ")
            + "Keep it to use it in the guide.";
        return el("figure", { className: "shot-setup__pose" },
          pz.url ? el("img", { src: pz.url, alt: `${name}, ${pz.label}`, className: "shot-setup__thumb" }) : null,
          el("figcaption", {}, el("strong", { textContent: `${name}, ${pz.label}` }),
            el("span", { className: ck.ran && !ck.passed && !pz.kept ? "is-error" : "", textContent: " " + say }),
            el("span", { className: "room-layout__acts" },
              btn(pz.url ? "Make it again" : `Make the ${pz.label} picture`, () => run({ action: "pose_make", name }), "btn--secondary"),
              pz.url && !pz.kept ? btn("Keep it", () => {
                if (ck.ran && !ck.passed && !window.confirm(`The check says: ${ck.why}\n\nKeep this picture anyway?`)) return;
                run({ action: "pose_keep", name }, "", () => run({ action: "guide", anyway: true }));
              },
                "btn--primary", "Use this picture in the guide (then the guide is made again)") : null)));
      }));
      return section("views", "How each character is seen", false,
        el("p", { className: "room-layout__hint", textContent: names.length ? "The Step 12 picture of each character that the "
          + "keyframe model gets, worked out from which way they face and where the camera is." : "Nobody is in this shot." }),
        wrap,
        Object.keys(st.pose_pictures || {}).length ? el("h4", { textContent: "Pose pictures (sitting, lying, bending, head down)" }) : null,
        Object.keys(st.pose_pictures || {}).length ? poses : null,
        names.length ? el("div", { className: "room-layout__acts" }, btn("Save the pictures", () => {
          const views = {};
          names.forEach(n => { views[n] = sels[n].value; });
          run({ action: "views_save", views });
        }, "btn--secondary")) : null);
    }

    // every picture of the room (its angles, other sets of the same room, Blender views): the one the keyframe uses, and the
    // look of the set drawn from this camera. Kept in the shot list (set_view), as the Step 18 card's Set view.
    function setPicturePart() {
      const sp = st.set_pictures || {};
      const opts = sp.options || [];
      if (!opts.length) return null;
      const choose = async (id, words) => {
        tell("Saving…");
        try {
          await post("/api/shot_edit", { project: slug, scene: sp.scene, n: Number(sp.n), action: "edit", fields: { set_view: id } });
          await run({}, id ? `The set's picture is ${words} now. Make the guide and draw again to use it.`
            : "The set's picture is chosen by the camera again.");
        } catch (e) { tell("Not saved: " + (e.message || e), true); }
      };
      const tile = (id, label, url) => {
        const on = (sp.chosen || "") === id;
        const b = el("button", { type: "button", className: "shot-setup__tile" + (on ? " is-on" : "") },
          // no Save-as button on these pictures: a button inside the tile's button is not allowed (media_save_as.js)
          url ? el("img", { src: url, alt: "", loading: "lazy", "data-no-save-as": "1" }) : el("span", { className: "shot-setup__auto", textContent: "Auto" }),
          el("span", { textContent: label }));
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.title = on ? "This is the set's picture" : "Use this picture";
        b.addEventListener("click", () => { if (!on) choose(id, label); });
        return b;
      };
      const grid = el("div", { className: "shot-setup__tiles" },
        tile("", `Chosen by the camera (${sp.by === "user" ? "automatic" : sp.now || "Main view"})`, ""),
        ...opts.map(o => tile(o.id, o.label, o.url)));
      return section("setpic", "The set's picture", false,
        el("p", { className: "room-layout__hint", textContent: `Every picture of ${st.set || "this set"}'s room (its angles, other sets of the `
          + `same room, and 3D room views). The one picked is the set the keyframe is drawn in, and the look of the set drawn from `
          + `this camera. Now: ${sp.now || "Main view"}${sp.by === "user" ? " (your pick)" : sp.by === "camera" ? " (from the shot's camera words)" : ""}. `
          + "The same choice as the Set view on the shot's card." }),
        grid);
    }

    function promptPart() {
      const pr = st.prompt || {};
      const pv = st.pictures || {};
      const model = pick((st.models || []).map(x => [x.key, x.label]), st.model, "The model that draws");
      model.addEventListener("change", () => run({ action: "model_save", model: model.value }));
      const lint = el("ul", { className: "shot-setup__lint" }, ...(pr.lint || []).map(l =>
        el("li", { className: l.level === "error" ? "is-error" : "is-warn", textContent: l.text })));
      const sents = el("ol", { className: "shot-setup__sents" }, ...(pr.sentences || []).map(s =>
        el("li", {}, el("span", { className: "shot-setup__src", textContent: s.source }), el("span", { textContent: " " + s.text }))));
      const pics = el("div", { className: "shot-setup__pictures" }, ...(pr.pictures || []).map(p =>
        el("figure", {}, p.url ? el("img", { src: p.url, alt: p.what, className: "shot-setup__thumb" }) : null,
          el("figcaption", { textContent: `Image ${p.n}: ${p.what}` }))));
      const made = el("div", { className: "room-layout__pics" },
        pic(pv.set && pv.set.url, pv.set && pv.set.fresh ? "The set drawn from this camera" : "The set drawn from this camera: out of date", "The set drawn from the camera"),
        pic(pv.guide && pv.guide.url, pv.guide && pv.guide.fresh ? "The guide: everyone put in at true size (image 1)" : "The guide: out of date, press Make the guide", "The guide"));
      return section("prompt", "Pictures and prompt", false,
        el("p", { className: "room-layout__hint", textContent: st.has_look === false ? `${st.set} has no set picture yet: make it in `
          + "Step 13 first, it gives the drawn set its look." : "Make the guide: the set is drawn from this camera in the set "
          + "picture's look (about half a minute), then everyone is put in at the size the camera sees them." }),
        el("div", { className: "room-layout__acts" }, btn("Make the guide", () => { const go = goAhead(); if (go) run(Object.assign({ action: "guide" }, go)); }, "btn--secondary"),
          field("The model that draws", model)),
        made,
        el("h4", { textContent: "The pictures the keyframe model gets" }), pics,
        el("h4", { textContent: "The prompt, sentence by sentence (where each comes from)" }), sents,
        (pr.lint || []).length ? el("h4", { textContent: "To check" }) : el("p", { className: "room-layout__hint", textContent: "Nothing to check in the prompt." }),
        lint);
    }

    // what to put right before drawing: someone the camera cuts off (the guide waits for it), an empty 3D room, a view
    // that does not match the camera
    const cutOff = () => (st.warnings || []).filter(w => w.kind === "frame");
    const goAhead = () => {
      const cut = cutOff();
      if (!cut.length) return {};
      return window.confirm(cut.map(w => w.text).join("\n\n") + "\n\nGo ahead anyway?") ? { anyway: true } : null;
    };
    function warningsPart() {
      const ws = st.warnings || [];
      if (!ws.length) return null;
      return el("div", { className: "shot-setup__warnings", role: "status" },
        el("h4", { textContent: "Before you draw" }),
        el("ul", {}, ...ws.map(w => el("li", { className: w.kind === "frame" ? "is-error" : "is-warn", textContent: w.text }))));
    }

    function drawPart() {
      const kf = st.keyframe || {};
      const cc = kf.cast_check || {};
      const checks = el("ul", { className: "shot-setup__checks" });
      if (cc.ran) {
        checks.append(el("li", { className: cc.passed ? "is-ok" : "is-error", textContent: cc.passed
          ? "People: the right number, nobody extra, each as described." : "People: " + ((cc.problems || []).join("; ") || "not as asked")
            + ". Draw again for another try, or Fix with the edit model; How to: fix a wrong keyframe (at the top) says what to change." }));
      }
      (kf.checks || []).forEach(c => checks.append(el("li", { className: c.passed ? "is-ok" : "is-error",
        textContent: c.passed ? (c.check === "count" ? "Everyone: each character once, nobody extra."
          : `${c.name}: in their place and looks like their picture.`) : c.why })));
      if (kf.changed) {
        checks.append(el("li", { className: "is-warn" }, "This picture was changed by another tool (Render Angle, an edit or the "
          + "card's draw) after the last checks, so they are not shown. ",
          btn("Check this picture", () => run({ action: "check" }), "btn--secondary")));
      } else if (kf.url && !cc.ran && !(kf.checks || []).length) {
        checks.append(el("li", { className: "is-warn", textContent: "Not checked: the local vision model (Ollama) did not answer." }));
      }
      const failed = (kf.checks || []).some(c => !c.passed);
      return section("draw", "Draw and check", !!kf.url,
        el("p", { className: "room-layout__hint", textContent: st.why ? "This shot is drawn without 3D (see above)." : kf.url && !kf.setup_used
          ? "The keyframe below was drawn before this setup. Draw it again to use the setup." : "The keyframe is drawn from the guide, then checked." }),
        el("div", { className: "room-layout__acts" },
          btn(kf.url ? "Draw again (new seed)" : "Draw the keyframe", () => {
            if (kf.kept && !window.confirm("This keyframe is kept (locked, so no automatic run draws it again). Draw it again "
              + "anyway? The lock comes off; press Keep it again when the new one is right.")) return;
            const go = goAhead();
            if (go) run(Object.assign({ action: "draw", fresh: !!kf.url, unkeep: !!kf.kept }, go));
          }, "btn--primary"),
          kf.url ? btn("Fix with the edit model", () => failed ? run({ action: "fix" })
            : tell("The checks found nothing to fix. Draw again for another try, or Keep it.", true), "btn--secondary") : null,
          kf.url ? btn(kf.kept ? "Kept ✓" : "Keep it", () => run({ action: "keep" }), "btn--secondary",
            "Keep this keyframe: it is locked, so no automatic run draws it again") : null),
        kf.url ? el("figure", { className: "shot-setup__kf" }, el("img", { src: kf.url, alt: `The keyframe of ${shotId}` })) : null,
        checks);
    }

    function draw() {
      body.textContent = "";
      body.append(guides());
      if (st.why) {
        body.append(el("p", { className: "room-layout__hint shot-setup__why", textContent: st.why }), setPicturePart(), promptPart(), drawPart());
        return;
      }
      body.append(...[warningsPart(), cameraPart(), placesPart(), momentPart(), viewsPart(), setPicturePart(), promptPart(), drawPart()]
        .filter(Boolean));
      putBack();
    }

    tell("Loading…");
    try {
      st = await api({});
      tell(st.why ? "This shot's set has no 3D room yet." : "Check each part, then Make the guide and Draw the keyframe.", !!st.why);
      draw();
      if (st.working) await follow();
      else if (!st.why && !(st.pictures && st.pictures.preview && st.pictures.preview.fresh)) await run({ action: "preview" });
    } catch (e) { tell("Could not open the shot setup: " + (e.message || e), true); }
  }

  return { open };
})();
