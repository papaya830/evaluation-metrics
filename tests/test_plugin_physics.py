"""The plugin's evaluate with a physics outcome, without local data: a made-up recorded run (test_ib_physics.write_outcome: person 1 falls at 0.1 s, nothing else moves much) next to
the made-up reference of test_plugin. `evalkit report --ib-outcome` and the plugin's evaluate give the same report numbers, fall time, physics block, curves and limit verdicts; the call
operations site.export and overview.build give what the direct functions give."""
import json
import tempfile
from pathlib import Path

import numpy as np
import pytest

from evalkit import curves as CV
from evalkit import plugin as PL
from evalkit import rules as R
from evalkit import summary as S
from evalkit.cli import main
from evalkit.io import save_npz
from evalkit.scenarios.scenario import load_scenario
from evalkit.summary import read_records
from evalkit.synthetic import make_clip
from test_ib_physics import FALL_S, write_outcome
from test_ib_adapter import resync
from test_plugin import make_run

GAP = "hand_gap_wrist_rr_handshake"


@pytest.fixture
def phys(tmp_path):
    request, d = make_run(tmp_path)
    outcome = write_outcome(tmp_path / "outcome", d)
    return {**request, "outcome": str(outcome)}, tmp_path


def strip_source(recs):
    for r in recs:
        r["result"]["meta"].pop("source_file", None)      # the one thing that names the door: the npz path of the command line, the reference's name for the plugin
    return recs


def test_evaluate_with_an_outcome_adds_the_physics_block_the_fall_time_and_a_physics_curve(phys):
    request, _ = phys
    res = PL.get_evaluator().evaluate(request)
    assert res["facts"]["physics"]["status"] == "available" and res["facts"]["physics"]["coverage"]
    recs = json.loads(Path(res["files"]["report.json"]).read_text())
    blocks = [r["result"]["physics_ib"]["pd"] for r in recs if "physics_ib" in r["result"]]
    assert blocks and all(b["schema"] == "interaction-eval.physics-ib.v1" and b["schema_version"] == 1 for b in blocks)
    assert all(b["fall"]["first_fall_time_s"] == pytest.approx(FALL_S) and b["fall"]["first_fall_frame"] == 3 for b in blocks)          # the made-up fall: 0.1 s, frame ceil(0.1 * 29.97)
    assert all(b["fall"]["robot1"]["fell"] and not b["fall"]["robot2"]["fell"] for b in blocks)
    curves = json.loads(Path(res["files"]["gap_curves.json"]).read_text())
    cand = curves["candidates"]["ib_gmr_physics_pd"]
    assert curves["schema"] == "interaction-eval.gap-curves.v1" and cand["fall_frame"] == 3 and len(cand["values"]) == len(curves["candidates"]["ib_gmr"]["values"])
    assert cand["windows"] == curves["candidates"]["ib_gmr"]["windows"]


def test_the_plugin_and_the_command_line_give_the_same_numbers_with_an_outcome(phys):
    request, tmp = phys
    res = PL.get_evaluator().evaluate(request)
    clip = res["files"]["common/999_ib_gmr.npz"]
    assert main(["report", "--clips", clip, "--robot-config", request["robot"], "--scenario", "handshake", "--out", str(tmp / "cli"), "--expect-f1", "", "--no-plots", "--no-color",
                 "--ib-outcome", f"{request['outcome']},{request['model']}"]) == 0
    a, b = strip_source(read_records([tmp / "cli" / "report.json"])), strip_source(read_records([res["files"]["report.json"]]))
    assert a == b                                                                                    # every record, key by key: metrics, thresholds, physics_ib, fall time
    assert any("physics_ib" in r["result"] for r in a)
    from evalkit.tools import export_gap_curves as G
    with tempfile.TemporaryDirectory() as site:
        cli_curves = json.loads(Path(G.export(str(tmp / "cli" / "report.json"), str(Path(clip).parent), str(Path(site) / "e"), None, request["robot"], site=Path(site), echo=lambda _l: None,
                                              scenario=load_scenario("handshake"))).read_text())
    blocks = {r["variant"]: r["result"]["physics_ib"] for r in a if r["keypoint_profile"] == "anatomical" and "physics_ib" in r["result"]}
    assert CV.with_physics(cli_curves, blocks) == json.loads(Path(res["files"]["gap_curves.json"]).read_text())


