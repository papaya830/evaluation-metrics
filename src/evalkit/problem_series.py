"""The per-frame values behind two whole-clip metrics, for the page's problem markers: robot overlap and sole below floor.

Nothing here is a new measurement. `metrics.kinematic.inter_robot_depth_series_cm` and `foot_floor_depth_series_cm` are the per-frame arrays that
`inter_robot_penetration` and `foot_floor_penetration` already summarise, called with the inputs `runner.run_clip` gives those two metrics (the robot config's radii and foot links,
the scenario's contact pairs, the floor height and contact tolerance of the run). `check` compares each series with the stored whole-clip numbers; the builders refuse to write a series that
does not reproduce them. A series is None when the metric does not run for the scenario or the clip has no sole geometry."""
from __future__ import annotations

import numpy as np

from .metrics.kinematic import foot_floor_depth_series_cm, inter_robot_depth_series_cm
from .scenarios.scenario import contact_link_pairs

DECIMALS = 4          # cm, like the exported hand-gap series
KEYS = ("overlap_cm", "sole_below_floor_cm")


def raw_series(clip, scn, cfg, floor_height: float, contact_tolerance_cm: float) -> dict:
    """{"overlap_cm": (T,) or None, "sole_below_floor_cm": (T,) or None}: the deepest counted sphere overlap of the two robots per frame, and the deepest foot of either robot below the floor per frame (true sole z)."""
    names, scope = clip.link_names, scn.metrics_in_scope("whole_clip")
    out = {k: None for k in KEYS}
    if "inter_robot_penetration" in scope:
        radii = cfg.radii_for(names)
        cpairs = contact_link_pairs(scn.contact_pairs, cfg.keypoints, cfg.torso_links, names)
        out["overlap_cm"] = inter_robot_depth_series_cm(clip.pos_r1, clip.pos_r2, radii, radii, cpairs, contact_tolerance_cm)
    if "foot_floor_penetration" in scope and clip.sole_z_r1 is not None and clip.sole_z_r2 is not None:
        per = [foot_floor_depth_series_cm(pos[:, cfg.foot_indices(names)], floor_height, 0.0, foot_z=sole)
               for pos, sole in ((clip.pos_r1, clip.sole_z_r1), (clip.pos_r2, clip.sole_z_r2))]
        out["sole_below_floor_cm"] = np.maximum(per[0], per[1])
    return out


def rounded(raw: dict) -> dict:
    return {k: None if v is None else np.round(v, DECIMALS).tolist() for k, v in raw.items()}


def check(raw: dict, result: dict, tol_cm: float = 1e-6) -> list:
    """Differences between the series and the whole-clip numbers of the same run's result (empty when they agree): the maximum, and for the overlap the number of frames with a counted overlap."""
    bad, w = [], result.get("whole_clip") or {}
    ov, ser = w.get("inter_robot_penetration"), raw.get("overlap_cm")
    if ser is not None and ov:
        if abs(float(ser.max()) - ov["inter_robot_penetration_max_depth_cm"]) > tol_cm:
            bad.append(f"overlap: the series maximum is {float(ser.max()):.6f} cm, the stored maximum depth {ov['inter_robot_penetration_max_depth_cm']:.6f} cm")
        if int((ser > 0).sum()) != ov["n_inter_robot_penetration_frames"]:
            bad.append(f"overlap: {int((ser > 0).sum())} frames above zero, the stored count {ov['n_inter_robot_penetration_frames']}")
    ser = raw.get("sole_below_floor_cm")
    if ser is not None:
        stored = [(w.get("foot_floor_penetration") or {}).get(f"robot{i}", {}).get("headline_true_sole", {}).get("max_depth_cm") for i in (1, 2)]
        if None in stored:
            bad.append("sole below floor: the result has no true-sole maximum depth to compare with")
        elif abs(float(ser.max()) - max(stored)) > tol_cm:
            bad.append(f"sole below floor: the series maximum is {float(ser.max()):.6f} cm, the stored maximum depth {max(stored):.6f} cm")
    return bad
