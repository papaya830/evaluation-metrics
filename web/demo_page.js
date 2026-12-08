// Demo build only (DEMO is set by demo.js): the replay panes, ready choices for typed values, and the ready pass/fail list. Menus come from configs/demo.yaml.
// Nothing here computes a result: the panes show frames rendered from the stored run files, the lines go through the same RulesCore as v1.

// ---- replay panes: one JPEG per frame, own frame count per run; frames past a run's end hold its last frame -------------------------
const frameInfo = (tl) => { const run = tl.kind === "human" ? "human" : tl.mode === "kinematic" ? tl.method : null, c = run && (DEMO.frames[tl.clip] || {})[run]; return c ? { run, ...c } : null; };
const frameUrl = (tl, f) => { const c = frameInfo(tl); return c ? "frames/" + tl.clip + "/" + c.run + "/" + String(Math.min(f, c.n_frames - 1)).padStart(4, "0") + ".jpg" : null; };
const frameCache = new Map();   // url -> Image, so stepping and playing never wait for the file
const GAP_COLORS = { normal: "#1D9E75", flagged: "#EF9F27", worst: "#E24B4A", fail: "#B3261E" };   // the hand-gap line: green, orange on a flagged frame, red on the worst frame
function framesPane(tl, i, color) {
  const c = frameInfo(tl);
  if (!c) return null;   // no run: the v1 box says "no data for this run"
  const img = h("img", { class: "vimg", alt: "Viewer " + (i + 1) + ": " + (tl.kind === "human" ? "human mocap" : candName(tl.method)) + " replay", style: "width:100%;height:auto;display:block;background:#fff" });
  const cap = h("p", { class: "small muted" });
  // the hand-gap line: wrist positions projected into this clip's fixed camera when the frames were rendered (tools/render_demo_frames.py, overlay.json)
  const ov = (DEMO.overlay[tl.clip] || {})[c.run], s = gapSeries(tl);
  let svg = null, line = null, ends = null, label = null, stats = null, lim = null;
  if (ov && s) {
    lim = gapLimit(s.cv, typeById(tl.type)); stats = gapStats(s, lim.cm);
    line = sv("line", { "stroke-width": 3, "stroke-linecap": "round" }); ends = [sv("circle", { r: 5, stroke: "#fff", "stroke-width": 1.5 }), sv("circle", { r: 5, stroke: "#fff", "stroke-width": 1.5 })];
    label = sv("text", { "font-size": 15, "font-weight": 700, "text-anchor": "middle", fill: "#fff", stroke: "#1d1d1b", "stroke-width": 3.5, "paint-order": "stroke", "font-family": "sans-serif" });
    svg = sv("svg", { viewBox: "0 0 " + ov.size[0] + " " + ov.size[1], "aria-label": "Hand gap drawn on the replay", style: "position:absolute;inset:0;width:100%;height:100%;pointer-events:none" }, line, ...ends, label);
  }
  (ui.imgs = ui.imgs || []).push({ tl, img, cap, c, ov, s, stats, lim, svg, line, ends, label });
  for (let k = 0; k < c.n_frames; k++) { const u = frameUrl(tl, k); if (!frameCache.has(u)) { const im = new Image(); im.src = u; frameCache.set(u, im); } }
  return h("div", {}, h("div", { style: "position:relative;border:3px solid " + color + ";border-radius:6px;overflow:hidden;line-height:0" }, img, svg), cap);
}
function demoGap(x, f) {   // draw the gap of this pane's run at frame f
  if (!x.svg) return;
  const w = x.ov.wrists[f], v = x.s.vals[f], k = x.s.pair && x.s.pair[f], on = vw().showGap && w && v !== undefined && k !== undefined;
  x.svg.style.display = on ? "" : "none";
  if (!on) return;
  const hard = x.lim && x.lim.hard != null && v > x.lim.hard && f >= x.s.from && f < x.s.to;   // past the hard limit: the clip fails on this frame
  const a = w[Math.floor(k / 2)], b = w[2 + (k % 2)], kind = hard ? "fail" : f === x.stats.worst ? "worst" : x.stats.flags.includes(f) ? "flagged" : "normal", col = GAP_COLORS[kind];
  x.line.setAttribute("stroke-width", kind === "fail" ? 6 : 3);
  x.line.setAttribute("x1", a[0]); x.line.setAttribute("y1", a[1]); x.line.setAttribute("x2", b[0]); x.line.setAttribute("y2", b[1]); x.line.setAttribute("stroke", col);
  x.ends.forEach((e, j) => { e.setAttribute("cx", (j ? b : a)[0]); e.setAttribute("cy", (j ? b : a)[1]); e.setAttribute("fill", col); });
  x.label.textContent = fmt(v) + " cm" + (kind === "fail" ? " (past the limit)" : kind === "worst" ? " (worst)" : "");
  x.label.setAttribute("x", (a[0] + b[0]) / 2); x.label.setAttribute("y", Math.min(a[1], b[1]) - 9);
}
// ---- the embedded InteractionBench viewer (third_party/ib_viewer): the pane of ONE run (DEMO.viewer3d: clip, method), when its build is in the folder --------------
// The page's frame counter stays in charge: demoFrames(f) sends every frame to the viewer (window.ibViewer.seek); the viewer's own controls are hidden.
// The hand-gap line cannot be drawn over this view, so the gap of the current frame is written next to it, from the same series the charts use.
// If the viewer does not report ready within V3_WAIT_MS (build missing, served from file://, no WebGL) the pane falls back to the rendered frames.
const V3_WAIT_MS = 15000;
const v3On = (tl) => !!(DEMO.viewer3d && tl.kind === "robot" && tl.mode === "kinematic" && tl.method === DEMO.viewer3d.method && tl.clip === DEMO.viewer3d.clip && frameInfo(tl));
function demoPane(tl, i, color) {
  if (!v3On(tl)) return framesPane(tl, i, color);
  const c = frameInfo(tl), s = gapSeries(tl), lim = s ? gapLimit(s.cv, typeById(tl.type)) : null, stats = s && lim ? gapStats(s, lim.cm) : null;
  const frame = h("iframe", { title: "Viewer " + (i + 1) + ": " + candName(tl.method) + " replay (InteractionBench viewer)", src: "viewer3d/index.html", style: "width:100%;aspect-ratio:16/9;border:0;display:block;background:#1a2036" });
  const cap = h("p", { class: "small muted", text: "Loading the 3D viewer…" }), gap = h("p", { class: "mono", "aria-live": "off" });
  const box = h("div", { style: "border:3px solid " + color + ";border-radius:6px;overflow:hidden;line-height:0" }, frame), wrap = h("div", {}, box, cap, gap);
  const x = { tl, c, s, lim, stats, frame, cap, gap, ready: false, reported: null, sent: null };
  x.timer = setTimeout(() => { if (x.ready) return; const fb = framesPane(tl, i, color); wrap.replaceWith(fb); ui.v3 = (ui.v3 || []).filter((y) => y !== x); }, V3_WAIT_MS);
  (ui.v3 = ui.v3 || []).push(x);
  return wrap;
}
window.addEventListener("message", (e) => {
  const d = e.data;
  if (!d || (d.type !== "ib-ready" && d.type !== "ib-frame")) return;
  const x = (ui.v3 || []).find((y) => y.frame.contentWindow === e.source);
  if (!x) return;
  if (d.type === "ib-ready") { x.ready = true; clearTimeout(x.timer); x.sent = null; demoFrames(Math.round(vw().frame)); return; }
  x.reported = d.frame;
  v3Caption(x, Math.round(vw().frame));
});
function v3Caption(x, f) {
  const n = x.c.n_frames, last = f > n - 1;
  x.cap.textContent = x.c.kind + " · " + n + " frames at " + x.c.fps + " fps · " + (last ? "run ended at frame " + (n - 1) : "frame " + f) + (x.ready ? " · the viewer shows frame " + x.reported : "");
}
function v3Gap(x, f) {   // the hand-gap value of this frame, with the same flagged / worst / past-the-limit wording as the line on the JPEG panes
  const v = x.s && x.s.vals[Math.min(f, x.c.n_frames - 1)];
  if (v === undefined || !x.lim) { x.gap.textContent = ""; return; }
  const k = Math.min(f, x.c.n_frames - 1), hard = x.lim.hard != null && v > x.lim.hard && k >= x.s.from && k < x.s.to;
  x.gap.textContent = "Hand gap now: " + fmt(v) + " cm" + (hard ? " (past the hard limit)" : k === x.stats.worst ? " (worst frame)" : x.stats.flags.includes(k) ? " (flagged)" : "");
}
function demoFrames(f) {   // called by vsync: every viewer shows the same frame number
  for (const x of ui.v3 || []) {
    const k = Math.min(f, x.c.n_frames - 1);
    if (x.ready && x.sent !== k) { x.sent = k; try { x.frame.contentWindow.ibViewer.seek(k); } catch (e) { x.ready = false; } }
    v3Caption(x, f); v3Gap(x, f);
  }
  for (const x of ui.imgs || []) {
    const fi = Math.min(f, x.c.n_frames - 1);
    x.img.src = frameUrl(x.tl, f);
    const last = f > x.c.n_frames - 1;
    x.cap.textContent = x.c.kind + " · " + x.c.n_frames + " frames at " + x.c.fps + " fps · " + (last ? "run ended at frame " + (x.c.n_frames - 1) : "frame " + f);
    demoGap(x, fi);
  }
}