def test_limit_verdicts_agree_between_the_two_doors_and_with_a_direct_computation(phys):
    request, tmp = phys
    res = PL.get_evaluator().evaluate(request)
    recs = read_records([res["files"]["report.json"]])
    curves = json.loads(Path(res["files"]["gap_curves.json"]).read_text())
    ser = curves["candidates"]["ib_gmr_physics_pd"]
    win = [i for a, b in ser["windows"] for i in range(a, min(b, len(ser["values"])))]
    assert win, "the made-up clip has an interaction window"
    vals = np.asarray(ser["values"], dtype=float)
    limit = float(np.max(vals[win])) * 0.5                                                           # computed from the series, not typed: half of its worst window value
    target = limit / 2
    assert limit > 0
    tables = S.build(recs)
    doc = {"rules_version": 1, "interaction_type": tables[0]["header"]["scenario"], "rules": [{"id": "gap", "metric": GAP, "must_be": "at_most", "value": {"value": target, "unit": "cm", "source": "guess"},
                                                                                             "hard_limit": {"value": limit, "unit": "cm", "source": "guess"}}]}
    R.attach_curves(tables, [curves], recs)
    v = R.verdicts(doc, tables[0])
    entry = next(e for e in v if e["column"] == "ib_gmr")
    x = entry["physics"][0]["targets"][0]
    past = [i for i in win if vals[i] > limit]
    worst = max(win, key=lambda i: (vals[i], -i))
    assert (x["state"], x["first_frame_past_limit"], x["worst_frame"], x["frames_past_limit"]) == ("fails", past[0], worst, len(past))      # strictly past, window frames, first and worst
    assert x["worst_value"] == vals[worst] and x["hard_limit"] == limit and x["hard_limit_origin"] == "reader"
    assert entry["physics"][0]["controller"] == "pd"
    # and the same verdict through the CLI summary with the curves given
    rules = tmp / "rules.yaml"
    rules.write_text(R.dump(doc))
    cpath = tmp / "curves.json"
    cpath.write_text(json.dumps(curves))
    out = tmp / "targets.json"
    assert main(["summary", res["files"]["report.json"], "--no-color", "--rules", str(rules), "--curves", str(cpath), "--targets-report", str(out)]) == 0
    got = next(r for r in json.loads(out.read_text()) if r["variant"] == "ib_gmr" and r["keypoint_profile"] == "anatomical")["passing_targets"]
    assert got["physics"][0]["targets"][0] == x


def test_an_outcome_of_another_reference_is_refused(phys, tmp_path):
    request, _ = phys
    _, od = make_run(tmp_path / "other")
    ref = json.loads((od / "reference.json").read_text())
    ref["actors"]["person1"]["qpos"][0][0] += 0.5                                                   # another reference (another file, another hash)
    (od / "reference.json").write_text(json.dumps(ref))
    resync(od)
    wrong = write_outcome(tmp_path / "wrong_outcome", od)                                            # a run recorded against that other reference
    from evalkit.adapters.common import AdapterError
    with pytest.raises((AdapterError, ValueError)):
        PL.get_evaluator().evaluate({**request, "outcome": str(wrong)})
    assert not Path(request["out"]).exists()                                                         # refused before anything was written


# ---- call: site.export and overview.build ------------------------------------------------------------------------------------------------

