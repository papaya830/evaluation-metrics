"""rules.py and rules_core.js give the same verdicts: the same generated cases (per-frame series with windows, values exactly at the limit, at_most and at_least, targets with and without
a hard limit, a whole-clip metric, share of the window, simulated runs) go through both engines and the results are compared key by key. The per-frame past-limit rule is strictly past the
limit, inside the interaction window, with the first and the worst frame; no metric value or threshold is involved."""
import json
import random
import subprocess
from pathlib import Path

import pytest

from evalkit import rules as R
from test_hard_limit import GAP
from test_metrics_page import needs_node

CORE = Path(__file__).resolve().parents[1] / "src" / "evalkit" / "web" / "rules_core.js"
LIM = 40.0


def node(expr, payload):
    code = f"const R=require({json.dumps(str(CORE))}); const p=JSON.parse(require('fs').readFileSync(0,'utf8')); console.log(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", code], input=json.dumps(payload), capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def table(series, with_curves=True, physics=True):
    """Two columns (a, b) of the hand gap; `series` = [values a, values b, windows]. Physics candidates for each column when asked."""
    va, vb, wins = series
    t = {"clip_id": "1", "columns": ["a", "b"], "header": {"scenario": "handshake"},
         "groups": [{"group": "g", "rows": [{"key": GAP, "unit": "cm", "cells": [{"status": "ok", "value": 30.0}, {"status": "ok", "value": 44.0}]},
                                            {"key": "overlap", "unit": "cm", "cells": [{"status": "ok", "value": 10.0}, {"status": "ok", "value": 4.0}]}]}]}
    if with_curves:
        cand = {"a": {"values": va, "windows": wins}, "b": {"values": vb, "windows": wins}}
        if physics:
            cand["a_physics_pd"] = {"values": [x + 5 for x in va], "windows": wins}
            cand["b_physics_yahmp"] = {"values": list(reversed(vb)), "windows": wins}
            cand["z_physics_pd"] = {"values": va, "windows": wins}      # not a column of this table: no entry
        t["curves"] = {"metric": GAP, "candidates": cand}
    return t


def rule(metric, must, target, limit=None, share=None, origin=None):
    r = {"id": f"r-{metric}-{must}", "metric": metric, "must_be": must, "value": {"value": target, "unit": "cm", "source": "guess"}}
    if limit is not None:
        r["hard_limit"] = {"value": limit, "unit": "cm", "source": "reported", **({"origin": origin[0], "scenario_file": "handshake.yaml", "scenario_sha256": "ab" * 32} if origin else {})}
    if share is not None:
        r["share_of_window"] = {"value": share, "unit": "percent", "source": "guess"}
    return r


def cases():
    rnd = random.Random(20260101)
    out = []
    fixed = [[LIM - 1, LIM, LIM, LIM + 1e-9, LIM - 5, 0.0], [LIM, LIM, LIM, LIM, LIM, LIM], [10, 20, 30, 35, 20, 10], [90, 10, 10, 90, 90, 90], [0.1] * 6]
    for k in range(60):
        n = rnd.randint(1, 12)
        base = fixed[k % len(fixed)] if k < 25 else [round(rnd.uniform(0, 80), 3) if rnd.random() < 0.8 else LIM for _ in range(n)]
        n = len(base)
        wins = sorted({(rnd.randint(0, n), rnd.randint(0, n + 2)) for _ in range(rnd.randint(0, 2))} | ({(0, n)} if k % 3 == 0 else set()))
        wins = [[a, b] for a, b in wins]
        vb = [round(x * rnd.uniform(0.5, 1.5), 3) for x in base]
        must = "at_most" if k % 4 else "at_least"
        past = (LIM + 5) if must == "at_most" else (LIM - 5)
        lim = LIM if must == "at_most" else LIM / 2
        origin = ("default_adopted",) if k % 5 == 0 else None
        doc = {"rules_version": 1, "interaction_type": "handshake", "rules": [
            rule(GAP, must, LIM - 10 if must == "at_most" else LIM, lim if k % 6 else None, origin=origin),
            {**rule("overlap", "at_most", 5, 12 if k % 2 else None), "id": "r-overlap"},
            *([{**rule(GAP, must, 30, share=50 if k % 2 else 99.5), "id": "r-share"}] if k % 7 == 0 else [])]}
        for with_curves in (True, False):
            out.append({"k": k, "doc": doc, "table": table([base, vb, wins], with_curves=with_curves), "past": past})
    return out


