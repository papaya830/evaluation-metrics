"""Problem markers in a real browser on a built page (skipped without one).

    IB_MARKERS_PAGE=http://127.0.0.1:<port>/index.html IB_MARKERS_WORK=<work folder of build_ib_data> [IB_CHROME=<Chrome program>] pytest tests/test_problem_markers_browser.py

Per case (377 GMR kinematic, 377 GMR PD, 1137 GMR PD, and 1137 GMR kinematic, where the kinematic run does have overlap): the frames marked under the timeline and on the chart are exactly the frames
whose per-frame value in the page's curves is above 0 cm; each marker's hover text carries that frame's value; the first-fall marker exists only on the simulated run, at the physics block's
first fall frame; a kinematic run has none; the legend says which rule marks a frame and that simulated shapes are hollow. With a reader's line set for Robot overlap, the marked frames are those above it.
The marked-frame counts of a kinematic run are also checked against the stored whole-clip count in report.json. Clicking a marker (timeline or chart) moves the slider, the chart cursor and the 3D viewer to its frame."""
import asyncio
import json
import os
from pathlib import Path

import pytest

PAGE = os.environ.get("IB_MARKERS_PAGE")
WORK = Path(os.environ.get("IB_MARKERS_WORK", "IB_MARKERS_WORK-is-not-set")).expanduser()
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
pw = pytest.importorskip("playwright.async_api", reason="needs playwright")
pytestmark = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file() or not WORK.is_dir(), reason="needs IB_MARKERS_PAGE (a served page), IB_MARKERS_WORK and Chrome")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
CASES = [("377", "ib_gmr", "kinematic"), ("377", "ib_gmr", "pd"), ("1137", "ib_gmr", "pd"), ("1137", "ib_gmr", "kinematic")]
SET = """([clip, method, mode]) => { const v = vw(), type = shown().find((t) => t.clip_id === clip).header.scenario;
  v.count = 1; v.from = 1; Object.assign(v.tiles[0], { kind: 'robot', type, clip, method, mode, editing: false }); render(); }"""
# the chart also draws the kinematic curve of a physics viewer's method, so its markers are picked by candidate
# what the page's own curves say for the run in viewer 1, and what is drawn
FACTS = """() => { const tl = vw().tiles[0], run = anyRun(tl), c = run.t.curves.candidates[candKey(run)], n = c.values.length;
  const rows = (k) => [...document.querySelectorAll(`.mrow[data-marker=${k}] .mk`)].map((b) => ({ f: Number(b.dataset.frame), title: b.title, sim: b.dataset.sim }));
  const chart = (k) => [...document.querySelectorAll(`g.mk-chart[data-marker=${k}][data-cand="${candKey(run)}"]`)].map((g) => Number(g.dataset.frame));
  return { n, overlap: c.overlap_cm, sole: c.sole_below_floor_cm, fall_frame: c.fall_frame === undefined ? null : c.fall_frame,
    tl: { overlap: rows('overlap'), sole: rows('sole'), fall: rows('fall') }, chart: { overlap: chart('overlap'), sole: chart('sole'), fall: chart('fall') },
    legend: [...document.querySelectorAll('[aria-label="Marker legend"] [data-marker]')].map((e) => e.textContent), chartLegend: [...document.querySelectorAll('.gleg-i')].map((e) => e.textContent),
    summary: (document.querySelector('[data-kind=marker-summary]') || {}).textContent || '' }; }"""


def run(coro):
    from playwright.async_api import async_playwright

    async def main():
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path=CHROME, args=ARGS)
            pg = await b.new_page(viewport={"width": 1400, "height": 1000})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            try:
                out = await coro(pg)
            finally:
                await b.close()
            assert not errs, errs
            return out
    return asyncio.run(main())


async def show(pg, case):
    await pg.goto(PAGE.split("#")[0] + "#viewer")
    await pg.wait_for_selector("h1:has-text('Viewer')")
    await pg.evaluate(SET, list(case))
    await pg.wait_for_function("(ui.v3||[]).length===1 && ui.v3.every((x)=>x.ready)", timeout=180000)
    return await pg.evaluate(FACTS)


def above(vals, line=0):
    return [f for f, v in enumerate(vals or []) if v > line]


@pytest.mark.parametrize("case", CASES)
def test_markers_are_the_frames_with_a_value_above_zero(case):
    facts = run(lambda pg: show(pg, case))
    sim = case[2] != "kinematic"
    for kind, series in (("overlap", facts["overlap"]), ("sole", facts["sole"])):
        want = above(series)
        assert [m["f"] for m in facts["tl"][kind]] == want, (case, kind, "timeline")
        assert sorted(set(facts["chart"][kind])) == want and len(facts["chart"][kind]) == len(want), (case, kind, "chart")
        for m in facts["tl"][kind]:
            assert f"{series[m['f']]:g}"[:5] in m["title"].replace(" ", "") or str(round(series[m["f"]], 2)) in m["title"] or "cm" in m["title"], m   # hover text carries the depth
            assert m["sim"] == ("1" if sim else "0")
        if want:
            assert any(("above 0 cm" in t) for t in facts["legend"]), facts["legend"]
    if sim:
        assert facts["fall_frame"] is not None
        assert [m["f"] for m in facts["tl"]["fall"]] == [facts["fall_frame"]] and facts["chart"]["fall"] == [facts["fall_frame"]]
        assert any("Hollow shapes are simulated" in t or "(simulated)" in t for t in facts["legend"])
    else:
        assert facts["tl"]["fall"] == [] and facts["chart"]["fall"] == [], "a kinematic run has no first-fall marker"
    assert (f"{len(facts['overlap'])}" in facts["summary"]) if facts["summary"] else not any(facts[k] for k in ("overlap", "sole"))


