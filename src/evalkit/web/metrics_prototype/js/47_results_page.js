"use strict";
// Results tab: bar charts of the ticked metrics for the runs set up on the Viewer page, and the export (46_export_core.js builds the files).
const EXPORT_ITEMS = [["summary", "Metrics summary (CSV)", "One row per metric, grouped like the metrics summary. Includes your pass/fail lines and met or not met."],
  ["flagged", "Flagged frames (CSV)", "The frame numbers and times where the hand gap is flagged. Other metrics have no per-frame values yet."],
  ["charts", "Charts (PNG)", "One image per chart, as shown on this page. A physics viewer's bars are drawn as on the page: dashed and marked simulated, with their notes."],
  ["full", "Full results (report.json)", "The report.json records of these runs, embedded in the page when it was built, for scripts."],
  ["files", "Scenario and rules files", "The settings these numbers were scored with, so someone can rerun them."]];
// shown only on a page with physics runs (InteractionBench results): the physics viewers' own numbers, never written into the kinematic files
const PHYSICS_ITEM = ["physics", "Physics results (CSV)", "One row per measurement of each physics viewer, with its run id, retargeter and controller. Values measured after a fall are marked; a value that is not available is empty, with the reason."];
const KINEMATIC_ITEMS = ["summary", "flagged"];   // these need a kinematic viewer (the charts also take physics viewers: their simulated bars)

function rs() {
  if (!st.rs) st.rs = { on: null, open: false, inc: { summary: true, flagged: false, charts: false, full: false, files: false, physics: true }, off: {}, layout: "table", msg: "" };
  return st.rs;
}
const robotRuns = () => shownTiles(vw()).map((tl, i) => ({ tl, i, run: runOf(tl) })).filter((x) => x.tl.kind === "robot" && !isPhysicsTile(x.tl));   // a physics viewer has no kinematic bars: its numbers are in the physics results below
// The export has its own list: the kinematic viewers (as on the charts) AND the physics viewers that have results, so a page showing only physics viewers can still export them.
const exportRuns = () => shownTiles(vw()).map((tl, i) => ({ tl, i, run: runOf(tl), phys: isPhysicsTile(tl) ? physBlock(tl) : null })).filter((x) => x.tl.kind === "robot" && (!isPhysicsTile(x.tl) || x.phys));
const runMeta = (x) => ({ viewer: x.i + 1, source: x.tl.src, type: x.tl.type, clip: x.tl.clip, method: x.tl.method, mode: x.tl.mode, policy: x.tl.policy,
  ...(x.phys ? { run_id: x.phys.source.run_id, retargeter: x.phys.source.retargeter, controller: x.phys.source.controller, status: x.phys.source.status } : {}) });
const orNull = (v) => (v === undefined ? null : v);
// one physics viewer's measurements as CSV rows (46_export_core.js physicsCsv): what the physics results table shows, with the after-a-fall and coverage notes
function physicsRows(x) {
  const b = x.phys, run = runMeta(x), f = b.fall, it = b.interaction, g = it.hand_gap_cm, tr = b.tracking, cf = b.contact_force, je = cf.joint_effort || {}, cov = b.source.coverage || {};
  const gp = "measured at the " + (g.measurement_point || "point not recorded");   // where the robot's hand gap is measured, from the run's own report (kept in the note: the metric names are the CSV's keys)
  const th = (...keys) => { const T = b.thresholds || {}, ks = keys.filter((k) => k in T); return b.thresholds ? [ks.map((k) => k + "=" + thrValue(T[k])).join("; "), ks.map((k) => T[k].basis).join("; "), ks.map((k) => T[k].origin.kind).join("; ")] : ["not recorded", "not recorded", "not recorded"]; };
  const r = (metric, unit, value, note, thr) => ({ run, metric, unit, value: orNull(value), note: note || "", thr });   // thr: [thresholds, basis, origin] texts for the rows a threshold decides
  const nAfter = orNull(tr.frames_after_first_fall), afterAll = nAfter ? "includes " + nAfter + " frames at or after the first fall" : "";
  const bff = tr.before_first_fall, effort = je.status === "available";
  const effortWhy = effort ? "" : "not available: " + (je.reason || "the outcome holds no effort measurement");
  return [
    r("Frames with physics data", "frames", orNull(b.source.frames_observed) === null ? b.source.kept_frames : b.source.frames_observed, cov.note || "every frame of the clip"),
    r("First fall (either robot)", "s", f.first_fall_time_s, f.first_fall_time_s === null ? "no fall by the rule in force" : "frame " + f.first_fall_frame + "; rule: " + f.robot1.rule, th(...fallKeysFor(b))),
    ...(f.default_rule && f.rule_selected && !f.rule_selected.is_default ? [r("First fall by the default rule A", "s", f.default_rule.first_fall_time_s, f.default_rule.first_fall_time_s === null ? "no fall by rule A" : "frame " + f.default_rule.first_fall_frame + "; rule: " + f.default_rule.text, th("fall.rule_a.pelvis_z_m", "fall.rule_a.min_duration_s"))] : []),
    ...["robot1", "robot2"].map((k, i) => r("Robot " + (i + 1) + " falls at", "s", f[k].time_s, f[k].fell ? "" : "never (rule " + (f.rule_selected ? f.rule_selected.rule : "A") + ")", th(...fallKeysFor(b)))),
    (() => { const lf = limitFacts(x.tl);   // the reader's hard limit on this run's hand gap: only a limit the reader set; otherwise "no limit set"
      return r("Hand gap: your hard limit", "cm", lf ? lf.limit : null, !lf ? "no limit set" : limitBasisText(lf.hl) + "; " + (lf.first === null ? "within the limit (worst " + fmt(lf.worstValue) + " cm at frame " + lf.worst + ")"
        : "FAILS: first past it at frame " + lf.first + " (" + secText(lf.first, lf.fps) + "); worst " + fmt(lf.worstValue) + " cm at frame " + lf.worst + " (" + secText(lf.worst, lf.fps) + ")")); })(),
    ...(() => { const lf = limitFacts(x.tl);   // the structured values of the same result (none when no limit is set)
      return lf ? [r("Hand gap: first frame past your hard limit", "frame", lf.first, lf.first === null ? "no window frame is past the limit" : secText(lf.first, lf.fps)),
        r("Hand gap: worst value in the window", "cm", lf.worstValue, lf.worst === null ? "" : "frame " + lf.worst + " (" + secText(lf.worst, lf.fps) + ")")] : []; })(),
    r("Hand gap, window mean, physics output", "cm", g.physics_window_mean, [g.mark, g.not_observed_mark, gp].filter(Boolean).join("; ")),
    r("Hand gap, window mean before the first fall, physics output", "cm", g.physics_window_mean_before_fall, gp),
    r("Hand gap, window mean after the first fall, physics output", "cm", g.physics_window_mean_after_fall, [g.physics_window_mean_after_fall === null ? "" : "measured after a fall", gp].filter(Boolean).join("; ")),
    ...["robot1", "robot2"].flatMap((k, i) => [
      r("MPJPE, all frames with physics data, robot " + (i + 1), "m", tr.all_frames[k].mpjpe_m, afterAll),
      r("MPJPE before the first fall, robot " + (i + 1), "m", bff && !bff.status ? bff[k].mpjpe_m : null, bff && bff.status ? "not available: " + bff.reason : bff ? "" : "no frame after a fall: see all frames"),
      r("Global position error, all frames with physics data, robot " + (i + 1), "m", tr.all_frames[k].global_position_error_m, afterAll),
      r("Joint angle RMS, all frames with physics data, robot " + (i + 1), "rad", tr.all_frames[k].joint_angle_rms_rad, afterAll),
      r("Ticks with floor contact, robot " + (i + 1), "ticks", cf[k].ticks_with_floor_contact, "of " + cf[k].ticks + " ticks"),
      r("Floor net force peak, robot " + (i + 1), "N", cf[k].floor_net_force_peak_n, "vector sum of the floor contact forces"),
      r("Joint effort clamped share, robot " + (i + 1), "fraction", effort ? je.clamped_fraction[i] : null, effortWhy),
      r("Peak measured joint effort, robot " + (i + 1), "N m", effort ? je.peak_measured_nm[i] : null, effortWhy)]),
    r("Ticks with robot-robot contact", "ticks", cf.robot_robot.ticks_with_contact, "counted from the contact rows, independent of the net force; " + (cf.count_resolution || "")),
    r("Success on the physics output", "", null, "not available: " + it.success.physics.reason)];
}