def py_side(c):
    ev = R.evaluate(c["doc"], c["table"])
    return {"evaluate": ev, "verdicts": R.verdicts(c["doc"], c["table"]), "physics": [{**q, "cells": [{k: v for k, v in x.items() if k != "rule"} for x in q["cells"]]} for q in R.evaluate_physics(c["doc"], c["table"])]}


def strip_reason(x):
    """The page and the report word one reason differently (a share needs a curve); everything else must be equal."""
    if isinstance(x, dict):
        return {k: strip_reason(v) for k, v in x.items() if not (k == "reason" and x.get("status") == "not evaluated" and "curve" in str(v))}
    return [strip_reason(v) for v in x] if isinstance(x, list) else x


@needs_node
def test_both_engines_give_the_same_evaluation_verdicts_and_physics_results_on_generated_cases():
    cs = cases()
    got = node("p.cases.map((c) => ({evaluate: R.evaluate(c.doc, c.table), verdicts: R.verdicts(c.doc, c.table), physics: R.evaluatePhysics(c.doc, c.table).map((q) => ({...q, cells: q.cells.map(({rule, ...rest}) => rest)}))}))", {"cases": cs})
    assert len(got) == len(cs) >= 100
    fails = ph_fails = 0
    for c, js_res in zip(cs, got, strict=True):
        py_res = py_side(c)
        assert strip_reason(json.loads(json.dumps(py_res))) == strip_reason(js_res), c["k"]
        fails += sum(t["state"] == "fails" for v in py_res["verdicts"] for t in v["targets"])
        ph_fails += sum(t["state"] == "fails" for v in py_res["verdicts"] for q in v.get("physics", []) for t in q["targets"])
    assert fails > 10 and ph_fails > 10                           # the cases do cross the limit, kinematic and simulated, so the comparison is not vacuous


def test_the_python_rule_is_strictly_past_inside_the_window_with_first_and_worst_frame():
    ser = {"values": [90, 10, 10, 90, 90, 90], "windows": [[1, 4]]}
    assert R.frames_past_limit(ser, 40, "at_most") == [3] and R.worst_frame(ser, "at_most") == 3          # the window end is excluded; frames outside count for nothing
    assert R.frames_past_limit({"values": [40, 41, 39.99], "windows": [[0, 3]]}, 40, "at_most") == [1]      # exactly at the limit is not past it
    assert R.frames_past_limit({"values": [40, 41, 39.99], "windows": [[0, 3]]}, 40, "at_least") == [2]
    assert R.worst_frame({"values": [5, 3, 3, 9], "windows": [[0, 4]]}, "at_least") == 1                    # the smallest, the first of equals
    assert R.worst_frame({"values": [1], "windows": [[3, 4]]}, "at_most") is None                          # a window beyond the series has no frame


def test_with_no_limit_python_records_no_fail_and_physics_says_no_limit_set():
    doc = {"rules_version": 1, "interaction_type": "handshake", "rules": [rule(GAP, "at_most", 30)]}
    t = table([[10, 90, 20], [10, 20, 30], [[0, 3]]])
    v = R.verdicts(doc, t)
    assert v[1]["targets"][0]["state"] == "does not meet target" and v[1]["targets"][0]["hard_limit_origin"] == "none" and v[1]["targets"][0]["first_frame_past_limit"] is None
    assert all(x["state"] == "no limit set" and x["hard_limit"] is None for e in v for q in e["physics"] for x in q["targets"])
    assert "fails" not in R.evaluate(doc, t)["counts"][0]


def test_physics_runs_are_in_passing_targets_with_limit_origin_first_frame_and_worst_value():
    doc = {"rules_version": 1, "interaction_type": "handshake", "rules": [rule(GAP, "at_most", 30, 40, origin=("default_adopted",))]}
    t = table([[10, 20, 30], [10, 20, 30], [[0, 3]]])           # the kinematic runs stay under 40; a's physics run (+5) does not reach it, b's reversed run does not either
    t["curves"]["candidates"]["a_physics_pd"]["values"] = [10, 55, 70]
    rec = {"clip_id": "1", "variant": "a", "result": {}}
    out = R.with_passing_targets(doc, [rec], [t])[0]
    assert set(out) == {"clip_id", "variant", "result", "passing_targets"}
    p = out["passing_targets"]["physics"][0]
    assert p["controller"] == "pd" and p["candidate"] == "a_physics_pd"
    x = p["targets"][0]
    assert (x["state"], x["hard_limit"], x["hard_limit_origin"], x["first_frame_past_limit"], x["worst_frame"], x["worst_value"], x["frames_past_limit"]) == ("fails", 40, "default_adopted", 1, 2, 70, 2)
    assert x["hard_limit_scenario"] == "handshake.yaml sha256 " + "ab" * 32 and out["passing_targets"]["targets"][0]["state"] != "fails"


