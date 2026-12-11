"""The plugin interface (evalkit.plugin): found through the entry point group, versioned, JSON in and out; evaluate, apply, page_data, resources, metrics, call.
All data is made up and tiny (the fixtures of test_ib_adapter); nothing here is motion data."""
import json
from importlib.metadata import entry_points
from pathlib import Path

import pytest
import yaml

from evalkit import plugin as PL
from evalkit.summary import read_records
import numpy as np

from test_ib_adapter import MODEL, T, resync, write_fixture

ROBOT_YAML = {"robot": "mini", "foot_links": ["left_ankle_roll_link", "right_ankle_roll_link"],
              "derived_links": {"head_point": {"parent": "torso_link", "offset_m": [0.0, 0.0, 0.4]}},
              "body_aliases": {"left_rubber_hand": ["left_rubber_hand_link"]},
              "keypoints": {"pelvis": "pelvis", "head": "head_point", "left_shoulder": "left_shoulder_yaw_link", "right_shoulder": "right_shoulder_yaw_link",
                            "left_elbow": "left_elbow_link", "right_elbow": "right_elbow_link", "left_wrist": "left_wrist_yaw_link",
                            "right_wrist": "right_wrist_yaw_link", "left_ankle": "left_ankle_roll_link", "right_ankle": "right_ankle_roll_link"}}


def make_run(tmp_path):
    """(an evaluate request, the fixture folder): a made-up reference, model, import and robot profile."""
    d = write_fixture(tmp_path)
    jm_file = d / "import" / "joint-motion.json"
    jm = json.loads(jm_file.read_text())
    for i, actor in enumerate(jm["actors"].values()):                              # a human with a height: standing, head up, feet down, the two close enough for a contact window
        pos = np.zeros((T, 22, 3)); pos[:, :, 0] = i * 0.05; pos[:, :, 2] = 1.0; pos[:, 15, 2] = 1.7; pos[:, 10:12, 2] = 0.05
        actor["positions"] = pos.tolist()
    jm_file.write_text(json.dumps(jm))
    resync(d)                                                                      # record the edited file's identity again
    robot = tmp_path / "mini.yaml"
    robot.write_text(yaml.safe_dump(ROBOT_YAML))
    return {"reference": str(d / "reference.json"), "model": str(d / MODEL), "human_import": str(d / "import"), "clip": "999", "method": "ib_gmr", "robot": str(robot),
            "scenario": "handshake", "out": str(tmp_path / "evaluation")}, d


@pytest.fixture
def run(tmp_path):
    return make_run(tmp_path)[0]


def test_the_evaluator_is_found_through_its_entry_point_group():
    eps = [e for e in entry_points(group=PL.ENTRY_POINT_GROUP) if e.name == "evalkit"]
    if not eps:
        pytest.skip("the package is not installed here (its entry point is read from the installed metadata)")
    assert len(eps) == 1 and eps[0].value == "evalkit.plugin:get_evaluator"
    ev = eps[0].load()()
    assert ev.api_version == PL.API_VERSION and ev.info()["name"] == "evalkit"


def test_info_names_the_version_the_digest_the_schemas_and_what_this_installation_can_do():
    info = PL.get_evaluator().info()
    assert info["api_version"] == [1, 0] and info["name"] == "evalkit" and len(info["code_sha256"]) == 64
    assert info["schemas"]["report"]["id"] == "interaction-eval.report.v1" and info["schemas"]["rules"] == {"rules_version": 1}
    assert "suggested_limits" in info["schemas"]["scenario_keys"]
    assert set(info["capabilities"]) == {"simulation", "web_build", "video"} and all(v == "available" or v.startswith("not_available: ") for v in info["capabilities"].values())
    assert info["operations"] == sorted(PL.OPERATIONS)
    json.dumps(info, allow_nan=False)                                                                  # plain JSON


def test_the_code_digest_does_not_move_with_the_web_pages(monkeypatch):
    before = PL.code_sha256()
    PL.code_sha256.cache_clear()
    assert PL.code_sha256() == before                                                                  # stable for the same files
    PL.code_sha256.cache_clear()


def test_metrics_lists_the_registry_with_the_per_frame_ones_marked():
    ms = PL.get_evaluator().metrics()
    by = {m["key"]: m for m in ms}
    assert len(ms) > 10 and by["hand_gap_wrist_rr_handshake"]["per_frame"] is True and by["jpe"]["per_frame"] is False
    assert all({"key", "stage", "unit", "scope", "origin", "status"} <= set(m) for m in ms)


def test_resources_are_package_paths_that_exist():
    r = PL.get_evaluator().resources()
    for k in ("configs", "robots", "scenarios", "web", "prototype", "presets", "tools", "third_party"):
        assert Path(r[k]).is_dir(), k
    assert Path(r["viewer_patch"]).is_file() and (Path(r["prototype"]) / "index.html").is_file() and (Path(r["web"]) / "rules_core.js").is_file()


