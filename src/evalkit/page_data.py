"""Data for the local metrics page: the `summary --json` tables plus values STORED in report.json (read-only, nothing computed).

Shared by tools/build_metrics_page.py (embedded in the page) and POST /api/apply (returned to the page).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from . import summary as S
from . import thresholds as TH
from .schemas import stamp

SUCCESS_VARIANTS = ("distance_std", "distance_duration", "box_surface")    # same precedence as selection.headline("task_success")
TRIGGER_KEYS = ("tau_m", "k_frames", "k_end_frames", "margin_m", "hysteresis", "hold_trim_frac", "contact_pairs", "success")


def web_labels() -> dict:
    """registry key -> plain name for the page (section `web_labels` of metric_groups.yaml; the terminal summary does not read it)."""
    return {str(k): str(v) for k, v in ((yaml.safe_load(Path(S.GROUPS_PATH).read_text()) or {}).get("web_labels") or {}).items()}


def report_fields(records, tables) -> None:
    """Attach values stored in report.json: the success task's longest in-window run per candidate, the trigger numbers of the
    scenario block, and `checks` only if a result carries one."""
    for t in tables:
        runs = [r for r in records if str(r["clip_id"]) == t["clip_id"] and r.get("keypoint_profile") == t.get("profile")]
        found = {}
        for lab, r in zip(t["columns"], runs):
            s = ((r["result"].get("in_window") or {}).get("success") or {})
            var = next((v for v in SUCCESS_VARIANTS if isinstance(s.get(v), dict)), None)
            if var and isinstance(s[var].get("longest_run_frames"), int):
                found[lab] = {"frames": s[var]["longest_run_frames"], "min_frames": s[var].get("min_frames"), "rule": var}
        if found:
            t["success_runs"] = found
        # a run's own frame count, rate and window [start, end): the runs of one clip can differ (clip 377: GMR 141 frames at 29.97 fps, OmniRetarget 142 at 30.0)
        own = {}
        for lab, r in zip(t["columns"], runs):
            m, w = r["result"].get("meta") or {}, ((r["result"].get("scenario") or {}).get("windows") or [None])[0]
            if isinstance(m.get("n_frames"), int) and m.get("fps") and w:
                own[lab] = {"n_frames": m["n_frames"], "fps": m["fps"], "window": [w[0], w[1]]}
        if own:
            t["run_frames"] = own
        if runs:
            sc = runs[0]["result"].get("scenario") or {}
            trig = {k: sc[k] for k in TRIGGER_KEYS if k in sc}
            if trig:
                t["trigger"] = trig
            hp = (runs[0]["result"].get("meta") or {}).get("hand_gap_point")
            if hp:
                t["hand_gap_point"] = hp                                 # where the report measured the hand gap: the viewer's distance line is drawn at the same point
            th = (runs[0]["result"].get("meta") or {}).get("thresholds")
            if th:
                t["thresholds"] = th                                     # basis and origin of every threshold the report used (evalkit.thresholds)
            chk = runs[0]["result"].get("checks")
            if isinstance(chk, dict):
                t["checks"] = chk


def page_data(report_paths) -> dict:
    return page_data_from_records(S.read_records(report_paths))


def page_data_from_records(records) -> dict:
    """The page data of report.json records already read (a host that holds the records builds its pages from them)."""
    tables = S.build(records)
    prof = S.PRIMARY_PROFILE if any(r.get("keypoint_profile") == S.PRIMARY_PROFILE for r in records) else (records[0].get("keypoint_profile") if records else None)
    for t in tables:
        t["profile"] = prof
    report_fields(records, tables)
    for t in tables:
        del t["profile"]
    return {**stamp("page_data"), "tables": tables, "labels": web_labels(), "threshold_map": {k: list(v) for k, v in TH.METRIC_THRESHOLDS.items()},
            "default_verdict_map": dict(TH.DEFAULT_VERDICT_FOR),
            "fall_defaults": {"A": {"pelvis_z_m": TH.default_value("fall.rule_a.pelvis_z_m"), "min_duration_s": TH.default_value("fall.rule_a.min_duration_s")},
                              "C": {"height_error_m": TH.default_value("fall.rule_c.height_error_m"), "rotation_error_rad": TH.default_value("fall.rule_c.rotation_error_rad")}}}