def test_attach_curves_adds_the_physics_series_of_the_records_and_keeps_existing_candidates():
    t = table([[1, 2, 3], [1, 2, 3], [[0, 3]]], with_curves=False)
    doc = {"clip_id": "1", "metric": GAP, "candidates": {"a": {"values": [1, 2, 3], "windows": [[0, 3]]}, "b": {"values": [1, 2, 3], "windows": [[0, 3]]}}}
    recs = [{"clip_id": "1", "variant": "a", "keypoint_profile": "anatomical", "result": {"physics_ib": {"pd": {"interaction": {"series_cm": {"physics": [1.00004, 50.0, 3.0]}}, "fall": {"first_fall_time_s": None, "first_fall_frame": None}}}}}]
    R.attach_curves([t], [doc], recs)
    assert t["curves"]["candidates"]["a_physics_pd"]["values"] == [1.0, 50.0, 3.0] and t["curves"]["candidates"]["a_physics_pd"]["windows"] == [[0, 3]] and set(t["curves"]["candidates"]) == {"a", "b", "a_physics_pd"}
    t2 = table([[1, 2, 3], [1, 2, 3], [[0, 3]]], with_curves=False)
    R.attach_curves([t2], [], recs)
    assert "curves" not in t2                                      # no curves document: the table keeps whole-clip numbers


def test_summary_with_curves_checks_every_frame_judges_the_simulated_run_and_writes_passing_targets(tmp_path, capsys):
    from evalkit.cli import main
    from test_summary import _run
    recs = [_run("gmr", 0.294, 10.2, 14.3, success=False), _run("omni", 0.154, 0.0, 0.0665, awd=0.0991)]
    recs[0]["result"]["physics_ib"] = {"pd": {"interaction": {"series_cm": {"physics": [10.0, 20.0, 41.0, 90.0]}}, "fall": {"first_fall_time_s": None, "first_fall_frame": None}}}
    report = tmp_path / "report.json"
    report.write_text(json.dumps(recs))
    clip = str(recs[0]["clip_id"])
    curves = tmp_path / "gap_curves.json"
    curves.write_text(json.dumps({"clip_id": clip, "metric": GAP, "candidates": {"gmr": {"values": [10, 20, 30, 50], "windows": [[0, 4]]}, "omni": {"values": [10, 10, 10, 10], "windows": [[0, 4]]}}}))
    rules = tmp_path / "rules.yaml"
    rules.write_text(R.dump({"rules_version": 1, "interaction_type": "handshake", "rules": [rule(GAP, "at_most", 40, 45)]}))
    before = report.read_bytes()
    new = tmp_path / "targets.json"
    assert main(["summary", str(report), "--no-color", "--rules", str(rules), "--curves", str(curves), "--targets-report", str(new)]) == 0
    out = capsys.readouterr().out
    assert "fails" in out and "first past the limit at frame 3, worst frame 3" in out          # gmr's 50 cm at frame 3 is past 45; its window mean is under the target
    got = {r["variant"]: r for r in json.loads(new.read_text())}
    t = got["gmr"]["passing_targets"]
    assert t["targets"][0]["state"] == "fails" and t["targets"][0]["first_frame_past_limit"] == 3 and t["targets"][0]["hard_limit_origin"] == "reader"
    p = t["physics"][0]["targets"][0]
    assert t["physics"][0]["controller"] == "pd" and (p["state"], p["first_frame_past_limit"], p["worst_frame"], p["worst_value"]) == ("fails", 3, 3, 90.0)
    assert "physics" not in got["omni"]["passing_targets"] and got["omni"]["passing_targets"]["targets"][0]["state"] != "fails"
    assert report.read_bytes() == before                                                       # the report is never changed


def test_curves_and_targets_report_need_rules(tmp_path):
    from evalkit.cli import main
    from test_summary import _run
    report = tmp_path / "report.json"
    report.write_text(json.dumps([_run("gmr", 0.294, 10.2, 14.3, success=False)]))
    with pytest.raises(SystemExit, match="need --rules"):
        main(["summary", str(report), "--targets-report", str(tmp_path / "x.json")])
