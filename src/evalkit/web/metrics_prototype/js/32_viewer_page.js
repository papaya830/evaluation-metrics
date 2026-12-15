"use strict";
// Viewer tab: up to four viewers side by side, one shared timeline, a replay of one metric, and a collapsible metrics summary.
// The video / 3D panes are placeholders until the retargeting program is attached. Every number comes from the loaded reports and the exported gap curves.
const VIEWER_COUNTS = [1, 2, 3, 4];
const modeName = (id) => (DATA.viewer.modes.find((m) => m.id === id) || {}).name || id;
const policyName = (p) => p || DATA.viewer.policies.none;

function vw() {
  if (DEMO && st.vw && st.vw.type !== st.type) st.vw = null;   // the demo follows the type picked on Library / Rules
  if (!st.vw) {
    const t0 = (DEMO && st.type && shown().find((x) => x.header.scenario === baseOf(typeById(st.type)))) || shown()[0], cols = t0 ? t0.columns : [];
    const tile = (kind, o) => ({ kind, editing: false, src: DATA.library.sources[0], type: t0 ? t0.header.scenario : "", clip: t0 ? t0.clip_id : "", method: cols[0] || "", mode: "kinematic", policy: "", ...o });
    st.vw = { type: st.type, count: (DEMO && DEMO.viewer.count) || 3, panel: false, frame: 0, play: false, speed: 1, only: !DEMO, showGap: true, loop: false, replay: "hand_gap", from: 2,
              tiles: DEMO ? [...DEMO.viewer.defaults.map((d) => (d === "human" ? tile("human") : tile("robot", { method: d.split(":")[0], mode: d.split(":")[1] || "kinematic" }))), tile(null), tile(null)] : [tile("human"), tile("robot"), tile("robot", { method: cols[1] || cols[0] || "" }), tile(null)] };   // 1 human reference, 2 and 3 the two kinematic runs of the first clip
  }
  return st.vw;
}
const tileTable = (tl) => shown().find((x) => x.clip_id === tl.clip && typeById(tl.type) && x.header.scenario === baseOf(typeById(tl.type))) || null;
const runOf = (tl) => {   // {t, col} when this viewer is a kinematic robot run that a loaded report holds, else null: "no data"
  const t = tl.kind === "robot" && tl.mode === "kinematic" ? tileTable(tl) : null, col = t ? t.columns.indexOf(tl.method) : -1;
  return col < 0 ? null : { t, col };
};
// A physics viewer (an InteractionBench simulator run, DEMO.physics[clip][method][controller]): the same table column and frames as the kinematic run, its own hand-gap candidate
// "<method>_physics_<controller>" in the curves. The tile's mode is the controller's id; "kinematic" means no physics.
const physBlock = (tl) => (DEMO && DEMO.physics && DEMO.physics[tl.clip] && DEMO.physics[tl.clip][tl.method] && DEMO.physics[tl.clip][tl.method][tl.mode]) || null;
const physicsOf = (tl) => {
  const t = tl.kind === "robot" && tl.mode !== "kinematic" && physBlock(tl) ? tileTable(tl) : null, col = t ? t.columns.indexOf(tl.method) : -1;
  return col < 0 ? null : { t, col, physics: true, mode: tl.mode };
};
const anyRun = (tl) => runOf(tl) || physicsOf(tl);
const candKey = (run) => run.t.columns[run.col] + (run.physics ? "_physics_" + run.mode : "");
// the words for one run, read from the build's labels (names that came from the runs' saved metadata): "GMR, physics PD"
const tileRun = (tl) => (DEMO && DEMO.labels ? DEMO.labels[tl.method + (tl.mode === "kinematic" ? "" : "_physics_" + tl.mode)] || null : null);
// why a choice has no data (null when it has): Retargeting or Physics of a viewer on its clip
const choiceWhy = (tl, method, mode) => { const c = DEMO && DEMO.choices && DEMO.choices[tl.clip] && DEMO.choices[tl.clip][method]; return c ? c[mode || "kinematic"] || null : null; };
const isPhysicsTile = (tl) => !!(DEMO && DEMO.physics && tl.kind === "robot" && tl.mode !== "kinematic");
const methodLabel = (m) => (DEMO && DEMO.viewer.method_names ? DEMO.viewer.method_names[m] || m : candName(m) + (liveTables().some((t) => t.columns.includes(m)) ? "" : " (no results loaded)"));
const methodOptions = () => DATA.viewer.methods;
const tileSummary = (tl) => [tl.src, (typeById(tl.type) || { name: tl.type }).name, "clip " + tl.clip, ...(tl.kind === "robot" ? (tileRun(tl) ? [tileRun(tl)] : [candName(tl.method), modeName(tl.mode), policyName(tl.policy)]) : [])].join(" · ");
const shownTiles = (r) => r.tiles.slice(0, r.count);
// "Add viewer": the next free slot becomes a retargeted-robot viewer on the same clip as the first robot viewer, set to another retargeter's kinematic run and open for editing, so that
// the choices are in front of the reader. Up to VIEWER_COUNTS' last number of viewers.
const MAX_VIEWERS = VIEWER_COUNTS[VIEWER_COUNTS.length - 1];
function addViewer() {
  const r = vw();
  if (r.count >= MAX_VIEWERS) return false;
  const tl = r.tiles[r.count], prev = r.tiles.slice(0, r.count).reverse().find((x) => x.kind === "robot"), ms = methodOptions();
  if (prev) Object.assign(tl, { src: prev.src, type: prev.type, clip: prev.clip, method: ms[(ms.indexOf(prev.method) + 1) % ms.length] || prev.method });
  Object.assign(tl, { kind: "robot", mode: "kinematic", editing: true });
  r.count++;
  return true;
}
const addViewerButton = (after) => { const full = vw().count >= MAX_VIEWERS;
  return h("button", { class: "primary", "data-kind": "add-viewer", disabled: full, onclick: () => { if (addViewer()) { after(); render(); } },
    title: full ? "All " + MAX_VIEWERS + " viewers are in use." : "Add another viewer to compare runs side by side. Choose its retargeting and physics, then press Done. Up to " + MAX_VIEWERS + " viewers." }, "+ Add viewer"); };

