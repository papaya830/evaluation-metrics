"""tools/build_ib_page.py and tools/ib_manifest.py: the physics curves, the compact block, the manifest. Made-up numbers only."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_ib_page as P  # noqa: E402
import ib_manifest as M  # noqa: E402


def curves(n=5):
    return {"clip_id": "999", "candidates": {"ib_gmr": {"values": [10.0, 9.0, 8.0, 7.0, 6.0], "windows": [[1, 5]], "n_frames": n, "pair_idx": [0] * n}}}


def physics(series_phys, series_kin, fall=0.1):
    return {"fall": {"first_fall_time_s": fall, "first_fall_frame": 3}, "interaction": {"series_cm": {"physics": series_phys, "kinematic_reference": series_kin}, "hand_gap_cm": {}}}


def test_physics_candidates_are_keyed_by_method_and_controller():
    kin = [10.0, 9.0, 8.0, 7.0, 6.0]
    cv = P.with_physics_curves(curves(), {"ib_gmr": {"pd": physics([20.0] * 5, kin, 0.1), "yahmp": physics([30.0] * 5, kin, 0.2)}})
    pd, ya = cv["candidates"]["ib_gmr_physics_pd"], cv["candidates"]["ib_gmr_physics_yahmp"]
    assert pd["values"] == [20.0] * 5 and pd["windows"] == [[1, 5]] and pd["fall_s"] == 0.1 and pd["fall_frame"] == 3
    assert ya["values"] == [30.0] * 5 and ya["fall_s"] == 0.2
    assert "ib_gmr_physics_pd" not in curves()["candidates"]            # the input is not changed


def test_refuses_a_series_that_is_not_the_exported_curve():
    with pytest.raises(SystemExit, match="differs from the exported curve"):
        P.with_physics_curves(curves(), {"ib_gmr": {"pd": physics([1.0] * 5, [10.0, 9.0, 8.0, 7.0, 6.5])}})
    with pytest.raises(SystemExit, match="frames"):
        P.with_physics_curves(curves(), {"ib_gmr": {"pd": physics([1.0] * 4, [10.0] * 4)}})


def test_compact_drops_the_series_only():
    p = physics([1.0] * 5, [2.0] * 5)
    assert "series_cm" not in P.compact(p)["interaction"] and "series_cm" in p["interaction"] and P.compact(p)["fall"] == p["fall"]


def make_outcome(folder: Path, controller: str, ref_text: str):
    folder.mkdir(parents=True)
    (folder / "reference.json").write_text(ref_text)
    con = sqlite3.connect(folder / "run.sqlite3")
    con.execute("create table run (id integer primary key, manifest text, result text, timing text)")
    con.execute("insert into run values (1, ?, '{}', '{}')", (json.dumps({"setup": {"controller": {"name": controller}}}),))
    con.commit(); con.close()


def write_manifest(tmp_path, ref_name="gmr", manifest_name=None, controllers=("pd", "yahmp")):
    ref = json.dumps({"provenance": {"retargeter": {"identity": {"name": ref_name}}}})
    outs = []
    for i, c in enumerate(controllers):
        make_outcome(tmp_path / f"out{i}", c, ref)
        outs.append(f"out{i}")
    (tmp_path / "manifest.json").write_text(json.dumps({"retargeters": ["gmr", "omni"], "controllers": ["pd", "yahmp"], "missing": {"omni": "no omni yet"},
                                                          "runs": [{"clip": "999", "retargeter": manifest_name or ref_name, "import": "imp", "model": "g1.xml", "outcomes": outs}]}))
    return tmp_path / "manifest.json"


def test_manifest_reads_names_from_the_runs_metadata(tmp_path):
    m = M.load(write_manifest(tmp_path))
    run = m["runs"][0]
    assert run["retargeter"] == "gmr" and run["method"] == "ib_gmr" and sorted(run["outcomes"]) == ["pd", "yahmp"] and m["missing"] == {"omni": "no omni yet"}
    assert M.display("gmr") == "GMR" and M.display("omni") == "OmniRetarget" and M.display("pd") == "PD" and M.display("yahmp") == "YAHMP" and M.display("xyz") == "XYZ"


def test_manifest_refuses_a_name_that_differs_from_the_metadata(tmp_path):
    with pytest.raises(SystemExit, match="provenance says"):
        M.load(write_manifest(tmp_path, ref_name="omni", manifest_name="gmr"))


def test_manifest_refuses_outcomes_of_different_references(tmp_path):
    mp = write_manifest(tmp_path)
    (tmp_path / "out1" / "reference.json").write_text("{}")
    with pytest.raises(SystemExit, match="share one reference"):
        M.load(mp)


def test_manifest_refuses_two_outcomes_with_one_controller(tmp_path):
    with pytest.raises(SystemExit, match="same controller"):
        M.load(write_manifest(tmp_path, controllers=("pd", "pd")))