// The chart viewers: the kinematic robot viewers (their report's numbers) AND the physics viewers, whose numbers are the same kinematic metrics computed on the SIMULATED robot (the
// report's physics_ib.kinematic_on_sim, source sim_qpos). Physics-only metrics (fall, tracking error, contact force) are not charts: they stay in the Physics results table.
const chartRuns = () => shownTiles(vw()).map((tl, i) => ({ tl, i, run: runOf(tl) || physicsOf(tl), phys: isPhysicsTile(tl) ? physBlock(tl) : null })).filter((x) => x.tl.kind === "robot");
// one physics viewer's value for one chart row, as the cell shape the kinematic table uses; the reason when it has none
function simCell(x, key) {
  const k = x.phys && x.phys.kinematic_on_sim, c = k && k.cells[key];
  return c ? { status: c.status, value: c.value, reason: c.reason } : { status: "na", value: null, reason: k ? (k.reason || "the simulated run has no value for this metric") : "this build holds no metric computed on the simulated robot" };
}
// where a simulated value sits in the run: the frames it covers, the first fall and the window start (so a window that begins after the fall is visible next to the number)
function simFacts(x, key) {
  const k = x.phys.kinematic_on_sim, c = k && k.cells[key], ff = x.phys.fall.first_fall_frame, w = k ? k.window_start_frame : null;
  return { frames: c ? c.frames : null, scope: c ? c.scope : null, total: k ? k.frames_total : null, ff, w, after: ff !== null && w !== null && w !== undefined && w >= ff };
}
const simText = (f) => (f.frames === null ? "" : f.frames + (f.scope === "in_window" ? " window frames" : " frames") + (f.total !== null && f.scope !== "in_window" && f.frames < f.total ? " of " + f.total : "") + " · ")
  + "first fall frame " + (f.ff === null ? "none" : f.ff) + " · window starts at frame " + (f.w === null || f.w === undefined ? "n/a" : f.w) + (f.after ? " (after the fall)" : f.ff !== null && f.w !== null && f.w !== undefined ? " (the fall is inside the window)" : "");
// How to read a simulated value on the two charts whose simulated numbers differ most from the kinematic ones. Both were traced to their cause (clips 377 and 1137, GMR PD): they are real
// measurements on the simulated robots, not drawing errors; the text says where they come from. Shown under the chart whenever a simulated bar is on it. Metric definitions are unchanged.
const SIM_READING = {
  sphere_inter_robot_penetration: "In these simulations the two robots do not collide with each other: the model's collision filter lets no geometry of one robot touch the other's, and no robot-robot contact is recorded. "
    + "A robot that falls or moves into the other is not stopped, so the simulated robots can pass through each other. The number is the same sphere approximation as for the kinematic runs, applied to the simulated pose; "
    + "the real collision shapes overlap too (clip 377: 8.8 cm, clip 1137: 10.6 cm). It can also come from the reference pose itself (clip 1137: the first frames, before any fall).",
  foot_penetration_max_depth: "The simulator's floor contact is soft: feet sink into the floor a little under load. This is the simulator's own contact (its recorded contact points show the same depth), not a drawing error. "
    + "In the runs checked (clips 377 and 1137, GMR PD) the feet are below the floor in most frames by a fraction of a millimetre, and this maximum is a single impact frame (at most three frames per robot go deeper than 1 cm). "
    + "A kinematic run has no contact model, so its value is not comparable."
};
const SIM_LEGEND = "Dashed, lighter bars marked \"simulated\" are measured on the simulated robot: the same metric functions run on the simulation's own joint angles (sim_qpos), over the whole clip or its window. They are not the kinematic reference's number for the same retargeter. Beside each one: the frames it covers, the first fall frame and the frame where the window starts. Fall time, tracking error and contact force are not charts; they are in Physics results.";
// the charts of one group, in on-screen order: the rows of the ticked metrics of that group, one panel each (the page and the PNG export both call this)
const panelsFor = (charts, cfirst, ty, all, rows, gid) => { const items = all.filter((x) => x.group === gid);
  return resultPanels(charts, ty, rows.filter((row) => items.some((x) => rowsFor(x, cfirst.run.t).includes(row)))); };
