"""The per-frame series behind the problem markers are the arrays the whole-clip metrics summarise, not a second formula."""
import numpy as np

from evalkit import problem_series as PS
from evalkit.metrics.kinematic import (foot_floor_depth_series_cm, foot_floor_penetration, inter_robot_depth_series_cm, inter_robot_penetration)


def _robots(seed=3, T=30, J=5):
    rng = np.random.default_rng(seed)
    return rng.normal(scale=0.2, size=(T, J, 3)), rng.normal(scale=0.2, size=(T, J, 3)), np.full(J, 0.12)


def test_overlap_series_reproduces_the_metric_summary_with_and_without_contact_pairs():
    a, b, r = _robots()
    for pairs in ((), [(0, 1), (2, 2)]):
        s = inter_robot_depth_series_cm(a, b, r, r, pairs, 2.0)
        m = inter_robot_penetration(a, b, r, r, pairs, 2.0)
        assert s.shape == (30,) and (s >= 0).all()
        assert np.isclose(s.max(), m["inter_robot_penetration_max_depth_cm"]) and int((s > 0).sum()) == m["n_inter_robot_penetration_frames"]


def test_overlap_series_is_independent_numpy():
    a, b, r = _robots(5)
    d = np.linalg.norm(a[:, :, None] - b[:, None], axis=-1)
    want = np.clip((2 * 0.12 - d).reshape(30, -1).max(axis=1), 0, None) * 100
    assert np.allclose(inter_robot_depth_series_cm(a, b, r, r), want)


def test_sole_series_reproduces_the_metric_summary():
    rng = np.random.default_rng(1)
    feet, sole = rng.normal(size=(40, 2, 3)), rng.normal(scale=0.02, size=(40, 2))
    s = foot_floor_depth_series_cm(feet, 0.0, 0.0, foot_z=sole)
    m = foot_floor_penetration(feet, 0.0, 0.0, foot_z=sole)
    assert np.allclose(s, np.clip(-sole, 0, None).max(axis=1) * 100)
    assert np.isclose(s.max(), m["foot_floor_penetration_max_depth_cm"]) and int((s > 0).sum()) == m["n_foot_floor_penetration_frames"]


def test_check_names_a_series_that_does_not_reproduce_the_stored_numbers():
    raw = {"overlap_cm": np.array([0.0, 1.5, 0.0]), "sole_below_floor_cm": None}
    ok = {"whole_clip": {"inter_robot_penetration": {"inter_robot_penetration_max_depth_cm": 1.5, "n_inter_robot_penetration_frames": 1}}}
    assert PS.check(raw, ok) == []
    bad = {"whole_clip": {"inter_robot_penetration": {"inter_robot_penetration_max_depth_cm": 2.0, "n_inter_robot_penetration_frames": 2}}}
    assert len(PS.check(raw, bad)) == 2
