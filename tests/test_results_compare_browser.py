"""Results tab, comparing viewers, in a real browser on a built supervisor page (skipped without one).

    IB_COMPARE_PAGE=http://127.0.0.1:<port>/index.html [IB_CHROME=<Chrome program>] pytest tests/test_results_compare_browser.py

The page must be built with --compare-landing (opens on Results, Viewer 1 = first retargeter kinematic, Viewer 2 = second retargeter kinematic).
Checks: the landing; "Add viewer" is findable and has a tooltip; a physics viewer in slot 2 draws bars marked "simulated" (the metric functions run on its simulated qpos) with its frame count, first-fall frame and window start beside them; "no value" appears
only where the simulated run has none, with the reason; kinematic viewers show no physics-only charts; physics-only numbers stay in the Physics results table; GMR vs OmniRetarget kinematic, and PD vs PD, on clips 377 and 1137 give one bar (or one physics column)
per viewer with the numbers of the same run on the Viewer tab."""
import asyncio
import os
from pathlib import Path

import pytest

PAGE = os.environ.get("IB_COMPARE_PAGE")
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
pw = pytest.importorskip("playwright.async_api", reason="needs playwright")
pytestmark = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file(), reason="needs IB_COMPARE_PAGE (a served supervisor page) and Chrome")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
COLORS = ["#5B6168", "#D85A30", "#378ADD", "#8F6FD0"]

SET = """([clip, runs]) => { const v = vw(), type = shown().find((t) => t.clip_id === clip).header.scenario;   // the clip's interaction type, as the Viewer's type menu would set it
  v.count = runs.length; runs.forEach(([m, mode], i) => { Object.assign(v.tiles[i], { kind: 'robot', type, clip, method: m, mode, editing: false }); }); render(); }"""
CHARTS = """() => [...document.querySelectorAll('.cpanel')].map((c) => ({ name: c.querySelector('b').textContent,
  bars: [...c.querySelectorAll('svg g')].map((g) => ({ label: [...g.querySelectorAll('text')].map((t) => t.textContent).find((t) => /^Viewer \\d/.test(t)), sim: [...g.querySelectorAll('text')].some((t) => t.textContent === 'simulated'), text: [...g.querySelectorAll('text')].map((t) => t.textContent),
    fill: (g.querySelector('rect,circle') || { getAttribute: () => ((g.querySelector('text.na').getAttribute('style') || '').match(/fill:(#\\w+)/) || [])[1] }).getAttribute('fill') })),
  notes: [...c.querySelectorAll('[data-kind=no-value-physics]')].map((n) => ({ text: n.textContent, color: n.querySelector('b').style.color })),
  reading: [...c.querySelectorAll('[data-kind=sim-reading-note]')].map((n) => n.textContent),
  simNotes: [...c.querySelectorAll('[data-kind=simulated]')].map((n) => ({ text: n.textContent, color: n.querySelector('b').style.color })) }))"""
# the Viewer tab's metrics summary: [{name, cells: [value text per viewer]}]
SUMMARY = """() => { vw().panel = true; location.hash = '#viewer'; render();
  return [...document.querySelectorAll('button.grid.row')].map((b) => ({ name: b.children[0].childNodes[0].textContent, cells: [...b.querySelectorAll('.mono')].map((m) => m.textContent) })); }"""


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


async def results(pg, clip, runs):
    await pg.goto(PAGE.split("#")[0] + "#results")
    await pg.wait_for_selector("h1:has-text('Results')")
    await pg.evaluate(SET, [clip, runs])
    return await pg.evaluate(CHARTS)


def test_the_page_opens_on_results_with_gmr_and_omni_kinematic_set():
    async def go(pg):
        await pg.goto(PAGE.split("#")[0])
        await pg.wait_for_selector("h1:has-text('Results')")
        tiles = await pg.evaluate("vw().tiles.slice(0, vw().count).map((t) => [t.clip, t.method, t.mode])")
        charts = await pg.evaluate(CHARTS)
        return tiles, charts
    tiles, charts = run(go)
    assert tiles == [["377", "ib_gmr", "kinematic"], ["377", "ib_omni", "kinematic"]]
    assert charts and all([b["label"] for b in c["bars"]] == ["Viewer 1", "Viewer 2"] for c in charts)


