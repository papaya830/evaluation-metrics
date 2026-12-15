"use strict";
// Problem markers: the frames of a run where something the page already measures is present, drawn on the hand-gap chart and under the timeline, and clicking one seeks every viewer.
// Nothing is measured here. The per-frame robot overlap and sole-below-floor depths are the arrays behind the whole-clip metrics of the same names (evalkit/problem_series.py, written
// into the curve candidates by the build); the first fall frame is the simulated run's own; the red ticks and ring of the reader's hard limit are drawn as before. Each kind has its own
// SHAPE (diamond, triangle, square), never a good/bad colour; a simulated run's shapes are hollow. A frame is marked when its value is above 0 cm, or above the reader's line for that
// metric when they set one (Rules page): the legend says which. A kinematic run has no first-fall marker.
const MARK_KINDS = {
  overlap: { label: "Robot overlap", series: "overlap_cm", metric: "sphere_inter_robot_penetration", path: "M0,-5 L5,0 L0,5 L-5,0 Z", shape: "diamond",
    what: "the two robots' link spheres overlap (sphere approximation; hover for the depth)" },
  sole: { label: "Sole below floor", series: "sole_below_floor_cm", metric: "foot_penetration_max_depth", path: "M0,-5 L5,4.5 L-5,4.5 Z", shape: "triangle",
    what: "the lowest foot sole is below the floor (hover for the depth)" },
  fall: { label: "First fall", series: null, metric: null, path: "M-4.5,-4.5 H4.5 V4.5 H-4.5 Z", shape: "square",
    what: "the first frame of the simulated run's fall, by the fall rule the report was made with" },
};
const typeOfClip = (clip) => { const tl = shownTiles(vw()).find((x) => x.kind === "robot" && x.clip === clip); return tl ? typeById(tl.type) : null; };
// the markers of one curve candidate: [{kind, sim, frames, vals, line, mine}]; a kind the candidate has no series for is absent, and "fall" exists only for a simulated candidate that fell
function candMarkers(cv, key, ty) {
  const c = cv.candidates[key], sim = key.includes("_physics_"), out = [];
  if (!c) return out;
  for (const kind of ["overlap", "sole"]) {
    const m = MARK_KINDS[kind], vals = c[m.series];
    if (!Array.isArray(vals)) continue;
    const rule = ty && linesDoc(ty).rules.find((x) => x.metric === m.metric && x.must_be === "at_most" && x.value && x.value.unit === "cm"), line = rule ? rule.value.value : 0;
    out.push({ kind, sim, vals, line, mine: !!rule, frames: vals.reduce((a, v, f) => (v > line ? (a.push(f), a) : a), []) });
  }
  if (sim && c.fall_frame !== null && c.fall_frame !== undefined) out.push({ kind: "fall", sim, vals: null, line: 0, mine: false, frames: [c.fall_frame], fall_s: c.fall_s });
  return out;
}
const seekTo = (f) => { const r = vw(); r.frame = f; vsync(); };
function markTitle(m, f, name, fps) {
  const k = MARK_KINDS[m.kind], when = "frame " + f + " (" + secText(f, fps) + ")", sim = m.sim ? ", simulated" : "";
  if (m.kind === "fall") return k.label + " of " + name + ": " + when + sim + ". Click to go to this frame.";
  return k.label + ", " + name + ", " + when + ": " + fmt(m.vals[f]) + " cm" + sim + (m.mine ? "; above your line of " + fmt(m.line) + " cm" : "; above 0 cm") + ". Click to go to this frame.";
}
const markShape = (m, color, size) => sv("path", { d: MARK_KINDS[m.kind].path, ...(size ? { transform: "scale(" + size / 5 + ")" } : {}), fill: m.sim ? "none" : color, stroke: color, "stroke-width": m.sim ? 1.6 : 1, "vector-effect": "non-scaling-stroke" });
// legend text of one kind as it applies to the runs drawn: which rule marks a frame, and that a simulated run is hollow
function markLegendText(kind, ms) {
  const k = MARK_KINDS[kind], any = ms.filter((m) => m.kind === kind), sim = any.some((m) => m.sim), kin = any.some((m) => !m.sim);
  if (kind === "fall") return k.label + " (simulated): " + k.what + ".";
  const first = any[0], rule = first.mine ? "above your line of " + fmt(first.line) + " cm for this metric" : "above 0 cm (you set no line for it)";
  return k.label + ": frames where " + k.what + " is " + rule + (sim && kin ? ". Hollow shapes are simulated runs, filled are kinematic" : sim ? ". Hollow shapes are simulated runs" : "") + ".";
}
const markSwatch = (kind, sim, color) => sv("svg", { width: 18, height: 14, viewBox: "-9 -7 18 14", "aria-hidden": "true" }, markShape({ kind, sim }, color || "var(--fg)", 5.5));

