"""The scenario files, the Rules page's export and evalkit's loader agree: one list of keys (Python and 41_scenario.js), every shipped file uses only those keys, what the page writes
from a shipped file (suggested limits and bases included) loads into the same Scenario, the reader's recorded hard limits are checked, and a misspelt key is refused."""
import dataclasses
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from evalkit import resources as RS
from evalkit.scenarios.scenario import SCENARIO_KEYS, check_scenario_keys, load_scenario, scenario_from_dict
from test_metrics_page import needs_node

JS = RS.PROTOTYPE_DIR / "js" / "41_scenario.js"
SHA = "ab" * 32
SHIPPED = sorted(p.stem for p in RS.SCENARIOS_DIR.glob("*.yaml"))


def settings(scn):
    """Everything the file says: the Scenario without where it was read from (file name, hash and the origin records that carry them)."""
    d = dataclasses.asdict(scn)
    for k in ("origin", "source_file", "source_sha256"):
        d.pop(k)
    return d


def js_keys():
    m = re.search(r"const SCENARIO_KEYS = \[([^\]]*)\]", JS.read_text(encoding="utf-8"))
    return tuple(re.findall(r'"([^"]+)"', m.group(1)))


def test_python_and_the_page_list_the_same_scenario_keys_in_the_same_order():
    assert js_keys() == SCENARIO_KEYS and "suggested_limits" in SCENARIO_KEYS


@pytest.mark.parametrize("name", SHIPPED)
def test_every_shipped_scenario_file_uses_only_those_keys_and_loads(name):
    doc = yaml.safe_load((RS.SCENARIOS_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    assert set(doc) <= set(SCENARIO_KEYS), sorted(set(doc) - set(SCENARIO_KEYS))
    assert load_scenario(name).name == doc["name"]


@needs_node
@pytest.mark.parametrize("name", SHIPPED)
def test_what_the_rules_page_writes_from_a_shipped_file_loads_into_the_same_scenario(name, tmp_path):
    doc = yaml.safe_load((RS.SCENARIOS_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    js = "const C = require(process.argv[1]); const d = JSON.parse(require('fs').readFileSync(0, 'utf8')); process.stdout.write(C.scenarioText(d, 'written by the Rules page'));"
    out = subprocess.run(["node", "-e", js, str(JS)], input=json.dumps(doc), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    f = tmp_path / f"{name}.yaml"
    f.write_text(out.stdout, encoding="utf-8")
    assert yaml.safe_load(out.stdout) == doc                                            # nothing lost, nothing added (suggested_limits and basis included)
    assert settings(load_scenario(str(f))) == settings(load_scenario(name))


def test_suggested_limits_are_in_the_two_scenarios_that_offer_them_and_survive_the_page_round_trip():
    assert load_scenario("handshake").suggested_limits and load_scenario("hug").suggested_limits
    assert load_scenario("dance").suggested_limits == {} and load_scenario("reach").suggested_limits == {}


def test_a_misspelt_scenario_key_is_refused_not_ignored():
    doc = yaml.safe_load((RS.SCENARIOS_DIR / "handshake.yaml").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match=r"unknown scenario keys \['suggested_limit'\]"):
        scenario_from_dict({**doc, "suggested_limit": {}})
    with pytest.raises(ValueError, match="unknown scenario keys"):
        check_scenario_keys({"nope": 1})


def limit(**kw):
    return {"metric": "hand_gap_wrist_rr_handshake", "must_be": "at_most", "value": 25, "unit": "cm", "source": "guess", **kw}


def test_the_hard_limits_the_page_records_are_checked_like_the_rules_file_checks_them():
    doc = yaml.safe_load((RS.SCENARIOS_DIR / "handshake.yaml").read_text(encoding="utf-8"))
    ok = [limit(), limit(origin="reader"), limit(source="reported", origin="default_adopted", scenario_file="handshake.yaml", scenario_sha256=SHA)]
    assert scenario_from_dict({**doc, "hard_limits": ok}).name == "handshake"
    for bad in ([limit(origin="tool")], [limit(origin="default_adopted")], [limit(must_be="sideways")], [limit(source="hunch")], [limit(extra=1)], [{"metric": "x"}], "nope"):
        with pytest.raises(ValueError):
            scenario_from_dict({**doc, "hard_limits": bad})
