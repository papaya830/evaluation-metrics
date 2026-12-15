"use strict";
// Pure state and helpers: no DOM. Config and data come from config.js / data.js (built by tools/build_metrics_page.py).
const CONFIG = Object.assign({}, window.EM_CONFIG.theme, window.EM_CONFIG.tabs, window.EM_CONFIG.metrics, { viewer: window.EM_CONFIG.viewer });
const HEADLINE = CONFIG.headline;   // page-side headline rows (registry keys) per interaction type: config/metrics.json
const DATA = window.EM_DATA.data;
const DEMO = window.EM_DEMO || null;   // set only in the demo build (demo.js): the menus are narrowed to configs/demo.yaml
const BUILDER_SPEC = window.EM_DATA.spec;
const PRESETS = window.EM_DATA.presets;   // web/presets/*.json, embedded at build time

const st = { fall: { rule: "A", pelvis: "", min: "", force: "", chosen: false }, rules: {}, rulesErr: [], rulesNote: "", clip: null, method: 0, frame: 0, play: false, speed: 1, all: false, focus: null, applied: null, applying: false, type: null, add: null };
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
const dirText = (r) => (r.better === "lower" || r.better === "higher" ? "registry convention: " + r.better + " reads as closer to the human; your line decides" : "");
const unitText = (r) => (r.unit && r.unit !== "bool" ? r.unit : "");
const isNum = (c) => c.status === "ok" && typeof c.value === "number";
// the thresholds that decide the fall time of a physics block, by the rule in force (an older block without rule_selected used rule A at the shipped numbers)
function fallKeysFor(b) {
  const sel = b.fall && b.fall.rule_selected, T = b.thresholds || {};
  if (!sel || (sel.rule === "A" && sel.is_default)) return ["fall.rule_a.pelvis_z_m", "fall.rule_a.min_duration_s"];
  if (sel.rule === "C") return ["fall.rule", "fall.rule_c.height_error_m", "fall.rule_c.rotation_error_rad"];
  if (sel.rule === "custom") return ["fall.rule", ...["fall.custom.pelvis_z_m", "fall.custom.min_duration_s", "fall.custom.torso_force_n"].filter((k) => k in T)];
  return ["fall.rule", "fall.rule_a.pelvis_z_m", "fall.rule_a.min_duration_s"];
}

// ---- the viewer's distance line: what the page tells the Godot viewer (window.ibViewer.setMeasure), pure so a test can run it ----------------------------------
// The point is the one the report measured at (meta.hand_gap_point): "wrist origin" -> wrist, "palm point" -> palm, anything else (a hand body) has no line. The reader's target is
// drawn as a neutral tick; only the reader's own target is ever used, never the tool's default verdict. The label is rounded the way the chart's stored series is.
const measurePointOf = (short) => (short === "wrist origin" ? "wrist" : short === "palm point" ? "palm" : null);
const seriesDecimals = (vals) => Math.min(6, Math.max(0, ...(vals || []).map((v) => { const s = String(v), i = s.indexOf("."); return i < 0 || /e/i.test(s) ? 0 : s.length - i - 1; })));
const readerThresholdCm = (lim) => (lim && lim.src === "your passing target" ? lim.cm : null);
const nn = (v) => (v === undefined || v === null ? null : v);
function measureConfig(o) {
  return { show: !!o.show && nn(o.point) !== null, scenario: o.scenario === "hug" ? "hug" : "handshake", point: o.point || "wrist", threshold_cm: nn(o.thresholdCm), fall_frame: nn(o.fallFrame),
    round_decimals: seriesDecimals(o.vals), limit_cm: nn(o.limitCm), limit_frames: o.limitFrames || null };   // limit_*: only the reader's own hard limit (typed or adopted); null draws the line neutral
}