// A run's own frame count, rate and interaction window [from, to): runs of one clip can differ (clip 377: GMR 141 frames at 29.97 fps, window [68, 141);
// OmniRetarget 142 frames at 30.0 fps, window [68, 142)), so flags and the worst frame use the run's own window, not the first viewer's.
const runWin = (run) => {
  const rf = (run.t.run_frames || {})[run.t.columns[run.col]], hd = run.t.header, w = hd.windows[0];
  if (rf) return { n: rf.n_frames, fps: rf.fps, from: rf.window[0], to: rf.window[1] };
  const from = w ? Math.round(w.start_s * hd.fps) : 0;
  return { n: hd.n_frames, fps: hd.fps, from, to: w ? Math.min(hd.n_frames, from + w.frames) : 0 };
};
// the shared timeline covers the longest shown run; the band covers the windows of all shown runs
function geometry(r) {
  const per = shownTiles(r).map((tl, i) => ({ tl, i, run: runOf(tl) })).filter((x) => x.run).map((x) => ({ i: x.i, tl: x.tl, w: runWin(x.run), t: x.run.t }));
  if (per.length) {
    const ws = per.map((x) => x.w);
    return { n: Math.max(...ws.map((w) => w.n)), fps: ws[0].fps, from: Math.min(...ws.map((w) => w.from)), to: Math.max(...ws.map((w) => w.to)), t: per[0].t, per };
  }
  const t = shownTiles(r).map(tileTable).find(Boolean), w = t && t.header.windows[0];   // human viewers only: the report header
  if (!t) return { n: 0, fps: CONFIG.fps, from: 0, to: 0, per: [] };
  const from = w ? Math.round(w.start_s * t.header.fps) : 0;
  return { n: t.header.n_frames, fps: t.header.fps, from, to: w ? Math.min(t.header.n_frames, from + w.frames) : 0, t, per: [] };
}
const winText = (w) => (w.from / w.fps).toFixed(2) + " to " + (w.to / w.fps).toFixed(2) + " s, " + (w.to - w.from) + " frames";
function windowNote(g) {
  if (!g.n) return "No viewer has a loaded report, so there is no timeline.";
  const same = g.per.every((x) => x.w.n === g.per[0].w.n && x.w.from === g.per[0].w.from && x.w.to === g.per[0].w.to && x.w.fps === g.per[0].w.fps);
  const base = g.per.length && !same ? "Interaction window per viewer: " + g.per.map((x) => "Viewer " + (x.i + 1) + " (" + candName(x.tl.method) + ") " + winText(x.w)).join("; ") + ". The runs have different frame counts, so the timeline covers the longest."
    : "The band is the interaction window (" + winText(g.per.length ? g.per[0].w : { from: g.from, to: g.to, fps: g.fps }) + ").";
  return base + " Orange ticks are the frames the replayed metric flags. One timeline drives every viewer.";
}