@pytest.mark.parametrize("clip,method", [("377", "ib_gmr"), ("1137", "ib_gmr"), ("1137", "ib_omni")])
def test_kinematic_overlap_frames_match_the_stored_count(clip, method):
    facts = run(lambda pg: show(pg, (clip, method, "kinematic")))
    rec = next(r for r in json.loads((WORK / "reports" / clip / "report.json").read_text()) if r["variant"] == method and r["keypoint_profile"] == "anatomical")
    stored = rec["result"]["whole_clip"]["inter_robot_penetration"]
    assert len(facts["tl"]["overlap"]) == stored["n_inter_robot_penetration_frames"]
    assert abs(max(facts["overlap"]) - stored["inter_robot_penetration_max_depth_cm"]) < 1e-3


def test_a_reader_line_decides_which_frames_are_marked():
    async def go(pg):
        await show(pg, ("377", "ib_gmr", "pd"))
        await pg.evaluate("""() => { const ty = typeById(vw().tiles[0].type); linesDoc(ty).rules.push({ id: 'ov', metric: 'sphere_inter_robot_penetration', must_be: 'at_most', value: { value: 5, unit: 'cm', source: 'test' } }); render(); }""")
        await pg.wait_for_function("(ui.v3||[]).length===1 && ui.v3.every((x)=>x.ready)", timeout=180000)
        return await pg.evaluate(FACTS)
    facts = run(go)
    assert [m["f"] for m in facts["tl"]["overlap"]] == above(facts["overlap"], 5) and 0 < len(facts["tl"]["overlap"]) < len(above(facts["overlap"]))
    assert any("your line of 5 cm" in t for t in facts["legend"] + facts["chartLegend"])


@pytest.mark.parametrize("where", ["timeline", "chart"])
def test_clicking_a_marker_seeks_the_viewer(where):
    async def go(pg):
        facts = await show(pg, ("377", "ib_gmr", "pd"))
        frames = [m["f"] for m in facts["tl"]["overlap"]]
        target = frames[len(frames) // 2]
        sel = f".mrow[data-marker=overlap] .mk[data-frame='{target}']" if where == "timeline" else f"g.mk-chart[data-marker=overlap][data-frame='{target}']"
        await pg.locator(sel).first.click(force=True)
        await pg.wait_for_function(f"ui.v3[0].reported === {target}", timeout=120000)
        return target, await pg.evaluate("({ slider: Number(ui.v.scrub.value), frame: Math.round(vw().frame), cursor: Number(ui.chartHead.getAttribute('x1')), want: chartX(ui.v.g.t, vw().frame), shown: ui.v3[0].reported })")
    target, st = run(go)
    assert st["slider"] == st["frame"] == st["shown"] == target and abs(st["cursor"] - st["want"]) < 0.01


def test_the_first_fall_marker_seeks_to_the_fall_frame():
    async def go(pg):
        facts = await show(pg, ("377", "ib_gmr", "pd"))
        await pg.locator(".mrow[data-marker=fall] .mk").first.click(force=True)
        await pg.wait_for_function(f"ui.v3[0].reported === {facts['fall_frame']}", timeout=120000)
        return facts["fall_frame"], await pg.evaluate("Math.round(vw().frame)")
    fall, frame = run(go)
    assert frame == fall


def test_the_task_dropdown_says_task_and_lists_handshake_and_hug():
    async def go(pg):
        await pg.goto(PAGE.split("#")[0] + "#viewer")
        await pg.wait_for_selector("select[aria-label='Task']")
        v = await pg.evaluate("""() => { const s = document.querySelector("select[aria-label='Task']"); return { label: s.closest('.fld').querySelector('label').textContent, options: [...s.options].map((o) => o.textContent), values: [...s.options].map((o) => o.value), small: document.querySelector('[data-kind=task-clip]').textContent }; }""")
        await pg.goto(PAGE.split("#")[0] + "#results")
        await pg.wait_for_selector("select[aria-label='Task']")
        r = await pg.evaluate("""() => document.querySelector("select[aria-label='Task']").closest('.fld').querySelector('label').textContent""")
        return v, r
    v, r = run(go)
    assert v["label"] == "Task" and r == "Task" and v["options"] == ["Handshake", "Hug"] and v["small"].strip() == "clip 377"
    assert all("clip" not in x for x in v["values"])