def test_add_viewer_is_a_labelled_button_with_a_tooltip_and_adds_a_viewer():
    async def go(pg):
        await pg.goto(PAGE.split("#")[0] + "#viewer")
        await pg.wait_for_selector("h1:has-text('Viewer')")
        btn = pg.get_by_role("button", name="+ Add viewer")
        assert await btn.count() == 1
        tip = await btn.get_attribute("title")
        await btn.click()
        return tip, await pg.evaluate("[vw().count, vw().tiles[2].kind, vw().tiles[2].editing]")
    tip, state = run(go)
    assert "compare" in tip and "Done" in tip
    assert state == [3, "robot", True]


PHYS_ONLY = ("first fall", "fall time", "mpjpe", "tracking error", "contact force", "joint effort", "joint angle", "floor net force")


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_physics_viewer_in_slot_2_draws_simulated_bars_with_its_frames_fall_and_window(clip):
    async def go(pg):
        charts = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_gmr", "pd"], ["ib_gmr", "kinematic"]])
        blk = await pg.evaluate("(() => { const b = physBlock(vw().tiles[1]); return { k: b.kinematic_on_sim, ff: b.fall.first_fall_frame }; })()")
        cols = await pg.evaluate("[...document.querySelectorAll('[data-kind=physics-column]')].map((x) => x.textContent)")
        legend = await pg.evaluate("(document.querySelector('[data-kind=sim-legend]') || {}).textContent")
        return charts, blk, cols, legend
    charts, blk, cols, legend = run(go)
    k = blk["k"]
    assert charts and "simulated" in legend and "sim_qpos" in legend
    for c in charts:
        assert [b["label"] for b in c["bars"]] == ["Viewer 1", "Viewer 2", "Viewer 3"], c["name"]
        assert [b["sim"] for b in c["bars"]] == [False, True, False], c["name"]                   # only the physics viewer's bar is marked simulated
        assert c["bars"][1]["fill"] == COLORS[1] and c["bars"][0]["fill"] == COLORS[0] and c["bars"][2]["fill"] == COLORS[2]
        assert c["bars"][0]["text"][0] == c["bars"][2]["text"][0] and c["bars"][1]["text"][0] != "no value", c["name"]
        assert c["notes"] == [] and len(c["simNotes"]) == 1, c["name"]
        note = c["simNotes"][0]["text"]
        assert "simulated robot" in note and "sim_qpos" in note and f"first fall frame {blk['ff']}" in note and f"window starts at frame {k['window_start_frame']}" in note, note
        assert c["simNotes"][0]["color"]
    assert len(cols) == 1 and "Viewer 2" in cols[0] and "physics PD" in cols[0]                   # the physics-only numbers stay in their own table
    gap = next(c for c in charts if c["name"] == {"377": "Hand gap", "1137": "Wrist gap (closest pair)"}[clip])
    want = {"377": ("35.1", "96.1"), "1137": ("14", "115")}[clip]                                   # window mean, cm: kinematic reference and the simulated run (3 digits as the page prints)
    assert (gap["bars"][0]["text"][0], gap["bars"][1]["text"][0]) == want, gap["bars"]


