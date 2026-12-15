"""Negative feedback in a real browser, the way a reader gets there: Rules -> set a limit (or none) -> Viewer -> Play -> Results -> Export. Needs a built page being served,
Playwright and a Chrome (skipped otherwise):

    IB_LINES_PAGE=http://127.0.0.1:<port>/index.html [IB_CHROME=<Chrome program>] IB_RUNS=<folder with manifest.json> pytest tests/test_negative_feedback_browser.py

The page must be built from this checkout (tools/ib_demo.py build, or tools/build_ib_page.py with a viewer built from third_party/ib_viewer/viewer.patch).
Checked: with no limit set nothing is red, nothing fails and every export row says "no limit set"; a typed limit gives a banner, red ticks, a red 3D line labelled "(past limit)" and
the exports, and they all name the same first frame; the suggested limit is only a button until it is pressed, then it is the reader's limit with its origin recorded, and a typed
limit replaces it; a value exactly at the limit is not past it; the fall banner follows the fall rule the reader chose."""
import asyncio
import csv
import io
import json
import os
import zipfile
from pathlib import Path

import pytest

PAGE = os.environ.get("IB_LINES_PAGE")
CHROME = os.environ.get("IB_CHROME", "/usr/bin/google-chrome")
IB_RUNS = Path(os.environ.get("IB_RUNS", "IB_RUNS-is-not-set")).expanduser()
pw = pytest.importorskip("playwright.async_api", reason="needs playwright")
pytestmark = pytest.mark.skipif(not PAGE or not Path(CHROME).is_file() or not (IB_RUNS / "manifest.json").is_file(), reason="needs IB_LINES_PAGE (a served page), Chrome and the local runs")
ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
GAP = "hand_gap_wrist_rr_handshake"
READY = "(ui.v3||[]).length===2 && ui.v3.every((x)=>x.ready)"
PANES = """() => ui.v3.map((x) => { const i = JSON.parse(x.frame.contentWindow.ibViewer.measureInfo()); return { label: i.label, past: i.past_limit, limit: i.limit_cm, at: i.frame }; })"""
FACTS = """() => shownTiles(vw()).map((tl) => { const f = limitFacts(tl); return f && { frames: f.frames, first: f.first, worst: f.worst, value: f.worstValue }; })"""


def run(coro):
    from playwright.async_api import async_playwright

    async def main():
        async with async_playwright() as p:
            return await coro(p)
    return asyncio.run(main())


