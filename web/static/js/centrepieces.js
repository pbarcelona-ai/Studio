// Studio centrepieces: the one picture at the top of Steps 10, 12, 18 and 19 that shows the whole step at a glance.
//   Step 10  the cast lineup      every character's front view, side by side on the studio backdrop
//   Step 12  the plate board      every set's plate, in set order
//   Step 18  the contact sheet    every keyframe of the film, one row per scene
//   Step 19  the film strip       every clip in cutting order, each frame as wide as the clip is long
// Each picture is a button: it opens (scrolls to and focuses) the card that edits it. The steps pass their own data in;
// nothing here calls the server.
(function () {
  "use strict";

  const reduceMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  // Bring a card into view, focus it and mark it briefly, so the eye lands on the card just opened.
  function openCard(card) {
    if (!card) return false;
    card.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
    if (!card.hasAttribute("tabindex")) card.setAttribute("tabindex", "-1");
    try { card.focus({ preventScroll: true }); } catch (_) { card.focus(); }
    card.classList.remove("cp-opened");
    void card.offsetWidth;                                    // restart the mark if the same card is opened twice
    card.classList.add("cp-opened");
    setTimeout(() => card.classList.remove("cp-opened"), 1800);
    return true;
  }

  // A picture, or the empty frame that says what is still to make.
  function picture(url, alt, emptyText) {
    if (url) {
      const im = el("img");
      im.src = url;
      im.alt = alt;
      im.loading = "lazy";
      im.decoding = "async";
      return im;
    }
    const empty = el("span", "cp-empty");
    empty.append(el("span", "", emptyText));
    return empty;
  }

  function pickButton(cls, label, onPick) {
    const b = el("button", cls);
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.title = label;
    b.addEventListener("click", () => { if (onPick) onPick(); });
    return b;
  }

  function show(host, on) {
    host.hidden = !on;
    if (!on) host.textContent = "";
  }

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  function seconds(total) {
    const s = Math.round(Number(total) || 0);
    if (s < 60) return `${s} s`;
    return `${Math.floor(s / 60)} min ${s % 60} s`;
  }

  // ---- Step 10: the cast lineup. people: [{ name, role, url, onPick }]
  function lineup(host, people) {
    if (!host) return;
    if (!people || !people.length) { show(host, false); return; }
    show(host, true);
    const prev = host.querySelector(".cp-lineup__row");
    const x = prev ? prev.scrollLeft : 0;
    host.textContent = "";
    const drawn = people.filter(p => p.url).length;
    host.append(el("p", "cp-caption",
      drawn === people.length
        ? `The whole cast, ${plural(people.length, "character", "characters")}. Pick one to open its card.`
        : `${drawn} of ${plural(people.length, "character", "characters")} drawn. Pick one to open its card.`));
    const row = el("ol", "cp-lineup__row");
    people.forEach(p => {
      const li = el("li", "cp-lineup__item");
      const b = pickButton("cp-lineup__pick", `Open ${p.name}'s card`, p.onPick);
      const fig = el("span", "cp-lineup__figure" + (p.url ? "" : " is-empty"));
      fig.append(picture(p.url, `${p.name}, front view`, "Not drawn yet"));
      const name = el("span", "cp-lineup__name", p.name);
      b.append(fig, name);
      if (p.role) b.append(el("span", "cp-lineup__role", p.role));
      li.append(b);
      row.append(li);
    });
    host.append(row);
    row.scrollLeft = x;
  }

  // ---- Step 12: the plate board. sets: [{ num, name, url, onPick }]
  function plates(host, sets) {
    if (!host) return;
    if (!sets || !sets.length) { show(host, false); return; }
    show(host, true);
    const prev = host.querySelector(".cp-plates__row");
    const x = prev ? prev.scrollLeft : 0;
    host.textContent = "";
    const done = sets.filter(s => s.url).length;
    host.append(el("p", "cp-caption",
      done === sets.length
        ? `Every set has its plate, ${plural(sets.length, "set", "sets")} in set order. Pick one to open its card.`
        : `${done} of ${plural(sets.length, "set", "sets")} have a plate. Pick one to open its card.`));
    const row = el("ol", "cp-plates__row");
    sets.forEach(s => {
      const li = el("li", "cp-plates__item");
      const b = pickButton("cp-plates__pick", `Open set ${s.num}, ${s.name}`, s.onPick);
      const frame = el("span", "cp-plates__frame" + (s.url ? "" : " is-empty"));
      frame.append(picture(s.url, `Plate of set ${s.num}, ${s.name}`, "No plate yet"));
      const label = el("span", "cp-plates__label");
      label.append(el("span", "cp-plates__num", s.num), el("span", "cp-plates__name", s.name));
      b.append(frame, label);
      li.append(b);
      row.append(li);
    });
    host.append(row);
    row.scrollLeft = x;
  }

  // ---- Step 18: the contact sheet. scenes: [{ id, heading, shots: [{ id, url, attention, onPick }] }], activeId
  function contactSheet(host, scenes, activeId) {
    if (!host) return;
    const total = (scenes || []).reduce((n, sc) => n + (sc.shots || []).length, 0);
    if (!total) { show(host, false); return; }
    show(host, true);
    const prev = host.querySelector(".cp-contact__sheet");
    const y = prev ? prev.scrollTop : 0;
    host.textContent = "";
    const drawn = scenes.reduce((n, sc) => n + (sc.shots || []).filter(s => s.url).length, 0);
    host.append(el("p", "cp-caption",
      `${drawn} of ${plural(total, "keyframe", "keyframes")} drawn across ${plural(scenes.length, "scene", "scenes")}. Pick a frame to open its shot.`));
    const sheet = el("div", "cp-contact__sheet");
    scenes.forEach(sc => {
      const shots = sc.shots || [];
      if (!shots.length) return;
      const row = el("div", "cp-contact__row" + (sc.id === activeId ? " is-active" : ""));
      row.setAttribute("role", "group");
      row.setAttribute("aria-label", `${sc.id}${sc.heading ? ", " + sc.heading : ""}`);
      const margin = el("div", "cp-contact__margin");
      margin.append(el("span", "cp-contact__scene", sc.id));
      const sceneDrawn = shots.filter(s => s.url).length;
      margin.append(el("span", "cp-contact__count", `${sceneDrawn}/${shots.length}`));
      if (sc.heading) margin.title = sc.heading;
      const frames = el("ol", "cp-contact__frames");
      shots.forEach(s => {
        const li = el("li", "cp-contact__item");
        const label = `Open shot ${s.id}` + (s.url ? "" : ", not drawn yet") + (s.attention ? ", needs attention" : "");
        const b = pickButton("cp-contact__pick" + (s.attention ? " is-flagged" : ""), label, s.onPick);
        const frame = el("span", "cp-contact__frame" + (s.url ? "" : " is-empty"));
        frame.append(picture(s.url, `Keyframe ${s.id}`, ""));
        b.append(frame, el("span", "cp-contact__id", s.id));
        li.append(b);
        frames.append(li);
      });
      row.append(margin, frames);
      sheet.append(row);
    });
    host.append(sheet);
    sheet.scrollTop = y;
  }

  // ---- Step 19: the film strip. shots: [{ id, seconds, url, filmed, onPick }]
  function filmStrip(host, shots) {
    if (!host) return;
    if (!shots || !shots.length) { show(host, false); return; }
    show(host, true);
    const prev = host.querySelector(".cp-film__strip");
    const x = prev ? prev.scrollLeft : 0;
    host.textContent = "";
    const len = s => Math.max(1, Number(s.seconds) || 4);
    const filmed = shots.filter(s => s.filmed);
    const runTime = shots.reduce((t, s) => t + len(s), 0);
    const filmedTime = filmed.reduce((t, s) => t + len(s), 0);
    host.append(el("p", "cp-caption",
      filmed.length === shots.length
        ? `All ${plural(shots.length, "shot", "shots")} filmed, ${seconds(runTime)} in all. Each frame is as wide as its clip is long.`
        : `${filmed.length} of ${plural(shots.length, "shot", "shots")} filmed, ${seconds(filmedTime)} of ${seconds(runTime)}. Each frame is as wide as its clip is long.`));
    const strip = el("ol", "cp-film__strip");
    shots.forEach(s => {
      const li = el("li", "cp-film__item");
      li.style.setProperty("--cp-len", String(len(s)));
      const state = s.filmed ? "filmed" : (s.url ? "not filmed yet" : "no keyframe yet");
      const b = pickButton("cp-film__pick" + (s.filmed ? " is-filmed" : (s.url ? " is-keyframe" : " is-empty")),
        `Open shot ${s.id}, ${Math.round(len(s) * 10) / 10} s, ${state}`, s.onPick);
      const frame = el("span", "cp-film__frame");
      frame.append(picture(s.url, `Shot ${s.id}`, ""));
      b.append(frame, el("span", "cp-film__id", s.id));
      li.append(b);
      strip.append(li);
    });
    host.append(strip);
    strip.scrollLeft = x;
  }

  window.StudioCentre = { lineup, plates, contactSheet, filmStrip, openCard };
})();