// one chart per ticked metric: a bar per robot viewer (in the viewer's colour), scaled from zero to the larger of the bars and your line. A physics viewer's bar is marked "sim".
function resultPanels(robots, ty, rows) {
  return rows.map((row) => {
    const cells = robots.map((x) => { if (x.phys) return simCell(x, row.key); const mine = x.run && allRows(x.run.t).find((y) => y.r.key === row.key); return mine ? mine.r.cells[x.run.col] : { status: "na", value: null, reason: "no data for this run" }; });
    const p = panelOf({ columns: robots.map((x) => "v" + (x.i + 1)), header: { scenario: ty.id } }, { ...row, cells }, -1, {});
    p.bars.forEach((b, k) => { const x = robots[k]; b.color = CONFIG.viewer.colors[x.i]; b.label = "Viewer " + (x.i + 1); b.selected = true;
      if (x.phys) { b.sim = true; b.run = tileRun(x.tl) || candName(x.tl.method) + " physics"; b.facts = simFacts(x, row.key);
        if (b.kind === "bar" || b.kind === "dot") b.title = "Viewer " + (x.i + 1) + " (simulated): " + row.key + ": " + String(b.value) + " (" + simText(b.facts) + ")";
        else { b.reason = cells[k].reason; b.kind = "phys"; b.title = "Viewer " + (x.i + 1) + ": no value for this viewer: " + plainText(b.reason); } } });
    const rule = linesDoc(ty).rules.find((x) => x.metric === row.key);
    if (rule) {   // the dashed line is your pass/fail line, in the metric's own unit
      const vmax = Math.max(Math.abs(rule.value.value), ...p.bars.filter((b) => b.kind === "bar").map((b) => Math.abs(b.value)));
      p.bars.forEach((b) => { if (b.kind === "bar") b.frac = Math.abs(b.value) / vmax; });
      p.line = { value: rule.value.value, frac: Math.abs(rule.value.value) / vmax };
    }
    p.ctx = { tables: robots.filter((x) => x.run).map((x) => x.run.t), hasSim: robots.some((x) => x.phys) };   // what the chart's note detail reads (never serialised)
    p.simReading = p.bars.some((b) => b.sim) ? SIM_READING[row.key] || null : null;
    // the hand gap has two numbers for a simulated run (the kinematic chart's function, and the physics table's own path): equal in every run so far; shown side by side when they are not
    p.pathNotes = robots.filter((x) => x.phys && x.phys.kinematic_on_sim && x.phys.kinematic_on_sim.hand_gap_two_paths.key === row.key).map((x) => ({ i: x.i, t: x.phys.kinematic_on_sim.hand_gap_two_paths }))
      .filter((q) => q.t.difference_cm !== null && Math.abs(q.t.difference_cm) > 1e-6);
    return p;
  });
}

// ---- export -----------------------------------------------------------------------------------------------------------------------
function saveBlob(name, data, type) {
  const a = h("a", { href: URL.createObjectURL(new Blob([data], { type })), download: name });
  document.body.append(a); a.click(); a.remove();
}
const wrapLines = (text, max) => { const out = []; let cur = ""; for (const w of String(text).split(" ")) { if ((cur + " " + w).trim().length > max && cur) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim(); } if (cur) out.push(cur); return out; };
function pngOf(p, runs) {   // an image of one chart: title above, the runs below, so the picture says where its numbers come from
  if (p.bars.some((b) => b.sim)) return pngOfSimulated(p, runs);   // a chart with a simulated bar carries the page's legend and notes: it cannot be taken for a kinematic result
  const W = 24 + p.bars.length * 56, lines = runs.map((x) => "Viewer " + x.viewer + ": " + [x.source, x.type, "clip " + x.clip, x.method, x.mode, x.policy || "no policy"].join(" · "));
  const H = 34 + 122 + 14 * lines.length + 6, S = 2;
  const svg = sv("svg", { xmlns: SVGNS, width: W * S, height: H * S, viewBox: "0 0 " + W + " " + H },
    sv("rect", { width: W, height: H, fill: "#ffffff" }), sv("text", { x: 8, y: 18, "font-size": 13, "font-weight": 700, fill: "#1d1d1b", "font-family": "sans-serif", text: p.name + (p.unit ? " (" + p.unit + ")" : "") }),
    sv("svg", { x: 0, y: 26, width: W, height: 122, viewBox: "0 0 " + W + " 122" }, sv("style", { text: "line{stroke:#888;stroke-width:1} .thr{stroke:#1d1d1b;stroke-width:1.5;stroke-dasharray:4 3} text{font:10px sans-serif;fill:#1d1d1b} .na{fill:#666}" }), ...panelSvg(p).childNodes),
    ...lines.map((t, k) => sv("text", { x: 8, y: 160 + 14 * k + 10, "font-size": 9, fill: "#444", "font-family": "sans-serif", text: t })));
  return svgToPng(svg, W, H, S, p.name);
}
// the same picture for a chart with simulated bars: wider, with the page's legend, one note per simulated viewer (frames, first fall, window start), "no value" slots with their reason,
// the "Reading the simulated value" note where there is one, and the runs, the physics ones marked simulated. Colours and labels are the page's (Viewer 1, 2, 3).
function pngOfSimulated(p, runs) {
  const NW = 600, MAXC = 118, S = 2, chart = panelSvg(p), ch = Number(chart.getAttribute("viewBox").split(" ")[3]), cw = 24 + p.bars.length * 56, W = Math.max(NW, cw);
  const rows = [];   // [{y-lines}]: text lines with an optional coloured head on the first line
  const add = (text, o = {}) => wrapLines((o.head || "") + text, MAXC).forEach((t, k) => rows.push({ t, k, ...o, gap: k === 0 ? (o.gap || 0) : 0 }));
  add(SIM_LEGEND, { bold: true });
  panelNotes(p).forEach((n) => add(n.text, { head: n.head, color: n.color, gap: 4, mute: n.kind === "reason" }));
  rows.push({ t: "", k: 0, gap: 6 });
  runs.forEach((x) => add("Viewer " + x.viewer + ": " + [x.source, x.type, "clip " + x.clip, x.method, x.mode, x.policy || "no policy"].join(" · ") + (x.run_id ? " · run " + x.run_id + " (simulated, sim_qpos)" : ""), { mute: true }));
  let y = 26 + ch + 12; const ys = rows.map((r) => (y += 11 + r.gap));
  const H = y + 8;
  const note = (r, i) => { const head = r.k === 0 && r.head ? r.head : "", base = { x: 8, y: ys[i], "font-size": 9, "font-family": "sans-serif", fill: r.mute ? "#444" : "#1d1d1b" };
    return head && r.t.startsWith(head) ? sv("text", base, sv("tspan", { fill: r.color || "#1d1d1b", "font-weight": 700, text: head }), sv("tspan", { text: r.t.slice(head.length) })) : sv("text", { ...base, "font-weight": r.bold ? 700 : 400, text: r.t }); };
  const svg = sv("svg", { xmlns: SVGNS, width: W * S, height: H * S, viewBox: "0 0 " + W + " " + H },
    sv("rect", { width: W, height: H, fill: "#ffffff" }), sv("text", { x: 8, y: 18, "font-size": 13, "font-weight": 700, fill: "#1d1d1b", "font-family": "sans-serif", text: p.name + (p.unit ? " (" + p.unit + ")" : "") }),
    sv("svg", { x: 0, y: 26, width: cw, height: ch, viewBox: "0 0 " + cw + " " + ch }, sv("style", { text: "line{stroke:#888;stroke-width:1} .thr{stroke:#1d1d1b;stroke-width:1.5;stroke-dasharray:4 3} text{font:10px sans-serif;fill:#1d1d1b} .na{fill:#666}" }), ...chart.childNodes),
    ...rows.map(note));
  return svgToPng(svg, W, H, S, p.name);
}
function svgToPng(svg, W, H, S, name) {
  return new Promise((ok, no) => {
    const img = new Image(), url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], { type: "image/svg+xml" }));
    img.onload = () => { const c = document.createElement("canvas"); c.width = W * S; c.height = H * S; c.getContext("2d").drawImage(img, 0, 0); URL.revokeObjectURL(url); c.toBlob((b) => b.arrayBuffer().then((buf) => ok(new Uint8Array(buf))), "image/png"); };
    img.onerror = () => no(new Error("could not draw " + name)); img.src = url;
  });
}

