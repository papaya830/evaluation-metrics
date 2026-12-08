"""Physics section from an InteractionBench outcome. All data is made up and tiny; nothing here is motion data."""
import json
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from evalkit import ib_physics as IP
from evalkit.adapters.common import AdapterError
from evalkit.adapters.ib import convert_reference
from evalkit.adapters.ib_outcome import OUTCOME_SCHEMA, read_outcome
from evalkit.scenarios.scenario import load_scenario
from test_adapters import CFG, N_DOF
from test_ib_adapter import NQ, STEP_NS, T, write_fixture

DT_NS = 5_000_000
N_TICKS = 400                      # 2 s at 200 Hz; the reference covers the first 0.33 s
FALL_S = 0.1                       # robot 1's pelvis drops at this time and stays down


def write_outcome(run_dir, *, status="completed", fall_s=FALL_S, dip_only=None, rr_contact=True, schema=OUTCOME_SCHEMA):
    """run.sqlite3 with two actors: person1 falls at fall_s (pelvis 0.9 -> 0.1 m), person2 stays up."""
    run_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(run_dir / "run.sqlite3")
    con.executescript("create table run (id integer primary key, manifest text not null, result text, timing text);"
                      "create table step (tick integer primary key, state text, contacts text not null, effects text not null, commands text not null, efforts text not null);")
    man = {"schema": schema, "run_id": "r1", "timestep_ns": DT_NS, "models": {"person1": {}, "person2": {}}, "setup_sha256": "ab" * 32,
           "reference_sha256": "cd" * 32, "setup": {"controller": {"name": "pd", "settings": {"kp": 30.0, "kd": 2.0}}},
           "simulation": {"capabilities": {"contact_observation": "solver_step"}}, "interactionbench_version": "0.3.0"}
    con.execute("insert into run values (1, ?, ?, '{}')", (json.dumps(man), json.dumps({"status": status})))
    for tick in range(N_TICKS):
        t = tick * DT_NS / 1e9
        z1 = 0.9 if t < fall_s - 1e-9 else 0.1
        if dip_only is not None:                       # a short dip of dip_only seconds starting at fall_s, then up again
            z1 = 0.1 if fall_s - 1e-9 <= t < fall_s + dip_only - 1e-9 else 0.9
        n = t / (STEP_NS / 1e9)                       # reference sample number at this time: the reference moves in x and in the left hip pitch
        conf = lambda z, shift: [shift + 0.01 * n, 0.0, z, 1.0, 0.0, 0.0, 0.0, 0.1 * np.sin(n)] + [0.0] * (N_DOF - 1)
        state = {"tick": tick, "time_s": t, "actors": {"person1": {"configuration": conf(z1, 0.0), "velocity": [], "body_poses": {"pelvis": [0, 0, z1, 1, 0, 0, 0]}},
                                                      "person2": {"configuration": conf(0.9, 1.0), "velocity": [], "body_poses": {"pelvis": [0, 0, 0.9, 1, 0, 0, 0]}}}}
        contacts = []
        if z1 < 0.5:                                   # person1's pelvis lies on the floor: 10 N up on it
            contacts.append({"body_a": "world", "body_b": "person1/pelvis", "force_on_b": [0, 0, 10.0], "normal": [0, 0, 1], "point": [0, 0, 0]})
        contacts.append({"body_a": "person2/left_ankle_roll_link", "body_b": "world", "force_on_b": [0, 0, -50.0], "normal": [0, 0, 1], "point": [0, 0, 0]})   # 50 N up on person2 (A)
        if rr_contact and tick == 300:
            contacts.append({"body_a": "person1/left_wrist_yaw_link", "body_b": "person2/right_wrist_yaw_link", "force_on_b": [3.0, 0, 0], "normal": [1, 0, 0], "point": [0, 0, 0]})
        eff = {a: {"hip": {"requested": 5.0, "accepted": 4.0 if a == "person1" else 5.0, "measured": 4.0}} for a in ("person1", "person2")}
        con.execute("insert into step values (?,?,?,?,?,?)", (tick, json.dumps(state), json.dumps(contacts), "[]", "{}", json.dumps(eff)))
    con.commit(); con.close()
    return run_dir


@pytest.fixture
def setup(tmp_path):
    d = write_fixture(tmp_path)
    ref_clip = convert_reference(d / "reference.json", d / "g1.xml", d / "import", CFG, clip_id="999", method="ib_gmr")
    out_dir = write_outcome(tmp_path / "outcome")
    (out_dir / "reference.json").write_bytes((d / "reference.json").read_bytes())          # the outcome keeps a copy of its reference
    return SimpleNamespace(d=d, ref=ref_clip, out=out_dir, tmp=tmp_path)


