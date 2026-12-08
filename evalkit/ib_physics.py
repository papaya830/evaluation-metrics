"""Physics section from an InteractionBench outcome (`run.sqlite3`): fall time, tracking error, contact force, and the interaction metrics
measured on the SIMULATED robots, with every value that is measured after a fall marked. Nothing is simulated here; the outcome is read.

Pieces:
  * physics_clip(): the outcome's sampled configurations, one per kept reference frame (nearest sampled tick), forward kinematics on the same
    model as the kinematic clip -> ClipData(source="physics_output", root_pinned=False). The root is NOT pinned in these runs, so the fall and
    global tracking metrics are real (the stored PD runs of v1.metrics pinned it).
  * falls: three rules, each labelled. A: pelvis below 0.45 m for at least 0.2 s (the rule InteractionBench's own docs use for these trials,
    docs/scope.md "Validation envelope"; the time is the start of that low stretch). B: a pelvis or torso contact with the floor with force > 0.01 N (same docs).
    C: evalkit's PDF rule (physics.fall_check: height error > 0.25 m or root rotation error > 0.8 rad), at clip frame resolution.
    The fall time used beside the interaction metrics is rule A (None when the robot never falls by A).
  * a value is "after a fall" when its frames are at or after the first fall time of EITHER robot (mutual fall, PDF 5.2).
"""
from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import numpy as np

from .adapters import fk
from .adapters.common import AdapterError
from .adapters.ib import read_reference, sha256_file
from .adapters.ib_outcome import read_outcome
from .keypoints import AWD_ROLES, human_keypoints, robot_keypoints
from .metrics import physics as P
from .metrics.interaction import awd
from .scenarios.scenario import min_distance, pair_distance_series
from .schema import ClipData

FALL_Z_M, FALL_MIN_S, TORSO_FORCE_N = 0.45, 0.2, 0.01
RULE_A = f"pelvis below {FALL_Z_M} m for at least {FALL_MIN_S} s (the rule InteractionBench's docs use; time = start of that stretch)"
RULE_B = f"pelvis or torso touching the floor with a contact force above {TORSO_FORCE_N} N (same docs)"
RULE_C = f"PDF 3.4 (evalkit): anchor or end-effector height error above {P.FALL_Z_M} m, or root rotation error above {P.FALL_ROT_RAD} rad"
EE_LINKS = ("left_ankle_roll_link", "right_ankle_roll_link", "left_wrist_yaw_link", "right_wrist_yaw_link")
NOT_AVAILABLE = {
    "contact_force_profile": "needs a human force reference (force plate or ground-reaction data); these InterHuman clips have none",
    "terrain_adaptation": "needs uneven terrain; these clips were captured and replayed on flat ground",
    "object_displacement_error": "needs a manipulated object with a reference pose; these clips have no objects",
}


def _head(clip: ClipData, k: int) -> ClipData:
    """The first k frames of a clip (arrays only; metadata unchanged)."""
    fields = {}
    for f in dataclasses.fields(clip):
        v = getattr(clip, f.name)
        if isinstance(v, np.ndarray) and v.ndim >= 1 and v.shape[0] == clip.n_frames:
            fields[f.name] = v[:k]
    return dataclasses.replace(clip, **fields)