// the reader's hard limit of one line for one run, as export text and as separate values: the limit, who set it and its basis, where the run first went past it, the worst value and the
// result. A line with no limit (or no line) says "no limit set" and nothing else: no fail is ever recorded without a limit the reader set.
function limitRecord(dt, fps) {
  const hl = dt && dt.rule.hard_limit;
  if (!hl) return { limit: "no limit set", limitLong: NO_LIMIT_ROW };
  const c = dt.cell, worstV = c.worst_value !== undefined ? c.worst_value : c.value, res = c.status === "fails" ? "fails" : c.status === "not evaluated" ? "not evaluated" : "within limit", t = (f) => (f / fps).toFixed(3);
  return { limit: fmt(hl.value) + " " + hl.unit + " (" + limitBasisText(hl) + "): " + res + (c.first_frame !== undefined ? "; first past it at frame " + c.first_frame + " (" + t(c.first_frame) + " s)" : "")
      + (worstV !== null && worstV !== undefined ? "; worst " + fmt(worstV) + (c.worst_frame !== undefined ? " at frame " + c.worst_frame : "") : ""),
    limitLong: [fmt(hl.value) + " " + hl.unit, limitOriginText(hl).replace(" by you", ""), hl.source, c.first_frame === undefined ? "" : c.first_frame, c.first_frame === undefined ? "" : t(c.first_frame),
      worstV === null || worstV === undefined ? "" : worstV, c.worst_frame === undefined ? "" : c.worst_frame, res] };
}
// everything the export panel can produce for the chosen runs and ticks. The kinematic files (summary, flagged frames, charts) list the kinematic viewers only;
// the physics viewers go to their own file, so a physics run is never given the kinematic run's values.
function exportModel(m) {
  const sel = m.ex.filter((x) => !rs().off[x.i]), kin = sel.filter((x) => !x.phys), phys = sel.filter((x) => x.phys), runs = kin.map(runMeta), s = summary(vw(), m.on);
  const rows = kin.length ? s.groups.flatMap((g) => g.rows.map((row) => ({ group: g.title, metric: displayName(row), unit: unitText(row), line: s.lineText(row),
    thr: describeThresholds(row.key, kin[0] && kin[0].run && kin[0].run.t.thresholds, DATA.threshold_map),       // thresholds this metric depends on, their basis and origin (from the report)
    defThr: (() => { const d = m.ty && kin.map((x) => lineDetails(m.ty, x, row.key)).find(Boolean); return d ? (d.def && d.def.label ? d.def.label : "no default threshold for this metric") : ""; })(),
    cells: kin.map((x) => { const c = s.cell(x, row), dt = m.ty ? lineDetails(m.ty, x, row.key) : null, u = dt && dt.rule.value.unit ? " " + dt.rule.value.unit : "", y = dt && dt.yours, d = dt && dt.def && !dt.def.unavailable ? dt.def : null;
      // your line's detail and the tool's default for this run, as text (table CSV) and as separate values (long CSV)
      return { value: c.n, status: c.chip[1], yours: y ? closenessText(y, u) : "", def: dt ? defaultText(dt.def) : "", ...limitRecord(dt, x.run && runWin(x.run).fps),
        long: dt ? [y ? y.closest : "", y && y.n !== null ? y.under : "", y ? y.margin : "", d ? (d.success ? "yes" : "no") : "", d ? d.label : (dt.def ? "" : "no default threshold for this metric"),
          d && d.closest !== null ? d.closest : "", d ? d.under : "", d && d.margin !== null ? d.margin : ""] : null }; }) }))) : [];
  return { sel, kin, phys, runs, rows, s, physRuns: phys.map(runMeta), physRows: phys.flatMap(physicsRows) };
}
const csvOf = (em) => (rs().layout === "table" ? tableCsv : longCsv)(em.runs, em.rows);
const previewOf = (em) => (em.kin.length ? csvOf(em) : em.phys.length ? physicsCsv(em.physRuns, em.physRows) : "");
function flaggedOf(em, m) {
  const v = vw();
  return em.kin.flatMap((x) => { const f = flagsOf({ ...v, from: x.i + 1, replay: "hand_gap" }), c = x.run && x.run.t.curves && x.run.t.curves.candidates[x.run.t.columns[x.run.col]], fps = x.run && runWin(x.run).fps;   // each run at its own frame rate
    return f.flags.map((fr) => ({ run: runMeta(x), metric: "Hand gap", frame: fr, time_s: (fr / fps).toFixed(3), value: c.values[fr], threshold_cm: f.lim && f.lim.cm, threshold_source: f.lim && f.lim.src })); });
}
// the charts of an export that includes physics viewers: the page's panels (kinematic bars, simulated bars, "no value" slots and notes) for the viewers ticked in the export
function exportChartPanels(m, em) {
  const charts = em.sel.map((x) => ({ ...x, run: x.phys ? physicsOf(x.tl) : x.run })), cfirst = charts.find((x) => x.run), ty = cfirst && typeById(cfirst.tl.type);
  if (!ty) return [];
  const all = CONFIG.bank.metrics.filter((q) => inScope(ty.doc, q)), rows = CONFIG.bank.metrics.filter((q) => m.on.includes(q.scope) && inScope(ty.doc, q)).flatMap((q) => rowsFor(q, cfirst.run.t));
  return CONFIG.bank.groups.filter(([gid]) => gid !== "physical").flatMap(([gid]) => panelsFor(charts, cfirst, ty, all, rows, gid));
}
async function exportFiles(m) {
  const em = exportModel(m), inc = rs().inc, ty = m.ety, files = [];
  if (!em.sel.length) return { files, base: "interactionbench" };
  const first = runMeta(em.sel[0]), base = "interactionbench_" + first.type + "_" + first.clip;
  if (inc.summary && em.kin.length) files.push({ name: base + "_metrics_summary.csv", data: csvOf(em) });
  if (inc.flagged && em.kin.length) files.push({ name: base + "_flagged_frames.csv", data: flaggedCsv(em.runs, flaggedOf(em, m)) });
  if (inc.charts && !em.phys.length && em.kin.length && m.ty) for (const p of resultPanels(em.kin, m.ty, em.s.groups.flatMap((g) => g.rows))) files.push({ name: base + "_chart_" + p.key + ".png", data: await pngOf(p, em.runs) });   // kinematic viewers only: as always
  if (inc.charts && em.phys.length) for (const p of exportChartPanels(m, em)) files.push({ name: base + "_chart_" + p.key + ".png", data: await pngOf(p, em.sel.map(runMeta)) });   // with physics viewers: what the page shows
  if (inc.physics && em.phys.length && DEMO && DEMO.physics) files.push({ name: base + "_physics_results.csv", data: physicsCsv(em.physRuns, em.physRows) });
  if (inc.full) {   // the records as they are; a record gains the NEW key passing_targets only when you set targets (no existing key changes)
    const doc = linesDoc(ty), withTargets = (rec) => {
      const t = tableOf(String(rec.clip_id)), i = t ? t.columns.indexOf(rec.variant) : -1;
      return i < 0 || !doc.rules.length ? rec : { ...rec, passing_targets: RulesCore.verdicts(doc, ty.id === t.header.scenario ? t : { ...t, header: { ...t.header, scenario: ty.id } })[i] };
    };
    files.push({ name: base + "_report.json", data: JSON.stringify(DATA.reports.filter((rec) => em.sel.some((x) => String(rec.clip_id) === x.tl.clip && rec.variant === x.tl.method)).map(withTargets), null, 1) });
  }
  if (inc.files) {
    files.push({ name: base + "_scenario.yaml", data: st.rl && st.rl.type === ty.id ? scenarioText(outDoc(st.rl), "Scenario written by the Rules page for " + ty.name + ".") : ty.scenario });
    files.push({ name: base + "_rules.yaml", data: RulesCore.dump(linesDoc(ty)) });
  }
  return { files, base };
}
async function downloadExport(m) {
  const r = rs();
  try {
    const { files, base } = await exportFiles(m);
    if (!files.length) { r.msg = "Tick at least one item to include."; return render(); }
    if (files.length === 1) saveBlob(files[0].name, files[0].data, "text/plain"); else saveBlob(base + "_export.zip", zipStore(files), "application/zip");
    r.msg = files.length === 1 ? "Downloaded " + files[0].name + "." : "Downloaded " + files.length + " files as one zip.";
  } catch (e) { r.msg = "Export failed: " + e.message; }
  render();
}
function exportPanel(m) {
  const r = rs(), em = exportModel(m), lines = previewOf(em).split("\n").slice(0, em.sel.length + 5).join("\n");
  const items = [...EXPORT_ITEMS, ...(DEMO && DEMO.physics ? [PHYSICS_ITEM] : [])];
  const offWhy = (k) => (KINEMATIC_ITEMS.includes(k) && !em.kin.length ? "Needs a kinematic viewer: the physics viewers' numbers are in Physics results (CSV)."
    : k === "physics" && !em.phys.length ? "No physics viewer is chosen." : null);
  const box = (label, on, set, sub, off) => h("label", { class: "xo" }, h("input", { type: "checkbox", "aria-label": label, checked: on, disabled: !!off, onchange: (e) => { set(e.target.checked); render(); } }), h("span", {}, h("b", { text: label }), h("br"), h("span", { class: "small muted", text: sub })));
  return h("div", { class: "wcard xpanel", role: "dialog", "aria-label": "Export" },
    h("div", { class: "step" }, h("h2", { text: "Export" }), h("button", { onclick: () => { r.open = false; render(); } }, "Close")),
    h("p", { class: "small muted", text: "Choose what to download for the runs on this page. Every file records each run's source, task, clip, method, mode and policy." }),
    h("p", { class: "glabel", text: "What to include" }), items.map(([k, label, sub]) => box(label, r.inc[k] && !offWhy(k), (v) => { r.inc[k] = v; }, offWhy(k) || sub, !!offWhy(k))),
    h("p", { class: "glabel", text: "Which runs" }), m.ex.map((x) => box("Viewer " + (x.i + 1), !r.off[x.i], (v) => { r.off[x.i] = !v; }, tileSummary(x.tl) + (x.phys ? " · run " + x.phys.source.run_id : ""))),
    box("Human mocap values, where available", false, () => {}, "None: the reports hold no per-metric human values.", true),
    h("p", { class: "glabel", text: "CSV layout" }), h("div", { class: "btns" }, [["table", "Like the table (default)"], ["long", "One row per metric per run"]].map(([k, txt]) => h("button", { "aria-pressed": String(r.layout === k), onclick: () => { r.layout = k; render(); } }, txt))),
    h("pre", { class: "code wrap", "aria-label": "CSV preview", text: lines }),
    h("div", { class: "btns" }, h("button", { disabled: !em.sel.length, onclick: () => downloadExport(m) }, "Download"), h("button", { onclick: () => { r.open = false; render(); } }, "Cancel")),
    r.msg ? h("p", { class: "small", role: "status", text: r.msg }) : null);
}

