"use strict";
// ---- viewer ----------------------------------------------------------------------------------------
function bands(head) {
  const T = head.n_frames / head.fps, s = h("div", { class: "strip", role: "img", "aria-label": "Scored window and hold" });
  for (const w of head.windows) {
    s.append(h("div", { class: "win", title: "scored window", style: "left:" + (100 * w.start_s / T) + "%;width:" + (100 * (w.end_s - w.start_s) / T) + "%" }));
    if (w.hold_start_s != null) s.append(h("div", { class: "hold", title: "hold", style: "left:" + (100 * w.hold_start_s / T) + "%;width:" + (100 * (w.hold_end_s - w.hold_start_s) / T) + "%" }));
  }
  return s;
}
// ---- focus mode: the exported gap curves as an inline-SVG line chart -------------------------------------
// The candidates the chart draws. InteractionBench build: the kinematic curve of the method of every shown viewer of this clip, and for every shown physics viewer its own
// physics curve ("<method>_physics_<controller>") with its first fall; everything else is left out, so a choice on the viewers changes the chart. Other builds: every method with a curve.
const candLabels = (t) => {
  const cv = t.curves, cols = t.columns.filter((c) => cv.candidates[c]);
  if (!(DEMO && DEMO.physics)) return cols;
  const tiles = shownTiles(vw()).filter((tl) => tl.kind === "robot" && tl.clip === t.clip_id), keys = [];
  tiles.forEach((tl) => { if (!keys.includes(tl.method)) keys.push(tl.method); });
  tiles.filter((tl) => tl.mode !== "kinematic").forEach((tl) => { const k = tl.method + "_physics_" + tl.mode; if (!keys.includes(k)) keys.push(k); });
  const got = keys.filter((k) => cv.candidates[k]);
  return got.length ? got : cols;
};
const CH = { W: 640, H: 236, L: (window.EM_DEMO && window.EM_DEMO.viewer && window.EM_DEMO.viewer.chartLeft) || 84, R: 10, T: 14, B: 34, ROW: 10 };   // L: room for the full method names in the rows; B: the time labels sit below the rows
// thr: the flag distance to keep on the plot (undefined = the curve's own, null = none, as for the difference-from-the-human view).
// The vertical axis fits the interaction window (the first window start to the last window end of the shown runs): before it the people are far apart and the curve would squash the part that matters.
function chartScale(t, thr, hard) {
  const cv = t.curves, labels = candLabels(t);
  const N = Math.max(cv.human_raw.length, ...labels.map((c) => cv.candidates[c].values.length));
  const win = labels.flatMap((c) => cv.candidates[c].windows || []), a = win.length ? Math.min(...win.map((w) => w[0])) : 0, b = win.length ? Math.max(...win.map((w) => w[1])) : N;
  const top = (fit) => { const s = (arr) => (fit ? arr.slice(a, b) : arr); return Math.max(...(thr === null ? [] : [thr === undefined ? cv.threshold_cm : thr]), ...(hard == null ? [] : [hard]), ...s(cv.human_raw), ...s(cv.human_scaled.values), ...labels.flatMap((c) => s(cv.candidates[c].values))); };
  const full = top(false), fit = top(true), whole = a === 0 && b >= N;
  return { labels, N, ymax: (whole ? full : fit) * 1.08, plotH: CH.H - CH.T - CH.B - labels.length * CH.ROW, fitted: !whole && fit < full * 0.98, win: [a, b] };
}
const chartX = (t, f) => CH.L + (CH.W - CH.L - CH.R) * f / Math.max(1, chartScale(t).N - 1);
function poly(t, vals, style, sc0, from) {   // sc0: the scale the card was drawn with (so the curves and the lines share one axis); from: index of vals[0]
  const sc = sc0 || chartScale(t), pts = vals.map((v, i) => chartX(t, i + (from || 0)).toFixed(1) + "," + (CH.T + sc.plotH * (1 - v / sc.ymax)).toFixed(1)).join(" ");
  return sv("polyline", { points: pts, fill: "none", style });
}
// The styles of the chart: the plot AND its legend draw from these, so the two cannot drift apart.
const GAP_STYLE = {
  humanRaw: "stroke:var(--muted);stroke-width:1.5;stroke-dasharray:6 4", humanScaled: "stroke:var(--muted);stroke-width:1.5;stroke-dasharray:1 4;stroke-linecap:round",
  threshold: "stroke:var(--amber-fg);stroke-width:1.5;stroke-dasharray:2 3", cursor: "stroke:var(--fg);stroke-width:1.5",
  limit: "stroke:#b3261e;stroke-width:1.5;stroke-dasharray:7 3", fall: "stroke:#b3261e;stroke-width:1.5;stroke-dasharray:3 3", fallFill: "rgba(179,38,30,.07)", fallNeutral: "stroke:var(--muted);stroke-width:1.5;stroke-dasharray:3 3", fallFillNeutral: "rgba(128,128,128,.08)", failSeg: "stroke:#b3261e;stroke-width:3.5;stroke-linecap:round",
  windowFill: "rgba(55,138,221,.18)", holdFill: "rgba(216,90,48,.2)", robot: (col, selected) => "stroke:" + col + ";stroke-width:2" + (selected ? "" : ";opacity:.6"),
};
// the one sentence for what is flagged; the replay panel's "Flagged:" line and the chart legend both use it
const flagText = (lim) => "the hand gap is above " + fmt(lim.cm) + " cm (" + lim.src + ")";
function runsOf(bools) {   // [start, end) runs of true
  const out = []; let a = null;
  bools.forEach((b, i) => { if (b && a === null) a = i; if ((!b || i === bools.length - 1) && a !== null) { out.push([a, b ? i + 1 : i]); a = null; } });
  return out;
}
function runsUnder(vals, thr) {
  const out = []; let a = null;
  vals.forEach((v, i) => { if (v < thr && a === null) a = i; if ((v >= thr || i === vals.length - 1) && a !== null) { out.push([a, v < thr ? i + 1 : i]); a = null; } });
  return out;
}
// lim: {cm, src} the flag distance in use (gapLimit in 32_viewer_page.js): your passing target when you set one, else the curve's own default. The curve values are
// precomputed (tools/export_gap_curves.py); the line, its label, the rows under the plot and the flags are drawn from those values in the page.
function curveCard(t, lim, mode) {
  const far = mode === "far_human";   // the difference-from-the-human view: no threshold, no human curves
  const cv = t.curves, thr = lim ? lim.cm : cv.threshold_cm, srcWord = lim ? lim.src : "stored default", hard = !far && lim && lim.hard != null ? lim.hard : null, sc = chartScale(t, far ? null : thr, hard), y = (v) => CH.T + sc.plotH * (1 - v / sc.ymax), fps = cv.fps;
  const ty = typeOfClip(t.clip_id), lanes = [];   // one lane under the plot per candidate and marker kind that has frames (frames are the same axis as the curves)
  sc.labels.forEach((c) => candMarkers(cv, c, ty).filter((m) => m.kind !== "fall" && m.frames.length).forEach((m) => lanes.push({ c, m })));
  const HH = CH.H + lanes.length * CH.ROW, svg = sv("svg", { viewBox: "0 0 " + CH.W + " " + HH, role: "img", "aria-label": far ? "Difference from the human's hand gap per frame, cm" : "Hand gap per frame, cm", style: "width:100%;height:auto" });
  const plot = sv("g", { "clip-path": "url(#gapclip)" });   // curves above the fitted axis are cut off at the top of the plot
  svg.append(sv("defs", {}, sv("clipPath", { id: "gapclip" }, sv("rect", { x: CH.L, y: CH.T, width: CH.W - CH.L - CH.R, height: sc.plotH }))));
  const sel = t.columns[st.method], selWin = (cv.candidates[sel] || Object.values(cv.candidates)[0]).windows;
  selWin.forEach((w) => svg.append(sv("rect", { x: chartX(t, w[0]), y: CH.T, width: chartX(t, w[1]) - chartX(t, w[0]), height: sc.plotH, fill: GAP_STYLE.windowFill }, sv("title", { text: "scored window" }))));
  t.header.windows.forEach((w) => { if (w.hold_start_s != null) svg.append(sv("rect", { x: chartX(t, w.hold_start_s * fps), y: CH.T, width: chartX(t, w.hold_end_s * fps) - chartX(t, w.hold_start_s * fps), height: sc.plotH, fill: GAP_STYLE.holdFill }, sv("title", { text: "hold" }))); });
  const mine = typeof fallsAreMine === "function" && fallsAreMine(), fallLine = mine ? GAP_STYLE.fall : GAP_STYLE.fallNeutral;
  const falls = sc.labels.filter((c) => cv.candidates[c].fall_s != null).map((c) => ({ c, f: cv.candidates[c].fall_s * fps }));   // a physics run that fell: the first fall time (either robot)
  falls.forEach(({ c, f }) => svg.append(sv("rect", { x: chartX(t, f), y: CH.T, width: Math.max(0, CH.W - CH.R - chartX(t, f)), height: sc.plotH, fill: mine ? GAP_STYLE.fallFill : GAP_STYLE.fallFillNeutral }, sv("title", { text: "after the first fall of the physics run" })),
    sv("line", { x1: chartX(t, f), x2: chartX(t, f), y1: CH.T, y2: CH.T + sc.plotH, style: fallLine }, sv("title", { text: "first fall " + fmt(cv.candidates[c].fall_s) + " s" })),
    sv("text", { class: "cand", x: chartX(t, f) + 4, y: CH.T + 22, fill: mine ? "#b3261e" : "var(--muted)", text: "first fall " + fmt(cv.candidates[c].fall_s) + " s (" + candName(c) + ")" })));
  sc.labels.forEach((c) => candMarkers(cv, c, ty).filter((m) => m.kind === "fall").forEach((m) => { const f = m.frames[0], col = candColor(c);
    svg.append(sv("g", { class: "mk-chart", "data-marker": "fall", "data-frame": f, "data-cand": c, "data-sim": "1", transform: "translate(" + chartX(t, f).toFixed(1) + "," + (CH.T + 8) + ")", style: "cursor:pointer", onclick: () => seekTo(f) },
      sv("title", { text: markTitle(m, f, candName(c), fps) }), sv("rect", { x: -7, y: -7, width: 14, height: 14, fill: "transparent" }), markShape(m, col, 4))); }));
  svg.append(sv("line", { class: "axis", x1: CH.L, x2: CH.W - CH.R, y1: y(0), y2: y(0) }), sv("line", { class: "axis", x1: CH.L, x2: CH.L, y1: CH.T, y2: y(0) }),
    sv("text", { class: "cand", x: CH.L - 4, y: y(0) + 3, "text-anchor": "end", text: "0" }), sv("text", { class: "cand", x: CH.L - 4, y: CH.T + 8, "text-anchor": "end", text: fmt(sc.ymax) + " cm" }),
    sv("text", { class: "cand", x: CH.L, y: HH - 6, text: "0 s" }), sv("text", { class: "cand", x: CH.W - CH.R, y: HH - 6, "text-anchor": "end", text: ((sc.N - 1) / fps).toFixed(2) + " s" }));
  if (!far) svg.append(sv("line", { x1: CH.L, x2: CH.W - CH.R, y1: y(thr), y2: y(thr), style: GAP_STYLE.threshold }, sv("title", { text: "threshold " + fmt(thr) + " cm: " + (lim && lim.src === "your passing target" ? "your passing target" : cv.threshold_source) })),
    sv("text", { class: "cand", x: CH.L + 6, y: y(thr) - 3, text: "threshold " + fmt(thr) + " cm" + (lim && lim.src === "your passing target" ? " (your target)" : "") }));   // short on the plot; the legend says where it comes from
  if (hard !== null) svg.append(sv("line", { x1: CH.L, x2: CH.W - CH.R, y1: y(hard), y2: y(hard), style: GAP_STYLE.limit }, sv("title", { text: "hard limit " + fmt(hard) + " cm: past it the clip fails" })),
    sv("text", { class: "cand", x: CH.W - CH.R - 2, y: y(hard) - 3, "text-anchor": "end", fill: "#b3261e", text: "hard limit " + fmt(hard) + " cm (fails past this)" }));
  if (!far) plot.append(poly(t, cv.human_raw, GAP_STYLE.humanRaw, sc), poly(t, cv.human_scaled.values, GAP_STYLE.humanScaled, sc));
  sc.labels.forEach((c, k) => {
    const cd = cv.candidates[c], col = candColor(c), vals = cd.values;
    plot.append(poly(t, vals, GAP_STYLE.robot(col, c === sel), sc));
    const past = hard === null ? [] : RulesCore.framesPastLimit(cd, hard, "at_most"), pastSet = new Set(past);   // the same frames as the banner, the timeline ticks and the 3D line
    if (hard !== null) runsOf(vals.map((v, f) => pastSet.has(f))).forEach(([a, b]) => plot.append(poly(t, vals.slice(Math.max(0, a - 1), b), GAP_STYLE.failSeg, sc, Math.max(0, a - 1))));   // the frames past the hard limit, in red on the curve
    if (past.length) svg.append(sv("circle", { class: "firstpast", cx: chartX(t, past[0]), cy: y(vals[past[0]]), r: 6, fill: "none", stroke: "#b3261e", "stroke-width": 2.5 }, sv("title", { text: candName(c) + " first past the hard limit: frame " + past[0] + " (" + (past[0] / fps).toFixed(2) + " s)" })));
    let best = null;
    cd.windows.forEach((w) => { for (let i = w[0]; i < Math.min(w[1], vals.length); i++) { if (best === null || vals[i] < vals[best]) best = i; } });
    if (best !== null) svg.append(sv("circle", { cx: chartX(t, best), cy: y(vals[best]), r: 4, fill: col, stroke: "var(--card)", "stroke-width": 1.5 }, sv("title", { text: candName(c) + " closest frame " + best + ": " + String(vals[best]) + " cm" })));
    const ry = CH.T + sc.plotH + 6 + k * CH.ROW;     // this candidate's own row: the frames the rule flags (above the limit, inside its window) are shaded
    if (!far) svg.append(sv("text", { class: "cand", x: CH.L - 4, y: ry + 8, "text-anchor": "end", text: candName(c) }));
    if (!far) runsOf(vals.map((v, f) => v > thr && cd.windows.some((w) => f >= w[0] && f < w[1]))).forEach(([a, b]) => svg.append(sv("rect", { x: chartX(t, a), y: ry, width: Math.max(1.5, chartX(t, b) - chartX(t, a)), height: CH.ROW - 3, fill: col }, sv("title", { text: candName(c) + " flagged, frames " + a + " to " + (b - 1) }))));
  });
  const step = (CH.W - CH.L - CH.R) / Math.max(1, sc.N - 1);   // one frame's width: a marker's click area is no wider, so a click lands on the frame it shows
  lanes.forEach(({ c, m }, j) => {   // the problem markers: one shape per frame, in the run's colour, hollow when simulated; hover gives the depth, click seeks
    const col = candColor(c), ly = CH.T + sc.plotH + 6 + sc.labels.length * CH.ROW + 2 + j * CH.ROW;
    svg.append(sv("text", { class: "cand", x: CH.L - 4, y: ly + 7, "text-anchor": "end", text: MARK_KINDS[m.kind].label.toLowerCase() + (m.sim ? " (sim.)" : "") }));
    m.frames.forEach((f) => svg.append(sv("g", { class: "mk-chart", "data-marker": m.kind, "data-frame": f, "data-cand": c, "data-sim": m.sim ? "1" : "0", transform: "translate(" + chartX(t, f).toFixed(1) + "," + (ly + CH.ROW / 2) + ")", style: "cursor:pointer", onclick: () => seekTo(f) },
      sv("title", { text: markTitle(m, f, candName(c), fps) }), sv("rect", { x: -step / 2, y: -CH.ROW / 2, width: step, height: CH.ROW, fill: "transparent" }), sv("g", { "pointer-events": "none" }, markShape(m, col, 3)))));
  });
  svg.append(plot);
  ui.chartHead = sv("line", { x1: chartX(t, st.frame), x2: chartX(t, st.frame), y1: CH.T, y2: CH.T + sc.plotH, style: GAP_STYLE.cursor });
  svg.append(ui.chartHead);
  const r = cv.rule || {}, ratio = cv.human_scaled.ratio, holdDrawn = t.header.windows.some((w) => w.hold_start_s != null);
  // the legend lists only what is drawn above: robots, human curves, threshold, band(s), dots, cursor and the flagged bars, in the plot's own styles
  const sw = (...kids) => sv("svg", { width: 30, height: 12, viewBox: "0 0 30 12", "aria-hidden": "true" }, ...kids);
  const swLine = (style) => sw(sv("line", { x1: 1, x2: 29, y1: 6, y2: 6, style })), swBox = (fill) => sw(sv("rect", { x: 1, y: 1, width: 28, height: 10, fill }));
  const swDots = (cols) => sw(...cols.map((col, k) => sv("circle", { cx: 8 + k * 14, cy: 6, r: 4, fill: col, stroke: "var(--card)", "stroke-width": 1.5 })));
  const swBars = (cols) => sw(...cols.map((col, k) => sv("rect", { x: 3, y: 1 + k * 5.5, width: 24, height: 4, fill: col })));
  const li = (swatch, text) => h("span", { class: "gleg-i" }, swatch, h("span", { text }));
  const w0 = selWin[0], cols = sc.labels.map((c) => candColor(c));
  const legend = h("div", { class: "gleg", role: "list", "aria-label": "Chart legend" },
    ...sc.labels.map((c) => li(swLine(GAP_STYLE.robot(candColor(c), c === sel)), candName(c) + (far ? " robot: difference from the scaled human" : " robot"))),
    far ? null : li(swLine(GAP_STYLE.humanRaw), "human, raw"),
    far || !cv.human_scaled.values.length ? null : li(swLine(GAP_STYLE.humanScaled), "human scaled to the robot's size (× " + ratio.toFixed(3) + ")"),
    far ? null : li(swLine(GAP_STYLE.threshold), "threshold " + fmt(thr) + " cm (" + srcWord + ")"),
    hard === null ? null : li(swLine(GAP_STYLE.limit), "hard limit " + fmt(hard) + " cm (automatic fail)"),
    hard === null ? null : li(swLine(GAP_STYLE.failSeg), "red on a curve: frames past the hard limit"),
    hard === null ? null : li(sw(sv("circle", { cx: 15, cy: 6, r: 5, fill: "none", stroke: "#b3261e", "stroke-width": 2 })), "red ring: the first frame past the hard limit"),
    w0 ? li(swBox(GAP_STYLE.windowFill), "interaction window (frames " + w0[0] + " to " + (w0[1] - 1) + ", " + candName(sel) + ")") : null,
    holdDrawn ? li(swBox(GAP_STYLE.holdFill), "hold phase") : null,
    li(swDots(cols), far ? "closest to the human (dot on a curve)" : "closest frame (dot on a curve)"),
    ...(() => { const ms = sc.labels.flatMap((c) => candMarkers(cv, c, ty)); return ["overlap", "sole", "fall"].filter((k) => ms.some((m) => m.kind === k && (k === "fall" || m.frames.length))).map((k) => li(markSwatch(k, ms.filter((m) => m.kind === k).every((m) => m.sim), "var(--fg)"), markLegendText(k, ms))); })(),
    ...falls.map(({ c }) => li(swLine(fallLine), "first fall of " + candName(c) + ", " + fmt(cv.candidates[c].fall_s) + " s: the shaded part after it is measured after a fall")),
    li(swLine(GAP_STYLE.cursor), "current frame"),
    far ? null : li(swBars(cols), "bars under the plot, one row per robot. Flagged: " + flagText(lim || { cm: thr, src: srcWord }) + "."));
  return h("div", { class: "wcard" }, h("h3", { text: far ? "Difference from the human's hand gap per frame (cm)" : "Hand gap per frame (cm)" }), legend, svg,
    DEMO && DEMO.viewer3d && DEMO.viewer3d.label ? h("div", { class: "legend", style: "color:#b3261e", text: DEMO.viewer3d.label + "." }) : null,
    sc.fitted ? h("div", { class: "legend", text: "The vertical axis fits the interaction window (frames " + sc.win[0] + " to " + (sc.win[1] - 1) + "); the curve above it, where the people are far apart, is cut off." }) : null,
    !far && r.min_frames && !(lim && lim.src === "your passing target") ? h("div", { class: "legend" }, "Stored success rule: under " + fmt(r.dist_m * 100) + " cm for at least " + r.min_frames + " consecutive window frames. ", basisChips(tableThr(t, "success.dist_m"))) : null,
    h("div", { class: "legend", text: "Robot and human frames are aligned by an assumption (frame 0)." }));
}
