"""The per-frame hand-gap curves of simulated runs: a candidate "<column>_physics_<controller>" beside the kinematic one of its column.

The series is the physics block's own (`physics_ib.interaction.series_cm.physics`, rounded to 4 decimals like the exported kinematic series); the windows and every other key are the
kinematic candidate's. A run that ended early keeps only the frames it has: nothing is padded or repeated, and every consumer reads a window frame beyond the series as absent."""
from __future__ import annotations

PHYSICS = "_physics_"


def physics_candidate(kinematic: dict, block: dict) -> dict:
    """The curve candidate of one simulated run (a `physics_ib` block) on the kinematic candidate of its column."""
    ps = (block.get("kinematic_on_sim") or {}).get("problem_series_cm") or {}   # the simulated robots' own overlap and sole series, never the kinematic run's
    return {**kinematic, "values": [round(float(v), 4) for v in block["interaction"]["series_cm"]["physics"]], "pair_idx": None,
            "fall_s": block["fall"]["first_fall_time_s"], "fall_frame": block["fall"]["first_fall_frame"],
            "overlap_cm": ps.get("overlap_cm"), "sole_below_floor_cm": ps.get("sole_below_floor_cm")}


def with_physics(curves: dict, blocks: dict) -> dict:
    """A copy of the curves document with a physics candidate for every run of `blocks` = {column: {controller: physics_ib block}}; a candidate that is already there is kept."""
    out = {**curves, "candidates": dict(curves["candidates"])}
    for column, per_controller in blocks.items():
        kinematic = out["candidates"].get(column)
        if kinematic is None:
            continue
        for controller, block in per_controller.items():
            out["candidates"].setdefault(f"{column}{PHYSICS}{controller}", physics_candidate(kinematic, block))
    return out