// flagged frames and the worst frame of the picked viewer for the picked replay, inside that run's own window; only the hand gap has per-frame values (tools/export_gap_curves.py)
// The flag distance of the hand gap: your passing target when you set one for it (at most, in cm), else the curve's own default (the stored success distance on
// handshake; on hug the shipped hug default, a guess, because the hug success rule is to the torso).
function gapLimit(cv, ty) {
  const rule = ty && cv.metric && linesDoc(ty).rules.find((x) => x.metric === cv.metric && x.must_be === "at_most");
  if (rule) return { cm: rule.value.value, src: "your passing target", hard: rule.hard_limit ? rule.hard_limit.value : null };
  return { cm: cv.threshold_cm, src: cv.rule && cv.rule.dist_m ? "stored default: the scenario's success distance, basis reported" : "stored default, basis guess", hard: null };
}
// the hand-gap series of one viewer: values per frame in cm, which wrist pair defines the gap at each frame, and the interaction window [from, to) of that run
function gapSeries(tl) {
  const t = tileTable(tl), cv = t && t.curves;
  if (!cv) return null;
  if (tl.kind === "human") { const w = t.header.windows[0], from = w ? Math.round(w.start_s * t.header.fps) : 0; return { cv, t, vals: cv.human_raw, pair: cv.human_pair_idx, from, to: w ? from + w.frames : cv.human_raw.length }; }
  const run = anyRun(tl), c = run && cv.candidates[candKey(run)];
  if (!c) return null;
  const w = runWin(run);
  return { cv, t, vals: c.values, pair: c.pair_idx, from: w.from, to: w.to };
}
// flagged frames (gap above the limit, inside the window) and the worst frame (largest gap in the window) of a series
function gapStats(s, lim) {
  const frames = Array.from({ length: Math.max(0, Math.min(s.to, s.vals.length) - s.from) }, (_, k) => s.from + k);
  return { flags: frames.filter((f) => s.vals[f] > lim), worst: frames.reduce((b, f) => (b === null || s.vals[f] > s.vals[b] ? f : b), null) };
}
// The "Show me where" list: the metrics chosen for this type on Rules step 4. The hand gap (and how far it is from the human's) have per-frame values; every other
// chosen metric is listed too and says "no per-frame values". Before anything is chosen the config list is shown.
function replayOptions(r) {
  const rob = r.tiles.find((x) => x.kind === "robot"), ty = rob && typeById(rob.type), ticked = ty ? tickedFor(ty) : [], cfg = CONFIG.viewer.replay, out = [];
  CONFIG.bank.metrics.filter((m) => !m.physical && !m.unavailable && ticked.includes(m.scope)).forEach((m) => {
    if (m.scope === "hand_gap") { out.push(cfg.find((x) => x.id === "hand_gap"), cfg.find((x) => x.id === "far_human")); return; }
    const id = CONFIG.viewer.replayOf[m.key] || "m:" + m.key, known = cfg.find((x) => x.id === id);
    out.push(known ? { ...known, perFrame: false } : { id, label: keyName(m.key) + " is flagged", perFrame: false });
  });
  return out.length ? out : cfg;
}
const replaySpec = (r) => replayOptions(r).find((x) => x.id === r.replay) || { id: r.replay, perFrame: false };
// Switch the task: the scenarios that have a report (Handshake clip 377, Hug clip 1137 in the demo). The choice is the page-wide type, so Rules, the Viewer and Results follow it.
// The entries are the task names; a native dropdown cannot show a smaller size inside an entry, so the clip number of the chosen task is the small text beside it.
function clipSwitch() {
  const opts = DATA.library.types.filter((ty) => ty.doc && shown().some((t) => t.header.scenario === baseOf(ty))).flatMap((ty) => ty.clips.map((c) => [ty.id, ty.name, c.clip]));
  const now = opts.find((x) => x[0] === st.type) || opts[0];   // before a task is picked the first entry is the one shown
  return h("div", { class: "fld" }, h("label", { text: "Task" }), h("span", { class: "taskpick" }, h("select", { "aria-label": "Task", onchange: (e) => { const o = opts.find((x) => x[0] === e.target.value); st.type = o[0]; st.clip = o[2]; st.vw = null; st.rs = null; render(); } },
    opts.map(([id, txt]) => h("option", { value: id, selected: id === st.type }, txt))), now ? h("span", { class: "small muted", "data-kind": "task-clip", text: " clip " + now[2] }) : null));
}
function flagsOf(r) {
  const run = anyRun(r.tiles[r.from - 1] || {}), spec = replaySpec(r);
  if (!spec.perFrame) return { flags: [], worst: null, best: null, note: "No per-frame values for this metric in the demo." };
  if (!run || !run.t.curves) return { flags: [], worst: null, best: null, note: "No per-frame gap curve is loaded for that viewer's clip." };
  const cv = run.t.curves, vals = cv.candidates[candKey(run)] && cv.candidates[candKey(run)].values;
  if (!vals) return { flags: [], worst: null, best: null, note: "No gap curve for that method." };
  const w = runWin(run), frames = Array.from({ length: Math.max(0, Math.min(w.to, vals.length) - w.from) }, (_, k) => w.from + k), lim = gapLimit(cv, typeById(r.tiles[r.from - 1].type));
  const score = r.replay === "hand_gap" ? (f) => vals[f] : (f) => Math.abs(vals[f] - cv.human_scaled.values[f]);
  const worst = frames.reduce((b, f) => (b === null || score(f) > score(b) ? f : b), null), best = frames.reduce((b, f) => (b === null || score(f) < score(b) ? f : b), null);   // best = the smallest value in the window
  return { lim, flags: r.replay === "hand_gap" ? frames.filter((f) => vals[f] > lim.cm) : [], worst, best, note: r.replay === "hand_gap" ? "Flagged: " + flagText(lim) + "." : "Worst: the robot's hand gap differs most from the scaled human's. Best: it differs least." };
}

// ---- negative feedback: only from a limit or a fall rule the READER set ------------------------------------------------------------------------------------------------
// The reader's hard limit on a robot viewer's hand-gap curve and where the run went past it; null when the reader set none (nothing is then shown as a fail). The frames are
// RulesCore.framesPastLimit's, the one rule the verdict, the banner, the markers, the red 3D line and the exports share. Window frames only; a value exactly at the limit is not past it.
// the window frame with the largest value of a curve candidate (null when it has none)
function worstInWindows(c) {
  let worst = null;
  for (const w of c.windows) for (let i = w[0]; i < Math.min(w[1], c.values.length); i++) if (worst === null || c.values[i] > c.values[worst]) worst = i;
  return worst;
}
function limitFacts(tl) {
  const ty = tl.kind === "robot" && typeById(tl.type), run = ty && anyRun(tl), cv = run && run.t.curves, c = cv && cv.candidates[candKey(run)];
  if (!c || !Array.isArray(c.windows)) return null;
  const rule = linesDoc(ty).rules.find((x) => x.metric === cv.metric && x.must_be === "at_most" && x.hard_limit);
  if (!rule) return null;
  const frames = RulesCore.framesPastLimit(c, rule.hard_limit.value, rule.must_be);
  const worst = worstInWindows(c);
  return { rule, hl: rule.hard_limit, limit: rule.hard_limit.value, unit: rule.hard_limit.unit, frames, first: frames.length ? frames[0] : null, worst, worstValue: worst === null ? null : c.values[worst], fps: runWin(run).fps };
}
// the frames of every shown robot viewer past the reader's limit (the red ticks on the timeline)
const failFramesOf = (r) => [...new Set(shownTiles(r).flatMap((tl) => { const f = limitFacts(tl); return f ? f.frames : []; }))].sort((x, y) => x - y);
// Every shown robot viewer that FAILS the reader's limit: a per-frame hand gap on any robot run (the physics run too), and a whole-clip metric of a kinematic run
// -> {i, tl, name, value, unit, limit, hl, first, worst (frame, null for a whole-clip metric), fps}
function viewerFailures(r) {
  const out = [];
  shownTiles(r).forEach((tl, i) => {
    const ty = tl.kind === "robot" && typeById(tl.type);
    if (!ty || !linesDoc(ty).rules.some((x) => x.hard_limit)) return;
    const f = limitFacts(tl), run = runOf(tl);
    if (f && f.first !== null) out.push({ i, tl, name: "hand gap", value: f.worstValue, unit: f.unit, limit: f.limit, hl: f.hl, first: f.first, worst: f.worst, fps: f.fps });
    if (!run) return;
    const doc = linesDoc(ty), res = RulesCore.evaluate(doc, ty.id === run.t.header.scenario ? run.t : { ...run.t, header: { ...run.t.header, scenario: ty.id } }), rows = RulesCore.metricRows(run.t);
    res.rows.forEach((row) => {
      const c = row.cells[run.col];
      if (c.status === "fails" && c.first_frame === undefined) out.push({ i, tl, name: rows[row.rule.metric] ? displayName(rows[row.rule.metric]).toLowerCase() : row.rule.metric, value: c.value, unit: row.rule.value.unit, limit: row.rule.hard_limit.value, hl: row.rule.hard_limit, first: null, worst: null, fps: null });
    });
  });
  return out;
}
const failText = (f) => "Fails: " + f.name + " went past your hard limit of " + fmt(f.limit) + " " + f.unit + (f.first !== null
  ? ". First past it at frame " + f.first + " (" + secText(f.first, f.fps) + "); worst " + fmt(f.value) + " " + f.unit + " at frame " + f.worst + " (" + secText(f.worst, f.fps) + ")."
  : ": the clip's value is " + fmt(f.value) + " " + f.unit + ".");
