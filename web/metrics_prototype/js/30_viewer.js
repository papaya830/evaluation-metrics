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
const CH = { W: 640, H: 236, L: 84, R: 10, T: 14, B: 34, ROW: 10 };   // L: room for the full method names in the rows; B: the time labels sit below the rows
// thr: the flag distance to keep on the plot (undefined = the curve's own, null = none, as for the difference-from-the-human view).
// The vertical axis fits the interaction window (the first window start to the last window end of the shown runs): before it the people are far apart and the curve would squash the part that matters.
function chartScale(t, thr) {
  const cv = t.curves, labels = t.columns.filter((c) => cv.candidates[c]);
  const N = Math.max(cv.human_raw.length, ...labels.map((c) => cv.candidates[c].values.length));
  const win = labels.flatMap((c) => cv.candidates[c].windows || []), a = win.length ? Math.min(...win.map((w) => w[0])) : 0, b = win.length ? Math.max(...win.map((w) => w[1])) : N;
  const top = (fit) => { const s = (arr) => (fit ? arr.slice(a, b) : arr); return Math.max(...(thr === null ? [] : [thr === undefined ? cv.threshold_cm : thr]), ...s(cv.human_raw), ...s(cv.human_scaled.values), ...labels.flatMap((c) => s(cv.candidates[c].values))); };
  const full = top(false), fit = top(true), whole = a === 0 && b >= N;
  return { labels, N, ymax: (whole ? full : fit) * 1.08, plotH: CH.H - CH.T - CH.B - labels.length * CH.ROW, fitted: !whole && fit < full * 0.98, win: [a, b] };
}
const chartX = (t, f) => CH.L + (CH.W - CH.L - CH.R) * f / Math.max(1, chartScale(t).N - 1);
function poly(t, vals, style) {
  const sc = chartScale(t), pts = vals.map((v, i) => chartX(t, i).toFixed(1) + "," + (CH.T + sc.plotH * (1 - v / sc.ymax)).toFixed(1)).join(" ");
  return sv("polyline", { points: pts, fill: "none", style });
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
  const cv = t.curves, thr = lim ? lim.cm : cv.threshold_cm, srcWord = !lim ? "stored rule" : lim.src === "your passing target" ? "your passing target" : /guess/.test(lim.src) ? "shipped default, a guess" : "stored rule", sc = chartScale(t, far ? null : thr), y = (v) => CH.T + sc.plotH * (1 - v / sc.ymax), fps = cv.fps;
  const svg = sv("svg", { viewBox: "0 0 " + CH.W + " " + CH.H, role: "img", "aria-label": far ? "Difference from the human's hand gap per frame, cm" : "Hand gap per frame, cm", style: "width:100%;height:auto" });
  const plot = sv("g", { "clip-path": "url(#gapclip)" });   // curves above the fitted axis are cut off at the top of the plot
  svg.append(sv("defs", {}, sv("clipPath", { id: "gapclip" }, sv("rect", { x: CH.L, y: CH.T, width: CH.W - CH.L - CH.R, height: sc.plotH }))));
  const sel = t.columns[st.method], selWin = (cv.candidates[sel] || Object.values(cv.candidates)[0]).windows;
  selWin.forEach((w) => svg.append(sv("rect", { x: chartX(t, w[0]), y: CH.T, width: chartX(t, w[1]) - chartX(t, w[0]), height: sc.plotH, fill: "rgba(55,138,221,.18)" }, sv("title", { text: "scored window" }))));
  t.header.windows.forEach((w) => { if (w.hold_start_s != null) svg.append(sv("rect", { x: chartX(t, w.hold_start_s * fps), y: CH.T, width: chartX(t, w.hold_end_s * fps) - chartX(t, w.hold_start_s * fps), height: sc.plotH, fill: "rgba(216,90,48,.2)" }, sv("title", { text: "hold" }))); });
  svg.append(sv("line", { class: "axis", x1: CH.L, x2: CH.W - CH.R, y1: y(0), y2: y(0) }), sv("line", { class: "axis", x1: CH.L, x2: CH.L, y1: CH.T, y2: y(0) }),
    sv("text", { class: "cand", x: CH.L - 4, y: y(0) + 3, "text-anchor": "end", text: "0" }), sv("text", { class: "cand", x: CH.L - 4, y: CH.T + 8, "text-anchor": "end", text: fmt(sc.ymax) + " cm" }),
    sv("text", { class: "cand", x: CH.L, y: CH.H - 6, text: "0 s" }), sv("text", { class: "cand", x: CH.W - CH.R, y: CH.H - 6, "text-anchor": "end", text: ((sc.N - 1) / fps).toFixed(2) + " s" }));
  if (!far) svg.append(sv("line", { x1: CH.L, x2: CH.W - CH.R, y1: y(thr), y2: y(thr), style: "stroke:var(--amber-fg);stroke-width:1.5;stroke-dasharray:2 3" }, sv("title", { text: "threshold " + fmt(thr) + " cm: " + (lim && lim.src === "your passing target" ? "your passing target" : cv.threshold_source) })),
    sv("text", { class: "cand", x: CH.L + 6, y: y(thr) - 3, text: "threshold " + fmt(thr) + " cm (" + srcWord + ")" }));
  if (!far) plot.append(poly(t, cv.human_raw, "stroke:var(--muted);stroke-width:1.5;stroke-dasharray:6 4"), poly(t, cv.human_scaled.values, "stroke:var(--muted);stroke-width:1.5;stroke-dasharray:1 4;stroke-linecap:round"));
  sc.labels.forEach((c, k) => {
    const cd = cv.candidates[c], col = candColor(c), vals = cd.values;
    plot.append(poly(t, vals, "stroke:" + col + ";stroke-width:2" + (c === sel ? "" : ";opacity:.6")));
    let best = null;
    cd.windows.forEach((w) => { for (let i = w[0]; i < Math.min(w[1], vals.length); i++) { if (best === null || vals[i] < vals[best]) best = i; } });
    if (best !== null) svg.append(sv("circle", { cx: chartX(t, best), cy: y(vals[best]), r: 4, fill: col, stroke: "var(--card)", "stroke-width": 1.5 }, sv("title", { text: candName(c) + " closest frame " + best + ": " + String(vals[best]) + " cm" })));
    const ry = CH.T + sc.plotH + 6 + k * CH.ROW;     // this candidate's own row: frames under the threshold are shaded
    svg.append(sv("text", { class: "cand", x: CH.L - 4, y: ry + 8, "text-anchor": "end", text: candName(c) }));
    if (!far) runsUnder(vals, thr).forEach(([a, b]) => svg.append(sv("rect", { x: chartX(t, a), y: ry, width: Math.max(1.5, chartX(t, b) - chartX(t, a)), height: CH.ROW - 3, fill: col }, sv("title", { text: candName(c) + " under the threshold, frames " + a + " to " + (b - 1) }))));
  });
  svg.append(plot);
  ui.chartHead = sv("line", { x1: chartX(t, st.frame), x2: chartX(t, st.frame), y1: CH.T, y2: CH.T + sc.plotH, style: "stroke:var(--fg);stroke-width:1.5" });
  svg.append(ui.chartHead);
  const r = cv.rule || {}, ratio = cv.human_scaled.ratio;
  return h("div", { class: "wcard" }, h("h3", { text: far ? "Difference from the human's hand gap per frame (cm)" : "Hand gap per frame (cm)" }), svg,
    sc.fitted ? h("div", { class: "legend", text: "The vertical axis fits the interaction window (frames " + sc.win[0] + " to " + (sc.win[1] - 1) + "); the curve above it, where the people are far apart, is cut off." }) : null,
    far ? h("div", { class: "legend", text: "Each line: how far that robot's hand gap is from the scaled human's at each frame (absolute difference, cm). Solid: " + candidateList(sc.labels) + ". Dot: the frame closest to the human." }) : h("div", { class: "legend" }, "dashed grey: human, raw.  dotted grey: scaled human = human × " + ratio.toFixed(3) + " (" + cv.human_scaled.source + ").  Solid: " + candidateList(sc.labels) + ".  Dot: closest frame.  Rows under the plot: frames under the threshold."),
    far ? null : h("div", { class: "legend", text: "Threshold " + fmt(thr) + " cm: " + (lim && lim.src === "your passing target" ? "your passing target (Rules, step 6)" : cv.threshold_source) + (r.min_frames && !(lim && lim.src === "your passing target") ? "; rule: under the threshold for at least " + r.min_frames + " consecutive window frames" : "") + "." }),
    h("div", { class: "legend", text: "Robot and human frames are aligned by an assumption (frame 0)." }));
}
