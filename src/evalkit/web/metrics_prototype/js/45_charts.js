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
      g.append(sv("circle", { cx, cy: base - 4, r: 4, fill: b.color || candColor(b.cand) }), sv("text", { class: "lbl", x: cx, y: base - 12, "text-anchor": "middle", text: "0" }));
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
function panelNode(p) {
  const reasons = new Map();
  p.bars.filter((b) => b.kind === "na" || b.kind === "ran").forEach((b) => { const k = (b.kind === "ran" ? "ran" : "n/a") + (b.reason ? ": " + b.reason : ""); reasons.set(k, [...(reasons.get(k) || []), candName(b.cand)]); });
  return h("div", { class: "cpanel" + (p.dupOf ? " dup" : ""), title: p.key },
    panelSvg(p),
    h("div", {}, h("b", { text: p.name }), p.unit ? h("span", { class: "small muted", text: " (" + p.unit + ")" }) : null),
    p.better ? h("div", { class: "small muted", text: p.better }) : null,
    p.dupOf ? h("span", { class: "badge", text: "same as " + p.dupOf }) : null,
    p.degenerate ? h("span", { class: "badge", text: "near ceiling or nothing to find" }) : null,
    [...reasons].map(([why, who]) => h("div", { class: "small muted", text: who.join(", ") + " " + why })),
    p.bars.filter((b) => b.sim && b.kind !== "phys").map((b) => h("div", { class: "small", "data-kind": "simulated" }, h("b", { style: "color:" + b.color, text: b.label }), " (" + b.run + "): simulated robot, value from the simulation's qpos (sim_qpos), not the kinematic reference of this retargeter · " + simTextOf(b.facts))),
    p.bars.filter((b) => b.kind === "phys").map((b) => h("div", { class: "small", "data-kind": "no-value-physics" }, h("b", { style: "color:" + b.color, text: b.label }), " (" + b.run + "): no value for this viewer: " + (b.reason || "no value on the simulated run") + " · " + simTextOf(b.facts))),
    p.simReading ? h("div", { class: "small", "data-kind": "sim-reading-note" }, h("b", { text: "Reading the simulated value: " }), p.simReading) : null,
    (p.pathNotes || []).map((q) => h("div", { class: "small", "data-kind": "hand-gap-two-paths" }, "Viewer " + (q.i + 1) + " hand gap, two paths: " + fmt(q.t.run_clip_hand_gap_cm) + " cm by the kinematic chart's function (this bar), " + fmt(q.t.physics_block_window_mean_cm) + " cm by the physics table's own path; difference " + fmt(q.t.difference_cm) + " cm (both simulated)")));
}