def test_a_metric_the_simulated_run_has_no_value_for_says_no_value_and_why_and_only_there():
    async def go(pg):
        await pg.goto(PAGE.split("#")[0] + "#results")
        await pg.wait_for_selector("h1:has-text('Results')")
        await pg.evaluate("""() => { const b = physBlock({ clip: '377', method: 'ib_gmr', mode: 'pd' }); const c = b.kinematic_on_sim.cells.contact_preservation;
          c.value = null; c.status = 'na'; c.reason = 'made-up reason for this test'; }""")
        return await results(pg, "377", [["ib_gmr", "kinematic"], ["ib_gmr", "pd"]])
    charts = run(go)
    by = {c["name"]: c for c in charts}
    gone = by["Contact preserved"]
    assert gone["bars"][1]["text"][0] == "no value" and len(gone["notes"]) == 1 and "made-up reason for this test" in gone["notes"][0]["text"] and "first fall frame" in gone["notes"][0]["text"]
    for name, c in by.items():
        if name != "Contact preserved":
            assert c["bars"][1]["text"][0] != "no value" and c["bars"][1]["sim"] and not c["notes"], name


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_the_two_charts_with_a_traced_cause_say_how_to_read_the_simulated_value(clip):
    async def go(pg):
        both = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_gmr", "pd"]])
        kin = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        return both, kin
    both, kin = run(go)
    with_note = {c["name"] for c in both if c["reading"]}
    assert with_note == {"Robot overlap", "Sole below floor"}
    by = {c["name"]: c["reading"][0] for c in both if c["reading"]}
    assert "do not collide with each other" in by["Robot overlap"] and "pass through each other" in by["Robot overlap"]
    assert "soft" in by["Sole below floor"] and "single impact frame" in by["Sole below floor"]
    assert all(not c["reading"] for c in kin)                                                 # kinematic viewers carry no such note


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_kinematic_viewers_show_no_physics_only_charts_and_a_physics_viewer_adds_none(clip):
    async def go(pg):
        kin = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        both = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_gmr", "pd"]])
        sim_in_kin = await pg.evaluate("0")
        await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        sim_in_kin = await pg.evaluate("document.querySelectorAll('[data-kind=simulated], [data-kind=sim-legend]').length")
        return kin, both, sim_in_kin
    kin, both, sim_in_kin = run(go)
    names = lambda cs: [c["name"] for c in cs]  # noqa: E731
    assert names(kin) == names(both) and kin
    assert not [n for n in names(kin) + names(both) if any(w in n.lower() for w in PHYS_ONLY)]
    assert all(not b["sim"] for c in kin for b in c["bars"]) and sim_in_kin == 0               # kinematic viewers carry no simulated mark


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_gmr_and_omni_kinematic_one_bar_per_viewer_equal_to_the_viewer_tab(clip):
    async def go(pg):
        charts = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        return charts, await pg.evaluate(SUMMARY)
    charts, summ = run(go)
    by = {s["name"]: s["cells"] for s in summ}
    assert charts
    for c in charts:
        assert [b["label"] for b in c["bars"]] == ["Viewer 1", "Viewer 2"], c["name"]
        assert [b["fill"] for b in c["bars"]] == COLORS[:2]
        cells = by[c["name"]]
        for b, cell in zip(c["bars"], cells):
            assert cell.split(" ")[0] == b["text"][0], (clip, c["name"], b, cell)


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_pd_vs_pd_one_physics_column_per_viewer_with_the_numbers_of_its_viewer_tab_card(clip):
    async def go(pg):
        charts = await results(pg, clip, [["ib_gmr", "pd"], ["ib_omni", "pd"]])
        table = await pg.evaluate("[...document.querySelectorAll('table.small tr')].map((r) => [...r.children].map((c) => c.textContent))")
        head = await pg.evaluate("[...document.querySelectorAll('[data-kind=physics-column]')].map((x) => x.textContent)")
        blocks = await pg.evaluate("[0, 1].map((i) => physBlock(vw().tiles[i]))")
        await pg.evaluate("location.hash = '#viewer'; render()")
        card = await pg.evaluate("[...document.querySelectorAll('.wcard')].map((c) => c.innerText).filter((t) => /: simulator run/.test(t))")
        return charts, table, head, blocks, card
    charts, table, head, blocks, cards = run(go)
    assert charts and all([b["label"] for b in c["bars"]] == ["Viewer 1", "Viewer 2"] and all(b["sim"] for b in c["bars"]) for c in charts)   # both viewers are physics runs: simulated bars
    assert len(head) == 2 and "Viewer 1" in head[0] and "Viewer 2" in head[1] and "GMR" in head[0] and "OmniRetarget" in head[1]
    fall = next(r for r in table if r[0].startswith("First fall (either robot)"))
    for k, b in enumerate(blocks):
        t = b["fall"]["first_fall_time_s"]
        want = "none" if t is None else f"{t:.3g}"
        assert fall[1 + k].startswith(want[:4]) or want == "none", (clip, fall, want)
        assert f"frame {b['fall']['first_fall_frame']}" in cards[k] and str(b["source"]["run_id"]) in cards[k]


