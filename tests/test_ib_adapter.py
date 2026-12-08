"""InteractionBench adapter (kinematic part). All data is made up and tiny; nothing here is motion data."""
import json
from pathlib import Path

import numpy as np
import pytest

from evalkit.adapters import fk
from evalkit.adapters.common import AdapterError
from evalkit.adapters.ib import SMPL22, convert_reference, read_receipt, read_reference, report_lines, sha256_file
from evalkit.cli import main
from evalkit.io import load_npz
from test_adapters import CFG, MINI_XML, N_DOF

T, STEP_NS = 21, 16_683_350   # 59.94 Hz
NQ = 7 + N_DOF


def make_qpos(t, shift):
    q = np.zeros((t, NQ)); q[:, 2] = 0.9; q[:, 0] = shift + 0.01 * np.arange(t); q[:, 3] = 1.0
    q[:, 7] = 0.1 * np.sin(np.arange(t))   # left hip pitch moves
    return q


def write_fixture(tmp_path, *, stand_in=True, times=None, joints=SMPL22, actors=("person1", "person2")):
    d = tmp_path / "run"; imp = d / "import"; imp.mkdir(parents=True)
    times = list(range(0, T * STEP_NS, STEP_NS)) if times is None else times
    ref = {"schema": "interactionbench.reference.v1", "times_ns": times,
           "actors": {a: {"model_sha256": "0" * 64, "qpos": make_qpos(len(times), i).tolist(), "qvel": []} for i, a in enumerate(actors)},
           "provenance": {"retargeter": {"identity": {"name": "gmr", "distribution": {"name": "interactionbench-gmr", "version": "0.3.0"}}}}}
    (d / "reference.json").write_text(json.dumps(ref))
    jm = {"schema": "interactionbench.joint-motion.v1", "times_ns": list(range(0, T * STEP_NS, STEP_NS)),
          "actors": {a: {"joints": list(joints), "positions": (np.arange(T)[:, None, None] * 0.001 + i + np.zeros((T, 22, 3))).tolist(),
                         "rotations_wxyz": []} for i, a in enumerate(actors)}}
    (imp / "joint-motion.json").write_text(json.dumps(jm))
    addon = {"name": "STAND-IN: python smplx 0.1.28 (not the Blender add-on)"} if stand_in else {"name": "smplx_blender_addon"}
    (imp / "import-receipt.json").write_text(json.dumps({"addon": addon, "blender": {"version": "5.2"}, "source": {"name": "x.pkl"}}))
    (d / "g1.xml").write_text(MINI_XML)
    return d


def test_read_reference_checks(tmp_path):
    d = write_fixture(tmp_path)
    ref = read_reference(d / "reference.json")
    assert sorted(ref["actors"]) == ["person1", "person2"] and ref["actors"]["person1"].shape == (T, NQ)
    bad = json.loads((d / "reference.json").read_text()); bad["schema"] = "other"
    (d / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(AdapterError, match="schema"):
        read_reference(d / "bad.json")
    one = json.loads((d / "reference.json").read_text()); del one["actors"]["person2"]
    (d / "one.json").write_text(json.dumps(one))
    with pytest.raises(AdapterError, match="two actors"):
        read_reference(d / "one.json")
    nan = json.loads((d / "reference.json").read_text()); nan["actors"]["person1"]["qpos"][3][4] = float("nan")
    (d / "nan.json").write_text(json.dumps(nan))
    with pytest.raises(AdapterError, match="finite"):
        read_reference(d / "nan.json")


def test_convert_stride_frames_and_fk(tmp_path):
    d = write_fixture(tmp_path)
    clip = convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="ib_gmr")
    assert clip.n_frames == 11 and clip.fps == pytest.approx(29.97) and clip.source == "reference" and not clip.root_pinned
    assert clip.pos_h1.shape == (11, 22, 3) and clip.pos_r1.shape[0] == 11
    q = make_qpos(T, 0)[::2]                                       # robot frame i is native frame 2i
    np.testing.assert_allclose(clip.qpos_r1, q)
    np.testing.assert_allclose(clip.pos_r1[:, clip.link_names.index("pelvis")], q[:, :3])
    assert clip.pos_h1[3, 0, 0] == pytest.approx(0.001 * 6)       # human frame i = native frame 2i too (same times_ns)
    assert clip.sole_z_r1.shape == (11, 2)


def test_provenance_records_hashes_actor_map_and_stand_in(tmp_path):
    d = write_fixture(tmp_path)
    clip = convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="ib_gmr")
    p = json.loads(clip.provenance)
    assert p["reference"]["sha256"] == sha256_file(d / "reference.json") and p["model"]["sha256"] == sha256_file(d / "g1.xml")
    assert p["import"]["joint_motion_sha256"] == sha256_file(d / "import" / "joint-motion.json")
    assert p["import"]["receipt_sha256"] == sha256_file(d / "import" / "import-receipt.json")
    assert p["smplx_stand_in"] is True and p["actor_map"] == {"robot1": "person1", "robot2": "person2", "human1": "person1", "human2": "person2"}
    assert p["resample"].startswith("stride 2") and p["floor_snap"] == "none" and p["smoothing"] == "none"
    text = "\n".join(report_lines(clip))
    assert "INTERACTIONBENCH RUN 999/ib_gmr" in text and "STAND-IN" in text and p["reference"]["sha256"][:16] in text