def test_read_outcome_force_bookkeeping(setup):
    o = read_outcome(setup.out, ["person1", "person2"])
    assert o["run_id"] == "r1" and o["n_ticks"] == N_TICKS and o["status"] == "completed" and o["controller"]["name"] == "pd"
    k = int(FALL_S / (DT_NS / 1e9))
    np.testing.assert_allclose(o["floor_force"][k + 1, 0], [0, 0, 10.0])               # force_on_b acts on person1's pelvis (B)
    np.testing.assert_allclose(o["floor_force"][k + 1, 1], [0, 0, 50.0])               # person2 is body A: the opposite of force_on_b acts on it
    assert o["floor_force"][0, 0].tolist() == [0, 0, 0]
    np.testing.assert_allclose(o["robot_robot_force"][300, 0], [-3.0, 0, 0]) and np.testing.assert_allclose(o["robot_robot_force"][300, 1], [3.0, 0, 0])
    assert o["torso_floor_force"][k + 1, 0] == pytest.approx(10.0) and o["torso_floor_force"][:, 1].max() == 0.0     # a foot is not a torso
    assert o["effort"]["clamped_fraction"] == [pytest.approx(1.0), 0.0]                # person1's effort is always clamped, person2's never


def test_read_outcome_refusals(setup):
    bad = write_outcome(setup.tmp / "unfin", status="failed")
    with pytest.raises(AdapterError, match="not finalized"):
        read_outcome(bad, ["person1", "person2"])
    with pytest.raises(AdapterError, match="schema"):
        read_outcome(write_outcome(setup.tmp / "old", schema="interactionbench.run.sqlite.v1"), ["person1", "person2"])
    with pytest.raises(AdapterError, match="actors"):
        read_outcome(setup.out, ["a", "b"])


def test_fall_rule_a_needs_the_stretch_to_last():
    t = np.arange(0, 1, 0.005); z = np.full(len(t), 0.9)
    z[(t >= 0.3) & (t < 0.45)] = 0.1                    # 0.15 s low: not a fall
    assert IP.fall_rule_a(t, z, 0.005) is None
    z[(t >= 0.6) & (t < 0.85)] = 0.1                    # 0.25 s low: a fall, at the start of the stretch
    assert IP.fall_rule_a(t, z, 0.005) == pytest.approx(0.6)


def test_physics_clip_and_checks(setup):
    sim, out, info = IP.physics_clip(setup.ref, setup.out, setup.d / "g1.xml", CFG)
    assert sim.source == "physics_output" and not sim.root_pinned and sim.n_frames == setup.ref.n_frames == 11
    assert info["max_sample_time_error_ms"] <= 2.5 + 1e-6
    assert sim.pos_r1[0, sim.link_names.index("pelvis"), 2] == pytest.approx(0.9) and sim.pos_r1[5, sim.link_names.index("pelvis"), 2] == pytest.approx(0.1)
    assert sim.contact_forces.shape == (11, 2, 3)
    other = write_outcome(setup.tmp / "other")
    (other / "reference.json").write_text((setup.d / "reference.json").read_text().replace("0.9", "0.8"))      # a different reference
    with pytest.raises(AdapterError, match="not the reference"):
        IP.physics_clip(setup.ref, other, setup.d / "g1.xml", CFG)
    with pytest.raises(AdapterError, match="no reference.json"):
        IP.physics_clip(setup.ref, write_outcome(setup.tmp / "bare"), setup.d / "g1.xml", CFG)


def kin_result():
    return {"meta": {"height_ratio_robot_over_human": 0.9}, "scenario": {"windows": [[2, 11]]}, "in_window": {"success": {"distance_std": {"success": True}}}}


def test_block_fall_time_marks_and_values(setup):
    scn = load_scenario("handshake")
    b = IP.physics_block(setup.ref, setup.out, setup.d / "g1.xml", CFG, scn, kin_result())
    f = b["fall"]
    assert f["robot1"]["fell"] and f["robot1"]["time_s"] == pytest.approx(FALL_S) and not f["robot2"]["fell"] and f["robot2"]["time_s"] is None
    assert f["first_fall_time_s"] == pytest.approx(FALL_S) and f["first_fall_frame"] == 3          # ceil(0.1 s * 29.97 fps)
    assert f["robot1"]["torso_floor_contact_time_s"] == pytest.approx(FALL_S) and f["robot1"]["pdf_rule_first_frame"] is not None
    it = b["interaction"]
    assert it["window_frames"] == 9 and it["window_frames_before_first_fall"] == 1 and it["window_frames_after_first_fall"] == 8   # window starts at frame 2, fall at frame 3
    assert it["hand_gap_cm"]["measured_after_a_fall"] and "AFTER A FALL: 8 of 9" in it["hand_gap_cm"]["mark"]
    assert it["success"]["physics"]["status"] == "not_available" and it["success"]["kinematic_reference"] == {"distance_std": True}
    tr = b["tracking"]
    assert tr["frames_before_first_fall"] == 3 and "AFTER A FALL for frames 3..10" in tr["all_frames_after_a_fall"]
    assert tr["all_frames"]["robot2"]["mpjpe_m"] < 0.01                                            # robot 2 follows its reference (up to the 2.5 ms sampling)
    assert tr["all_frames"]["robot1"]["mpjpe_m"] > 0.1 and tr["before_first_fall"]["robot1"]["mpjpe_m"] < 0.01
    cf = b["contact_force"]
    assert cf["robot_robot"]["ticks_with_contact"] == 1 and cf["robot_robot"]["contact_force_symmetry"]["status"] == "not_computed"
    assert cf["robot1"]["floor_force_peak_n"] == pytest.approx(10.0) and cf["robot2"]["floor_force_peak_n"] == pytest.approx(50.0)
    assert set(b["not_available"]) == {"contact_force_profile", "terrain_adaptation", "object_displacement_error"}
    assert all(v["status"] == "not_available" and v["reason"] for v in b["not_available"].values())
    assert b["source"]["retargeter"] == "gmr" and b["source"]["controller"] == "pd" and b["source"]["run_id"] == "r1" and b["source"]["smplx_stand_in"] is True and b["source"]["reference_sha256"] and not b["source"]["root_pinned"]
    json.dumps(b)                                                                                  # the whole block must be JSON