def physics_clip(ref_clip: ClipData, run_dir, model_xml, cfg):
    """(sim ClipData, outcome dict, info dict). Refuses an outcome whose reference is not the one the kinematic clip was made from."""
    prov = json.loads(ref_clip.provenance)
    ids = [prov["actor_map"]["robot1"], prov["actor_map"]["robot2"]]
    run_dir = Path(run_dir)
    if not (run_dir / "reference.json").is_file():
        raise AdapterError(f"{run_dir}: the outcome folder has no reference.json to check against")
    ref_sha = sha256_file(run_dir / "reference.json")
    if ref_sha != prov["reference"]["sha256"]:
        raise AdapterError(f"{run_dir}: its reference.json ({ref_sha[:16]}) is not the reference of this clip ({prov['reference']['sha256'][:16]})")
    out = read_outcome(run_dir, ids)
    ref = read_reference(run_dir / "reference.json")
    idx = np.arange(0, len(ref["times_ns"]), prov["stride"])
    if len(idx) != ref_clip.n_frames:
        raise AdapterError(f"the outcome's reference gives {len(idx)} kept frames, the clip has {ref_clip.n_frames}")
    t_keep = ref["times_ns"][idx] / 1e9
    st = out["sample_time_s"]
    sel = np.abs(st[None, :] - t_keep[:, None]).argmin(axis=1)
    err_ms = float(np.abs(st[sel] - t_keep).max() * 1000)
    model = fk.load_model(str(model_xml))
    names_base = tuple(cfg.emit_links) or fk.body_names(model)
    q = [out["sample_configuration"][sel, k] for k in (0, 1)]
    pos = [fk.fk_links(model, qk, names_base, dict(cfg.body_aliases), dict(cfg.derived_links))[0] for qk in q]
    sole = [fk.foot_sole_z(model, qk, cfg.foot_links) for qk in q] if cfg.foot_links else [None, None]
    tick = out["sample_ticks"][sel]
    rr = out["robot_robot_force"][tick]                                                # net force of the other robot on each robot, N
    sim_prov = {"adapter": "evalkit.ib_physics.physics_clip", "kind": "physics output", "run_id": out["run_id"], "outcome_dir": str(run_dir),
                "database_sha256": out["database_sha256"], "reference_sha256": ref_sha, "sample_rule": "nearest sampled tick to each kept reference frame",
                "max_sample_time_error_ms": err_ms}
    sim = ClipData(fps=ref_clip.fps, link_names=ref_clip.link_names, pos_r1=pos[0], pos_r2=pos[1], sole_z_r1=sole[0], sole_z_r2=sole[1],
                   qpos_r1=q[0], qpos_r2=q[1], pos_h1=ref_clip.pos_h1, pos_h2=ref_clip.pos_h2, contact_forces=rr,
                   clip_id=ref_clip.clip_id, method=ref_clip.method, robot=ref_clip.robot, source="physics_output", root_pinned=False,
                   provenance=json.dumps(sim_prov))
    return sim, out, {"max_sample_time_error_ms": err_ms, "ids": ids, "sample_index": sel}


# ------------------------------------------------------------------------------------------------------------------ falls
def fall_rule_a(t, pelvis_z, dt) -> float | None:
    """Start time of the first stretch with the pelvis below FALL_Z_M lasting at least FALL_MIN_S; None if there is none."""
    low = np.asarray(pelvis_z) < FALL_Z_M
    i = 0
    while i < len(t):
        if low[i]:
            j = i
            while j < len(t) and low[j]:
                j += 1
            if t[j - 1] - t[i] + dt >= FALL_MIN_S - 1e-9:
                return float(t[i])
            i = j
        else:
            i += 1
    return None


def falls(ref_clip, sim_clip, out) -> dict:
    dt = out["timestep_ns"] / 1e9
    res = {}
    for k, key in enumerate(("robot1", "robot2")):
        a = fall_rule_a(out["sample_time_s"], out["sample_pelvis"][:, k, 2], dt)
        hit = np.nonzero(out["torso_floor_force"][:, k] > TORSO_FORCE_N)[0]
        c = P.fall_check(ref_clip, sim_clip, k + 1, "pelvis", [n for n in EE_LINKS if n in ref_clip.link_names])
        res[key] = {"fell": a is not None, "time_s": a, "rule": RULE_A,
                    "torso_floor_contact_time_s": (float(out["tick_time_s"][hit[0]]) if len(hit) else None), "torso_floor_rule": RULE_B,
                    "pdf_rule_first_frame": c["first_fall_frame"], "pdf_rule_time_s": (None if c["first_fall_frame"] is None else c["first_fall_frame"] / ref_clip.fps),
                    "pdf_rule": RULE_C,
                    "lowest_pelvis_m": float(out["sample_pelvis"][:, k, 2].min()),
                    "pelvis_m_first_second": {f"{x:.1f}s": float(np.interp(x, out["sample_time_s"], out["sample_pelvis"][:, k, 2])) for x in np.arange(0, 1.01, 0.1)}}
    times = [r["time_s"] for r in res.values() if r["time_s"] is not None]
    res["first_fall_time_s"] = min(times) if times else None
    res["first_fall_frame"] = None if not times else int(math.ceil(min(times) * ref_clip.fps - 1e-9))
    res["note"] = "a value is marked 'after a fall' when its frames are at or after the first fall of either robot"
    return res