// ---- under the timeline -----------------------------------------------------------------------------------------------------------
// every shown robot viewer's markers: [{i, tl, name, fps, ms}]
function viewerMarkers(r) {
  return shownTiles(r).map((tl, i) => ({ tl, i, run: tl.kind === "robot" ? anyRun(tl) : null })).filter((x) => x.run && x.run.t.curves).map((x) => {
    const cv = x.run.t.curves, ms = candMarkers(cv, candKey(x.run), typeById(x.tl.type));
    return { i: x.i, tl: x.tl, name: tileRun(x.tl) || candName(x.tl.method), fps: runWin(x.run).fps, ms, n: cv.candidates[candKey(x.run)].values.length };
  });
}
function markerRows(r, g) {
  const pct = (f) => (g.n > 1 ? (100 * f) / (g.n - 1) : 0) + "%", vms = viewerMarkers(r), rows = [];
  vms.forEach((v) => v.ms.filter((m) => m.frames.length).forEach((m) => {
    const color = CONFIG.viewer.colors[v.i], k = MARK_KINDS[m.kind];
    rows.push(h("span", { class: "lbl", style: "color:" + color, text: "Viewer " + (v.i + 1) + " · " + k.label.toLowerCase() + (m.sim ? " (simulated)" : "") }));
    rows.push(h("div", { class: "mrow", role: "group", "aria-label": "Viewer " + (v.i + 1) + " " + k.label + " markers", "data-kind": "marker-row", "data-marker": m.kind, "data-viewer": String(v.i + 1), "data-sim": m.sim ? "1" : "0", style: "--n:" + Math.max(1, g.n - 1) },
      m.frames.map((f) => h("button", { class: "mk", tabindex: "-1", title: markTitle(m, f, v.name, v.fps), "aria-label": markTitle(m, f, v.name, v.fps), "data-marker": m.kind, "data-frame": String(f), "data-viewer": String(v.i + 1),
        "data-sim": m.sim ? "1" : "0", style: "left:" + pct(f), onclick: () => seekTo(f) }, markShape2(m, color)))));
  }));
  return { rows, vms };
}
const markShape2 = (m, color) => sv("svg", { viewBox: "-7 -7 14 14", "aria-hidden": "true" }, markShape(m, color));
function markSummary(vms) {
  return vms.filter((v) => v.ms.length).map((v) => "Viewer " + (v.i + 1) + " (" + v.name + "): " + v.ms.map((m) => (m.kind === "fall" ? "first fall at frame " + m.frames[0] : MARK_KINDS[m.kind].label.toLowerCase() + " " + m.frames.length + " of " + v.n + " frames")).join(", ") + ".").join(" ");
}
function markNowText(r, f) {   // the raw per-frame values at the current frame
  const parts = viewerMarkers(r).map((v) => { const vals = v.ms.filter((m) => m.vals).map((m) => MARK_KINDS[m.kind].label.toLowerCase() + " " + (f < m.vals.length ? fmt(m.vals[f]) + " cm" : "no data")); return vals.length ? "Viewer " + (v.i + 1) + ": " + vals.join(", ") : ""; }).filter(Boolean);
  return parts.length ? "At this frame · " + parts.join(" · ") : "";
}
function markerLegend(vms) {
  const all = vms.flatMap((v) => v.ms), kinds = ["overlap", "sole", "fall"].filter((k) => all.some((m) => m.kind === k));
  return h("div", { class: "gleg", role: "list", "aria-label": "Marker legend" }, kinds.map((k) => h("span", { class: "gleg-i", role: "listitem", "data-marker": k }, markSwatch(k, all.filter((m) => m.kind === k).every((m) => m.sim)), h("span", { text: markLegendText(k, all) }))));
}
