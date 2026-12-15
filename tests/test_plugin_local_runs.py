"""The plugin's evaluate against `evalkit report` on your own recorded runs (the GMR PD outcomes of the manifest in IB_RUNS): every record of report.json, the physics block and fall
time, the per-frame curves and the limit verdicts are the same by either door. Nothing about the runs is written into the repository or into a message of this test; skipped without
IB_RUNS (a folder with manifest.json, as the page build reads it) and MuJoCo.

    IB_RUNS=<folder with manifest.json> pytest tests/test_plugin_local_runs.py"""
import json
import os
import tempfile
from pathlib import Path

import pytest

IB_RUNS = Path(os.environ.get("IB_RUNS", "IB_RUNS-is-not-set")).expanduser()
pytestmark = pytest.mark.skipif(not (IB_RUNS / "manifest.json").is_file(), reason="needs IB_RUNS (a folder with manifest.json)")
pytest.importorskip("mujoco")

from evalkit import curves as CV  # noqa: E402
from evalkit import plugin as PL  # noqa: E402
from evalkit import rules as R  # noqa: E402
from evalkit import summary as S  # noqa: E402
from evalkit.cli import main  # noqa: E402
from evalkit.scenarios.scenario import scenario_for_clip  # noqa: E402
from evalkit.summary import read_records  # noqa: E402
from evalkit.tools import export_gap_curves as G  # noqa: E402
from evalkit.tools import ib_manifest as M  # noqa: E402


def runs():
    if not (IB_RUNS / "manifest.json").is_file():   # collection reads this for the parametrization: without IB_RUNS there are no runs (the module is skipped), never a SystemExit
        return []
    man = M.load(IB_RUNS / "manifest.json")
    return [r for r in man["runs"] if r["retargeter"] == "gmr" and "pd" in r["outcomes"]]


def strip_source(recs):
    for r in recs:
        r["result"]["meta"].pop("source_file", None)      # names the door (the command line's npz, the plugin's reference.json), nothing else may differ
    return recs


@pytest.mark.parametrize("run", runs() or [None], ids=lambda r: f"clip{r['clip']}-{r['retargeter']}-pd" if r else "none")
def test_the_plugin_and_the_command_line_agree_on_a_recorded_physics_run(run, tmp_path):
    if run is None:
        pytest.skip("the manifest lists no GMR run with a PD outcome")
    robot = str(Path(PL.get_evaluator().resources()["robots"]) / "g1_mjlab.yaml")
    pd = str(run["outcomes"]["pd"])
    res = PL.get_evaluator().evaluate({"reference": str(run["reference"]), "model": str(run["model"]), "human_import": str(run["import"]), "clip": run["clip"], "method": run["method"],
                                       "robot": robot, "outcome": pd, "out": str(tmp_path / "plugin")})
    assert res["facts"]["physics"]["status"] == "available"
    cli = tmp_path / "cli"
    assert main(["convert-ib", "--reference", str(run["reference"]), "--model", str(run["model"]), "--import-dir", str(run["import"]), "--clip", run["clip"], "--method", run["method"],
                 "--out", str(cli / "common"), "--robot-config", robot]) == 0
    npz = cli / "common" / f"{run['clip']}_{run['method']}.npz"
    assert main(["report", "--clips", str(npz), "--robot-config", robot, "--out", str(cli), "--expect-f1", "", "--no-plots", "--no-color", "--ib-outcome", f"{pd},{run['model']}"]) == 0
    a, b = strip_source(read_records([cli / "report.json"])), strip_source(read_records([res["files"]["report.json"]]))
    assert a == b                                                                                    # every number of every record, the physics block and the fall time included
    falls = lambda recs: [(r["variant"], c, bl["fall"]["first_fall_time_s"], bl["fall"]["first_fall_frame"]) for r in recs if "physics_ib" in r["result"] for c, bl in r["result"]["physics_ib"].items()]  # noqa: E731
    assert falls(a) == falls(b) and falls(a)
    with tempfile.TemporaryDirectory() as site:
        mine = json.loads(Path(G.export(str(cli / "report.json"), str(cli / "common"), str(Path(site) / "e"), None, robot, site=Path(site), echo=lambda _l: None)).read_text())
    blocks = {r["variant"]: r["result"]["physics_ib"] for r in a if r["keypoint_profile"] == "anatomical" and "physics_ib" in r["result"]}
    theirs = json.loads(Path(res["files"]["gap_curves.json"]).read_text())
    assert CV.with_physics(mine, blocks) == theirs
    for limit in (25, 40):                                                                           # the limit verdicts, kinematic and physics, from the two reports and their curves
        out = []
        for recs, curves in ((a, CV.with_physics(mine, blocks)), (b, theirs)):
            tables = S.build(recs)
            doc = {"rules_version": 1, "interaction_type": tables[0]["header"]["scenario"], "rules": [{"id": "gap", "metric": curves["metric"], "must_be": "at_most",
                   "value": {"value": 12.5, "unit": "cm", "source": "guess"}, "hard_limit": {"value": limit, "unit": "cm", "source": "guess"}}]}
            R.attach_curves(tables, [curves], recs)
            out.append(json.loads(json.dumps(R.verdicts(doc, tables[0]))))
        assert out[0] == out[1] and any(e.get("physics") for e in out[0])
    assert scenario_for_clip(run["clip"])[0].name == res["facts"]["scenario"]