// The banner on the Viewer and on Results. onJump: what a jump button does (the Viewer moves its frame; Results opens the Viewer at it).
function failBanner(r, onJump) {
  const fs = viewerFailures(r), jump = onJump || ((fr) => { r.frame = fr; vsync(); });
  if (!fs.length) return null;
  return h("div", { class: "failmsg", role: "alert" }, fs.map((f) => h("div", {}, h("b", { text: failText(f) }), " (" + (tileRun(f.tl) || candName(f.tl.method)) + ", Viewer " + (f.i + 1) + ") ",
    f.first !== null ? h("button", { class: "small", onclick: () => jump(f.first) }, "Jump to first frame past the limit (" + f.first + ")") : null, " ",
    f.worst !== null ? h("button", { class: "small", onclick: () => jump(f.worst) }, "Jump to worst frame (" + f.worst + ")") : null,
    h("div", { class: "small", "data-kind": "limit-basis", text: "Limit " + fmt(f.limit) + " " + f.unit + ": " + limitBasisText(f.hl) + "." }))));
}
// With no limit set there is nothing negative to show: say so, plainly, and where to set one.
function limitNote(r) {
  const robots = shownTiles(r).filter((tl) => tl.kind === "robot" && typeById(tl.type));
  if (!robots.length || robots.some((tl) => linesDoc(typeById(tl.type)).rules.some((x) => x.hard_limit))) return null;
  return h("p", { class: "small muted", role: "status", "data-kind": "no-limit", text: "No limit set: nothing here is marked as a fail. Set a hard limit on the Rules page (step 6) to turn on automatic fail feedback." });
}
// Physics: a fall banner only from the fall rule the reader chose, in the words of that rule, with the first fall, who fell and the rule's basis. A report made with another rule is
// not shown as a fail (the page cannot recompute a fall); the default rule A on its own is never a fail here.
function fallBanners(r) {
  if (!DEMO || !DEMO.physics) return [];   // only the page with physics runs has a fall to show
  const tiles = physTiles(r);
  if (!tiles.length) return [];
  const f = st.fall;
  if (!f.chosen) return [h("p", { class: "small muted", role: "status", "data-kind": "no-fall-rule", text: "No fall rule chosen: no fall is marked as a fail. Choose one on the Rules page (Fall rule)." })];
  return tiles.map((tl) => {
    const b = physBlock(tl), sel = b.fall.rule_selected, name = (tileRun(tl) || candName(tl.method) + " physics");
    if (!fallMatches(f, b)) return h("p", { class: "small muted", role: "status", "data-kind": "fall-needs-rerun", text: name + ": you chose rule " + f.rule + ", but this report was made with rule " + (sel ? sel.rule : "A") + ", so no fall is marked until the report is rerun with your rule." });
    const keys = Object.keys(b.thresholds || {}).filter((k) => (f.rule === "A" ? /^fall\.rule_a\./ : f.rule === "C" ? /^fall\.rule_c\./ : /^fall\.custom\./).test(k));
    const basis = keys.map((k) => k.replace(/^fall\./, "") + " " + thrValue(b.thresholds[k]) + " (" + b.thresholds[k].basis + ", " + originText(b.thresholds[k].origin) + ")").join("; ");
    const who = ["robot1", "robot2"].filter((k) => b.fall[k].fell).map((k) => "robot " + k.slice(-1) + " fell at " + fmt(b.fall[k].time_s) + " s");
    if (!who.length) return h("p", { class: "small muted", role: "status", "data-kind": "no-fall", text: name + ": no fall by your rule (" + (sel ? sel.text : "rule A") + ")." });
    return h("div", { class: "failmsg", role: "alert", "data-kind": "fall" }, h("b", { text: "Fell: " + name + ": " + who.join(", ") + ". First fall " + fmt(b.fall.first_fall_time_s) + " s (frame " + b.fall.first_fall_frame + ")." }), " ",
      h("button", { class: "small", onclick: () => { r.frame = b.fall.first_fall_frame; vsync(); } }, "Jump to first fall (" + b.fall.first_fall_frame + ")"),
      h("div", { class: "small", text: "Your fall rule: " + (sel ? sel.text : "rule A") + ". Basis: " + (basis || "not recorded") + "." }));
  });
}

