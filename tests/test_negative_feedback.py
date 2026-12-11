"""Negative feedback comes only from a limit the reader set: no limit -> nothing negative; a value exactly at the limit is not past it; the first and worst frames; the limit's origin
(typed by the reader, or the scenario file's suggested limit adopted by the reader's click) is validated, written and read back by both rules engines; the suggested limits
are offered by the scenario files and never used by a verdict."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from evalkit import rules as R
from evalkit.scenarios.scenario import load_scenario, scenario_from_dict
from test_hard_limit import GAP, TABLE
from test_metrics_page import needs_node

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "src" / "evalkit" / "web" / "rules_core.js"
SHA = "74f964633a76" + "0" * 52


def js(expr, payload):
    code = f"const R=require({json.dumps(str(CORE))}); const p=JSON.parse(require('fs').readFileSync(0,'utf8')); console.log(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", code], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def table(values, windows=((0, 5),)):
    return {"clip_id": "1", "columns": ["a"], "header": {"scenario": "handshake"},
            "groups": [{"group": "g", "rows": [{"key": GAP, "unit": "cm", "cells": [{"status": "ok", "value": 20.0}]}]}],
            "curves": {"metric": GAP, "candidates": {"a": {"values": values, "windows": [list(w) for w in windows]}}}}


def doc(limit=None, **extra):
    r = {"id": "r1", "metric": GAP, "must_be": "at_most", "value": {"value": 12.5, "unit": "cm", "source": "guess"}}
    if limit is not None:
        r["hard_limit"] = {"value": limit, "unit": "cm", "source": "guess", **extra}
    return {"rules_version": 1, "interaction_type": "handshake", "rules": [r]}


def cell(values, limit, windows=((0, 5),)):
    return js("R.evaluate(p.doc, p.table).rows[0].cells[0]", {"doc": doc(limit), "table": table(values, windows)})


# ---- limit set vs not set -------------------------------------------------------------------------------------------------------------

@needs_node
def test_with_no_limit_nothing_fails_and_no_fail_fields_exist():
    c = cell([10, 30, 80, 90, 20], None)
    assert c["status"] == "not met" and "first_frame" not in c and "frames_past_limit" not in c        # even a hand gap of 90 cm is only "not met" without a limit
    v = js("R.verdicts(p.doc, p.table)[0]", {"doc": doc(None), "table": table([10, 30, 80, 90, 20])})
    t = v["targets"][0]
    assert t["hard_limit"] is None and t["hard_limit_origin"] == "none" and t["hard_limit_basis"] is None and t["first_frame_past_limit"] is None
    assert v["counts"]["fails"] == 0 and t["state"] == "does not meet target"


@needs_node
def test_a_limit_the_reader_set_fails_the_run_and_names_the_first_and_worst_frames():
    c = cell([10, 30, 80, 90, 20], 40)
    assert c["status"] == "fails" and c["first_frame"] == 2 and c["first_value"] == 80 and c["worst_frame"] == 3 and c["worst_value"] == 90 and c["frames_past_limit"] == 2


@needs_node
def test_a_value_exactly_at_the_limit_is_not_past_it_and_the_next_float_is():
    assert cell([10, 40, 40, 40, 40], 40)["status"] == "not met"                      # at the limit: not past it
    c = cell([10, 40, 40.000001, 40, 40], 40)
    assert c["status"] == "fails" and c["first_frame"] == 2                           # just past it: fails at that frame
    assert js("R.framesPastLimit(p.s, 40, 'at_most')", {"s": {"values": [40, 41, 39.99], "windows": [[0, 3]]}}) == [1]


@needs_node
def test_only_window_frames_count_and_the_window_end_is_exclusive():
    values = [90, 10, 10, 90, 90, 90]                                                  # 90 cm before and after the window, and at its excluded end frame
    assert cell(values, 40, windows=((1, 3),))["status"] == "not met"
    c = cell(values, 40, windows=((1, 4),))
    assert c["status"] == "fails" and c["first_frame"] == 3 and c["frames_past_limit"] == 1
    c2 = cell(values, 40, windows=((0, 1), (3, 6)))                                    # several windows: the first past frame in time order
    assert c2["first_frame"] == 0 and c2["frames_past_limit"] == 4


@needs_node
def test_the_export_record_carries_limit_origin_basis_first_frame_and_result():
    d = doc(40, origin="default_adopted", scenario_file="handshake.yaml", scenario_sha256=SHA)
    d["rules"][0]["hard_limit"]["source"] = "reported"
    t = js("R.verdicts(p.doc, p.table)[0].targets[0]", {"doc": d, "table": table([10, 30, 80, 90, 20])})
    assert t["state"] == "fails" and t["hard_limit"] == 40 and t["hard_limit_origin"] == "default_adopted" and t["hard_limit_basis"] == "reported"
    assert t["hard_limit_scenario"] == f"handshake.yaml sha256 {SHA}" and t["first_frame_past_limit"] == 2 and t["frames_past_limit"] == 2 and t["worst_frame"] == 3
    typed = js("R.verdicts(p.doc, p.table)[0].targets[0]", {"doc": doc(40), "table": table([10, 30, 80, 90, 20])})
    assert typed["hard_limit_origin"] == "reader" and typed["hard_limit_scenario"] is None


# ---- origin: validation, file text, both engines --------------------------------------------------------------------------------------

ADOPTED = {"origin": "default_adopted", "scenario_file": "handshake.yaml", "scenario_sha256": SHA}
ORIGIN_CASES = [(doc(40), True), (doc(40, origin="reader"), True), (doc(40, **ADOPTED), True),
                (doc(40, origin="default_adopted"), False),                                          # an adopted default names the file and hash it came from
                (doc(40, origin="default_adopted", scenario_file="handshake.yaml", scenario_sha256="abc"), False),
                (doc(40, origin="tool"), False),                                                      # the tool itself is never an origin
                (doc(40, origin="reader", scenario_file="handshake.yaml"), False)]


@needs_node
def test_both_engines_agree_on_which_limit_origins_are_valid():
    table_ = {**TABLE, "groups": [{"group": "g", "rows": [{"key": GAP, "unit": "cm", "cells": [{"status": "ok", "value": 20.0}]}]}]}
    got_js = js("p.cases.map((d) => R.validate(d, [p.table]).ok)", {"cases": [c for c, _ in ORIGIN_CASES], "table": table_})
    got_py = []
    for c, _ in ORIGIN_CASES:
        try:
            R.validate(c, [table_])
            got_py.append(True)
        except R.RulesError:
            got_py.append(False)
    assert got_js == got_py == [ok for _, ok in ORIGIN_CASES]
    errs_js = js("R.validate(p.d, [p.table]).errors", {"d": ORIGIN_CASES[3][0], "table": table_})
    with pytest.raises(R.RulesError) as e:
        R.validate(ORIGIN_CASES[3][0], [table_])
    assert errs_js == e.value.errors and any("scenario_file" in x for x in errs_js)


@needs_node
def test_the_adopted_origin_survives_the_rules_file_in_both_engines():
    d = doc(40, **ADOPTED)
    text_js = js("R.dump(p)", d)
    assert text_js == R.dump(d)
    assert f"hard_limit: {{value: 40, unit: cm, source: guess, origin: default_adopted, scenario_file: handshake.yaml, scenario_sha256: {SHA}}}" in text_js
    back = js("R.parse(p)", text_js)
    assert back["ok"] and back["doc"]["rules"][0]["hard_limit"]["scenario_sha256"] == SHA
    assert R.load_text(text_js)["rules"][0]["hard_limit"]["origin"] == "default_adopted"


@needs_node
def test_a_typed_limit_replaces_an_adopted_one_without_leftover_origin_fields():
    typed = {**doc(60)}      # what the page writes when the reader types a value after adopting: a fresh block, origin reader
    typed["rules"][0]["hard_limit"]["origin"] = "reader"
    assert js("R.validate(p.d, [p.t]).ok", {"d": typed, "t": table([1])}) is True
    stale = doc(60, origin="reader", scenario_file="handshake.yaml", scenario_sha256=SHA)       # a typed limit that kept the adopted file fields is refused
    assert js("R.validate(p.d, [p.t]).ok", {"d": stale, "t": table([1])}) is False


# ---- suggested limits: offered by the scenario file, never used by a verdict -------------------------------------------------------------

def test_shipped_scenarios_offer_suggested_limits_with_a_basis_and_the_demo_values():
    demo = yaml.safe_load((ROOT / "src" / "evalkit" / "configs" / "demo.yaml").read_text())
    for name in ("handshake", "hug"):
        sl = load_scenario(name).suggested_limits
        assert sl, name
        for line in demo["lines"][name]:
            got = sl[line["metric"]]
            assert got["value"] == line["limit_cm"][0] and got["unit"] == "cm"           # the basis text says "the first of the example hard limits in configs/demo.yaml"
            assert got["basis"] == "guess" and "configs/demo.yaml" in got["source"]
    assert load_scenario("dance").suggested_limits == {} and load_scenario("reach").suggested_limits == {}


def test_suggested_limits_are_validated_and_change_no_threshold_or_metric_setting():
    base = yaml.safe_load((ROOT / "src" / "evalkit" / "scenarios" / "handshake.yaml").read_text())
    without = {k: v for k, v in base.items() if k != "suggested_limits"}
    a, b = scenario_from_dict(without), scenario_from_dict(base)
    assert a.thresholds() == b.thresholds() and a.whole_clip_metrics == b.whole_clip_metrics and a.in_window_metrics == b.in_window_metrics    # no threshold or metric depends on them
    for bad in ({"m": {"value": 40, "unit": "cm"}},                                         # no basis
                {"m": {"value": -1, "unit": "cm", "basis": "guess", "source": "x"}},
                {"m": {"value": 40, "unit": "cm", "basis": "hunch", "source": "x"}},
                {"m": {"value": "40", "unit": "cm", "basis": "guess", "source": "x"}}, ["not a mapping"]):
        with pytest.raises(ValueError):
            scenario_from_dict({**without, "suggested_limits": bad})


def test_the_scenario_export_keeps_suggested_limits():
    src = (ROOT / "src" / "evalkit" / "web" / "metrics_prototype" / "js" / "41_scenario.js").read_text()
    assert '"suggested_limits"' in src.split("const SCENARIO_KEYS")[1].split("\n")[0]