# ------------------------------------------------------------------------------------------------------------ interaction
def headline_gap_cm(clip: ClipData, scn, cfg, ratio):
    """Per-frame hand gap (cm) of the scenario's headline definition for the ROBOTS: hug = closest of the four wrist-link pairs,
    otherwise the scenario's contact pair(s). Same construction as runner.run_clip / tools/export_gap_curves.py."""
    if scn.name == "hug":
        a, b = (clip.link_names.index(cfg.keypoints[k]) for k in ("left_wrist", "right_wrist"))
        d = np.stack([np.linalg.norm(clip.pos_r1[:, i] - clip.pos_r2[:, j], axis=-1) for i in (a, b) for j in (a, b)])
        return d.min(0) * 100.0
    r1 = robot_keypoints(clip.pos_r1, clip.link_names, cfg.keypoints, cfg.hand_offset_m)
    r2 = robot_keypoints(clip.pos_r2, clip.link_names, cfg.keypoints, cfg.hand_offset_m)
    d = min_distance(pair_distance_series(scn.contact_pairs, r1, r2, scn.torso_depth_m, scn.torso_margin_m, depth_scale=ratio))
    return np.asarray(d) * 100.0


def _mean(x):
    return float(np.mean(x)) if len(x) else None


def interaction_block(ref_clip, sim_clip, fall, kin_result, scn, cfg, ratio) -> dict:
    fps, n = ref_clip.fps, ref_clip.n_frames
    mask = np.zeros(n, dtype=bool)
    for a, b in (kin_result.get("scenario") or {}).get("windows") or []:
        mask[a:min(b, n)] = True
    t = np.arange(n) / fps
    ft = fall["first_fall_time_s"]
    after = np.zeros(n, dtype=bool) if ft is None else t >= ft - 1e-9
    g_ref, g_sim = headline_gap_cm(ref_clip, scn, cfg, ratio), headline_gap_cm(sim_clip, scn, cfg, ratio)
    w_after, w_before = mask & after, mask & ~after
    ok = lambda res: {k: bool(v.get("success")) for k, v in ((res.get("in_window") or {}).get("success") or {}).items() if isinstance(v, dict)}
    return {
        "window_frames": int(mask.sum()), "window_frames_after_first_fall": int(w_after.sum()), "window_frames_before_first_fall": int(w_before.sum()),
        "first_fall_time_s": ft,
        "hand_gap_cm": {"definition": ("closest of the four wrist-link pairs" if scn.name == "hug" else "the scenario's contact pair") + " (robot link origins)",
                        "kinematic_reference_window_mean": _mean(g_ref[mask]),
                        "physics_window_mean": _mean(g_sim[mask]), "physics_window_mean_before_fall": _mean(g_sim[w_before]),
                        "physics_window_mean_after_fall": _mean(g_sim[w_after]),
                        "measured_after_a_fall": bool(w_after.any()),
                        "mark": (None if not w_after.any() else
                                 f"AFTER A FALL: {int(w_after.sum())} of {int(mask.sum())} window frames are at or after the first fall ({ft:.3f} s)")},
        "success": {"kinematic_reference": ok(kin_result),
                    "physics": {"status": "not_available", "reason": "the success detectors run through run_clip, which estimates the robot's height from head and feet; "
                                                                      "that is undefined once a robot lies on the floor (the height would be zero or negative)"},
                    "mark": None},
        "series_cm": {"kinematic_reference": [round(float(x), 3) for x in g_ref], "physics": [round(float(x), 3) for x in g_sim]},
    }


