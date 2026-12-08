"""tools/build_ib_page.py: the physics curve and the compact physics block. Made-up numbers only."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_ib_page as P  # noqa: E402


def curves(n=5):
    return {"clip_id": "999", "candidates": {"ib_gmr": {"values": [10.0, 9.0, 8.0, 7.0, 6.0], "windows": [[1, 5]], "n_frames": n, "pair_idx": [0] * n}}}


def physics(series_phys, series_kin, fall=0.1):
    return {"fall": {"first_fall_time_s": fall, "first_fall_frame": 3}, "interaction": {"series_cm": {"physics": series_phys, "kinematic_reference": series_kin}, "hand_gap_cm": {}}}


def test_physics_candidate_carries_fall_and_window():
    cv = P.with_physics_curve(curves(), physics([20.0, 21.0, 22.0, 23.0, 24.0], [10.0, 9.0, 8.0, 7.0, 6.0]))
    c = cv["candidates"]["ib_gmr_physics"]
    assert c["values"] == [20.0, 21.0, 22.0, 23.0, 24.0] and c["windows"] == [[1, 5]] and c["fall_s"] == 0.1 and c["fall_frame"] == 3
    assert "ib_gmr_physics" not in curves()["candidates"]            # the input is not changed


def test_refuses_a_series_that_is_not_the_exported_curve():
    with pytest.raises(SystemExit, match="differs from the exported curve"):
        P.with_physics_curve(curves(), physics([1.0] * 5, [10.0, 9.0, 8.0, 7.0, 6.5]))
    with pytest.raises(SystemExit, match="frames"):
        P.with_physics_curve(curves(), physics([1.0] * 4, [10.0] * 4))


def test_compact_drops_the_series_only():
    p = physics([1.0] * 5, [2.0] * 5)
    assert "series_cm" not in P.compact(p)["interaction"] and "series_cm" in p["interaction"] and P.compact(p)["fall"] == p["fall"]
