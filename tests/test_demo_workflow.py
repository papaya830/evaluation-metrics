"""The demo workflow: ready targets are possible values, and the Viewer's "Show me where" list follows the metrics chosen on Rules."""
from pathlib import Path

import pytest
import yaml

from test_apply import _page_run, page_report  # noqa: F401  (fixture)
from test_library import user_dir  # noqa: F401  (autouse fixture: an empty configs/user/)
from test_metrics_page import needs_node

ROOT = Path(__file__).resolve().parents[1]


def test_ready_targets_in_the_manifest_are_possible_values():
    cfg = yaml.safe_load((ROOT / "configs" / "demo.yaml").read_text())
    for typ, lines in cfg["lines"].items():
        for ln in lines:
            assert ln["unit"] == "cm" and ln["must_be"] in ("at_most", "at_least")                # distances and depths only: a fraction would need 0 to 1
            assert 0 < ln["strict"] <= ln["medium"] <= ln["lenient"], (typ, ln["metric"])         # never negative, never zero, ordered
            assert ln["source"] == "guess"                                                         # shown as a guess, not a recommendation


@needs_node
def test_show_me_where_lists_the_chosen_metrics_and_says_when_there_are_no_per_frame_values(tmp_path, page_report):
    res = _page_run(tmp_path, page_report, {"actions": [{"hash": "#viewer"}]})
    txt = res["snaps"][-1]["rootText"]
    assert "Hand gap is large" in txt and "Hand is far from the human's" in txt                    # the hand gap has per-frame values
    assert "Robot overlap is large (no per-frame values)" in txt and "Foot is skating (no per-frame values)" in txt   # chosen, but no per-frame values
    assert "Average workspace distance is flagged (no per-frame values)" in txt                      # any other chosen metric is listed too