# ------------------------------------------------------------------------------------------------------------------ tracking
def tracking_block(ref_clip, sim_clip, fall, cfg) -> dict:
    n, names = ref_clip.n_frames, list(ref_clip.link_names)
    anchor = names.index("pelvis")
    ff = fall["first_fall_frame"]

    def over(k):
        rc, sc = _head(ref_clip, k), _head(sim_clip, k)
        out = {}
        for i in (1, 2):
            ps, pr = getattr(sc, f"pos_r{i}"), getattr(rc, f"pos_r{i}")
            qs, qr = getattr(sc, f"qpos_r{i}"), getattr(rc, f"qpos_r{i}")
            out[f"robot{i}"] = {
                "mpjpe_m": P.mpjpe(ps, pr)["mpjpe_m"],
                "local_position_error_m": P.local_tracking_error(ps, pr, qs[:, 3:7], qr[:, 3:7], anchor)["local_position_error_m"],
                **{k_: v for k_, v in P.global_tracking_error(rc, sc, i).items() if k_ != "root_pinned"},
                "joint_angle_rms_rad": float(np.sqrt(np.mean((qs[:, 7:] - qr[:, 7:]) ** 2))),
                "large_angle_ratio": P.large_angle_ratio(sc, i)["large_angle_ratio"]}
        return out
    block = {"frames_all": n, "all_frames": over(n),
             "definition": "sim = outcome configuration at the kept frames, ref = the kinematic reference, link positions by FK on the same model; "
                           "mpjpe: mean joint-position error; local: pelvis-centred, yaw-aligned (PDF 3.2 position part); global: root position and yaw (PDF 3.3); "
                           "joint angle RMS: all 29 joints, sim vs reference qpos"}
    if ff is None:
        block["all_frames_after_a_fall"] = "no fall by rule A: every frame counts as before a fall"
    elif ff >= 2:
        block["frames_before_first_fall"] = int(ff)
        block["before_first_fall"] = over(ff)
        block["all_frames_after_a_fall"] = f"AFTER A FALL for frames {ff}..{n - 1} ({n - ff} of {n} frames): the 'all_frames' numbers include them"
    else:
        block["before_first_fall"] = {"status": "not_available", "reason": f"the first fall is at frame {ff}: fewer than two frames before it"}
        block["all_frames_after_a_fall"] = f"AFTER A FALL for frames {ff}..{n - 1}: every number here was measured after a fall"
    # AWD on the physics output (human unscaled in the PDF variant, scaled in the primary one), same keypoints as the kinematic runs
    h1, h2 = human_keypoints(ref_clip.pos_h1), human_keypoints(ref_clip.pos_h2)
    k = lambda d: np.stack([d[r] for r in AWD_ROLES], 1)
    rk = lambda c: (k(robot_keypoints(c.pos_r1, c.link_names, cfg.keypoints)), k(robot_keypoints(c.pos_r2, c.link_names, cfg.keypoints)))
    (a1, a2), (b1, b2) = rk(sim_clip), rk(ref_clip)
    block["awd_m"] = {"physics_awd_full": awd(a1, a2, k(h1), k(h2), 1.0)["awd_full_m"], "kinematic_awd_full": awd(b1, b2, k(h1), k(h2), 1.0)["awd_full_m"],
                      "note": "PDF 4.2 full-matrix variant, human unscaled, all frames (includes frames after a fall when there is one)"}
    return block


