"use strict";
// ---- one chart panel (used by the Results tab) ------------------------------------------------------------------------------------
function panelSvg(p) {
  const n = p.bars.length, sw = 56, bw = 34, W = 24 + n * sw, base = 100, top = 22, plot = base - top;
  const sim = p.bars.some((b) => b.sim), H = sim ? 134 : 122;   // a simulated bar gets a second label line ("simulated")
  const svg = sv("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": p.name }, sv("line", { class: "axis", x1: 8, x2: W - 8, y1: base, y2: base }));
  p.bars.forEach((b, i) => {
    const cx = 12 + i * sw + sw / 2, g = sv("g", { title: b.title, opacity: b.degenerate ? 0.4 : (b.selected ? 1 : CONFIG.mutedOpacity) }, sv("title", { text: b.title }));
    if (b.kind === "bar") {
      const hgt = Math.max(2, b.frac * plot);
      g.append(sv("rect", b.sim ? { x: cx - bw / 2, y: base - hgt, width: bw, height: hgt, fill: b.color, "fill-opacity": 0.35, stroke: b.color, "stroke-width": 2, "stroke-dasharray": "4 2", rx: 2, "data-sim": "1" }
                                : { x: cx - bw / 2, y: base - hgt, width: bw, height: hgt, fill: b.color || candColor(b.cand), rx: 2 }),
               sv("text", { class: "lbl", x: cx, y: base - hgt - 4, "text-anchor": "middle", text: fmt(b.value) }));
    } else if (b.kind === "dot") {
      g.append(sv("circle", b.sim ? { cx, cy: base - 4, r: 4, fill: b.color, "fill-opacity": 0.35, stroke: b.color, "stroke-width": 1.5, "stroke-dasharray": "2 1.5", "data-sim": "1" } : { cx, cy: base - 4, r: 4, fill: b.color || candColor(b.cand) }), sv("text", { class: "lbl", x: cx, y: base - 12, "text-anchor": "middle", text: "0" }));
    } else if (b.kind === "phys") {   // a physics viewer in this slot: no kinematic value for this metric, said in the viewer's colour (never a silent gap)
      g.append(sv("text", { class: "na", x: cx, y: base - 10, "text-anchor": "middle", style: "fill:" + b.color + ";font-weight:700", text: "no value" }));
    } else {
      g.append(sv("text", { class: "na", x: cx, y: base - 10, "text-anchor": "middle", text: b.kind === "ran" ? "ran" : "n/a" }));
    }
    const nm = b.label || candName(b.cand), short = nm.length > 9 ? nm.slice(0, 8) + "…" : nm;
    g.append(sv("text", { class: "cand", x: cx, y: base + 13, "text-anchor": "middle", text: short }));
    if (b.sim) g.append(sv("text", { class: "cand", x: cx, y: base + 25, "text-anchor": "middle", style: "font-style:italic", text: "simulated" }));
    svg.append(g);
  });
  if (p.line) svg.append(sv("line", { class: "thr", x1: 8, x2: W - 8, y1: base - p.line.frac * plot, y2: base - p.line.frac * plot }), sv("text", { class: "cand", x: W - 8, y: base - p.line.frac * plot - 3, "text-anchor": "end", text: "your line " + fmt(p.line.value) }));
  return svg;
}
const simTextOf = (f) => (f ? simText(f) : "");
// The notes under one chart as data, so the page and the exported PNG say the same things: [{kind, color, head, text}]. kind: reason | simulated | no-value-physics | sim-reading-note | hand-gap-two-paths.
function panelNotes(p) {
  const out = [], reasons = new Map();
  p.bars.filter((b) => b.kind === "na" || b.kind === "ran").forEach((b) => { const k = (b.kind === "ran" ? "ran" : "n/a") + (b.reason ? ": " + b.reason : ""); reasons.set(k, [...(reasons.get(k) || []), candName(b.cand)]); });
  [...reasons].forEach(([why, who]) => out.push({ kind: "reason", text: who.join(", ") + " " + plainReason(why) }));
  p.bars.filter((b) => b.sim && b.kind !== "phys").forEach((b) => out.push({ kind: "simulated", color: b.color, head: b.label, text: " (" + b.run + "): simulated robot, value from the simulation's qpos (sim_qpos), not the kinematic reference of this retargeter · " + simTextOf(b.facts) }));
  p.bars.filter((b) => b.kind === "phys").forEach((b) => out.push({ kind: "no-value-physics", color: b.color, head: b.label, text: " (" + b.run + "): no value for this viewer: " + plainText(b.reason || "no value on the simulated run") + " · " + simTextOf(b.facts) }));
  if (p.simReading) out.push({ kind: "sim-reading-note", head: "Reading the simulated value: ", text: p.simReading });
  (p.pathNotes || []).forEach((q) => out.push({ kind: "hand-gap-two-paths", text: "Viewer " + (q.i + 1) + " hand gap, two paths: " + fmt(q.t.run_clip_hand_gap_cm) + " cm by the kinematic chart's function (this bar), " + fmt(q.t.physics_block_window_mean_cm) + " cm by the physics table's own path; difference " + fmt(q.t.difference_cm) + " cm (both simulated)" }));
  return out;
}
// ---- the note under a chart: one sentence from the metric's own definition, a direction tag, and the fuller detail behind an info button -------------------------------------
// The sentences, their sources and the plain n/a reasons are in config/metrics.json (metricNotes); each sentence carries the exact quote it comes from. Nothing here is a measurement.
const metricNote = (key) => ((CONFIG.metricNotes || {}).metrics || {})[key] || null;
const plainText = (why) => { const hit = ((CONFIG.metricNotes || {}).naPlain || []).find((x) => new RegExp(x.match).test(why)); return hit ? hit.text : why; };
const plainReason = (why) => { const t = plainText(why); return t === why ? why : "n/a: " + t; };
const dirTag = (p, n) => (n && n.tag) || ((CONFIG.metricNotes || {}).directionWords || {})[p.dir || (n && n.dir)] || "";
function noteDetail(p, n) {
  const c = p.ctx || { tables: [], hasSim: false }, t = c.tables[0], hd = t && t.header, mn = CONFIG.metricNotes, out = [];
  const row = (k, v) => out.push(h("div", { class: "small" }, h("b", { text: k + ": " }), v));
  row("Definition", n.src.map((q, i) => h("span", { class: "notesrc" }, (i ? " · " : "") + "\u201C" + q.quote + "\u201D (" + q.file + ", " + q.where + ")")));
  row("Measured on", n.measured + (/^hand_gap/.test(p.key) && t && t.hand_gap_point ? " This report measured at the " + t.hand_gap_point.short + "." : "")
    + (c.hasSim ? " Bars marked simulated are the same functions run on the simulation's own joint angles; the others are the kinematic reference." : ""));
  const w = hd && hd.windows && hd.windows[0], a = w ? Math.round(w.start_s * hd.fps) : null;
  row("Frames", !hd ? "not available" : n.frames === "window" ? (w ? "frames " + a + " to " + (a + w.frames - 1) + " of " + hd.n_frames + " (the interaction window, " + w.frames + " frames)" : "the interaction window (this clip has none)") : "all " + hd.n_frames + " frames of the clip at " + hd.fps.toFixed(2) + " fps");
  const thr = (n.thr || []).map((k) => (t && t.thresholds && t.thresholds[k]) ? (t.thresholds[k].name || k) + " " + thrValue(t.thresholds[k]) + " (" + t.thresholds[k].basis + ")" : null).filter(Boolean);
  row("Threshold used", ([...thr, ...(n.fixedThr ? [n.fixedThr] : [])].join("; ") || "none") + (thr.length && n.thrWhy ? " (" + n.thrWhy + ")" : ""));
  const rep = t && DATA.reports.find((r) => String(r.clip_id) === String(t.clip_id) && r.keypoint_profile === "anatomical" && r.verified && n.result in r.verified), ver = rep ? rep.verified[n.result] : null;
  if (rep) row("Origin", rep.origin[n.result] + (ver === false ? ". " + mn.unchecked : ""));
  return h("div", { class: "notedetail small muted", hidden: true, "data-kind": "metric-detail" }, out);
}
function panelNote(p) {
  const n = metricNote(p.key), tag = dirTag(p, n);
  if (!n) return tag ? h("div", { class: "small muted", "data-kind": "metric-note" }, h("span", { class: "dirtag", text: tag })) : null;
  const detail = noteDetail(p, n), btn = h("button", { class: "small thrinfo", "aria-expanded": "false", "aria-label": "About " + p.name + ": definition and details", title: "definition and details" }, "i");
  btn.addEventListener("click", () => { detail.hidden = !detail.hidden; btn.setAttribute("aria-expanded", String(!detail.hidden)); });
  return h("div", { "data-kind": "metric-note" }, h("div", { class: "small muted" }, h("span", { "data-kind": "metric-sentence", text: n.sentence + " " }), tag ? h("span", { class: "dirtag", "data-kind": "direction-tag", text: tag }) : null, " ", btn), detail);
}
function panelNode(p) {
  return h("div", { class: "cpanel" + (p.dupOf ? " dup" : ""), title: p.key },
    panelSvg(p),
    h("div", {}, h("b", { text: p.name }), p.unit ? h("span", { class: "small muted", text: " (" + p.unit + ")" }) : null),
    panelNote(p),
    p.dupOf ? h("span", { class: "badge", text: "same as " + p.dupOf }) : null,
    p.degenerate ? h("span", { class: "badge", text: "near ceiling or nothing to find" }) : null,
    panelNotes(p).map((n) => n.kind === "reason" ? h("div", { class: "small muted", text: n.text })
      : h("div", { class: "small", "data-kind": n.kind }, n.head ? h("b", { style: n.color ? "color:" + n.color : "", text: n.head }) : null, n.text)));
}