# ---- the PNG export -------------------------------------------------------------------------------------------------------------
CAPTURE = """() => { window.__svgs = []; const real = XMLSerializer.prototype.serializeToString; XMLSerializer.prototype.serializeToString = function (n) { const s = real.call(this, n); if (n && n.nodeName === 'svg') window.__svgs.push(s); return s; }; }"""


async def export_charts(pg, clip, runs, mutate=None, items=("Charts (PNG)",)):
    """Open Results on `runs`, tick only "Charts (PNG)" in the Export panel, press Download: ({file name: bytes}, [the SVG text of every image drawn])."""
    import io
    import zipfile
    await pg.goto(PAGE.split("#")[0] + "#results")
    await pg.wait_for_selector("h1:has-text('Results')")
    if mutate:
        await pg.evaluate(mutate)
    await pg.evaluate(SET, [clip, runs])
    await pg.evaluate(CAPTURE)
    await pg.get_by_role("button", name="Export", exact=True).click()
    for name in ("Metrics summary (CSV)", "Charts (PNG)", "Physics results (CSV)", "Full results (report.json)"):
        cb = pg.get_by_label(name)
        want = name in items
        if await cb.count() and await cb.is_enabled() and await cb.is_checked() != want:
            await cb.click()
    async with pg.expect_download() as d:
        await pg.get_by_role("button", name="Download", exact=True).click()
    data = Path(await (await d.value).path()).read_bytes()
    files = {n: zipfile.ZipFile(io.BytesIO(data)).read(n) for n in zipfile.ZipFile(io.BytesIO(data)).namelist()} if data[:2] == b"PK" else {"download": data}
    return files, await pg.evaluate("window.__svgs")


def chart_svgs(svgs):
    return [s for s in svgs if "<text" in s and "font-size=\"13\"" in s]          # the finished images (title at 13 px), not the page's own serialisations


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_export_with_a_slot_2_physics_viewer_draws_what_the_page_shows(clip):
    async def go(pg):
        return await export_charts(pg, clip, [["ib_gmr", "kinematic"], ["ib_gmr", "pd"], ["ib_omni", "kinematic"]])
    files, svgs = run(go)
    imgs = {n: s for n, s in zip(sorted(files), [s for s in chart_svgs(svgs)])}
    assert len(files) == 6 and all(b[:8] == b"\x89PNG\r\n\x1a\n" for b in files.values())
    svgs = chart_svgs(svgs)
    assert len(svgs) == 6
    for s in svgs:
        assert 'stroke-dasharray="' in s and ">simulated<" in s                                           # dashed, lighter bar (or ring, for a value of 0) and its label
        assert all(f">Viewer {k}<" in s for k in (1, 2, 3)) and all(c in s for c in COLORS[:3])           # the page's labels and viewer colours
        assert 'Dashed, lighter bars marked "simulated"' in s or "Dashed, lighter bars marked" in s       # the legend (wrapped, so match its first words)
        assert "simulated robot, value from the simulation" in s or "simulation&apos;s qpos" in s or "sim_qpos" in s
        assert "first fall frame" in s and "window starts at frame" in s and "(after the fall)" in s or "(the fall is inside the window)" in s
        assert "(simulated, sim_qpos)" in s                                                                 # the run line says which viewer is simulated
    overlap = next(s for s in svgs if "Robot overlap" in s)
    sole = next(s for s in svgs if "Sole below floor" in s)
    others = [s for s in svgs if s is not overlap and s is not sole]
    assert "Reading the simulated value:" in overlap and "do not collide" in overlap
    assert "Reading the simulated value:" in sole and "soft" in sole
    assert all("Reading the simulated value:" not in s for s in others)
    assert len(imgs) == 6