def test_no_fall_means_nothing_is_marked(setup):
    out = write_outcome(setup.tmp / "nofall", fall_s=99.0)
    (out / "reference.json").write_bytes((setup.d / "reference.json").read_bytes())
    b = IP.physics_block(setup.ref, out, setup.d / "g1.xml", CFG, load_scenario("handshake"), kin_result())
    assert b["fall"]["first_fall_time_s"] is None and b["fall"]["first_fall_frame"] is None
    assert not b["interaction"]["hand_gap_cm"]["measured_after_a_fall"] and b["interaction"]["hand_gap_cm"]["mark"] is None
    assert "no fall" in b["tracking"]["all_frames_after_a_fall"]


def test_text_shows_fall_time_beside_interaction_metrics_and_marks(setup):
    scn = load_scenario("handshake")
    res = {"physics_ib": {"pd": IP.physics_block(setup.ref, setup.out, setup.d / "g1.xml", CFG, scn, kin_result())}}
    text = IP.physics_text([SimpleNamespace(clip_id="999", variant="ib_gmr", result=res)])
    assert "first fall (either robot): 0.100 s" in text and "INTERACTION METRICS beside the fall time (first fall 0.100 s" in text
    assert "AFTER A FALL: 8 of 9 window frames" in text and "STAND-IN" in text and "r1" in text
    assert "contact_force_profile: not available:" in text and "contact force symmetry: not_computed" in text
    assert IP.physics_text([SimpleNamespace(clip_id="9", variant="x", result={})]) == ""


def test_attach_outcomes_keys_by_controller_and_matches_by_reference(setup):
    from evalkit.adapters.ib_outcome import OUTCOME_SCHEMA  # noqa: F401
    other = write_outcome(setup.tmp / "yahmp_out")
    (other / "reference.json").write_bytes((setup.d / "reference.json").read_bytes())
    con = sqlite3.connect(other / "run.sqlite3")
    man = json.loads(con.execute("select manifest from run").fetchone()[0]); man["setup"]["controller"] = {"name": "yahmp", "settings": {}}
    con.execute("update run set manifest = ?", (json.dumps(man),)); con.commit(); con.close()
    rec = SimpleNamespace(clip_id="999", variant="ib_gmr", profile="anatomical", result=kin_result())
    n = IP.attach_outcomes([rec], [setup.ref], [(setup.out, setup.d / "g1.xml"), (other, setup.d / "g1.xml")], lambda p: CFG, lambda c: load_scenario("handshake"))
    assert n == 2 and sorted(rec.result["physics_ib"]) == ["pd", "yahmp"]
    text = IP.physics_text([rec])
    assert text.count("PHYSICS  (InteractionBench outcome") == 2 and "controller yahmp" in text and "controller pd" in text
    twice = SimpleNamespace(clip_id="999", variant="ib_gmr", profile="anatomical", result=kin_result())
    with pytest.raises(AdapterError, match="two outcomes with the controller"):
        IP.attach_outcomes([twice], [setup.ref], [(setup.out, setup.d / "g1.xml"), (setup.out, setup.d / "g1.xml")], lambda p: CFG, lambda c: load_scenario("handshake"))


def test_an_outcome_of_another_reference_is_refused(setup):
    stranger = write_outcome(setup.tmp / "stranger")
    (stranger / "reference.json").write_text((setup.d / "reference.json").read_text().replace("0.9", "0.8"))
    rec = SimpleNamespace(clip_id="999", variant="ib_gmr", profile="anatomical", result=kin_result())
    with pytest.raises(AdapterError, match="matches none of the clips"):
        IP.attach_outcomes([rec], [setup.ref], [(stranger, setup.d / "g1.xml")], lambda p: CFG, lambda c: load_scenario("handshake"))