@pytest.fixture
def reported(tmp_path):
    """A report of made-up synthetic clips and their npz files (as tests/test_site.py makes them)."""
    npz = tmp_path / "npz"
    npz.mkdir()
    clips = [make_clip(method="good", clip_id="cl"), make_clip(method="never", clip_id="cl", robot_gap=(1.2, 1.2, (0, 0)))]
    files = [str(save_npz(c, npz / f"cl_{c.method}.npz")) for c in clips]
    robot = tmp_path / "r.yaml"
    robot.write_text((Path(PL.get_evaluator().resources()["robots"]) / "synthetic.yaml").read_text())
    assert main(["report", "--clips", *files, "--scenario", "handshake", "--out", str(tmp_path / "rep"), "--robot-config", str(robot), "--no-plots"]) == 0
    return tmp_path, robot


def test_call_site_export_writes_the_same_site_as_the_command(reported):
    tmp, robot = reported
    common = {"npz_dir": str(tmp / "npz"), "robot_config": str(robot), "videos_config": str(tmp / "none.yaml")}
    res = PL.get_evaluator().call("site.export", {"report_dirs": [str(tmp / "rep")], "out": str(tmp / "site_call"), **common})
    assert Path(res["out"]) == tmp / "site_call" and Path(res["manifest"]) == tmp / "site_call" / "manifest.json"
    assert main(["export-site", "--reports", str(tmp / "rep"), "--out", str(tmp / "site_cli"), "--npz-dir", common["npz_dir"], "--robot-config", common["robot_config"],
                 "--videos-config", common["videos_config"]]) == 0
    call_manifest = json.loads((tmp / "site_call" / "manifest.json").read_text())
    assert call_manifest == json.loads((tmp / "site_cli" / "manifest.json").read_text()) and call_manifest["clips"]["cl"]["runs"]
    assert sorted(p.name for p in (tmp / "site_call").iterdir()) == sorted(p.name for p in (tmp / "site_cli").iterdir())


def test_call_site_export_refuses_unknown_and_missing_keys(reported):
    tmp, _ = reported
    ev = PL.get_evaluator()
    with pytest.raises(ValueError, match="missing keys"):
        ev.call("site.export", {"out": str(tmp / "s")})
    with pytest.raises(ValueError, match="unknown keys"):
        ev.call("site.export", {"report_dirs": [], "out": str(tmp / "s"), "nope": 1})


def test_call_overview_build_writes_the_same_overview_as_the_function(tmp_path):
    from evalkit.overview_site import PD_NOTE, build_overview
    save_npz(make_clip(clip_id="377", method="omni", T=120, contact_frames=(40, 80)), tmp_path / "377_omni.npz")
    runs = tmp_path / "runs" / "377" / "g1" / "gmr"
    (runs / "pd_scored").mkdir(parents=True)
    (runs / "p1.pkl").write_bytes(b"x")
    (runs / "pd_scored" / "physics_stats.json").write_text("{}")
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    direct = build_overview({"clips": {}}, tmp_path / "a", tmp_path / "runs", str(tmp_path), None, None, None, echo=lambda _l: None)
    res = PL.get_evaluator().call("overview.build", {"manifest": {"clips": {}}, "out": str(tmp_path / "b"), "runs_root": str(tmp_path / "runs"), "npz_dir": str(tmp_path)})
    assert Path(res["out"]) == tmp_path / "b" and Path(res["file"]) == tmp_path / "b" / direct.name
    assert (tmp_path / "b" / direct.name).read_text() == direct.read_text()
    d = json.loads(direct.read_text().removeprefix("window.OVERVIEW = ").rstrip(";\n"))
    assert d["clips"]["377"]["check"]["status"] == "ok" and d["pd_note"] == PD_NOTE and d["clips"]["377"]["methods"]["gmr"]["pd"]["present"] is True


def test_call_overview_build_refuses_a_missing_manifest(tmp_path):
    with pytest.raises(ValueError, match="missing keys"):
        PL.get_evaluator().call("overview.build", {"out": str(tmp_path)})