// ---- the viewers ------------------------------------------------------------------------------------------------------------------
function tileView(r, i) {
  const tl = r.tiles[i], color = CONFIG.viewer.colors[i];
  const set = (k) => (e) => { tl[k] = e.target.value; if (DEMO && DEMO.choices && tl.kind === "robot" && choiceWhy(tl, tl.method, tl.mode)) tl.mode = "kinematic"; if (DEMO && DEMO.choices) render(); };
  const sel = (label, k, opts) => h("div", { class: "fld" }, h("label", { text: label }), h("select", { "aria-label": label + " of viewer " + (i + 1), onchange: set(k) }, opts.map(([v, txt, why]) => h("option", { value: v, selected: v === tl[k], disabled: !!why, title: why || null }, txt + (why ? " (disabled: " + why + ")" : "")))));
  const types = DATA.library.types.filter((x) => x.doc), ty = typeById(tl.type);
  const head = h("div", { class: "thead" }, h("span", { class: "dotc", style: "background:" + color }), h("b", { text: "Viewer " + (i + 1) }),
    tl.kind ? h("span", { class: "chip st-todo", text: tl.kind === "human" ? "Human mocap" : "Retargeted robot" }) : null,
    tl.kind && !tl.editing ? h("button", { class: "small", onclick: () => { tl.editing = true; render(); } }, "Edit") : null);
  let body;
  if (!tl.kind) {
    body = h("div", { class: "vpick" }, h("p", { class: "sq", text: "What do you want to watch here?" }),
      h("button", { onclick: () => { tl.kind = "human"; tl.editing = true; render(); } }, "Human mocap: the reference clip. Needs a source, task and clip."),
      h("button", { onclick: () => { tl.kind = "robot"; tl.editing = true; render(); } }, "Retargeted robot: one method's result. Also needs a method, mode and policy."));
  } else if (tl.editing) {
    const clips = ty ? ty.clips.map((c) => [c.clip, "Clip " + c.clip]) : [];
    if (clips.length === 1 && tl.clip !== clips[0][0]) tl.clip = clips[0][0];   // the one clip of the task, so hiding the dropdown never leaves the viewer without a clip
    body = h("div", {}, sel("Motion capture source", "src", DATA.library.sources.map((s) => [s, s])),
      h("div", { class: "fld" }, h("label", { text: "Task" }), h("select", { "aria-label": "Task of viewer " + (i + 1), onchange: (e) => { tl.type = e.target.value; const c = typeById(tl.type).clips; tl.clip = c.length ? c[0].clip : ""; if (DEMO) r.tiles.forEach((x) => { x.type = tl.type; x.clip = tl.clip; }); render(); } },
        types.map((x) => h("option", { value: x.id, selected: x.id === tl.type }, x.name)))),
      clips.length > 1 ? sel("Clip", "clip", clips) : null,   // a task with one clip (Handshake 377, Hug 1137) needs no Clip dropdown; tl.clip is set by the Task choice
      tl.kind === "robot" && DEMO && DEMO.choices ? [sel((DEMO.viewer.method_label || "Retargeting method"), "method", methodOptions().map((m) => [m, methodLabel(m), choiceWhy(tl, m, "kinematic")])),
        sel((DEMO.viewer.mode_label || "Mode"), "mode", DATA.viewer.modes.map((m) => [m.id, m.name, choiceWhy(tl, tl.method, m.id)]))]
      : tl.kind === "robot" ? [sel("Retargeting method", "method", methodOptions().map((m) => [m, methodLabel(m)])),
        sel("Mode", "mode", DATA.viewer.modes.map((m) => [m.id, m.name + (m.available ? "" : " (no results yet)")])),
        sel("Policy", "policy", [["", DATA.viewer.policies.none], ...DATA.viewer.policies.examples.map((p) => [p, p + " (example name)"])])] : null,
      h("div", { class: "btns" }, h("button", { onclick: () => { tl.editing = false; render(); } }, "Done"), h("button", { onclick: () => { tl.kind = null; tl.editing = false; render(); } }, "Change type")));
  } else {
    const run = runOf(tl);
    body = h("div", {}, h("p", { class: "small muted", text: tileSummary(tl) }),
      DEMO && demoPane(tl, i, color) || h("div", { class: "vpane", style: "background:" + color }, tl.kind === "human" ? ["Human mocap (the reference)", h("br"), "video placeholder"]
        : ["Viewer " + (i + 1), h("br"), candName(tl.method) + " · " + modeName(tl.mode).toLowerCase(), h("br"), run ? "video placeholder" : "no data for this run"]),
      h("p", { class: "small muted", text: tl.kind === "human" ? "What the people actually did." + (DEMO ? "" : " Placeholder.") : "What the robots did, same moment." + (DEMO ? "" : " Placeholder.") }));
  }
  return h("div", { class: "wcard" }, head, body);
}