def test_blender_import_is_not_flagged_as_stand_in(tmp_path):
    d = write_fixture(tmp_path, stand_in=False)
    assert read_receipt(d / "import")["stand_in"] is False
    clip = convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="ib_gmr")
    assert "STAND-IN" not in "\n".join(report_lines(clip))


def test_refuses_mismatched_inputs(tmp_path):
    d = write_fixture(tmp_path, times=list(range(0, (T + 1) * STEP_NS, STEP_NS)))        # reference has one more sample than the human
    with pytest.raises(AdapterError, match="times_ns"):
        convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="m")
    d2 = write_fixture(tmp_path / "b", joints=tuple(reversed(SMPL22)))
    with pytest.raises(AdapterError, match="SMPL order"):
        convert_reference(d2 / "reference.json", d2 / "g1.xml", d2 / "import", CFG, clip_id="999", method="m")
    d3 = write_fixture(tmp_path / "c", actors=("a", "b"))
    jm = json.loads((d3 / "import" / "joint-motion.json").read_text()); jm["actors"] = {"x": jm["actors"]["a"], "y": jm["actors"]["b"]}
    (d3 / "import" / "joint-motion.json").write_text(json.dumps(jm))
    with pytest.raises(AdapterError, match="actors"):
        convert_reference(d3 / "reference.json", d3 / "g1.xml", d3 / "import", CFG, clip_id="999", method="m")
    d4 = write_fixture(tmp_path / "d")
    (d4 / "g1.xml").write_text(MINI_XML.replace('<joint name="waist_yaw_joint" axis="0 0 1" range="-2.6 2.6"/>', ""))   # one joint fewer: nq differs
    with pytest.raises(AdapterError, match="qpos"):
        convert_reference(d4 / "reference.json", d4 / "g1.xml", d4 / "import", CFG, clip_id="999", method="m")


def test_uneven_time_steps_are_refused(tmp_path):
    times = list(range(0, T * STEP_NS, STEP_NS)); times[10] += 5_000_000
    d = write_fixture(tmp_path, times=times)
    jm = json.loads((d / "import" / "joint-motion.json").read_text()); jm["times_ns"] = times
    (d / "import" / "joint-motion.json").write_text(json.dumps(jm))
    with pytest.raises(AdapterError, match="evenly spaced"):
        convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="m")


CAPSULES = """<mujoco><worldbody><body name="foot" pos="0 0 1"><freejoint/>
  <geom type="capsule" size="0.01 0.05" pos="0 0 0"/>
  <geom type="capsule" size="0.02 0.04" pos="0 0 -0.2" euler="0 90 0"/></body></worldbody></mujoco>"""


def test_sole_z_counts_capsules_with_their_axis(tmp_path):
    p = tmp_path / "c.xml"; p.write_text(CAPSULES)
    m = fk.load_model(p)
    q = np.zeros((2, m.nq)); q[:, 2] = 1.0; q[:, 3] = 1.0
    z = fk.foot_sole_z(m, q, ["foot"])
    assert z[0, 0] == pytest.approx(0.8 - 0.02)                    # the horizontal capsule at z 0.8 reaches 0.78 (radius only); the vertical one at z 1 reaches 0.94
    q[1, 3:7] = [np.cos(np.pi / 4), 0, np.sin(np.pi / 4), 0]       # body turned 90 deg about y: the vertical capsule is now horizontal
    z = fk.foot_sole_z(m, q, ["foot"])
    assert z[1, 0] == pytest.approx(1.0 - 0.04 - 0.02)            # the second capsule's axis is now vertical (centre z 1): 0.94; the first is horizontal (0.99)


def test_cli_convert_ib_writes_a_loadable_npz(tmp_path, capsys):
    d = write_fixture(tmp_path)
    cfg_path = tmp_path / "robot.yaml"
    cfg_path.write_text("robot: mini\nfoot_links: [left_ankle_roll_link, right_ankle_roll_link]\n")
    assert main(["convert-ib", "--reference", str(d / "reference.json"), "--model", str(d / "g1.xml"), "--import-dir", str(d / "import"),
                 "--clip", "999", "--out", str(tmp_path / "out"), "--robot-config", str(cfg_path)]) == 0
    clip = load_npz(tmp_path / "out" / "999_ib_gmr.npz")
    assert clip.n_frames == 11 and clip.method == "ib_gmr" and json.loads(clip.provenance)["smplx_stand_in"] is True
    assert "python smplx package" in capsys.readouterr().out
