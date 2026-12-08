"""InteractionBench outcome (`run.sqlite3`, schema interactionbench.outcome.sqlite.v3) -> physics evidence. Read-only; nothing is simulated.

What is read (CONFIRMED in InteractionBench docs/evaluation.md and outcomes.py):
  table `run`  : manifest, result (status), timing, as JSON
  table `step` : one row per tick; `state` (only on sampled ticks: time_s, per actor configuration (qpos), body_poses), `contacts`
                 (every tick: body_a, body_b, point, normal, force_on_b in newtons, world frame; bodies are `<actor>/<body>`, `world`, `scene:<id>`),
                 `efforts` (requested / accepted / measured joint effort, N m).
Time of tick t is t * timestep_ns. Contacts of a tick describe the interval that ends at it (capability contact_observation: solver_step).
Force bookkeeping: force_on_b acts on body B; the opposite force acts on body A. Per actor and tick the sum of forces on its bodies is kept
split by what touches it: the floor (`world`), the other robot, or a scene object.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import numpy as np

from .common import AdapterError

OUTCOME_SCHEMA = "interactionbench.outcome.sqlite.v3"
TORSO_WORDS = ("pelvis", "torso")   # InteractionBench's own fall diagnostic: pelvis or torso touching the floor


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_outcome(run_dir, actor_ids) -> dict:
    """Everything the physics section needs from one outcome folder. `actor_ids`: the two actor ids, in robot 1 / robot 2 order."""
    run_dir = Path(run_dir)
    db_path = run_dir / "run.sqlite3"
    if not db_path.is_file():
        raise AdapterError(f"{run_dir}: no run.sqlite3")
    con = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro&immutable=1", uri=True)
    try:
        man_text, res_text = con.execute("select manifest, result from run where id = 1").fetchone()
        manifest = json.loads(man_text)
        result = json.loads(res_text) if res_text else None
        if manifest.get("schema") != OUTCOME_SCHEMA:
            raise AdapterError(f"{db_path}: schema {manifest.get('schema')!r}, expected {OUTCOME_SCHEMA!r}")
        if result is None or result.get("status") not in ("completed", "terminated"):
            raise AdapterError(f"{db_path}: the trial is not finalized as completed or terminated (status {None if result is None else result.get('status')!r})")
        dt_ns = int(manifest["timestep_ns"])
        ids = list(actor_ids)
        models = manifest.get("models") or {}
        if sorted(models) != sorted(ids):
            raise AdapterError(f"{db_path}: actors {sorted(models)} differ from the reference's {sorted(ids)}")
        rows = con.execute("select tick, state, contacts, efforts from step order by tick").fetchall()
    finally:
        con.close()
    n = len(rows)
    ticks = np.array([r[0] for r in rows], dtype=np.int64)
    if n < 2 or not np.array_equal(ticks, np.arange(n)):
        raise AdapterError(f"{db_path}: step rows are not the ticks 0..{n - 1} in order")
    floor, other, scene = (np.zeros((n, 2, 3)) for _ in range(3))
    torso_floor = np.zeros((n, 2))
    clamped = np.zeros(2); joint_ticks = np.zeros(2); peak_effort = np.zeros(2)
    s_idx, s_time, s_conf, s_pelvis = [], [], [], []
    actor_of = {a: k for k, a in enumerate(ids)}
    for i, (tick, state, contacts, efforts) in enumerate(rows):
        for c in json.loads(contacts):
            f = np.asarray(c["force_on_b"], dtype=np.float64)
            for body, sign, other_body in ((c["body_b"], 1.0, c["body_a"]), (c["body_a"], -1.0, c["body_b"])):
                owner, _, name = body.partition("/")
                if owner not in actor_of:
                    continue
                k, ofo = actor_of[owner], other_body.partition("/")[0]
                if other_body == "world":
                    floor[i, k] += sign * f
                    if any(w in name for w in TORSO_WORDS):
                        torso_floor[i, k] = max(torso_floor[i, k], float(np.linalg.norm(f)))
                elif ofo in actor_of:
                    other[i, k] += sign * f
                else:
                    scene[i, k] += sign * f
        if i > 0:
            for a, k in actor_of.items():
                for joint, e in (json.loads(efforts).get(a) or {}).items():
                    joint_ticks[k] += 1
                    if abs(e["accepted"] - e["requested"]) > 1e-9:
                        clamped[k] += 1
                    peak_effort[k] = max(peak_effort[k], abs(e["measured"]))
        if state is not None:
            s = json.loads(state)
            s_idx.append(i); s_time.append(float(s["time_s"]))
            s_conf.append([s["actors"][a]["configuration"] for a in ids])
            s_pelvis.append([s["actors"][a]["body_poses"]["pelvis"][:3] for a in ids])
    if len(s_idx) < 2:
        raise AdapterError(f"{db_path}: fewer than two sampled states")
    return {
        "run_id": manifest.get("run_id"), "dir": str(run_dir), "database_sha256": _sha(db_path), "schema": manifest["schema"],
        "status": result["status"], "timestep_ns": dt_ns, "n_ticks": n, "duration_s": float((n - 1) * dt_ns / 1e9),
        "setup_sha256": manifest.get("setup_sha256"), "reference_sha256_manifest": manifest.get("reference_sha256"),
        "controller": (manifest.get("setup") or {}).get("controller"), "simulation_capabilities": (manifest.get("simulation") or {}).get("capabilities"),
        "interactionbench_version": manifest.get("interactionbench_version"),
        "tick_time_s": ticks * dt_ns / 1e9, "floor_force": floor, "robot_robot_force": other, "scene_force": scene, "torso_floor_force": torso_floor,
        "effort": {"clamped_fraction": (clamped / np.maximum(joint_ticks, 1)).tolist(), "peak_measured_nm": peak_effort.tolist()},
        "sample_ticks": np.array(s_idx), "sample_time_s": np.array(s_time), "sample_configuration": np.array(s_conf), "sample_pelvis": np.array(s_pelvis),
    }
