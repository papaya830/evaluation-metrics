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