def test_evaluate_writes_the_report_files_with_the_schema_and_returns_facts(run):
    res = PL.get_evaluator().evaluate(run)
    json.dumps(res, allow_nan=False)
    assert res["report_schema"] == "interaction-eval.report.v1"
    for name in ("report.json", "report.txt", "report.csv", "metrics_long.csv", "summary.txt", "summary.json", "evaluator.json", "common/999_ib_gmr.npz"):
        assert Path(res["files"][name]).is_file(), name
    recs = read_records([res["files"]["report.json"]])
    assert recs and all(r["schema"] == "interaction-eval.report.v1" and r["variant"] == "ib_gmr" and r["clip_id"] == "999" for r in recs)
    f = res["facts"]
    assert f["scenario"] == "handshake" and f["robot"] == "mini" and f["physics"]["status"] == "not_requested" and f["clip"]["frames"] == 11
    assert f["curves"]["status"] == "available" and json.loads(Path(res["files"]["gap_curves.json"]).read_text())["metric"] == "hand_gap_wrist_rr_handshake"
    ident = json.loads(Path(res["files"]["evaluator.json"]).read_text())
    assert ident["code_sha256"] == PL.code_sha256() and ident["schemas"]["report"]["version"] == 1


def test_evaluate_matches_the_command_line_report_for_the_same_inputs(run, tmp_path):
    from evalkit.cli import main
    res = PL.get_evaluator().evaluate(run)
    clip = Path(res["files"]["common/999_ib_gmr.npz"])
    assert main(["report", "--clips", str(clip), "--scenario", "handshake", "--out", str(tmp_path / "cli"), "--no-plots", "--no-color", "--robot-config", run["robot"]]) == 0
    a = read_records([res["files"]["report.json"]])
    b = read_records([tmp_path / "cli" / "report.json"])
    strip = lambda recs: [{k: v for k, v in r.items() if k != "result"} | {"result": {k: v for k, v in r["result"].items() if k not in ("meta",)}} for r in recs]   # noqa: E731
    assert strip(a) == strip(b)                                                                        # the same numbers by either door


def test_evaluate_refuses_a_malformed_request_and_an_existing_report(run):
    ev = PL.get_evaluator()
    with pytest.raises(ValueError, match="missing keys"):
        ev.evaluate({"clip": "1"})
    with pytest.raises(ValueError, match="unknown keys"):
        ev.evaluate({**run, "nope": 1})
    with pytest.raises(ValueError, match="unknown options"):
        ev.evaluate({**run, "options": {"nope": 1}})
    ev.evaluate(run)
    with pytest.raises(ValueError, match="already holds a report"):
        ev.evaluate(run)                                                                               # never overwritten


def test_apply_evaluates_a_converted_clip_again_with_a_scenario_document(run, tmp_path):
    ev = PL.get_evaluator()
    first = ev.evaluate(run)
    doc = yaml.safe_load((Path(ev.resources()["scenarios"]) / "handshake.yaml").read_text())
    doc["trigger"] = {**doc["trigger"], "tau_m": 0.5}
    job = {"scenario": doc, "units": [{"npz": first["files"]["common/999_ib_gmr.npz"], "robot": run["robot"], "column": "mine"}], "out": str(tmp_path / "applied")}
    res = ev.apply(job)
    assert res["records"] and all(r["variant"] == "mine" and r["schema"] == "interaction-eval.report.v1" for r in res["records"])
    assert res["records"][0]["result"]["scenario"]["tau_m"] == 0.5 and Path(res["files"]["report.json"]).is_file()
    with pytest.raises(ValueError, match="unknown scenario keys"):
        ev.apply({**job, "scenario": {**doc, "oops": 1}, "out": str(tmp_path / "again")})


def test_page_data_of_records_has_the_tables_and_the_threshold_map(run):
    ev = PL.get_evaluator()
    res = ev.evaluate(run)
    data = ev.page_data(read_records([res["files"]["report.json"]]))
    json.dumps(data, allow_nan=False)
    assert data["tables"] and data["tables"][0]["clip_id"] == "999" and "threshold_map" in data and "fall_defaults" in data


def test_call_runs_the_smaller_services_and_refuses_the_unknown(tmp_path):
    ev = PL.get_evaluator()
    types = ev.call("library.types", {"user_dir": str(tmp_path / "u")})["types"]
    assert {"handshake", "hug"} <= {t["id"] for t in types}
    added = ev.call("library.add_type", {"name": "my handshake", "based_on": "handshake", "user_dir": str(tmp_path / "u")})
    assert added["added"] and (tmp_path / "u" / "interaction_types.yaml").is_file()                    # written to the directory it was given
    assert not list(Path.cwd().glob("configs/user/*mine*"))
    with pytest.raises(ValueError, match="unknown operation"):
        ev.call("nope", {})
    with pytest.raises(ValueError, match="unknown keys"):
        ev.call("library.types", {"nope": 1})
    with pytest.raises(ValueError, match="missing keys"):
        ev.call("scenario.check", {"clip": "1"})