// ---- the shared timeline ----------------------------------------------------------------------------------------------------------
function timeline(r, g, fl) {
  const pct = (f) => (g.n > 1 ? (100 * f) / (g.n - 1) : 0) + "%";
  const strip = h("div", { class: "strip", role: "img", "aria-label": "Interaction window and flagged frames" },
    g.to > g.from ? h("div", { class: "win", title: "interaction window", style: "left:" + pct(g.from) + ";width:" + (100 * (Math.min(g.to, g.n) - 1 - g.from) / (g.n - 1)) + "%" }) : null,
    fl.flags.map((f) => h("div", { class: "flag", title: "flagged frame " + f, style: "left:" + pct(f) })),
    failFramesOf(r).map((f) => h("div", { class: "failtick", title: "past your hard limit: frame " + f + ". Click to go to this frame.", "data-frame": f, style: "left:" + pct(f), onclick: () => seekTo(f) })));
  const head = h("div", { class: "head" }); strip.append(head);
  const scrub = h("input", { type: "range", min: 0, max: Math.max(0, g.n - 1), step: 1, value: Math.round(r.frame), "aria-label": "Pause at a frame", oninput: (e) => { r.frame = Number(e.target.value); vsync(); } });
  const text = h("span", { class: "small muted" }), play = h("button", { onclick: () => { r.play = !r.play; if (r.play) { if (r.frame >= g.n - 1) r.frame = 0; last = performance.now(); raf = requestAnimationFrame(vtick); } vsync(); } }, "Play");
  const near = (dir) => { const f = Math.round(r.frame), c = fl.flags.filter((x) => (dir > 0 ? x > f : x < f)); return c.length ? (dir > 0 ? c[0] : c[c.length - 1]) : null; };
  const go = (f) => () => { if (f() !== null) { r.frame = f(); vsync(); } };
  const speed = h("select", { "aria-label": "Speed", onchange: (e) => { r.speed = Number(e.target.value); } }, CONFIG.viewer.speeds.map((s) => h("option", { value: s, selected: s === r.speed }, s + "x")));
  ui.v = { scrub, text, play, head, g, pct };
  const toWindow = h("button", { disabled: !(g.to > g.from), title: "move every viewer to the first frame of the interaction window", onclick: () => { r.frame = g.from; vsync(); } }, "Jump to the interaction");
  const { rows, vms } = markerRows(r, g);
  ui.markNow = h("p", { class: "small mono", "data-kind": "marker-now", text: markNowText(r, Math.round(r.frame)) });
  const markNote = vms.some((v) => v.ms.length) ? [markerLegend(vms), h("p", { class: "small muted", "data-kind": "marker-summary", text: markSummary(vms) + " Click a marker to move every viewer to that frame." })] : [];
  return h("div", {}, h("div", { class: "tlg" }, h("span", { class: "lbl", text: "Timeline" }), strip, ...rows), scrub, text, ui.markNow, ...markNote, h("div", { class: "btns" }, play, toWindow,
    h("button", { disabled: near(-1) === null, onclick: go(() => near(-1)) }, "Previous flagged frame"), h("button", { disabled: near(1) === null, onclick: go(() => near(1)) }, "Next flagged frame"),
    h("button", { disabled: fl.worst === null, onclick: go(() => fl.worst) }, "Jump to worst frame"), h("label", { class: "small", text: "Speed " }, speed)),
    h("p", { class: "small muted", text: windowNote(g) + (failFramesOf(r).length ? " Red ticks are the frames past your hard limit." : "") }));
}
function vsync() {   // update the moving parts without redrawing, so the slider keeps its focus
  const r = vw(), v = ui.v; if (!v) return;
  const f = Math.round(r.frame);
  if (DEMO) demoFrames(f);
  v.scrub.value = String(f); v.play.textContent = r.play ? "Pause" : "Play"; v.head.style.left = v.pct(f);
  v.text.textContent = v.g.n ? "Frame " + f + " of " + v.g.n + " frames · " + (f / v.g.fps).toFixed(2) + " s" + gapReadout(r, f) : "";
  if (ui.gapNow) ui.gapNow.textContent = gapNow(r, f);
  if (ui.markNow) ui.markNow.textContent = markNowText(r, f);
  if (ui.chartHead && v.g.t && v.g.t.curves) { const x = chartX(v.g.t, f); ui.chartHead.setAttribute("x1", x); ui.chartHead.setAttribute("x2", x); }
}
function vtick(ts) {
  const r = vw(); if (!r.play) return;
  const g = ui.v.g, fl = flagsOf(r).flags;
  r.frame = Math.max(0, r.frame + (Math.max(0, ts - last) / 1000) * g.fps * r.speed); last = Math.max(last, ts);   // Play stamps `last` with performance.now() inside a frame that started earlier, so the first ts can be older than last: never step back, never go below frame 0
  if (r.only && fl.length) { if (!fl.includes(Math.floor(r.frame))) { const nx = fl.find((f) => f > r.frame); if (nx !== undefined) r.frame = nx; else if (r.loop) r.frame = fl[0]; else { r.frame = fl[fl.length - 1]; r.play = false; } } }
  else if (r.frame >= g.n - 1) { if (r.loop) r.frame = 0; else { r.frame = g.n - 1; r.play = false; } }
  vsync();
  if (r.play) raf = requestAnimationFrame(vtick);
}
const gapNow = (r, f) => {
  const s = gapSeries(r.tiles[r.from - 1] || {}) || gapSeries(shownTiles(r).find((tl) => gapSeries(tl)) || {});
  return s && f < s.vals.length ? fmt(s.vals[f]) + " cm" : "no data";
};
// "Hand gap now: X cm · Worst: Y cm at frame N" for the viewer chosen in "Jump using the flags of"; empty when there is no per-frame gap for it
function gapReadout(r, f) {
  const spec = replaySpec(r), s = spec.perFrame ? gapSeries(r.tiles[r.from - 1] || {}) : null;
  if (!s) return "";   // a metric without per-frame values has no readout
  if (r.replay === "far_human") {
    const d = (i) => Math.abs(s.vals[i] - s.cv.human_scaled.values[i]), fl = flagsOf(r);
    return " · Difference from the human now: " + (f < s.vals.length ? fmt(d(f)) + " cm" : "no data") + " · Worst: " + (fl.worst === null ? "no data" : fmt(d(fl.worst)) + " cm at frame " + fl.worst);
  }
  const lim = gapLimit(s.cv, typeById(r.tiles[r.from - 1].type)), w = gapStats(s, lim.cm).worst;
  return " · Hand gap now: " + (f < s.vals.length ? fmt(s.vals[f]) + " cm" : "no data") + " · Worst: " + (w === null ? "no data" : fmt(s.vals[w]) + " cm at frame " + w);
}