# ---------------------------------------------------------------------------------------------------------- contact force
def contact_block(out, fall) -> dict:
    t, ft = out["tick_time_s"], fall["first_fall_time_s"]
    floor, rr = out["floor_force"], out["robot_robot_force"]
    before = np.ones(len(t), dtype=bool) if ft is None else t < ft
    res = {"observation": (out.get("simulation_capabilities") or {}).get("contact_observation"),
           "definition": "per tick, the vector sum of the contact forces acting on a robot's bodies (N, world frame); floor = contacts with `world`; "
                         "robot-robot = contacts with the other robot. Contacts of tick t are those resolved in the interval that ends at t."}
    for k, key in enumerate(("robot1", "robot2")):
        mag = np.linalg.norm(floor[:, k], axis=1)
        res[key] = {"floor_force_peak_n": float(mag.max()), "floor_force_peak_time_s": float(t[mag.argmax()]),
                    "floor_vertical_mean_before_fall_n": _mean(floor[before, k, 2]),
                    "floor_vertical_mean_after_fall_n": (None if ft is None else _mean(floor[~before, k, 2])),
                    "ticks_with_floor_contact": int((mag > 0).sum()), "ticks": int(len(t)),
                    "robot_robot_force_peak_n": float(np.linalg.norm(rr[:, k], axis=1).max())}
    n_rr = int((np.linalg.norm(rr, axis=2).max(axis=1) > 0).sum())
    res["robot_robot"] = {"ticks_with_contact": n_rr,
                          "contact_force_symmetry": ({"status": "not_available", "reason": "no robot-robot contact in this run"} if n_rr == 0 else
                                                     {"status": "not_computed", "reason": "robot-robot contact exists; the symmetry definition is not implemented in this adapter yet"})}
    res["after_a_fall"] = (None if ft is None else f"floor forces from {ft:.3f} s on are measured after a fall (see the before/after means)")
    res["joint_effort"] = {"clamped_fraction": out["effort"]["clamped_fraction"], "peak_measured_nm": out["effort"]["peak_measured_nm"],
                           "definition": "share of joint-ticks where the accepted effort differs from the requested one (the simulation clamped it); peak |measured actuator effort|"}
    return res


# ------------------------------------------------------------------------------------------------------------------- block
def physics_block(ref_clip, run_dir, model_xml, cfg, scn, kin_result) -> dict:
    sim, out, info = physics_clip(ref_clip, run_dir, model_xml, cfg)
    ratio = kin_result["meta"]["height_ratio_robot_over_human"]
    fall = falls(ref_clip, sim, out)
    ref_prov = json.loads(ref_clip.provenance)
    ctl = out["controller"] or {}
    return {
        "source": {"run_id": out["run_id"], "outcome_dir": out["dir"], "database_sha256": out["database_sha256"], "setup_sha256": out["setup_sha256"],
                   "reference_sha256": ref_prov["reference"]["sha256"], "model_sha256": ref_prov["model"]["sha256"],
                   "retargeter": retargeter_id(ref_clip), "controller": ctl.get("name"), "controller_settings": ctl.get("settings"), "status": out["status"], "schema": out["schema"],
                   "ticks": out["n_ticks"], "timestep_ns": out["timestep_ns"], "duration_s": out["duration_s"],
                   "kept_frames": ref_clip.n_frames, "max_sample_time_error_ms": info["max_sample_time_error_ms"],
                   "smplx_stand_in": ref_prov["smplx_stand_in"], "root_pinned": False},
        "fall": fall,
        "interaction": interaction_block(ref_clip, sim, fall, kin_result, scn, cfg, ratio),
        "tracking": tracking_block(ref_clip, sim, fall, cfg),
        "contact_force": contact_block(out, fall),
        "not_available": {k: {"status": "not_available", "reason": v} for k, v in NOT_AVAILABLE.items()},
    }


def retargeter_id(clip: ClipData):
    """The retargeter's own name from the reference's saved provenance (e.g. 'gmr', 'omni'); None if it is not recorded."""
    prov = json.loads(clip.provenance)
    return (((prov.get("reference") or {}).get("provenance") or {}).get("retargeter") or {}).get("identity", {}).get("name")


