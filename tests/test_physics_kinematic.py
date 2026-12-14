"""The kinematic metrics computed on the SIMULATED robot (ib_physics.kinematic_on_sim). All data is made up and tiny; nothing here is motion data."""
import json

import numpy as np
import pytest

from evalkit import ib_physics as IP
from evalkit.adapters import fk
from evalkit.adapters.common import AdapterError
from evalkit.adapters.ib import convert_reference
from evalkit.runner import run_clip
from evalkit.scenarios.scenario import load_scenario
from test_adapters import CFG
from test_ib_adapter import MODEL, write_fixture
from test_ib_physics import FALL_S, kin_result, write_outcome  # noqa: F401  (the fixtures of the physics tests)
from test_ib_physics import setup  # noqa: F401
import evalkit.thresholds as TH

pytest.importorskip("mujoco")


def block(setup):
    return IP.physics_block(setup.ref, setup.out, setup.xml, CFG, load_scenario("handshake"), kin_result())


def test_every_value_records_its_source_and_the_frames_it_covers(setup):
    k = block(setup)["kinematic_on_sim"]
    assert k["source"] == "sim_qpos" and k["complete"] and k["frames_observed"] == k["frames_total"] == 11
    assert k["first_fall_frame"] == 3 and k["window"] == [2, 11] and k["window_start_frame"] == 2 and k["window_frames_observed"] == 9
    assert k["window_starts_after_first_fall"] is False                                            # window starts at frame 2, the fall is at frame 3: the fall is inside the window
    ok = {key: c for key, c in k["cells"].items() if c["status"] == "ok"}
    assert ok and all(c["source"] == "sim_qpos" for c in k["cells"].values())
    assert all(c["frames"] == (9 if c["scope"] == "in_window" else 11) for c in k["cells"].values())
    assert {"awd", "contact_preservation", "sphere_inter_robot_penetration", "foot_skating_duration", "foot_penetration_max_depth"} <= set(ok) | set(k["cells"])
    json.dumps(k)


def test_the_hand_gap_by_both_paths_is_reported_side_by_side(setup):
    k = block(setup)["kinematic_on_sim"]
    two = k["hand_gap_two_paths"]
    assert set(two) == {"key", "run_clip_hand_gap_cm", "physics_block_window_mean_cm", "difference_cm", "paths"}   # the made-up human has no interaction window, so no hand-gap value here:
    assert two["key"] is None and two["difference_cm"] is None                                                    # the two paths agree on real runs (tests/test_physics_kinematic_local_runs.py)
    assert set(two["paths"]) == {"run_clip_hand_gap_cm", "physics_block_window_mean_cm"}


def test_the_values_are_the_kinematic_path_run_on_the_simulated_clip(setup):
    b = block(setup)
    sim, out, info = IP.physics_clip(setup.ref, setup.out, setup.xml, CFG)
    res = run_clip(sim, load_scenario("handshake"), CFG, height_ratio=0.9, estimate_ratio_for_meta=False)
    assert res["meta"]["height_ratio_estimated_from_this_clip"] is None and res["meta"]["height_ratio_robot_over_human"] == 0.9
    k = b["kinematic_on_sim"]
    assert k["height_ratio"] == 0.9 and "not estimated" in k["height_ratio_source"]
    assert k["cells"]["awd"]["value"] == pytest.approx(res["whole_clip"]["awd"]["awd_cross_m"])   # the registry's primary variant


def test_fk_from_the_simulated_qpos_is_the_pose_mujoco_gives_for_that_qpos_in_the_clips_link_order(setup):
    sim, out, info = IP.physics_clip(setup.ref, setup.out, setup.xml, CFG)
    import mujoco
    m = mujoco.MjModel.from_xml_path(str(setup.xml))
    d = mujoco.MjData(m)
    checked = 0
    for k, (q, pos) in enumerate(((sim.qpos_r1, sim.pos_r1), (sim.qpos_r2, sim.pos_r2))):
        for f in range(sim.n_frames):
            d.qpos[:] = q[f]
            mujoco.mj_kinematics(m, d)
            for j, name in enumerate(sim.link_names):
                bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, name)
                if bid >= 0:                                                                    # a derived link (head_point) is not a body
                    assert pos[f, j] == pytest.approx(d.xpos[bid], abs=1e-9), (k, f, name)
                    checked += 1
    assert checked > 50
    assert tuple(sim.link_names) == tuple(setup.ref.link_names)
    ref_pos, ref_names = fk.fk_links(m, setup.ref.qpos_r1, tuple(CFG.emit_links) or fk.body_names(m), dict(CFG.body_aliases), dict(CFG.derived_links))
    assert tuple(ref_names) == tuple(sim.link_names) and np.allclose(ref_pos, setup.ref.pos_r1)     # the reference's own qpos gives the reference's stored positions


def test_a_link_order_that_differs_from_the_reference_is_refused(setup, monkeypatch):
    real = fk.fk_links
    monkeypatch.setattr(fk, "fk_links", lambda *a, **k: (lambda p, n: (p, tuple(reversed(n))))(*real(*a, **k)))
    with pytest.raises(AdapterError, match="link order"):
        IP.physics_clip(setup.ref, setup.out, setup.xml, CFG)


def test_a_run_the_metric_functions_cannot_handle_says_why_instead_of_failing_the_report(setup, monkeypatch):
    import evalkit.runner as R
    monkeypatch.setattr(R, "run_clip", lambda *a, **k: (_ for _ in ()).throw(ValueError("too few frames")))
    k = block(setup)["kinematic_on_sim"]
    assert k["status"] == "not_available" and "too few frames" in k["reason"] and k["cells"] == {}


def test_the_default_of_the_new_argument_keeps_kinematic_reports_as_they_were():
    import inspect
    assert inspect.signature(run_clip).parameters["estimate_ratio_for_meta"].default is True