// ---- step 3: ready choices instead of typing -----------------------------------------------------------------------------------------
function framesChoice(s, edit, live) {
  const opts = [...new Set([...DEMO.hold_frames, s.min_frames])].sort((a, b) => a - b);
  return h("select", { "aria-label": "Frames in a row", onchange: (e) => { edit({ min_frames: Number(e.target.value) }); live(); } },
    opts.map((v) => h("option", { value: v, selected: v === s.min_frames }, v + " frames")));
}

// ---- step 6: the ready list of pass/fail lines ---------------------------------------------------------------------------------------
const LEVELS = [["off", "Off"], ["strict", "Strict"], ["medium", "Medium"], ["lenient", "Lenient"]];
function stepLinesDemo(ty, r, t, live) {
  const tab = rlTable(ty, r), choices = lineChoices(ty, r), doc = linesDoc(ty), obs = suggestCm(tab);
  const levelOf = (L) => {
    const x = doc.rules.find((y) => y.metric === L.metric);
    if (!x) return "off";
    if (x.value.source === "observed") return "observed";
    return ["strict", "medium", "lenient"].find((k) => L[k] === x.value.value) || "custom";
  };
  const set = (L, k) => {
    const rules = doc.rules.filter((x) => x.metric !== L.metric), old = doc.rules.find((x) => x.metric === L.metric);
    r.note = "";
    if (k !== "off") { let n = rules.length + 1; while (rules.some((x) => x.id === "r" + n)) n++;
      const rule = { id: "r" + n, metric: L.metric, must_be: L.must_be, value: { value: k === "observed" ? obs : L[k], unit: L.unit, source: k === "observed" ? "observed" : L.source } };
      if (old && old.hard_limit) {   // the hard limit stays only while it is still past the new target
        if (RulesCore.validate({ ...doc, rules: [{ ...rule, hard_limit: old.hard_limit }] }, rlTagged(ty)).ok) rule.hard_limit = old.hard_limit;
        else r.note = "The hard limit for " + L.metric + " was cleared: it must be past the target (at least " + rule.value.value + " " + L.unit + ").";
      }
      rules.push(rule); }
    const cand = { ...doc, rules }, v = RulesCore.validate(cand, rlTagged(ty));
    if (!v.ok) { r.errs = v.errors; return render(); }
    st.rules[ty.id] = cand; r.errs = []; render();
  };
  const setLimit = (L, val) => {   // the optional hard limit (automatic fail) of a line that has a target
    const rules = doc.rules.map((x) => { if (x.metric !== L.metric) return x; const y = { ...x }; if (val === "") delete y.hard_limit; else y.hard_limit = { value: Number(val), unit: L.unit, source: L.source }; return y; });
    const cand = { ...doc, rules }, v = RulesCore.validate(cand, rlTagged(ty));
    if (!v.ok) { r.errs = v.errors; return render(); }
    st.rules[ty.id] = cand; r.errs = []; r.note = ""; render();
  };
  const row = (L) => {
    const row0 = RulesCore.metricRows(tab)[L.metric], on = choices.some((x) => x.key === L.metric), cur = levelOf(L);
    const levels = [...LEVELS, ...(L.observed && obs !== null ? [["observed", "Observed on the human clip"]] : [])];
    const x = doc.rules.find((y) => y.metric === L.metric);
    return h("div", { class: "wcard" }, h("b", { text: row0 ? displayName(row0) : L.metric }),
      h("div", { class: "btns", role: "group", "aria-label": "Level of the line for " + L.metric },
        levels.map(([k, txt]) => h("button", { "aria-pressed": String(cur === k), disabled: !on, title: on ? null : "tick this metric in step 4 first", onclick: () => set(L, k) },
          txt + (k === "off" ? "" : " (" + (k === "observed" ? obs : L[k]) + " " + L.unit + ")")))),
      x ? h("p", { class: "small" }, tab ? ruleSentence(tab, x) : x.metric, " ", sourceTag(x.value.source)) : h("p", { class: "small muted", text: "No line: still measured and shown, without a verdict." }),
      L.limit_cm ? h("div", { class: "fld" }, h("label", { text: "Hard limit (automatic fail)" }),
        h("select", { "aria-label": "Hard limit for " + L.metric, disabled: !x, title: x ? null : "choose a line first", onchange: (e) => setLimit(L, e.target.value) },
          h("option", { value: "", selected: !(x && x.hard_limit) }, "No limit"),
          L.limit_cm.map((v) => { const ok = x && (L.must_be === "at_most" ? v >= x.value.value : v <= x.value.value); return h("option", { value: v, selected: !!(x && x.hard_limit && x.hard_limit.value === v), disabled: !ok, title: ok ? null : "must be past the target" }, v + " " + L.unit + (ok ? "" : " (not past the target)")); })),
        x && x.hard_limit ? sourceTag(x.hard_limit.source) : null,
        h("span", { class: "small muted", text: "Past this value the clip fails, whatever the rest looks like." })) : null);
  };
  return card(6, "Your pass/fail lines", "A pass/fail line turns a measured number into \"met\" or \"not met\". You decide which lines are on and how strict each one is. The tool never decides for you.",
    h("p", { class: "small muted", text: "Not recommendations. Strict, medium and lenient are GUESS values from configs/demo.yaml; \"observed\" is measured on the human clip." }),
    tab ? DEMO.lines[ty.id].map(row) : h("p", { class: "small muted", text: "No report for this type is loaded in the page, so a line cannot be checked yet." }),
    r.errs && r.errs.length ? h("ul", { class: "errs", role: "alert" }, r.errs.map((e) => h("li", { text: e }))) : null,
    r.note ? h("p", { class: "small", role: "status", text: r.note }) : null,
    h("p", { class: "glabel", text: "Where a number comes from" }),
    [["guess", "A starting value we picked. Not checked against anything."], ["reported", "A value taken from a paper or dataset, with the source named."],
     ["observed", "Measured on the human mocap clip, for example the largest hand gap a person showed."], ["calibrated", "Tuned using clips you marked as good or bad."]]
      .map(([k, txt]) => h("div", { class: "fld" }, st_chip(k === "guess" ? "guess" : "todo", k), h("span", { class: "small", text: txt }))));
}

