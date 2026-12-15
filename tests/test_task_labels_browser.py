"""The per-viewer picker on the Viewer tab, in a real browser on a built page (skipped without one).

    IB_COMPARE_PAGE=http://127.0.0.1:<port>/index.html [IB_CHROME=<Chrome program>] pytest tests/test_task_labels_browser.py

The dropdown that chooses Handshake / Hug is labelled "Task" (not "Interaction type"); there is no "Clip" dropdown while the chosen task has one clip (Handshake 377, Hug 1137); the button that
empties a viewer is still "Change type" (it changes the viewer's kind, human or robot, not the task)."""
import asyncio
import os
from pathlib import Path

import pytest

PAGE = os.environ.get("IB_COMPARE_PAGE")
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
pw = pytest.importorskip("playwright.async_api", reason="needs playwright")
pytestmark = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file(), reason="needs IB_COMPARE_PAGE (a served page) and Chrome")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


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


def test_the_picker_says_task_and_hides_the_clip_dropdown_for_one_clip_tasks():
    async def go(pg):
        await pg.goto(PAGE.split("#")[0] + "#viewer")
        await pg.wait_for_selector("h1:has-text('Viewer')")
        out = {}
        for tid in ("handshake", "hug"):
            await pg.evaluate("""(tid) => { const v = vw(), tl = v.tiles[0], ty = typeById(tid); Object.assign(tl, { kind: 'robot', type: tid, clip: ty.clips[0].clip, editing: true }); render(); }""", tid)
            out[tid] = await pg.evaluate("""() => { const c = document.querySelector('.vgrid .wcard'); return { labels: [...c.querySelectorAll('label')].map((l) => l.textContent), selects: [...c.querySelectorAll('select')].map((s) => s.getAttribute('aria-label')),
              buttons: [...c.querySelectorAll('button')].map((b) => b.textContent), clip: vw().tiles[0].clip, text: c.textContent }; }""")
        return out
    out = run(go)
    for tid, clip in (("handshake", "377"), ("hug", "1137")):
        o = out[tid]
        assert "Task" in o["labels"] and "Interaction type" not in o["text"] and "Task of viewer 1" in o["selects"], o
        assert "Clip" not in o["labels"] and not any((s or "").startswith("Clip") for s in o["selects"]) and o["clip"] == clip, o
        assert "Change type" in o["buttons"] and "Done" in o["buttons"]
