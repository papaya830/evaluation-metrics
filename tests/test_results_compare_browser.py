"""Results tab, comparing viewers, in a real browser on a built supervisor page (skipped without one).

    IB_COMPARE_PAGE=http://127.0.0.1:<port>/index.html [IB_CHROME=<Chrome program>] pytest tests/test_results_compare_browser.py

The page must be built with --compare-landing (opens on Results, Viewer 1 = first retargeter kinematic, Viewer 2 = second retargeter kinematic).
Checks: the landing; "Add viewer" is findable and has a tooltip; a physics viewer in slot 2 is not a silent gap (a "no value" slot in its colour and a note on every chart, bars for the kinematic
viewers 1 and 3 in their own colours, and its numbers in the physics group under its Viewer label); GMR vs OmniRetarget kinematic, and PD vs PD, on clips 377 and 1137 give one bar (or one physics column)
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
  bars: [...c.querySelectorAll('svg g')].map((g) => ({ label: g.querySelectorAll('text')[g.querySelectorAll('text').length - 1].textContent, text: [...g.querySelectorAll('text')].map((t) => t.textContent),
    fill: (g.querySelector('rect,circle') || { getAttribute: () => ((g.querySelector('text.na').getAttribute('style') || '').match(/fill:(#\\w+)/) || [])[1] }).getAttribute('fill') })),
  notes: [...c.querySelectorAll('[data-kind=no-value-physics]')].map((n) => ({ text: n.textContent, color: n.querySelector('b').style.color })) }))"""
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


@pytest.mark.parametrize("clip", ["377", "1137"])
def test_physics_viewer_in_slot_2_is_said_not_silent(clip):
    async def go(pg):
        charts = await results(pg, clip, [["ib_gmr", "kinematic"], ["ib_gmr", "pd"], ["ib_gmr", "kinematic"]])
        cols = await pg.evaluate("[...document.querySelectorAll('[data-kind=physics-column]')].map((x) => x.textContent)")
        return charts, cols
    charts, cols = run(go)
    assert charts
    for c in charts:
        assert [b["label"] for b in c["bars"]] == ["Viewer 1", "Viewer 2", "Viewer 3"], c["name"]
        assert c["bars"][1]["text"][0] == "no value" and c["bars"][1]["fill"] == COLORS[1], c["name"]
        assert c["bars"][0]["text"][0] == c["bars"][2]["text"][0] and c["bars"][0]["fill"] == COLORS[0] and c["bars"][2]["fill"] == COLORS[2], c["name"]   # same run twice: same number
        assert len(c["notes"]) == 1 and "no value for this viewer: physics run" in c["notes"][0]["text"], c["name"]
    assert len(cols) == 1 and "Viewer 2" in cols[0] and "physics PD" in cols[0]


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
        card = await pg.evaluate("[...document.querySelectorAll('.wcard')].map((c) => c.innerText).filter((t) => /: his simulator/.test(t))")
        return charts, table, head, blocks, card
    charts, table, head, blocks, cards = run(go)
    assert charts == []   # no kinematic chart: both viewers are physics runs; their numbers are the physics columns
    assert len(head) == 2 and "Viewer 1" in head[0] and "Viewer 2" in head[1] and "GMR" in head[0] and "OmniRetarget" in head[1]
    fall = next(r for r in table if r[0].startswith("First fall (either robot)"))
    for k, b in enumerate(blocks):
        t = b["fall"]["first_fall_time_s"]
        want = "none" if t is None else f"{t:.3g}"
        assert fall[1 + k].startswith(want[:4]) or want == "none", (clip, fall, want)
        assert f"frame {b['fall']['first_fall_frame']}" in cards[k] and str(b["source"]["run_id"]) in cards[k]