// ---- replay one metric ------------------------------------------------------------------------------------------------------------
function replayCard(r, fl) {
  const robots = shownTiles(r).map((tl, i) => [tl, i]).filter(([tl]) => tl.kind === "robot");
  const jumpTo = (f) => () => { if (f !== null) { r.frame = f; vsync(); } };   // worst / best frame of the focused metric for the viewer chosen below
  const spec = replaySpec(r), per = spec.perFrame, cvFar = (cv) => ({ ...cv, human_raw: [], human_scaled: { ...cv.human_scaled, values: [] },
    candidates: Object.fromEntries(Object.entries(cv.candidates).map(([k, c]) => [k, { ...c, values: c.values.map((v, i) => Math.abs(v - cv.human_scaled.values[i])) }])) });
  ui.gapNow = h("p", { class: "mono", text: gapNow(r, Math.round(r.frame)) });
  const box = (label, k, off) => h("label", { class: "small" }, h("input", { type: "checkbox", checked: r[k], disabled: !!off, title: off || null, onchange: (e) => { r[k] = e.target.checked; vsync(); } }), " " + label);
  const run = anyRun(r.tiles[r.from - 1] || {});
  return h("div", { class: "wcard" }, h("h2", { text: "2 · Replay one metric" }), h("div", { class: "line" }, clipSwitch(),
    h("div", { class: "fld" }, h("label", { text: "Show me where" }), h("select", { "aria-label": "Show me where", onchange: (e) => { r.replay = e.target.value; render(); } },
      replayOptions(r).map((x) => h("option", { value: x.id, selected: x.id === r.replay }, x.label + (x.perFrame ? "" : " (no per-frame values)"))))),
    h("div", { class: "fld" }, h("label", { text: "Jump using the flags of" }), h("select", { "aria-label": "Jump using the flags of", disabled: !robots.length, onchange: (e) => { r.from = Number(e.target.value); render(); } },
      robots.map(([, i]) => h("option", { value: i + 1, selected: i + 1 === r.from }, "Viewer " + (i + 1))))),
    h("button", { disabled: fl.worst === null, onclick: jumpTo(fl.worst) }, "Jump to worst frame"), h("button", { disabled: fl.best === null, onclick: jumpTo(fl.best) }, "Jump to best frame")),
    h("p", { class: "small muted", text: fl.note + (fl.worst !== null ? " Worst frame: " + fl.worst + ". Best frame: " + fl.best + "." : "") }),
    h("div", {}, box("Only play flagged frames", "only"), " ", box("Loop", "loop"), " ", DEMO ? box("Show hand gap on the clip", "showGap") : box("Draw a line between the two wrists", "line", "needs the video panes, which are placeholders")),
    r.replay === "hand_gap" ? h("div", { class: "line" }, h("div", {}, h("span", { class: "small muted", text: "Hand gap now (first robot viewer)" }), ui.gapNow)) : null,
    !per ? h("div", { class: "wcard" }, h("h3", { text: "Per-frame chart" }), h("p", { class: "small muted", text: "No per-frame values for this metric in the demo." }))   // never the hand-gap curve under another metric's name
      : run && run.t.curves ? (st.frame = Math.round(r.frame), st.method = run.col, curveCard(r.replay === "far_human" ? { ...run.t, curves: cvFar(run.t.curves) } : run.t, gapLimit(run.t.curves, typeById(r.tiles[r.from - 1].type)), r.replay)) : null);   // the chart marks the viewer's method and the current frame
}