def attach_outcomes(runs, clips, outcomes, cfg_for, scn_for) -> int:
    """Set result['physics_ib'][controller] on every run whose clip the outcome belongs to. outcomes: [(run folder, model xml)].
    An outcome belongs to the clip whose reference.json it carries (sha256 of the file), so several retargeters and several controllers of one
    clip go into one report. The key is the controller's name from the outcome's own manifest ('pd', 'yahmp', ...); two outcomes with the same
    controller for one clip are refused. cfg_for(profile) / scn_for(clip_id): the robot config of the run's keypoint profile and the scenario."""
    n = 0
    for run_dir, model_xml in outcomes:
        sha = sha256_file(Path(run_dir) / "reference.json")
        owners = [c for c in clips if json.loads(c.provenance)["reference"]["sha256"] == sha]
        if not owners:
            raise AdapterError(f"{run_dir}: its reference.json matches none of the clips given to the report")
        for clip in owners:
            blocks = {}
            for r in runs:
                if str(r.clip_id) != str(clip.clip_id) or r.variant != clip.method:
                    continue
                if r.profile not in blocks:
                    blocks[r.profile] = physics_block(clip, run_dir, model_xml, cfg_for(r.profile), scn_for(str(clip.clip_id)), r.result)
                ctl = blocks[r.profile]["source"]["controller"] or "unknown"
                have = r.result.setdefault("physics_ib", {})
                if ctl in have:
                    raise AdapterError(f"clip {clip.clip_id} {clip.method}: two outcomes with the controller {ctl!r}")
                have[ctl] = blocks[r.profile]
                n += 1
    return n


# ------------------------------------------------------------------------------------------------------------------- text
def _f(x, nd=3, unit=""):
    return "n/a" if x is None else f"{x:.{nd}f}{unit}"


def physics_text(runs) -> str:
    seen, out = set(), []
    for r in runs:
        blocks = (r.result or {}).get("physics_ib") or {}
        for b in ([] if (r.clip_id, r.variant) in seen else blocks.values()):
            out.append(_physics_one(r, b))
        seen.add((r.clip_id, r.variant))
    return "\n".join(out)


