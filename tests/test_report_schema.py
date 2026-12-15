"""report.json carries a schema id and version on every record; a record without them is a legacy record and is read as before; a newer version or another schema is refused."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evalkit import schemas as SC
from evalkit.cli import main
from evalkit.summary import read_records

ROOT = Path(__file__).resolve().parents[1]


def test_the_schema_constants_agree():
    assert SC.REPORT_SCHEMA_ID == "interaction-eval.report.v1" and SC.REPORT_VERSION == 1
    assert SC.report_stamp() == {"schema": "interaction-eval.report.v1", "schema_version": 1}


def test_a_written_report_carries_the_schema_on_every_record_and_reads_back(tmp_path):
    clip = tmp_path / "c.npz"
    assert main(["synth", "--out", str(clip)]) == 0
    assert main(["report", "--clips", str(clip), "--scenario", "hug", "--out", str(tmp_path / "o"), "--no-plots", "--no-color", "--robot-config", str(ROOT / "src/evalkit/configs/robots/synthetic.yaml")]) == 0
    recs = json.loads((tmp_path / "o" / "report.json").read_text())
    assert recs and all(r["schema"] == "interaction-eval.report.v1" and r["schema_version"] == 1 for r in recs)
    assert list(recs[0])[:3] == ["schema", "schema_version", "clip_id"]                       # the stamp comes first; every other key is where it was
    assert read_records([tmp_path / "o" / "report.json"]) == recs


def rec(**extra):
    return {"clip_id": "1", "variant": "a", "result": {}, **extra}


@pytest.mark.parametrize("extra,ok", [
    ({}, True),                                                                                 # a legacy record: no schema keys
    ({"schema": "interaction-eval.report.v1", "schema_version": 1}, True),
    ({"schema": "interaction-eval.report.v2", "schema_version": 2}, False),                     # newer than this evalkit reads
    ({"schema": "other.report.v1", "schema_version": 1}, False),                                # another schema
    ({"schema": "interaction-eval.report.v1", "schema_version": 2}, False),                     # id and version disagree
    ({"schema": "interaction-eval.report.v1"}, False),
    ({"schema_version": 1}, False)])
def test_read_records_accepts_legacy_and_current_and_refuses_the_rest(tmp_path, extra, ok):
    f = tmp_path / "report.json"
    f.write_text(json.dumps([rec(**extra)]))
    if ok:
        assert read_records([f])[0]["clip_id"] == "1"
    else:
        with pytest.raises(ValueError, match="schema"):
            read_records([f])


def test_a_newer_report_names_the_versions(tmp_path):
    f = tmp_path / "report.json"
    f.write_text(json.dumps([rec(schema="interaction-eval.report.v9", schema_version=9)]))
    with pytest.raises(ValueError, match="version 9.*up to version 1"):
        read_records([f])


# ---- the other documents: physics_ib, gap_curves.json, the page data --------------------------------------------------------------------------

def test_every_family_has_an_id_and_a_version_and_the_plugin_lists_them():
    from evalkit.plugin import get_evaluator
    assert {f: SC.schema_id(f) for f in SC.FAMILIES} == {"report": "interaction-eval.report.v1", "physics_ib": "interaction-eval.physics-ib.v1",
                                                         "gap_curves": "interaction-eval.gap-curves.v1", "page_data": "interaction-eval.page-data.v1"}
    listed = get_evaluator().info()["schemas"]
    assert all(listed[f]["id"] == SC.schema_id(f) and listed[f]["version"] == 1 for f in SC.FAMILIES)


def test_the_page_data_carries_its_schema_first():
    from evalkit.page_data import page_data_from_records
    data = page_data_from_records([])
    assert list(data)[:2] == ["schema", "schema_version"] and data["schema"] == "interaction-eval.page-data.v1"


@pytest.mark.parametrize("family", ["gap_curves", "physics_ib"])
@pytest.mark.parametrize("extra,ok", [("legacy", True), ("current", True), ("newer", False), ("other", False)])
def test_gap_curves_and_physics_blocks_are_checked_when_read(tmp_path, family, extra, ok):
    stamp = {"legacy": {}, "current": SC.stamp(family), "newer": {"schema": SC.FAMILIES[family][0] + ".v9", "schema_version": 9}, "other": {"schema": "x.v1", "schema_version": 1}}[extra]
    if family == "gap_curves":
        from evalkit.rules import attach_curves
        doc = {**stamp, "clip_id": "1", "metric": "m", "candidates": {}}
        call = lambda: attach_curves([{"clip_id": "1", "columns": [], "groups": []}], [doc])           # noqa: E731
    else:
        f = tmp_path / "report.json"
        f.write_text(json.dumps([{"clip_id": "1", "variant": "a", "result": {"physics_ib": {"pd": {**stamp}}}}]))
        call = lambda: read_records([f])                                                                 # noqa: E731
    if ok:
        call()
    else:
        with pytest.raises(ValueError, match="schema"):
            call()
