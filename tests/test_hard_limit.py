"""The hard limit (automatic fail) next to a passing target: validation, saving, and that both rules engines agree."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from evalkit import rules as R
from evalkit.scenarios.scenario import scenario_from_dict
from test_metrics_page import needs_node

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "evalkit" / "web" / "rules_core.js"
TABLE = {"clip_id": "1", "columns": ["a"], "header": {"scenario": "handshake"},
         "groups": [{"group": "g", "rows": [{"key": "hand_gap", "unit": "cm", "cells": [{"status": "ok", "value": 29.4}]},
                                            {"key": "kept", "unit": "fraction", "cells": [{"status": "ok", "value": 0.9}]}]}]}


def doc(metric, must_be, value, unit, limit=None, limit_unit=None):
    r = {"id": "r1", "metric": metric, "must_be": must_be, "value": {"value": value, "unit": unit, "source": "guess"}}
    if limit is not None:
        r["hard_limit"] = {"value": limit, "unit": limit_unit or unit, "source": "guess"}
    return {"rules_version": 1, "interaction_type": "handshake", "rules": [r]}


CASES = [(doc("hand_gap", "at_most", 30, "cm", 40), True), (doc("hand_gap", "at_most", 30, "cm", 30), True),        # past the target, or equal: fine
         (doc("hand_gap", "at_most", 30, "cm", 25), False),                                                          # below the target: it would fail before it misses
         (doc("kept", "at_least", 0.8, "fraction", 0.5), True), (doc("kept", "at_least", 0.8, "fraction", 0.9), False),
         (doc("hand_gap", "at_most", 30, "cm", 40, "m"), False), (doc("hand_gap", "at_most", 30, "cm"), True)]       # unit must equal the target's


def py(d):
    """(ok, errors) of evalkit.rules.validate, which raises RulesError for a bad file."""
    try:
        R.validate(d, [TABLE])
        return True, []
    except R.RulesError as e:
        return False, list(e.errors)


def js(expr, payload):
    code = f"const R=require({json.dumps(str(CORE))}); const p=JSON.parse(require('fs').readFileSync(0,'utf8')); console.log(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", code], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_limit_must_be_past_the_target_and_both_engines_agree():
    got_js = js("p.cases.map((d) => R.validate(d, [p.table]).ok)", {"cases": [c for c, _ in CASES], "table": TABLE})
    got_py = [py(c)[0] for c, _ in CASES]
    assert got_js == got_py == [ok for _, ok in CASES]
    bad = py(CASES[2][0])[1]
    assert any("hard_limit.value: must be at least the target" in e for e in bad)
    assert any("must be at most the target" in e for e in py(CASES[4][0])[1])
    assert any("hard_limit.unit" in e for e in py(CASES[5][0])[1])


@needs_node
def test_hard_limit_is_written_to_the_rules_file_and_read_back():
    d = CASES[0][0]
    text_js = js("R.dump(p)", d)
    assert text_js == R.dump(d) and "hard_limit: {value: 40, unit: cm, source: guess}" in text_js
    back = js("R.parse(p)", text_js)
    assert back["ok"] and back["doc"]["rules"][0]["hard_limit"] == {"value": 40, "unit": "cm", "source": "guess"}
    assert R.load_text(text_js)["rules"][0]["hard_limit"]["value"] == 40            # evalkit's own reader loads what the page writes


def test_a_scenario_file_with_hard_limits_still_loads_in_evalkit():
    d = yaml.safe_load((ROOT / "evalkit" / "scenarios" / "handshake.yaml").read_text())
    d["hard_limits"] = [{"metric": "hand_gap_wrist_rr_handshake", "must_be": "at_most", "value": 40, "unit": "cm", "source": "guess"}]
    assert scenario_from_dict(d).name == "handshake"                       # a new optional key; the loader ignores what it does not know


def test_demo_hard_limit_choices_are_past_every_target_choice_of_their_line():
    cfg = yaml.safe_load((ROOT / "configs" / "demo.yaml").read_text())
    n = 0
    for typ, lines in cfg["lines"].items():
        for ln in lines:
            for v in ln.get("limit_cm", []):
                n += 1
                assert v >= ln["lenient"] and ln["must_be"] == "at_most" and ln["unit"] == "cm", (typ, ln["metric"], v)   # past even the lenient target: any target choice stays valid
    assert n >= 6
