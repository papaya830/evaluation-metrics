"use strict";
// Pure state and helpers: no DOM. Config and data come from config.js / data.js (built by tools/build_metrics_page.py).
const CONFIG = Object.assign({}, window.EM_CONFIG.theme, window.EM_CONFIG.tabs, window.EM_CONFIG.metrics, { viewer: window.EM_CONFIG.viewer });
const HEADLINE = CONFIG.headline;   // page-side headline rows (registry keys) per interaction type: config/metrics.json
const DATA = window.EM_DATA.data;
const DEMO = window.EM_DEMO || null;   // set only in the demo build (demo.js): the menus are narrowed to configs/demo.yaml
const BUILDER_SPEC = window.EM_DATA.spec;
const PRESETS = window.EM_DATA.presets;   // web/presets/*.json, embedded at build time

const st = { rules: {}, rulesErr: [], rulesNote: "", clip: null, method: 0, frame: 0, play: false, speed: 1, all: false, focus: null, applied: null, applying: false, type: null, add: null };
const CURVE_KEYS = CONFIG.curveKeys;   // rows that have an exported per-frame curve (handshake hand gap)
let ui = {}, raf = 0, last = 0;

// ---- pure helpers (also exported for the node test) -------------------------------------------------
const liveTables = () => (DATA ? DATA.tables.map((t) => (st.applied && st.applied.clip === t.clip_id ? st.applied.table : t)) : []);
const shown = () => liveTables().filter((t) => CONFIG.scenarios[t.header && t.header.scenario]);
const tableOf = (id) => shown().find((t) => t.clip_id === id);
const cur = () => tableOf(st.clip);
const headlineKeys = (t) => HEADLINE[t.header.scenario] || [];
const candName = (c) => CONFIG.names[c] || c;
const candColor = (c) => CONFIG.colors[c] || CONFIG.colors.other;
const candidateList = (cs) => cs.map(candName).join(", ");
const allRows = (t) => t.groups.flatMap((g) => g.rows.map((r) => ({ g: g.group, r })));
const rowId = (r) => r.key + "|" + r.name;
const displayName = (r) => (DATA && DATA.labels && DATA.labels[r.key]) || r.label || r.name;
function fmt(v) {
  if (v === 0) return "0";
  const a = Math.abs(v);
  return a >= 1e5 || a < 1e-3 ? v.toPrecision(3) : String(Number(v.toPrecision(3)));
}
const dirText = (r) => (r.better === "lower" || r.better === "higher" ? r.better + " is better" : "");
const unitText = (r) => (r.unit && r.unit !== "bool" ? r.unit : "");
const isNum = (c) => c.status === "ok" && typeof c.value === "number";
// One chart panel per metric: bars scaled from zero to the larger value in THIS panel only.
function panelOf(t, r, sel, dup) {
  const vmax = Math.max(0, ...r.cells.filter(isNum).map((c) => Math.abs(c.value)));
  const bars = r.cells.map((c, i) => {
    const cand = t.columns[i], base = { cand, selected: i === sel, degenerate: !!c.degenerate };
    if (isNum(c)) {
      return { ...base, kind: c.value === 0 ? "dot" : "bar", value: c.value, frac: vmax ? Math.abs(c.value) / vmax : 0,
               title: r.key + ": " + String(c.value) };
    }
    return { ...base, kind: c.status === "ran" ? "ran" : "na", value: null, reason: c.reason || "", title: r.key + ": " + (c.status === "ran" ? "ran" : "n/a") + (c.reason ? " (" + c.reason + ")" : "") };
  });
  return { key: r.key, name: displayName(r), unit: unitText(r), better: dirText(r), dupOf: dup[rowId(r)] || null,
           headline: headlineKeys(t).includes(r.key), degenerate: bars.some((b) => b.degenerate), bars };
}
function phaseAt(t, wins) {
  for (const w of wins) {
    if (t >= w.start_s && t < w.end_s) {
      if (w.hold_start_s != null && t >= w.hold_end_s) return "release";
      if (w.hold_start_s != null && t >= w.hold_start_s) return "hold";
      return "contact";
    }
  }
  return !wins.length || wins.some((w) => t < w.start_s) ? "approach" : "release";
}
const sharedFrames = (share, W) => Math.floor((share * W + 99) / 100);   // rounded UP: "at least" the share
if (typeof module !== "undefined" && module.exports) {
  module.exports = { panelOf, phaseAt, fmt, HEADLINE, CONFIG, sharedFrames };
}