def _physics_one(r, b) -> str:
    out = []
    s, fl, it, tr, cf = b["source"], b["fall"], b["interaction"], b["tracking"], b["contact_force"]
    ft = fl["first_fall_time_s"]
    out += ["=" * 110, f"PHYSICS  (InteractionBench outcome, read from run.sqlite3)   clip {r.clip_id}  {r.variant}  retargeter {s['retargeter']}  controller {s['controller']}", "=" * 110,
            f"run id {s['run_id']}; controller {s['controller']} {s['controller_settings']}; status {s['status']}; {s['ticks']} ticks of {s['timestep_ns'] / 1e6:g} ms "
            f"({s['duration_s']:.2f} s); root NOT pinned; frames kept {s['kept_frames']} (nearest sampled tick, max time error {s['max_sample_time_error_ms']:.2f} ms)",
            f"sha256: reference {s['reference_sha256'][:16]}, model {s['model_sha256'][:16]}, outcome database {s['database_sha256'][:16]}, setup {str(s['setup_sha256'])[:16]}"]
    if s["smplx_stand_in"]:
        out.append("WARNING SMPL-X STAND-IN: the human the retargeter used came from the python smplx package, not the Blender add-on; provisional.")
    out += ["", "FALL", f"  rule A (headline): {RULE_A}", f"  rule B: {RULE_B}", f"  rule C: {RULE_C}"]
    for key in ("robot1", "robot2"):
        f = fl[key]
        out.append(f"  {key}: fell {'at ' + _f(f['time_s'], 3, ' s') if f['fell'] else 'never (rule A)'} | torso/pelvis on floor from {_f(f['torso_floor_contact_time_s'], 3, ' s')} | "
                   f"rule C at {_f(f['pdf_rule_time_s'], 3, ' s')} | lowest pelvis {f['lowest_pelvis_m']:.3f} m")
        out.append("     pelvis height (m) at 0.0 .. 1.0 s: " + " ".join(f"{v:.2f}" for v in f["pelvis_m_first_second"].values()))
    out.append(f"  first fall (either robot): {_f(ft, 3, ' s')}" + ("" if ft is None else f" = frame {fl['first_fall_frame']} of {s['kept_frames']}"))
    g = it["hand_gap_cm"]
    out += ["", f"INTERACTION METRICS beside the fall time (first fall {_f(ft, 3, ' s')}; window {it['window_frames']} frames, {it['window_frames_after_first_fall']} of them at or after the fall)",
            f"  hand gap, {g['definition']}, window mean (cm):",
            f"     kinematic reference {_f(g['kinematic_reference_window_mean'], 1)} | physics output {_f(g['physics_window_mean'], 1)}"
            f" | before the fall {_f(g['physics_window_mean_before_fall'], 1)} | after the fall {_f(g['physics_window_mean_after_fall'], 1)}",
            f"     {g['mark'] or 'no window frame is after a fall'}",
            f"  success: kinematic reference {it['success']['kinematic_reference']} | physics output: not available: {it['success']['physics']['reason']}"]
    out += ["", "TRACKING ERROR (simulated robots against the kinematic reference)", f"  {tr['all_frames_after_a_fall'] if 'all_frames_after_a_fall' in tr else ''}",
            "  robot | frames | MPJPE m | local pos m | global pos m | global yaw rad | joint RMS rad | large-angle share"]
    for label, blk, nfr in (("all frames", tr["all_frames"], tr["frames_all"]), ("before first fall", tr.get("before_first_fall"), tr.get("frames_before_first_fall"))):
        if not isinstance(blk, dict) or "status" in blk:
            out.append(f"  {label}: not available ({(blk or {}).get('reason', 'no fall: same as all frames')})")
            continue
        for key in ("robot1", "robot2"):
            v = blk[key]
            out.append(f"  {key} {label:17s}| {nfr:6d} | {v['mpjpe_m']:.3f} | {v['local_position_error_m']:.3f} | {v['global_position_error_m']:.3f} | "
                       f"{v['global_yaw_error_rad']:.3f} | {v['joint_angle_rms_rad']:.3f} | {v['large_angle_ratio']:.3f}")
    out.append(f"  AWD (PDF full, human unscaled, all frames): physics {tr['awd_m']['physics_awd_full']:.3f} m, kinematic reference {tr['awd_m']['kinematic_awd_full']:.3f} m")
    out += ["", "CONTACT FORCE (N)", f"  {cf['definition']}"]
    for key in ("robot1", "robot2"):
        v = cf[key]
        out.append(f"  {key}: floor force peak {v['floor_force_peak_n']:.0f} at {v['floor_force_peak_time_s']:.2f} s; mean vertical {_f(v['floor_vertical_mean_before_fall_n'], 0)} before the fall, "
                   f"{_f(v['floor_vertical_mean_after_fall_n'], 0)} after; robot-robot peak {v['robot_robot_force_peak_n']:.1f}")
    rr = cf["robot_robot"]
    out += [f"  robot-robot contact: {rr['ticks_with_contact']} ticks; contact force symmetry: {rr['contact_force_symmetry']['status']} ({rr['contact_force_symmetry']['reason']})",
            f"  joint effort clamped by the simulation (share of joint-ticks): robot1 {cf['joint_effort']['clamped_fraction'][0]:.3f}, robot2 {cf['joint_effort']['clamped_fraction'][1]:.3f}"]
    if cf["after_a_fall"]:
        out.append("  " + cf["after_a_fall"])
    out += ["", "NOT AVAILABLE"] + [f"  {k}: not available: {v['reason']}" for k, v in b["not_available"].items()] + [""]
    return "\n".join(out)
