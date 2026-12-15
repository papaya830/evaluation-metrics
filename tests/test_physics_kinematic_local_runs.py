"""The kinematic metrics on the simulated robot, on your own recorded GMR PD runs (clips 377 and 1137 of the manifest in IB_RUNS): the simulated link positions are the pose MuJoCo gives for the
outcome's qpos in the reference's link order, the hand gap by the kinematic chart's function equals the physics table's own path, every value says sim_qpos and its frames, and the window and
first-fall frames beside it are the report's. Nothing about the runs is written into the repository or a message of this test; skipped without IB_RUNS and MuJoCo.

    IB_RUNS=<folder with manifest.json> pytest tests/test_physics_kinematic_local_runs.py"""
import os
from pathlib import Path

import numpy as np
import pytest

IB_RUNS = Path(os.environ.get("IB_RUNS", "IB_RUNS-is-not-set")).expanduser()
pytestmark = pytest.mark.skipif(not (IB_RUNS / "manifest.json").is_file(), reason="needs IB_RUNS (a folder with manifest.json)")
mujoco = pytest.importorskip("mujoco")

from evalkit import ib_physics as IP  # noqa: E402
from evalkit import plugin as PL  # noqa: E402
from evalkit.cli import main  # noqa: E402
from evalkit.io import load_npz  # noqa: E402
from evalkit.robot_config import load_robot_config  # noqa: E402
from evalkit.summary import read_records  # noqa: E402
from evalkit.tools import ib_manifest as M  # noqa: E402


def runs():
    if not (IB_RUNS / "manifest.json").is_file():   # collection reads this for the parametrization: without IB_RUNS there are no runs (the module is skipped), never a SystemExit
        return []
    man = M.load(IB_RUNS / "manifest.json")
    return [r for r in man["runs"] if r["retargeter"] == "gmr" and "pd" in r["outcomes"]]


@pytest.mark.parametrize("run", runs() or [None], ids=lambda r: f"clip{r['clip']}-gmr-pd" if r else "none")
def test_kinematic_metrics_on_the_simulated_robot_of_a_recorded_run(run, tmp_path):
    if run is None:
        pytest.skip("the manifest lists no GMR run with a PD outcome")
    robot = str(Path(PL.get_evaluator().resources()["robots"]) / "g1_mjlab.yaml")
    pd = str(run["outcomes"]["pd"])
    assert main(["convert-ib", "--reference", str(run["reference"]), "--model", str(run["model"]), "--import-dir", str(run["import"]), "--clip", run["clip"], "--method", run["method"],
                 "--out", str(tmp_path / "common"), "--robot-config", robot]) == 0
    npz = tmp_path / "common" / f"{run['clip']}_{run['method']}.npz"
    assert main(["report", "--clips", str(npz), "--robot-config", robot, "--out", str(tmp_path), "--expect-f1", "", "--no-plots", "--no-color", "--ib-outcome", f"{pd},{run['model']}"]) == 0
    rec = next(r for r in read_records([tmp_path / "report.json"]) if r["keypoint_profile"] == "anatomical")
    blk = rec["result"]["physics_ib"]["pd"]
    k = blk["kinematic_on_sim"]
    # 1. the simulated link positions: MuJoCo's pose for the outcome's qpos, by body name, in the reference clip's link order
    cfg = load_robot_config(robot).with_profile("anatomical")
    clip = load_npz(npz)
    sim, out, info = IP.physics_clip(clip, pd, run["model"], cfg)
    assert tuple(sim.link_names) == tuple(clip.link_names)
    m = mujoco.MjModel.from_xml_path(str(run["model"]))
    d = mujoco.MjData(m)
    checked = 0
    for q, pos in ((sim.qpos_r1, sim.pos_r1), (sim.qpos_r2, sim.pos_r2)):
        for f in range(0, sim.n_frames, 7):
            d.qpos[:] = q[f]
            mujoco.mj_kinematics(m, d)
            for j, name in enumerate(sim.link_names):
                bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, name)
                if bid >= 0:
                    assert np.allclose(pos[f, j], d.xpos[bid], atol=1e-9), (f, name)
                    checked += 1
    assert checked > 500
    # 2. what the values say about themselves
    assert k["source"] == "sim_qpos" and k["complete"] and k["frames_observed"] == k["frames_total"] == clip.n_frames
    assert k["window_matches_kinematic"]
    assert k["first_fall_frame"] == blk["fall"]["first_fall_frame"]
    assert all(c["source"] == "sim_qpos" and c["frames"] > 0 for c in k["cells"].values() if c["status"] == "ok")
    for key in ("awd", "contact_preservation", "sphere_inter_robot_penetration", "foot_skating_duration", "foot_penetration_max_depth"):
        assert k["cells"][key]["status"] == "ok" and np.isfinite(k["cells"][key]["value"]), key
    # 3. the hand gap by the kinematic chart's function equals the physics table's own path
    two = k["hand_gap_two_paths"]
    assert two["key"].startswith("hand_gap") and abs(two["difference_cm"]) < 1e-9
    assert two["physics_block_window_mean_cm"] == blk["interaction"]["hand_gap_cm"]["physics_window_mean"]