// Demo build only (tools/build_demo.py appends this to demo.js, after window.EM_DEMO): narrows the menus to configs/demo.yaml and adds the footer label.
(() => {
  const D = window.EM_DEMO, data = window.EM_DATA.data, ids = Object.keys(D.clips);
  data.library.types = data.library.types.filter((t) => ids.includes(t.id)).map((t) => ({ ...t, clips: t.clips.filter((c) => c.clip === D.clips[t.id].clip) }));
  data.library.sources = [D.source];
  data.sources = data.sources.filter((s) => s.name === D.source);
  data.viewer = { methods: D.viewer.methods, modes: data.viewer.modes.filter((m) => D.viewer.modes.includes(m.id)), policies: { none: data.viewer.policies.none, examples: [] } };
  data.tables.forEach((t) => {   // only the methods of the menu (clip 1137's report also holds partner / sticking-off variants)
    const keep = t.columns.map((c, i) => (D.viewer.methods.includes(c) ? i : -1)).filter((i) => i >= 0);
    if (keep.length === t.columns.length) return;
    t.columns = keep.map((i) => t.columns[i]);
    t.groups.forEach((g) => g.rows.forEach((r) => { r.cells = keep.map((i) => r.cells[i]); }));
    ["run_frames", "success_runs"].forEach((k) => { if (t[k]) t[k] = Object.fromEntries(Object.entries(t[k]).filter(([c]) => t.columns.includes(c))); });
  });
  const foot = document.createElement("footer");
  foot.className = "small muted";
  foot.style.cssText = "padding:12px 16px;text-align:center;opacity:.7";
  foot.textContent = D.footer;
  // a short walk-through for the presenter, collapsed by default (the five clicks that show the workflow), and the licence line
  const how = document.createElement("details");
  how.style.cssText = "max-width:760px;margin:6px auto 0;text-align:left;opacity:1";
  const sum = document.createElement("summary");
  sum.textContent = "How to demo this";
  sum.style.cssText = "cursor:pointer;text-align:center";
  const ol = document.createElement("ol");
  [["Pick the clip.", " Library: Handshake is selected; click Hug to switch. Everything below follows that choice."],
   ["Pick the metrics.", " Rules, step 4: tick the metrics to measure. Step 6: pick a ready pass/fail line (Strict, Medium or Lenient)."],
   ["Open the Viewer.", " Press Play: the human, GMR and OmniRetarget replay together. The green line is the hand gap in cm; it turns orange when the frame is flagged."],
   ["Jump to the worst frame.", " \"Jump to worst frame\" (the line turns red) or \"Jump to the interaction\"; the readout shows the gap now and the worst gap."],
   ["Open Results and Export.", " The charts show exactly the chosen metrics with your line; Export downloads the numbers, the report and the scenario and rules files."]]
    .forEach(([b, t]) => { const li = document.createElement("li"), bold = document.createElement("b"); bold.textContent = b; li.append(bold, t); ol.append(li); });
  how.append(sum, ol);
  const lic = document.createElement("div");
  lic.textContent = (window.EM_CONFIG.theme || {}).licence || "";
  lic.style.cssText = "margin-top:6px";
  foot.append(how, lic);
  document.body.append(foot);
})();
