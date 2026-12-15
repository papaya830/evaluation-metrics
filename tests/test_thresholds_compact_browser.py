"""The compact "Thresholds used" card on the Results tab, in a real browser on a built page (skipped without one).

    IB_COMPARE_PAGE=http://127.0.0.1:<port>/index.html [IB_CHROME=<Chrome program>] pytest tests/test_thresholds_compact_browser.py

Collapsed on load under a header with the count; expands; every threshold of the report has a row with a basis chip and an origin chip; the source sentence is in a row detail that opens
from the row or from its keyboard-reachable info button; the shipped file and sha256 are said once in the footer, and only rows from another file name theirs; a threshold whose origin is a
user value shows "your value". The texts are the report's own: nothing is recomputed."""
import asyncio
import os
from pathlib import Path

import pytest

PAGE = os.environ.get("IB_COMPARE_PAGE")
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
pw = pytest.importorskip("playwright.async_api", reason="needs playwright")
pytestmark = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file(), reason="needs IB_COMPARE_PAGE (a served page) and Chrome")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
STATE = """() => { const c = document.querySelector('[data-kind=thresholds-card]'), body = document.getElementById('thr-body'), vis = (e) => !!e && e.offsetParent !== null;
  return { head: c.querySelector('[data-kind=thresholds-toggle]').textContent.trim(), expanded: c.querySelector('[data-kind=thresholds-toggle]').getAttribute('aria-expanded'), bodyVisible: vis(body),
    rows: [...c.querySelectorAll('[data-kind=threshold-row]')].map((r) => ({ key: r.dataset.key, cells: [...r.children].map((t) => t.textContent), chips: [...r.querySelectorAll('.chip')].map((x) => x.textContent), visible: vis(r) })),
    details: [...c.querySelectorAll('[data-kind=threshold-detail]')].map((d) => ({ text: d.textContent, visible: vis(d) })), footer: (c.querySelector('[data-kind=threshold-footer]') || {}).textContent || '' }; }"""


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


async def results(pg):
    await pg.goto(PAGE.split("#")[0] + "#results")
    await pg.wait_for_selector("[data-kind=thresholds-card]")


def test_collapsed_on_load_then_expands_with_every_row_and_its_chips():
    async def go(pg):
        await results(pg)
        before = await pg.evaluate(STATE)
        await pg.locator("[data-kind=thresholds-toggle]").click()
        after = await pg.evaluate(STATE)
        want = await pg.evaluate("""() => { const t = shown()[0]; return Object.keys(t.thresholds || {}).length; }""")
        return before, after, want
    before, after, want = run(go)
    assert before["expanded"] == "false" and not before["bodyVisible"] and not any(r["visible"] for r in before["rows"])
    assert before["head"].endswith(f"({len(before['rows'])})") and len(before["rows"]) >= want > 0
    assert after["expanded"] == "true" and after["bodyVisible"] and all(r["visible"] for r in after["rows"])
    for r in after["rows"]:
        assert r["chips"][0] in ("guess", "reported", "observed", "calibrated") and r["chips"][1] in ("default", "your value"), r
        assert len(r["cells"]) == 5 and r["cells"][0] and r["cells"][1]
    assert not any(d["visible"] for d in after["details"]), "source sentences stay in the row detail until asked for"


def test_the_source_sentence_is_in_the_row_detail_opened_by_row_or_info_button_and_the_file_is_said_once():
    async def go(pg):
        await results(pg)
        await pg.locator("[data-kind=thresholds-toggle]").click()
        src = await pg.evaluate("""() => { const t = shown()[0], k = Object.keys(t.thresholds)[0]; return { key: k, source: t.thresholds[k].basis_source }; }""")
        row = pg.locator(f"[data-kind=threshold-row][data-key='{src['key']}']")
        await row.click()
        opened_by_row = await pg.evaluate(STATE)
        await row.click()
        info = row.locator("button.thrinfo")
        await info.focus()
        await pg.keyboard.press("Enter")
        opened_by_key = await pg.evaluate(STATE)
        return src, opened_by_row, opened_by_key, await info.get_attribute("aria-expanded")
    src, by_row, by_key, expanded = run(go)
    for st in (by_row, by_key):
        shown = [d for d in st["details"] if d["visible"]]
        assert len(shown) == 1 and src["source"] in shown[0]["text"]
    assert expanded == "true"
    footer = by_key["footer"]
    assert footer.count("sha256") >= 1 and footer.count("configs/thresholds.yaml") == 1 and footer.count("handshake.yaml") == 1, footer   # each shipped file and its sha256 once
    assert all("sha256" not in " ".join(r["cells"]) and ".yaml" not in " ".join(r["cells"]) for r in by_key["rows"]), "no row repeats the file in its columns"
    assert any("configs/thresholds.yaml" in d["text"] for d in by_key["details"]) and any("handshake.yaml" in d["text"] for d in by_key["details"]), "with several files the detail names the row's own"


def test_a_user_set_threshold_shows_your_value():
    async def go(pg):
        await results(pg)
        await pg.evaluate("""() => { const t = shown()[0]; t.thresholds['success.dist_m'] = { ...t.thresholds['success.dist_m'], origin: { kind: 'user', from: 'the Rules page', equals_shipped_default: false } }; render(); }""")
        await pg.wait_for_selector("[data-kind=thresholds-card]")
        await pg.locator("[data-kind=thresholds-toggle]").click()
        return await pg.evaluate(STATE)
    st = run(go)
    mine = next(r for r in st["rows"] if r["key"] == "success.dist_m")
    assert mine["chips"][1] == "your value" and all(r["chips"][1] == "default" for r in st["rows"] if r["key"] != "success.dist_m")
    assert any("user value: the Rules page" in d["text"] for d in st["details"]), "a user value always names where it came from"