async def open_rules(p, target="Example: strict"):
    """A new page at Rules step 6 with the hand-gap target chosen by its button and no hard limit."""
    b = await p.chromium.launch(executable_path=CHROME, args=ARGS)
    pg = await b.new_page(viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    logs = []
    pg.on("pageerror", lambda e: logs.append("PAGEERROR " + str(e)))
    await pg.goto(PAGE.split("#")[0] + "#rules")
    await pg.wait_for_selector("h1:has-text('Rules')")
    for _ in range(8):
        if await pg.evaluate("rl().step") == 6:
            break
        await pg.locator(".nav button", has_text="Next:").first.click()
    await pg.get_by_role("group", name=f"Level of the line for {GAP}").get_by_role("button", name=target).click()
    return b, pg, logs


async def type_limit(pg, value):
    await pg.get_by_label(f"Your hard limit for {GAP}").fill(str(value))
    await pg.get_by_role("button", name="Set my hard limit").first.click()


async def to_viewer(pg):
    await pg.get_by_role("button", name="Next: open in Viewer").click()
    await pg.wait_for_function("location.hash === '#viewer'", timeout=15000)
    await pg.wait_for_function(READY, timeout=180000)
    await asyncio.sleep(1.5)


async def at_frame(pg, f):
    await pg.evaluate(f"() => {{ vw().frame = {f}; vsync(); }}")
    await asyncio.sleep(0.9)
    return await pg.evaluate(PANES)


async def export_zip(pg, include=(), layout=None):
    """Results -> Export with the extra items ticked -> Download; the files of the zip by name."""
    await pg.evaluate("location.hash = '#results'")
    await pg.wait_for_function("document.querySelector('h1').textContent === 'Results'")
    await asyncio.sleep(1.0)
    await pg.get_by_role("button", name="Export").click()
    for label in include:
        await pg.get_by_label(label).check()
    if layout:
        await pg.get_by_role("button", name=layout).click()
    async with pg.expect_download() as d:
        await pg.get_by_role("button", name="Download").click()
    z = zipfile.ZipFile(await (await d.value).path())
    return {n.split("_", 3)[-1]: z.read(n).decode() for n in z.namelist()}


def rows(text):
    return list(csv.DictReader(io.StringIO("".join(ln for ln in text.splitlines(True) if not ln.startswith("#")))))


def test_with_no_limit_set_nothing_is_negative_anywhere_and_the_default_is_only_offered():
    async def go(p):
        b, pg, logs = await open_rules(p)
        rules_text = await pg.locator("[data-kind=hard-limit]").first.inner_text()
        assert "no limit set" in rules_text and "Use the suggested limit (40 cm, basis guess)" in rules_text            # offered with its basis ...
        assert await pg.evaluate("JSON.stringify(st.rules.handshake.rules.map((r) => !!r.hard_limit))") == "[false]"     # ... and not applied
        await to_viewer(pg)
        out = {"banners": await pg.locator(".failmsg").count(), "ticks": await pg.locator(".failtick").count(), "rings": await pg.locator("circle.firstpast").count(),
               "note": await pg.locator("[data-kind=no-limit]").count(), "facts": await pg.evaluate(FACTS), "panes": []}
        for f in (0, 68, 100, 141):
            out["panes"] += await at_frame(pg, f)
        files = await export_zip(pg, include=["Full results (report.json)"], layout="One row per metric per run")
        out["results_fail_chips"] = await pg.locator(".st-fails").count()
        out["results_text"] = await pg.evaluate("document.body.innerText")
        out["files"] = files
        await b.close()
        return out, logs
    out, logs = run(go)
    assert out["banners"] == 0 and out["ticks"] == 0 and out["rings"] == 0 and out["note"] >= 1 and out["facts"] == [None, None]
    assert all(not x["past"] and x["limit"] is None and "past limit" not in x["label"] for x in out["panes"])           # the line stays neutral, the label has no "past limit"
    assert out["results_fail_chips"] == 0 and "no limit set" in out["results_text"] and "Fails" not in out["results_text"]
    long = rows(next(v for k, v in out["files"].items() if k.endswith("metrics_summary.csv")))
    assert long and all(r["limit result"] == "no limit set" and r["hard limit"] == "no limit set" and r["first frame past limit"] == "" for r in long)
    phys = rows(next(v for k, v in out["files"].items() if k.endswith("physics_results.csv")))
    assert [r["note"] for r in phys if r["metric"] == "Hand gap: your hard limit"] == ["no limit set"]
    report = json.loads(next(v for k, v in out["files"].items() if k.endswith("report.json")))
    targets = [t for rec in report for t in (rec.get("passing_targets") or {}).get("targets", [])]
    assert targets and all(t["hard_limit"] is None and t["hard_limit_origin"] == "none" and t["first_frame_past_limit"] is None and t["state"] != "fails" for t in targets)
    assert not logs, logs[:3]


def test_a_typed_limit_gives_banner_ticks_red_line_and_exports_that_all_name_the_same_frames():
    async def go(p):
        b, pg, logs = await open_rules(p)
        await type_limit(pg, 25)
        await to_viewer(pg)
        out = {"banner": await pg.locator(".failmsg").first.inner_text(), "facts": await pg.evaluate(FACTS)}
        out["ticks"] = await pg.evaluate("[...document.querySelectorAll('.failtick')].map((e) => Number(e.dataset.frame))")
        out["ring"] = await pg.evaluate("[...document.querySelectorAll('circle.firstpast title')].map((e) => e.textContent)")
        first, worst0 = out["facts"][0]["first"], out["facts"][0]["worst"]
        out["panes"] = {f: await at_frame(pg, f) for f in (0, first - 1, first, worst0, out["facts"][1]["worst"], 141)}
        await pg.get_by_role("button", name="Jump to first frame past the limit").first.click()                        # the banner's own jump button
        out["jumped"] = await pg.evaluate("Math.round(vw().frame)")
        await pg.evaluate("() => { vw().frame = 60; vsync(); }")
        await pg.get_by_role("button", name="Play").click()
        # pause from inside the page the moment the frame is past the first one past the limit: a Pause click on a busy machine can arrive after the clip's end, and Play then restarts it from 0
        await pg.wait_for_function("() => { if (vw().frame > 72) { vw().play = false; vsync(); return true; } return false; }", timeout=30000)
        await asyncio.sleep(1.0)
        out["played"] = {"frame": await pg.evaluate("Math.round(vw().frame)"), "panes": await pg.evaluate(PANES)}
        out["files"] = await export_zip(pg, include=["Full results (report.json)", "Scenario and rules files"], layout="One row per metric per run")
        out["results"] = await pg.evaluate("document.body.innerText")
        await b.close()
        return out, logs
    out, logs = run(go)
    f0, f1 = out["facts"]
    assert f0["first"] == 68 and f0["value"] > 25 and f1["first"] == 68                                                  # both robot runs cross 25 cm at the window start
    assert f"First past it at frame {f0['first']}" in out["banner"] and f"worst {f0['value']:.3g} cm at frame {f0['worst']}" in out["banner"] and "typed by you, basis guess" in out["banner"]
    assert out["ticks"] == sorted(set(f0["frames"]) | set(f1["frames"]))                                                  # the red ticks are the frames of the facts, no other
    assert out["ring"] and all(f"frame {f0['first']} " in t for t in out["ring"][:1])                                     # the chart's first-past ring
    for f, panes in out["panes"].items():
        for pane, facts in zip(panes, (f0, f1), strict=True):
            past = f in facts["frames"]
            assert pane["past"] is past and ("(past limit)" in pane["label"]) is past and pane["limit"] == 25, (f, pane)   # the red line and its label follow the same frames
    assert out["jumped"] == f0["first"]
    assert out["played"]["frame"] > 68 and all(x["past"] for x in out["played"]["panes"])                                 # Play ran through the first frame past the limit with the line red
    assert "typed by you" in out["results"] and f"first past your limit at frame {f0['first']}" in out["results"]
    long = rows(next(v for k, v in out["files"].items() if k.endswith("metrics_summary.csv")))
    gap = next(r for r in long if r["metric"] == "Hand gap")
    assert (gap["hard limit"], gap["hard limit origin"], gap["hard limit basis"], gap["limit result"]) == ("25 cm", "typed", "guess", "fails")
    assert gap["first frame past limit"] == str(f0["first"]) and float(gap["worst value"]) == pytest.approx(f0["value"]) and gap["worst frame"] == str(f0["worst"])
    assert float(gap["first time past limit (s)"]) == pytest.approx(f0["first"] / 29.97, abs=0.001)
    phys = rows(next(v for k, v in out["files"].items() if k.endswith("physics_results.csv")))
    note = next(r["note"] for r in phys if r["metric"] == "Hand gap: your hard limit")
    assert f"first past it at frame {f1['first']}" in note and f"at frame {f1['worst']}" in note and "typed by you" in note
    first_row = next(r for r in phys if r["metric"] == "Hand gap: first frame past your hard limit")
    worst_row = next(r for r in phys if r["metric"] == "Hand gap: worst value in the window")
    assert float(first_row["value"]) == f1["first"] and float(worst_row["value"]) == pytest.approx(f1["value"]) and f"frame {f1['worst']}" in worst_row["note"]
    report = json.loads(next(v for k, v in out["files"].items() if k.endswith("report.json")))
    pt = [x for rec in report for x in (rec.get("passing_targets") or {}).get("physics", [])]                 # the simulated runs are in passing_targets too
    px = next(t for q in pt for t in q["targets"] if t["metric"] == GAP)
    assert (px["state"], px["hard_limit"], px["hard_limit_origin"], px["first_frame_past_limit"], px["worst_frame"]) == ("fails", 25, "reader", f1["first"], f1["worst"]) and px["worst_value"] == pytest.approx(f1["value"])
    t = next(t for rec in report for t in (rec.get("passing_targets") or {}).get("targets", []) if t["metric"] == GAP)
    assert (t["state"], t["hard_limit"], t["hard_limit_origin"], t["first_frame_past_limit"], t["worst_frame"]) == ("fails", 25, "reader", f0["first"], f0["worst"])
    rules_yaml = next(v for k, v in out["files"].items() if k.endswith("rules.yaml"))
    assert "hard_limit: {value: 25, unit: cm, source: guess, origin: reader}" in rules_yaml
    assert not logs, logs[:3]


def test_the_suggested_limit_does_nothing_until_pressed_then_it_is_the_readers_with_its_origin_and_a_typed_limit_replaces_it():
    async def go(p):
        b, pg, logs = await open_rules(p)
        out = {"before": await pg.evaluate("JSON.stringify(st.rules.handshake.rules[0].hard_limit || null)")}
        await pg.locator("[data-kind=adopt]").first.click()
        out["adopted"] = await pg.evaluate("st.rules.handshake.rules[0].hard_limit")
        out["sha"] = await pg.evaluate("(() => { const e = Object.values(rlTables(typeById('handshake'))[0].thresholds).find((q) => q.origin && q.origin.file === 'handshake.yaml'); return e.origin.sha256; })()")
        out["rules_text"] = await pg.locator("[data-kind=hard-limit]").first.inner_text()
        await to_viewer(pg)
        out["banner"] = await pg.locator(".failmsg").first.inner_text()
        out["files"] = await export_zip(pg, include=["Full results (report.json)", "Scenario and rules files"], layout="One row per metric per run")
        await pg.evaluate("location.hash = '#rules'")
        await pg.wait_for_selector("h1:has-text('Rules')")
        for _ in range(8):
            if await pg.evaluate("rl().step") == 6:
                break
            await pg.locator(".nav button", has_text="Next:").first.click()
        await type_limit(pg, 30)
        out["typed"] = await pg.evaluate("st.rules.handshake.rules[0].hard_limit")
        out["after"] = await pg.locator("[data-kind=hard-limit]").first.inner_text()
        await b.close()
        return out, logs
    out, logs = run(go)
    assert out["before"] == "null"                                                                                     # offered, not applied
    a = out["adopted"]
    assert (a["value"], a["unit"], a["source"], a["origin"], a["scenario_file"], a["scenario_sha256"]) == (40, "cm", "guess", "default_adopted", "handshake.yaml", out["sha"])
    assert "default adopted by you, basis guess, from handshake.yaml sha256 " + out["sha"][:12] in out["rules_text"]
    assert "Fails:" in out["banner"] and "default adopted by you" in out["banner"] and "Limit 40 cm" in out["banner"]       # adopting turns the full feedback on
    long = rows(next(v for k, v in out["files"].items() if k.endswith("metrics_summary.csv")))
    gap = next(r for r in long if r["metric"] == "Hand gap")
    assert (gap["hard limit"], gap["hard limit origin"], gap["limit result"]) == ("40 cm", "default adopted", "fails")
    report = json.loads(next(v for k, v in out["files"].items() if k.endswith("report.json")))
    t = next(t for rec in report for t in (rec.get("passing_targets") or {}).get("targets", []) if t["metric"] == GAP)
    assert t["hard_limit_origin"] == "default_adopted" and t["hard_limit_scenario"] == f"handshake.yaml sha256 {out['sha']}" and t["hard_limit_basis"] == "guess"
    assert f"origin: default_adopted, scenario_file: handshake.yaml, scenario_sha256: {out['sha']}" in next(v for k, v in out["files"].items() if k.endswith("rules.yaml"))
    assert out["typed"] == {"value": 30, "unit": "cm", "source": "guess", "origin": "reader"}                           # a typed limit overrides: its own origin, no adopted-file fields left
    assert "typed by you" in out["after"] and "suggested limit 40 cm (basis guess): would fail" in out["after"]          # beside it, muted words about the suggestion
    assert not logs, logs[:3]


def test_a_value_exactly_at_the_limit_is_not_past_it():
    async def go(p):
        b, pg, logs = await open_rules(p)
        worst = await pg.evaluate("(() => { const tl = shownTiles(vw())[0], run = anyRun(tl), c = run.t.curves.candidates[candKey(run)], v = []; c.windows.forEach((w) => { for (let i = w[0]; i < w[1]; i++) v.push(c.values[i]); }); return Math.max(...v); })()")
        await type_limit(pg, repr(worst))
        await to_viewer(pg)
        out = {"worst": worst, "facts": await pg.evaluate(FACTS), "banner": await pg.locator(".failmsg").first.inner_text() if await pg.locator(".failmsg").count() else ""}
        await b.close()
        return out, logs
    out, logs = run(go)
    k, ph = out["facts"]
    assert k is not None and k["frames"] == [] and k["first"] is None                                                  # Viewer 1's worst value equals the limit: not past it
    assert ph is not None and ph["first"] == 68                                                                       # the physics run's worst value is above it
    assert "Viewer 1" not in out["banner"] and "Viewer 2" in out["banner"]
    assert not logs, logs[:3]


def test_the_fall_banner_follows_the_fall_rule_the_reader_chose():
    async def go(p):
        b, pg, logs = await open_rules(p)
        await to_viewer(pg)
        out = {"none": {"fall": await pg.locator("[data-kind=fall]").count(), "note": await pg.locator("[data-kind=no-fall-rule]").count()}}
        await pg.evaluate("location.hash = '#rules'")
        await pg.wait_for_selector("h1:has-text('Rules')")
        for _ in range(8):
            if await pg.evaluate("rl().step") == 6:
                break
            await pg.locator(".nav button", has_text="Next:").first.click()
        await pg.get_by_role("group", name="Fall rule").get_by_role("button", name="Rule A (default)").click()        # the reader chooses rule A, which is also the default
        await pg.get_by_role("button", name="Next: open in Viewer").click()
        await pg.wait_for_function("location.hash === '#viewer'", timeout=15000)
        await pg.wait_for_function(READY, timeout=180000)
        await asyncio.sleep(1.5)
        out["rule_a"] = await pg.locator("[data-kind=fall]").first.inner_text()
        out["first_fall_frame"] = await pg.evaluate("physBlock(shownTiles(vw())[1]).fall.first_fall_frame")
        await pg.locator("[data-kind=fall] button").first.click()
        out["jumped"] = await pg.evaluate("Math.round(vw().frame)")
        await pg.evaluate("location.hash = '#rules'")
        await pg.wait_for_selector("h1:has-text('Rules')")
        for _ in range(8):
            if await pg.evaluate("rl().step") == 6:
                break
            await pg.locator(".nav button", has_text="Next:").first.click()
        await pg.get_by_role("group", name="Fall rule").get_by_role("button", name="Rule C").click()
        await pg.get_by_role("button", name="Next: open in Viewer").click()
        await pg.wait_for_function("location.hash === '#viewer'", timeout=15000)
        await pg.wait_for_function(READY, timeout=180000)
        await asyncio.sleep(1.5)
        out["rule_c"] = {"fall": await pg.locator("[data-kind=fall]").count(), "rerun": await pg.locator("[data-kind=fall-needs-rerun]").all_inner_texts()}
        await b.close()
        return out, logs
    out, logs = run(go)
    assert out["none"] == {"fall": 0, "note": 1}                                                                       # no rule chosen: no fall is shown as a fail
    assert out["rule_a"].startswith("Fell:") and "pelvis below 0.45 m" in out["rule_a"] and "rule_a.pelvis_z_m 0.45 m (reported" in out["rule_a"] and "First fall 0.61 s" in out["rule_a"]
    assert "robot 1 fell at" in out["rule_a"] and "robot 2 fell at" in out["rule_a"]                                  # who fell
    assert out["jumped"] == out["first_fall_frame"]
    assert out["rule_c"]["fall"] == 0 and len(out["rule_c"]["rerun"]) == 1 and "you chose rule C" in out["rule_c"]["rerun"][0]   # a report made with rule A is not shown as rule C's fall
    assert not logs, logs[:3]


FALL_STYLES = """() => ({ chart: [...document.querySelectorAll('svg line')].filter((l) => (l.querySelector('title') || {}).textContent?.startsWith('first fall')).map((l) => l.getAttribute('style')),
  marks: [...document.querySelectorAll('[data-kind=fall-mark]')].map((p) => ({ text: p.textContent, color: p.style.color, muted: p.classList.contains('muted') })) })"""


def test_a_fall_is_neutral_until_the_reader_picks_a_fall_rule_and_red_only_after():
    async def go(p):
        b, pg, logs = await open_rules(p)
        await to_viewer(pg)
        out = {"before": await pg.evaluate(FALL_STYLES), "banner_before": await pg.locator(".failmsg[data-kind=fall]").count()}
        await pg.evaluate("location.hash = '#rules'")
        await pg.wait_for_selector("h1:has-text('Rules')")
        for _ in range(8):
            if await pg.evaluate("rl().step") == 6:
                break
            await pg.locator(".nav button", has_text="Next:").first.click()
        await pg.get_by_role("group", name="Fall rule").get_by_role("button", name="Rule A (default)").click()
        await pg.get_by_role("button", name="Next: open in Viewer").click()
        await pg.wait_for_function("location.hash === '#viewer'", timeout=15000)
        await pg.wait_for_function(READY, timeout=180000)
        await asyncio.sleep(1.5)
        out["after"] = await pg.evaluate(FALL_STYLES)
        await b.close()
        return out, logs
    out, logs = run(go)
    assert out["before"]["chart"] and all("#b3261e" not in s and "var(--muted)" in s for s in out["before"]["chart"])      # drawn, but in neutral grey
    assert all(m["color"] == "" for m in out["before"]["marks"]) and out["banner_before"] == 0
    assert out["after"]["chart"] and all("#b3261e" in s for s in out["after"]["chart"])                                   # red once the reader chose the rule
    assert out["before"]["marks"] and all(m["muted"] for m in out["before"]["marks"])                                       # the card's "after a fall" mark: neutral text
    assert out["after"]["marks"] and all(m["color"] != "" and not m["muted"] for m in out["after"]["marks"])
    assert not logs, logs[:3]


def test_physics_runs_are_in_the_results_targets_and_in_the_suggested_limit_note():
    async def go(p):
        b, pg, logs = await open_rules(p)
        await to_viewer(pg)
        out = {"facts_none": await pg.evaluate(FACTS)}
        await pg.evaluate("location.hash = '#results'")
        await pg.wait_for_selector("[data-kind=physics-targets]")
        out["none"] = await pg.locator("[data-kind=physics-target]").all_inner_texts()
        await pg.evaluate("location.hash = '#rules'")
        await pg.wait_for_selector("h1:has-text('Rules')")
        for _ in range(8):
            if await pg.evaluate("rl().step") == 6:
                break
            await pg.locator(".nav button", has_text="Next:").first.click()
        await pg.get_by_role("group", name=f"Level of the line for {GAP}").get_by_role("button", name="Example: strict").click()
        await type_limit(pg, 25)
        out["note"] = await pg.locator("[data-kind=suggested-compare]").inner_text()
        await pg.get_by_role("button", name="Next: open in Viewer").click()
        await pg.wait_for_function("location.hash === '#viewer'", timeout=15000)
        await pg.wait_for_function(READY, timeout=180000)
        await asyncio.sleep(1.5)
        out["facts"] = await pg.evaluate(FACTS)
        await pg.evaluate("location.hash = '#results'")
        await pg.wait_for_selector("[data-kind=physics-targets]")
        out["rows"] = await pg.locator("[data-kind=physics-target]").all_inner_texts()
        await pg.locator("[data-kind=physics-target] button", has_text="Open at frame").first.click()
        await pg.wait_for_function("location.hash === '#viewer'")
        out["opened"] = await pg.evaluate("Math.round(vw().frame)")
        await b.close()
        return out, logs
    out, logs = run(go)
    assert out["none"] and all("no limit set" in t and "fails" not in t for t in out["none"])                            # no limit: said so, nothing negative
    f = out["facts"][1]                                                                                                    # the physics viewer is the second one
    assert f["first"] is not None and out["rows"] and all(f"first past it at frame {f['first']}" in t and f"at frame {f['worst']}" in t for t in out["rows"][:1])
    assert "fails past 25 cm" in out["rows"][0] and f"worst {f['value']:.3g} cm" in out["rows"][0]
    assert out["opened"] == f["first"]
    assert "(physics)" in out["note"] and "suggested limit 40 cm" in out["note"] and "first past it at frame" in out["note"] and "would fail" in out["note"]
    assert not logs, logs[:3]