// ---- the tab ----------------------------------------------------------------------------------------------------------------------
function viewerCard(tl, i) {
  const robot = tl.kind === "robot", name = robot ? "Viewer " + (i + 1) : "Human Mocap Reference";
  return h("div", { class: "wcard" }, h("div", { class: "thead" }, h("span", { class: "dotc", style: "background:" + CONFIG.viewer.colors[i] }), h("b", { text: name }),
    robot ? h("span", { class: "chip st-todo", text: tileRun(tl) || candName(tl.method) + " · " + (tl.mode === "physics" ? "physics" : "kinematic") }) : null),
    h("p", { class: "small", text: [tl.src, (typeById(tl.type) || { name: tl.type }).name, "clip " + tl.clip].join(" · ") }),
    h("p", { class: "small muted", text: robot ? (DEMO && DEMO.choices ? "Physics: " + modeName(tl.mode) : "Policy: " + policyName(tl.policy)) : "Not scored: the reference has no bars." }));
}
// Your passing targets, one row per target and one cell per robot viewer: the state as colour AND text, the value, the target, the hard limit if set, and for a per-frame metric the worst frame
// with a button that opens the Viewer at that frame. A summary line above counts the states per viewer.
// ---- the tool's default verdict beside the reader's own line ----------------------------------------------------------------------------------------------
// A reader's pass/fail line is shown with what the tool's own threshold says for the same run, as PLAIN TEXT labelled "at default threshold X (basis)" and with the closest value,
// the frames under and the margin for both. The tool has a default only for the hand-gap lines (its built-in success rule); any other metric says so. The default is for comparison:
// it is never used to colour, order or count runs.
const sgn = (v, f) => (v >= 0 ? "+" : "-") + f(Math.abs(v));
const f2 = (v) => (Math.abs(v) >= 1 ? v.toFixed(2) : fmt(v));
function closenessText(c, unit) {   // {closest, under, n, margin} -> "closest 31.00 cm, 0 of 74 window frames meet it, margin -1.00 cm"
  if (!c) return "not available";
  if (c.n === null) return "value " + f2(c.closest) + unit + " (one value for the whole clip: no frames), margin " + sgn(c.margin, f2) + unit;
  return "closest " + f2(c.closest) + unit + ", " + c.under + " of " + c.n + " window frames meet it, margin " + sgn(c.margin, f2) + unit;
}
// the reader's line: the closest window frame, how many window frames meet it and the margin of the closest frame to the target, from the exported per-frame curve when the line's metric has one;
// otherwise the one value of the clip and its margin. margin > 0: inside the target by that much.
function readerCloseness(t, rule, col, cell) {
  const lim = rule.value.value, atMost = rule.must_be === "at_most", cv = t.curves, ser = cv && cv.metric === rule.metric && cv.candidates && cv.candidates[col];
  if (ser && Array.isArray(ser.values) && Array.isArray(ser.windows)) {
    const vals = [];
    for (const w of ser.windows) for (let i = w[0]; i < Math.min(w[1], ser.values.length); i++) vals.push(ser.values[i]);
    if (vals.length) { const closest = atMost ? Math.min(...vals) : Math.max(...vals); return { closest, under: vals.filter((v) => (atMost ? v <= lim : v >= lim)).length, n: vals.length, margin: atMost ? lim - closest : closest - lim }; }
  }
  return typeof cell.value === "number" ? { closest: cell.value, under: null, n: null, margin: atMost ? lim - cell.value : cell.value - lim } : null;
}
// the tool's default verdict for the run's column, from the report's stored success block and its recorded threshold; null when the tool has none for this metric
function defaultVerdict(t, col, metric) {
  const kind = (DATA.default_verdict_map || {})[metric];
  if (!kind) return null;
  const rec = DATA.reports.find((x) => String(x.clip_id) === String(t.clip_id) && x.variant === col && x.keypoint_profile === "anatomical"), s = rec && rec.result.in_window && rec.result.in_window.success;
  const v = s && (s.distance_std || s.distance_duration || s.box_surface), e = tableThr(t, "success.dist_m");
  if (!v || !v.threshold_label) return { kind, unavailable: "this report holds no default verdict for it" };
  const basis = e ? e.basis : "basis not recorded";
  return { kind, success: v.success, label: v.threshold_label + " (" + basis + ")", closest: v.closest_gap_m === null ? null : v.closest_gap_m * 100, under: v.n_frames_under_threshold, n: v.n_window_frames,
    margin: v.margin_m === null ? null : v.margin_m * 100 };
}
const defaultText = (d) => (!d ? "no default threshold for this metric" : d.unavailable ? "default verdict: " + d.unavailable
  : "default: " + (d.success ? "yes" : "no") + " " + d.label + "; " + (d.closest === null ? "no finite gap in the window" : "closest " + d.closest.toFixed(2) + " cm, " + d.under + " of " + d.n + " window frames under, margin " + sgn(d.margin, (v) => v.toFixed(2)) + " cm")
    + (d.kind === "other" ? " [the default hug rule measures the wrist to the partner's torso, not this line's quantity]" : ""));
