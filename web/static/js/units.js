"use strict";
/* The units Studio shows lengths in: metric (m, cm) or imperial (ft, in), one choice for the whole of Studio
   (POST /api/v2_units, kept by scripts/units.py). Lengths are stored in metres; a box may be typed in any unit either way.
   A box filled from a stored length keeps that length exactly when it is not changed (read()), so switching units and
   saving never moves anything by the rounding of what is shown. */
window.StudioUnits = (() => {
  const INCH = 0.0254;
  let units = "metric";
  let asked = null;
  const token = () => { const m = document.querySelector('meta[name="studio-token"]'); return (m && m.getAttribute("content")) || ""; };
  async function call(body) {
    const r = await window.fetch("/api/v2_units", { method: "POST", headers: { "Content-Type": "application/json",
      "X-Studio-Token": token() }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j.units === "imperial" ? "imperial" : "metric";
  }
  // the saved choice, asked once per page
  function ready() {
    if (!asked) asked = call({}).then(u => { units = u; return u; }).catch(() => units);
    return asked;
  }
  const get = () => units;
  async function set(u) {
    units = await call({ units: u });
    asked = Promise.resolve(units);
    document.dispatchEvent(new CustomEvent("studio-units", { detail: units }));
    return units;
  }
  const trim = (x, places) => String(+x.toFixed(places));
  // a length in metres, written in the chosen units: "2.45 m" or "8 ft 0.5 in" (to a tenth of an inch)
  function len(m, places) {
    if (m === "" || m === null || m === undefined || isNaN(+m)) return "";
    m = +m;
    if (units !== "imperial") return `${trim(m, places === undefined ? 3 : places)} m`;
    const sign = m < 0 ? "-" : "";
    const inch = +(Math.abs(m) / INCH).toFixed(1);
    let ft = Math.floor(inch / 12), rest = +(inch - ft * 12).toFixed(1);
    if (rest >= 12) { ft += 1; rest = 0; }
    if (!ft) return `${sign}${trim(rest, 1)} in`;
    return `${sign}${ft} ft` + (rest ? ` ${trim(rest, 1)} in` : "");
  }
  // a box's example: the metric one, or the imperial one
  const example = (metric, imperial) => units === "imperial" ? imperial : metric;
  // fill a box from a stored length (metres); read() gives it back exactly when it was not changed
  function fill(input, m) {
    const shown = len(m);
    input.value = shown;
    input.dataset.metres = shown ? String(+m) : "";
    input.dataset.shown = shown;
    return input;
  }
  function read(input) {
    const v = String(input.value || "").trim();
    if (input.dataset.metres && v === input.dataset.shown) return `${input.dataset.metres} m`;
    return v;
  }
  // after the units change: the boxes filled from a stored length and not changed since are written in the new units
  function refresh(root) {
    (root || document).querySelectorAll("input[data-metres]").forEach(i => {
      if (i.dataset.metres && String(i.value || "").trim() === i.dataset.shown) fill(i, +i.dataset.metres);
    });
  }
  // the choice, as a select for a window's header; onChange(units) runs after it is saved
  function picker(onChange) {
    const s = document.createElement("select");
    s.setAttribute("aria-label", "Units lengths are shown in");
    [["metric", "Metric (m, cm)"], ["imperial", "Imperial (ft, in)"]].forEach(([v, t]) => {
      const o = document.createElement("option");
      o.value = v; o.textContent = t; o.selected = v === units;
      s.append(o);
    });
    s.addEventListener("change", async () => {
      try { await set(s.value); if (onChange) onChange(units); } catch (e) { s.value = units; alert("Units not saved: " + (e.message || e)); }
    });
    const l = document.createElement("label");
    l.className = "studio-units";
    const t = document.createElement("span");
    t.textContent = "Units ";
    l.append(t, s);
    l.title = "How Studio shows lengths, for the whole of Studio. You can type a length in any unit either way.";
    return l;
  }
  return { ready, get, set, len, example, fill, read, refresh, picker };
})();