def test_export_says_no_value_and_why_where_the_simulated_run_has_none():
    async def go(pg):
        mutate = """() => { const c = physBlock({ clip: '377', method: 'ib_gmr', mode: 'pd' }).kinematic_on_sim.cells.contact_preservation; c.value = null; c.status = 'na'; c.reason = 'made-up reason for this test'; }"""
        return await export_charts(pg, "377", [["ib_gmr", "kinematic"], ["ib_gmr", "pd"]], mutate)
    files, svgs = run(go)
    svgs = chart_svgs(svgs)
    gone = next(s for s in svgs if "Contact preserved" in s)
    assert ">no value<" in gone and "no value for this viewer: made-up reason for this test" in gone and ">simulated<" in gone
    assert all(">no value<" not in s for s in svgs if s is not gone)


def test_export_of_physics_viewers_only_has_the_charts_too():
    async def go(pg):
        return await export_charts(pg, "377", [["ib_gmr", "pd"], ["ib_omni", "pd"]])
    files, svgs = run(go)
    svgs = chart_svgs(svgs)
    assert len(files) == 6 and len(svgs) == 6 and all(s.count(">simulated<") == 2 for s in svgs)
    assert not [n for n in files if any(w in n for w in ("fall", "mpjpe", "tracking", "force"))]            # physics-only metrics are not charts


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_export_of_kinematic_viewers_only_is_the_plain_chart_as_before(clip):
    async def go(pg):
        return await export_charts(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
    files, svgs = run(go)
    svgs = chart_svgs(svgs)
    assert len(files) == len(svgs) == 6
    for s in svgs:
        assert not any(w in s for w in ("simulated", "sim_qpos", "Dashed", "Reading the", "no value", 'stroke-dasharray="'))   # nothing of the simulated layout
        assert 'viewBox="0 0 136 ' in s and "no policy" in s                                                  # the old layout: 24 + 2 bars x 56 wide, the run lines below


@pytest.mark.skipif(not os.environ.get("IB_PREVIOUS_PAGE"), reason="needs IB_PREVIOUS_PAGE: a page built before the PNG change, with the same data")
@pytest.mark.parametrize("clip", ["377", "1137"])
def test_kinematic_only_pngs_are_byte_for_byte_those_of_the_previous_build(clip):
    async def both(pg):
        global PAGE
        mine = await export_charts(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        saved, PAGE = PAGE, os.environ["IB_PREVIOUS_PAGE"]
        try:
            before = await export_charts(pg, clip, [["ib_gmr", "kinematic"], ["ib_omni", "kinematic"]])
        finally:
            PAGE = saved
        return mine[0], before[0]
    mine, before = run(both)
    renamed = [n for n in mine if "hand_gap_wrist_min4_hug" in n]   # the hug gap chart's title changed ("Wrist gap (closest pair)"), and the image draws its title: it alone may differ
    assert mine.keys() == before.keys() and len(mine) == 6 and all(mine[n] == before[n] for n in mine if n not in renamed) and len(renamed) == (1 if clip == "1137" else 0)


def test_exported_chart_images_name_no_person():
    import re

    async def go(pg):
        return await export_charts(pg, "377", [["ib_gmr", "kinematic"], ["ib_gmr", "pd"], ["ib_omni", "kinematic"]])
    files, svgs = run(go)
    svgs = chart_svgs(svgs)
    assert len(svgs) == 6 and not [s for s in svgs if re.search("brian", s, re.I)]
    assert not [n for n in files if re.search("brian", n, re.I)]


def test_exported_report_json_names_no_person():
    import re

    async def go(pg):
        return await export_charts(pg, "377", [["ib_gmr", "kinematic"], ["ib_gmr", "pd"]], items=("Full results (report.json)",))
    files, _ = run(go)
    assert any(n.endswith("_report.json") for n in files) or list(files) == ["download"]
    assert files and not [n for n, b in files.items() if re.search(rb"brian", b, re.I) or re.search("brian", n, re.I)]
    assert any(b"basis_source" in b for b in files.values())                           # it is the full record, thresholds included