// everything for one line and one run: the reader's own detail and the tool's default (used by the card below and by the exports)
function lineDetails(ty, x, key) {
  const doc = linesDoc(ty), k = doc.rules.findIndex((r) => r.metric === key);
  if (k < 0) return null;
  const t = ty.id === x.run.t.header.scenario ? x.run.t : { ...x.run.t, header: { ...x.run.t.header, scenario: ty.id } }, col = x.run.t.columns[x.run.col];
  const rule = doc.rules[k], cell = RulesCore.evaluate(doc, t).rows[k].cells[x.run.col];
  return { rule, cell, yours: cell.status === "not evaluated" ? null : readerCloseness(x.run.t, rule, col, cell), def: defaultVerdict(x.run.t, col, key) };
}
// Every threshold the shown report used, with its value, basis (guess / reported / observed / calibrated), source and origin (shipped default or your value). From the report's
// meta.thresholds; a physics run adds the fall rules from its own block. An older report that recorded none says so.
// Compact: collapsed under a header with the count; one row per threshold (name, value, basis chip, origin chip); the source sentence is in the row's detail (click the row or its info
// button); each shipped file and its sha256 are said once in the footer, and a row's detail names its file only when the footer names several. Only where the text is shown changed.
function thresholdsCard(t, physBlk) {
  const ents = [...Object.entries((t && t.thresholds) || {}), ...Object.entries((physBlk && physBlk.thresholds) || {})];
  if (!ents.length) return h("div", { class: "wcard" }, h("h3", { text: "Thresholds used" }), h("p", { class: "small" }, basisChips(null), " This report records no basis for its thresholds."));
  const ui0 = st.thr || (st.thr = { open: false, rows: {} });
  const files = new Map();   // the shipped files the defaults were read from, each said once in the footer
  ents.forEach(([, e]) => { const o = e.origin; if (o && o.kind === "default") files.set(o.file + "\u0000" + o.sha256, o); });
  const foot = [...files.values()], sameFile = (o) => foot.length === 1 && !!o && o.kind === "default";   // a detail names its file unless the footer names the only one
  const body = h("div", { id: "thr-body", hidden: !ui0.open });
  const trs = [];
  ents.forEach(([key, e], i) => {
    const user = e.origin && e.origin.kind === "user", did = "thr-d" + i, on = !!ui0.rows[i];
    const detail = h("tr", { class: "thrdetail", id: did, hidden: !on, "data-kind": "threshold-detail" }, h("td", { colspan: 5, class: "small muted" },
      h("div", { text: e.basis_source }), sameFile(e.origin) ? null : h("div", { text: originText(e.origin) })));
    const btn = h("button", { class: "small thrinfo", "aria-expanded": String(on), "aria-controls": did, "aria-label": "Source of " + (e.name || key), title: "show or hide the source" }, "i");
    const toggle = () => { ui0.rows[i] = !ui0.rows[i]; detail.hidden = !ui0.rows[i]; btn.setAttribute("aria-expanded", String(!!ui0.rows[i])); };
    btn.addEventListener("click", (ev) => { ev.stopPropagation(); toggle(); });
    trs.push(h("tr", { class: "thrrow", "data-kind": "threshold-row", "data-key": key, onclick: toggle }, h("td", { text: e.name || key, title: key }), h("td", { class: "mono", text: thrValue(e) }),
      h("td", {}, st_chip(e.basis, e.basis, e.basis + ": " + e.basis_source)), h("td", {}, st_chip(user ? "user" : "default", user ? "your value" : "default", originText(e.origin))), h("td", {}, btn)), detail);
  });
  body.append(h("p", { class: "small muted", text: "What each number rests on: guess = picked by us, reported = taken from a source named here (not re-checked), observed = measured on data in hand, calibrated = tuned on clips marked good or bad. Default = read from a shipped file; your value = set by you. Click a row for its source." }),
    h("table", { class: "rtab thrtab" }, h("thead", {}, h("tr", {}, ["Threshold", "Value", "Basis", "Origin", ""].map((x) => h("th", { text: x })))), h("tbody", {}, trs)),
    foot.length ? h("p", { class: "small muted", "data-kind": "threshold-footer", text: "Defaults are read from " + foot.map((o) => originText(o).replace(/^shipped default: /, "")).join("; ") + (foot.length > 1 ? ". A row's detail names its file." : ".") }) : null);
  const head = h("button", { class: "thrhead", "aria-expanded": String(ui0.open), "aria-controls": "thr-body", "data-kind": "thresholds-toggle" }, h("span", { class: "thrcaret", "aria-hidden": "true", text: ui0.open ? "\u25BE " : "\u25B8 " }), "Thresholds used (" + ents.length + ")");
  head.addEventListener("click", () => { ui0.open = !ui0.open; body.hidden = !ui0.open; head.setAttribute("aria-expanded", String(ui0.open)); head.querySelector(".thrcaret").textContent = ui0.open ? "\u25BE " : "\u25B8 "; });
  return h("div", { class: "wcard", "data-kind": "thresholds-card" }, h("h3", {}, head), body);
}
// The shown physics runs against the reader's hard limit on the hand gap (the one metric with a per-frame series): [{tl, name, f}], f = limitFacts (null: no limit set).
const physicsTargets = (ty) => shownTiles(vw()).filter((tl) => isPhysicsTile(tl) && physicsOf(tl) && typeById(tl.type) === ty).map((tl) => ({ tl, name: tileRun(tl) || candName(tl.method) + " physics", f: limitFacts(tl) }));
function physicsTargetsNode(phys) {
  const open = (f) => () => { vw().frame = f; location.hash = "#viewer"; };
  const row = (q) => { const f = q.f, u = f ? " " + f.unit : "";
    return h("div", { class: "small", "data-kind": "physics-target" }, h("b", { text: q.name + ", hand gap: " }),
      !f ? h("span", { "data-kind": "no-limit", text: "no limit set" })
        : f.first === null ? h("span", { "data-kind": "within", text: "within your hard limit of " + fmt(f.limit) + u + " (worst " + fmt(f.worstValue) + u + " at frame " + f.worst + ")" })
        : [statusChip({ status: "fails" }), " fails past " + fmt(f.limit) + u + " (" + limitBasisText(f.hl) + "); first past it at frame " + f.first + " (" + secText(f.first, f.fps) + ") ",
          h("button", { class: "small", onclick: open(f.first), "aria-label": "Open the Viewer at frame " + f.first + " (" + q.name + ", first past the limit)" }, "Open at frame " + f.first),
          " worst " + fmt(f.worstValue) + u + " at frame " + f.worst + " ", h("button", { class: "small", onclick: open(f.worst), "aria-label": "Open the Viewer at frame " + f.worst + " (" + q.name + ", worst)" }, "Open at frame " + f.worst)]); };
  return h("div", { "data-kind": "physics-targets" }, h("h3", { text: "Physics runs" }), phys.map(row));
}
function targetsCard(ty, robots) {
  const doc = linesDoc(ty), live = robots.filter((x) => x.run), phys = physicsTargets(ty);
  if (!doc.rules.length || !(live.length || phys.length)) return null;
  if (!live.length) return h("div", { class: "wcard" }, h("h2", { text: "Your passing targets" }), physicsTargetsNode(phys));
  const rows0 = RulesCore.metricRows(live[0].run.t);
  const results = live.map((x) => ({ x, res: RulesCore.evaluate(doc, ty.id === x.run.t.header.scenario ? x.run.t : { ...x.run.t, header: { ...x.run.t.header, scenario: ty.id } }) }));
  const count = ({ x, res }, s) => res.rows.filter((r) => r.cells[x.run.col].status === s).length;
  const line = results.map((q) => candName(q.x.tl.method) + " (Viewer " + (q.x.i + 1) + "): " + count(q, "fails") + " fail, " + count(q, "not met") + " do not meet target, " + count(q, "met") + " meet target").join("  ·  ");
  const style = "grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) minmax(0,1fr)" + " minmax(0,1.5fr)".repeat(live.length);
  const open = (f) => () => { vw().frame = f; location.hash = "#viewer"; };
  return h("div", { class: "wcard" }, h("h2", { text: "Your passing targets" }),
    h("p", { role: "status", class: "mono", text: line }),
    h("p", { class: "small muted", text: "Under each verdict: yours (closest value, window frames that meet your target, margin) and the tool's default threshold for the same run, labelled with its basis. The default is shown for comparison only: it never colours, orders or counts the runs." }),
    h("div", { class: "grid small muted", style }, h("span", { text: "Metric" }), h("span", { text: "Target" }), h("span", { text: "Hard limit" }), ...live.map((x) => h("span", { text: candName(x.tl.method) + " (Viewer " + (x.i + 1) + ")" }))),
    doc.rules.map((rule, k) => { const m = rows0[rule.metric];
      return h("div", { class: "grid row", style }, h("span", { text: m ? displayName(m) : rule.metric }),
        h("span", { text: RulesCore.WORDS[rule.must_be] + " " + fmt(rule.value.value) + (rule.value.unit ? " " + rule.value.unit : "") }),
        h("span", { "data-kind": rule.hard_limit ? "limit" : "no-limit" }, rule.hard_limit ? "fails past " + fmt(rule.hard_limit.value) + " " + rule.hard_limit.unit : "no limit set", rule.hard_limit ? h("div", { class: "small muted", text: limitBasisText(rule.hard_limit) }) : null),
        ...results.map(({ x, res }) => { const c = res.rows[k].cells[x.run.col], u = rule.value.unit ? " " + rule.value.unit : "", dt = lineDetails(ty, x, rule.metric);
          return h("span", {}, statusChip(c), " ", c.status === "not evaluated" ? null : h("span", { class: "mono", text: fmt(c.value) + u }),
            dt && dt.yours ? h("div", { class: "small muted", "data-kind": "yours" }, "yours: " + closenessText(dt.yours, u)) : null,
            h("div", { class: "small muted", "data-kind": "default" }, defaultText(dt && dt.def)),
            c.first_frame !== undefined ? h("div", { class: "small", "data-kind": "first-past" }, "first past your limit at frame " + c.first_frame + " (" + secText(c.first_frame, x.run.t.header.fps) + ") ", h("button", { class: "small", onclick: open(c.first_frame), "aria-label": "Open the Viewer at frame " + c.first_frame + " (first past the limit)" }, "Open at frame " + c.first_frame)) : null,
            c.worst_frame !== undefined ? h("div", { class: "small" }, "worst " + fmt(c.worst_value) + u + " at frame " + c.worst_frame + " ", h("button", { class: "small", onclick: open(c.worst_frame), "aria-label": "Open the Viewer at frame " + c.worst_frame + " (" + candName(x.tl.method) + ", " + (m ? displayName(m) : rule.metric) + ")" }, "Open at frame " + c.worst_frame)) : null); })); }),
    phys.length ? physicsTargetsNode(phys) : null);
}
function renderResults() {
  const r = rs(), robots = robotRuns(), first = robots.find((x) => x.run), charts = chartRuns(), cfirst = charts.find((x) => x.run), ty = cfirst && typeById(cfirst.tl.type);
  const ex = exportRuns(), firstPhys = ex.find((x) => x.phys), ety = ty || (firstPhys && typeById(firstPhys.tl.type)) || null;   // export works with physics viewers only
  const all = ty ? CONFIG.bank.metrics.filter((m) => inScope(ty.doc, m)) : [], on = r.on || (ty ? tickedFor(ty) : []);
  const set = (scope, v) => { r.on = v ? [...on, scope] : on.filter((x) => x !== scope); render(); };
  const rows = ty ? CONFIG.bank.metrics.filter((m) => on.includes(m.scope) && inScope(ty.doc, m)).flatMap((m) => rowsFor(m, cfirst.run.t)) : [];
  const m = { robots, ty, on, ex, ety };
  const group = ([gid, title]) => {
    const ps = panelsFor(charts, cfirst, ty, all, rows, gid);
    if (gid === "physical" && DEMO && DEMO.physics) return physicsResults();
    if (gid === "physical") return [h("h2", { text: title }), h("p", { class: "small muted", text: "Placeholder: no physics results exist yet, and the repo ties none to a run, so there is nothing to chart here." })];
    return ps.length ? [h("h2", { text: title }), h("div", { class: "cgrid" }, ps.map(panelNode))] : [];
  };
  return h("div", { style: "position:relative" }, h("div", { class: "thead" }, h("div", { style: "flex:1" }, h("h1", { text: "Results" }),
    h("p", { class: "small muted", text: "Results show the metrics you tick as charts, grouped as in the metrics summary. The first group answers \"how accurate is the robot to the human mocap?\" The dashed line, when there is one, is your own pass/fail line." })),
    clipSwitch(), h("button", { "aria-expanded": String(r.open), onclick: () => { r.open = !r.open; r.msg = ""; render(); } }, "Export")),
    r.open ? (ety ? exportPanel(m) : h("p", { class: "small", role: "status", text: "Nothing to export: no viewer shows a run with results." })) : null,
    h("div", { class: "thead" }, h("h2", { text: "What each viewer is showing" }), h("span", { style: "margin-left:auto" }, addViewerButton(() => { location.hash = "#viewer"; }))),
    h("p", { class: "small muted", text: "To compare more runs, add a viewer, choose its run on the Viewer page, then come back here. Each viewer is one bar per chart, in its own colour." }),
    h("div", { class: "vgrid" }, shownTiles(vw()).map((tl, i) => (tl.kind ? viewerCard(tl, i) : null)).filter(Boolean)),
    failBanner(vw(), (f) => { vw().frame = f; location.hash = "#viewer"; }), ...fallBanners(vw()), limitNote(vw()),
    ety ? targetsCard(ety, robots) : null,
    ty ? h("div", { class: "rlayout" }, h("div", { class: "wcard" }, h("h3", { text: "Metrics" }), h("p", { class: "small muted", text: on.filter((s) => all.some((x) => x.scope === s)).length + " of " + all.length + " ticked" }),
      CONFIG.bank.groups.filter(([gid]) => gid !== "physical").flatMap(([gid, title]) => [h("p", { class: "glabel", text: title }), ...all.filter((x) => x.group === gid).map((x) => h("label", { class: "xo" },
        h("input", { type: "checkbox", "aria-label": keyName(x.key), checked: on.includes(x.scope), onchange: (e) => set(x.scope, e.target.checked) }), " " + keyName(x.key)))])), h("div", { class: "wcard" }, charts.some((x) => x.phys) ? h("p", { class: "small", "data-kind": "sim-legend", text: SIM_LEGEND }) : null, CONFIG.bank.groups.flatMap(group)))
      : h("div", {}, h("p", { class: "small", text: "No kinematic robot viewer with results yet. Set one up on the Viewer page." }), ...(DEMO && DEMO.physics ? physicsResults() : [])),
    thresholdsCard(first && first.run && first.run.t, (ex.find((x) => x.phys) || {}).phys),
    h("div", { class: "nav" }, h("button", { onclick: () => { location.hash = "#viewer"; } }, "Back"), h("span")));
}