// ---- the reader's hard limit (automatic fail): where it came from, and the words for it ----------------------------------------------------------------------------
// Nothing fails without one. It is typed by the reader, or it is the suggested limit of the scenario file adopted by the reader's click; the tool's own default is never one.
const limitOriginText = (hl) => (hl && hl.origin === "default_adopted" ? "default adopted by you" : "typed by you");
const limitBasisText = (hl) => limitOriginText(hl) + ", basis " + (hl.source || "not recorded") + (hl.scenario_sha256 ? ", from " + hl.scenario_file + " sha256 " + hl.scenario_sha256.slice(0, 12) : "");
const secText = (f, fps) => (f / fps).toFixed(2) + " s";

// ---- thresholds: the basis and the origin the report recorded for each threshold (meta.thresholds, attached to the table as table.thresholds by evalkit/page_data.py) ----
// A value is shown the way evalkit.thresholds.format_value writes it (30.0 -> "30"); the metric -> thresholds table is DATA.threshold_map, the one in evalkit.thresholds.
const fmtThr = (v) => (Array.isArray(v) ? "[" + v.map(fmtThr).join(", ") + "]" : typeof v === "number" && Number.isInteger(v) ? String(v) : String(v));
const thrValue = (e) => fmtThr(e.value) + (e.unit ? " " + e.unit : "");
const originText = (o) => (!o ? "origin not recorded"
  : o.kind === "default" ? "shipped default: " + o.file + " (sha256 " + String(o.sha256).slice(0, 12) + ")"
  : "user value: " + o.from + (o.file ? " (" + o.file + ")" : "") + (o.equals_shipped_default === true ? "; equals the shipped default" : ""));
function thresholdKeysFor(metricKey, thresholds, map) {
  const out = [];
  for (const k of (map || {})[metricKey] || []) {
    if (k === "window") out.push("trigger.tau_m", "trigger.k_frames", "trigger.margin_m");
    else if (k === "success.*") out.push(...Object.keys(thresholds).filter((x) => x.startsWith("success.")));
    else out.push(k);
  }
  return out.filter((k) => thresholds && k in thresholds);
}
// [threshold, basis, origin] texts for one metric, item by item, as the CSV exports write them (same as evalkit.thresholds.describe_for_metric)
function describeThresholds(metricKey, thresholds, map) {
  if (!(metricKey in (map || {}))) return ["", "", ""];
  if (!thresholds) return ["not recorded", "not recorded", "not recorded"];
  const ks = thresholdKeysFor(metricKey, thresholds, map);
  return [ks.map((k) => k + "=" + thrValue(thresholds[k])).join("; "), ks.map((k) => thresholds[k].basis).join("; "), ks.map((k) => thresholds[k].origin.kind).join("; ")];
}
// One chart panel per metric: bars scaled from zero to the larger value in THIS panel only.
function panelOf(t, r, sel, dup) {
  const vmax = Math.max(0, ...r.cells.filter(isNum).map((c) => Math.abs(c.value)));
  const bars = r.cells.map((c, i) => {
    const cand = t.columns[i], base = { cand, selected: i === sel, degenerate: !!c.degenerate };
    if (isNum(c)) {
      return { ...base, kind: c.value === 0 ? "dot" : "bar", value: c.value, frac: vmax ? Math.abs(c.value) / vmax : 0,
               title: r.key + ": " + String(c.value) };
    }
    return { ...base, kind: c.status === "ran" ? "ran" : "na", value: null, reason: c.reason || "", title: r.key + ": " + (c.status === "ran" ? "ran" : "n/a") + (c.reason ? " (" + (typeof plainText === "function" ? plainText(c.reason) : c.reason) + ")" : "") };
  });
  return { key: r.key, name: displayName(r), unit: unitText(r), better: dirText(r), dir: r.better === "lower" || r.better === "higher" ? r.better : "", dupOf: dup[rowId(r)] || null,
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
  module.exports = { panelOf, phaseAt, fmt, HEADLINE, CONFIG, sharedFrames, describeThresholds, thrValue, originText, measureConfig, measurePointOf, seriesDecimals, readerThresholdCm };
}
