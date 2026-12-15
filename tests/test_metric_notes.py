"""The notes under each Results chart: one sentence from the metric's own definition, a direction tag, and the detail behind an info button.

Python side (always runs): every quote a note cites is an exact piece of the file it names (docs/metrics.pdf through pdftotext when that is installed; the registry and the metric docstrings as text).
Browser side (needs IB_COMPARE_PAGE, a served page, and Chrome): every chart has its sentence, tag and info detail; the old wording is gone; an n/a chart gives a plain reason; simulated bars keep their label."""
import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NOTES = json.loads((ROOT / "src" / "evalkit" / "web" / "metrics_prototype" / "config" / "metrics.json").read_text(encoding="utf-8"))["metricNotes"]
norm = lambda s: re.sub(r"\s+", " ", s)


def source_text(rel):
    p = ROOT / rel
    if rel.endswith(".pdf"):
        if not shutil.which("pdftotext"):
            return None
        return subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True, check=True).stdout
    return p.read_text(encoding="utf-8")


def test_every_note_has_a_sentence_and_at_least_one_source():
    assert NOTES["metrics"]
    for key, n in NOTES["metrics"].items():
        assert n["sentence"].strip().endswith((".", ")")) and n["src"] and n["result"] and n["frames"] in ("whole", "window"), key


def test_every_quote_is_an_exact_piece_of_its_source_file():
    for key, n in NOTES["metrics"].items():
        for q in n["src"]:
            text = source_text(q["file"])
            if text is None:
                pytest.skip("pdftotext is not installed")
            assert norm(q["quote"]) in norm(text), (key, q["file"], q["quote"])


def test_the_keys_are_metrics_of_the_registry_or_the_page_bank():
    reg = (ROOT / "src" / "evalkit" / "configs" / "metric_registry.yaml").read_text(encoding="utf-8")
    for key in NOTES["metrics"]:
        assert re.search(rf"^  {re.escape(key)}:", reg, re.M), key


PAGE = os.environ.get("IB_COMPARE_PAGE")
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
browser = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file(), reason="needs IB_COMPARE_PAGE (a served page) and Chrome")
SHOW = """async (clip) => { const v = vw(), type = shown().find((t) => t.clip_id === clip).header.scenario; v.count = 3;
  [['ib_gmr', 'kinematic'], ['ib_omni', 'kinematic'], ['ib_gmr', 'pd']].forEach(([m, mo], i) => Object.assign(v.tiles[i], { kind: 'robot', type, clip, method: m, mode: mo, editing: false })); render();
  document.querySelectorAll('label.xo input').forEach((i) => { if (!i.checked) i.click(); }); }"""
PANELS = """() => [...document.querySelectorAll('.cpanel')].map((c) => { const n = c.querySelector('[data-kind=metric-note]'), d = c.querySelector('[data-kind=metric-detail]'), b = c.querySelector('button.thrinfo');
  return { key: c.title, text: c.textContent, sentence: (c.querySelector('[data-kind=metric-sentence]') || {}).textContent || '', tag: (c.querySelector('.dirtag') || {}).textContent || '', hasInfo: !!b, hasDetail: !!d,
    detailHidden: d ? d.hidden : null, ariaLabel: b ? b.getAttribute('aria-label') : null, sims: [...c.querySelectorAll('text')].filter((t) => t.textContent === 'simulated').length }; })"""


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


async def charts(pg, clip):
    await pg.goto(PAGE.split("#")[0] + "#results")
    await pg.wait_for_selector(".cpanel")
    await pg.evaluate(SHOW, clip)
    await pg.wait_for_timeout(1200)
    return await pg.evaluate(PANELS)


@browser
@pytest.mark.parametrize("clip,keys", [("377", {"awd", "jpe", "hand_gap_wrist_rr_handshake", "contact_preservation", "sphere_inter_robot_penetration", "foot_skating_duration", "foot_penetration_max_depth"}),
                                       ("1137", {"awd", "jpe", "hand_gap_wrist_min4_hug", "contact_preservation", "sphere_inter_robot_penetration", "foot_skating_duration", "foot_penetration_max_depth"})])
def test_every_chart_has_its_sentence_tag_and_info_detail(clip, keys):
    async def go(pg):
        ps = await charts(pg, clip)
        info = {}
        for i, p in enumerate(ps):
            if p["hasInfo"]:
                btn = pg.locator(".cpanel").nth(i).locator("button.thrinfo")
                await btn.focus()
                await pg.keyboard.press("Enter")
                info[p["key"]] = await pg.evaluate("(i) => { const c = document.querySelectorAll('.cpanel')[i]; const d = c.querySelector('[data-kind=metric-detail]'); return { hidden: d.hidden, text: d.textContent, expanded: c.querySelector('button.thrinfo').getAttribute('aria-expanded') }; }", i)
        return ps, info
    ps, info = run(go)
    by = {p["key"]: p for p in ps}
    assert keys <= set(by), keys - set(by)
    for k in keys:
        p = by[k]
        assert p["sentence"].strip() == (NOTES["metrics"][k]["sentence"]) and p["tag"] and p["hasInfo"] and p["hasDetail"] and p["detailHidden"] is True and "definition" in p["ariaLabel"], k
        assert "registry convention" not in p["text"] and "your line decides" not in p["text"], k
        d = info[k]
        assert d["hidden"] is False and d["expanded"] == "true", k
        for word in ("Definition:", "Measured on:", "Frames:", "Threshold used:", "Origin:"):
            assert word in d["text"], (k, word)
        assert "Definition not yet checked against the paper." in d["text"], k
    assert by["awd"]["tag"] == "lower = closer to the human" and by["contact_preservation"]["tag"] == "higher = closer to the human"
    assert "all 142 frames" in info["awd"]["text"] or "all 132 frames" in info["awd"]["text"]
    hg = "hand_gap_wrist_rr_handshake" if clip == "377" else "hand_gap_wrist_min4_hug"
    assert "interaction window" in info[hg]["text"] and "wrist origin" in info[hg]["text"]
    assert "0.2" in info["foot_skating_duration"]["text"] and "m/s" in info["foot_skating_duration"]["text"]
    assert sum(p["sims"] for p in ps) >= len(keys), "simulated bars keep their label"


@browser
def test_an_n_a_chart_gives_a_plain_reason_without_the_internal_field_names():
    ps = run(lambda pg: charts(pg, "377"))
    jpe = next(p for p in ps if p["key"] == "jpe")
    assert "Needs the human skeleton rescaled to the robot's bone lengths; this data doesn't provide it." in jpe["text"]
    assert "pos_h1_rescaled" not in jpe["text"] and "pos_h2_rescaled" not in jpe["text"]
    assert "simulated" in jpe["text"] or jpe["sims"] > 0