// ---- the metrics summary ----------------------------------------------------------------------------------------------------------
// One column per robot viewer: the value, and met / not met / no line against the lines set on the Rules page. Human viewers are not scored.
function summary(r, ticks) {
  const robots = shownTiles(r).map((tl, i) => ({ tl, i, run: runOf(tl) })).filter((x) => x.tl.kind === "robot" && !isPhysicsTile(x.tl));
  const first = robots.find((x) => x.run), ty = first && typeById(first.tl.type), ticked = ticks || (ty ? tickedFor(ty) : []);
  const res = new Map();   // evaluated once per report: the lines of this type against that report's runs
  const evalFor = (run) => { if (!res.has(run.t)) { const doc = linesDoc(ty), tt = ty.id === run.t.header.scenario ? run.t : { ...run.t, header: { ...run.t.header, scenario: ty.id } }; res.set(run.t, RulesCore.evaluate(doc, tt)); } return res.get(run.t); };
  const tally = (x) => { if (!x.run) return "no data"; const k = evalFor(x.run).counts[x.run.col]; return k.evaluated ? k.met + " of " + k.evaluated + " met" + (k.fails ? ", " + k.fails + " fails" : "") : "no lines"; };
  const groups = CONFIG.bank.groups.filter(([g]) => g !== "physical").map(([gid, title]) => ({ title, rows: ty ? CONFIG.bank.metrics.filter((m) => m.group === gid && ticked.includes(m.scope)).flatMap((m) => rowsFor(m, first.run.t)) : [] })).filter((g) => g.rows.length);
  const cell = (x, row) => {
    if (!x.run) return { v: "no data", n: null, chip: ["todo", "no data"] };
    const mine = allRows(x.run.t).find((y) => y.r.key === row.key), c = mine && mine.r.cells[x.run.col];
    if (!c || !isNum(c)) return { v: c && c.status === "ran" ? "ran" : "no data", n: null, chip: ["todo", "no data"] };
    const line = evalFor(x.run).rows.find((y) => y.rule.metric === row.key), st0 = line && line.cells[x.run.col].status;
    return { v: fmt(c.value) + (unitText(row) ? " " + unitText(row) : ""), n: c.value, chip: st0 === "met" ? ["met", "Meets target", "Meets target"] : st0 === "not met" ? ["notmet", "Does not meet target", "Does not meet target"] : st0 === "fails" ? ["fails", "Fails", "Fails: past the hard limit"] : ["todo", "no line"] };
  };
  const lineText = (row) => { const rule = ty && linesDoc(ty).rules.find((x) => x.metric === row.key); return rule ? RulesCore.WORDS[rule.must_be] + " " + fmt(rule.value.value) + " " + rule.value.unit : "no line"; };
  return { robots, groups, tally, cell, ty, evalFor, lineText };
}
// a bank metric's rows in this report: the hand gap is one row per scenario (the type's headline rows that hold numbers), the rest are one row each
function rowsFor(m, t) {
  const rows = allRows(t).filter((y) => y.g !== "success").map((y) => y.r);
  if (m.scope !== "hand_gap") return rows.filter((r) => r.key === m.key);
  const gap = rows.filter((r) => r.key.startsWith("hand_gap") && (HEADLINE[t.header.scenario] || []).includes(r.key));
  return gap.some((r) => r.cells.some(isNum)) ? gap.filter((r) => r.cells.some(isNum)) : gap.slice(0, 1);
}
function summaryPanel(r) {
  const s = summary(r), badge = s.robots.map((x) => s.tally(x).replace(" met", "").replace(/, \d+ fails/, "")).join(" · ") || "no robots";
  if (!r.panel) return h("button", { class: "sidetab", "aria-label": "Open the metrics summary", onclick: () => { r.panel = true; render(); } }, h("b", { text: "Metrics summary" }), h("span", { class: "small muted", text: badge }));
  const style = "grid-template-columns:minmax(0,1.4fr)" + " minmax(0,1fr)".repeat(Math.max(1, s.robots.length));
  return h("div", { class: "wcard" }, h("div", { class: "step" }, h("h2", { text: "3 · Metrics summary" }), h("button", { "aria-label": "Collapse the metrics summary", onclick: () => { r.panel = false; render(); } }, "Collapse")),
    h("p", { class: "small muted", text: "Each viewer's values next to the lines you set on the Rules page. Human mocap viewers are the reference and are not scored." }),
    s.robots.length ? null : h("p", { class: "small", text: "No retargeted robot viewer yet. Choose \"Retargeted robot\" in a viewer to see its metrics here." }),
    s.robots.length ? h("div", { class: "grid small", style }, h("span"), s.robots.map((x) => h("span", {}, h("b", { text: "Viewer " + (x.i + 1) }), h("br"), candName(x.tl.method) + " · " + modeName(x.tl.mode).toLowerCase(), h("br"), s.tally(x)))) : null,
    s.groups.flatMap((g) => [h("p", { class: "glabel", text: g.title }), ...g.rows.map((row) => h("button", { class: "grid row clickable", style, title: "replay this metric", onclick: () => { const id = /^hand_gap/.test(row.metric || row.key) ? "hand_gap" : CONFIG.viewer.replayOf[row.key] || "m:" + (row.metric || row.key); if (replayOptions(r).some((x) => x.id === id)) { r.replay = id; render(); } } },
      h("span", {}, displayName(row), h("br"), h("span", { class: "small muted", text: s.lineText(row) })),
      s.robots.map((x) => { const c = s.cell(x, row); return h("span", {}, h("span", { class: "mono", text: c.v }), " ", st_chip(...c.chip)); })))]),
    h("p", { class: "glabel", text: "Physical (physics runs only)" }), h("p", { class: "small muted", text: "Placeholder: no physics results exist yet, so nothing is shown here." }));
}

// ---- the tab ----------------------------------------------------------------------------------------------------------------------
function renderViewer() {
  const r = vw(); { const o = replayOptions(r); if (!o.some((x) => x.id === r.replay)) r.replay = o[0].id; }
  const g = geometry(r), fl = flagsOf(r);
  ui = {};
  const setup = h("div", { class: "wcard" }, h("div", { class: "line" },
    h("div", { class: "fld" }, addViewerButton(() => {})),
    h("div", { class: "fld" }, h("span", { text: "How many viewers" }), h("div", { class: "btns", role: "group", "aria-label": "How many viewers" }, VIEWER_COUNTS.map((n) => h("button", { "aria-pressed": String(r.count === n), onclick: () => { r.count = n; if (r.from > n) r.from = 2; render(); } }, String(n))))),
    h("label", { class: "small" }, h("input", { type: "checkbox", checked: true, disabled: true, title: "one timeline drives every viewer for now" }), " Keep all viewers on the same frame")),
    h("p", { class: "small muted", text: DEMO && DEMO.physics ? "InteractionBench results in the InteractionBench viewer (" + DEMO.viewer3d.label + "): the kinematic reference and the simulator runs. Choose Retargeting and Physics for a viewer with Edit; a choice without data is disabled and says why." : "Start each viewer by choosing its type. Methods: GMR and OmniRetarget for now. Modes: only kinematic replay has results. Policy names are examples: no policy list exists in the repo." }));
  const watch = h("div", { class: "wcard" }, h("h2", { text: "1 · Watch" }), h("div", { class: "vgrid" }, shownTiles(r).map((_, i) => tileView(r, i))), timeline(r, g, fl));
  const t = (shownTiles(r).map(runOf).find(Boolean) || {}).t;
  const out = h("div", {}, h("h1", { text: "Viewer" }), failBanner(r), ...fallBanners(r), limitNote(r), h("p", { class: "small muted", text: "Watch one or more runs side by side, then compare their metrics. Each viewer has its own source, type, clip, retargeting method, mode and policy." }),
    setup, h("div", { class: "vlayout" }, watch, summaryPanel(r)), replayCard(r, fl), ...(DEMO && DEMO.physics ? physicsCards(r) : []),
    t ? h("details", { class: "card" }, h("summary", { text: "Report details (from report.json)" }), headerBlock(t), checksLine(t), warningsBlock(t)) : null,
    h("div", { class: "nav" }, h("button", { onclick: () => { location.hash = "#rules"; } }, "Back"), h("button", { class: "primary", onclick: () => { location.hash = "#results"; } }, "Next: see results")));
  vsync();
  if (r.play) { last = performance.now(); raf = requestAnimationFrame(vtick); }
  return out;
}
