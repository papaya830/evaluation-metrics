"""InteractionBench outputs -> ClipData.

Kinematic part: `reference.json` (`interactionbench.reference.v1`, the retargeter's output, tracks per actor of full qpos) plus the model it
targets and the import folder (`joint-motion.json`, `import-receipt.json`). Nothing is simulated, smoothed or snapped to the floor.

Frames and time: the reference samples sit at `times_ns` (the source rate, 59.94 Hz for InterHuman). The common clip is at the human's
~30 Hz, so an explicit integer stride is used (stride_for), the same rule as the other adapters; the human joints come from the SAME
import (`joint-motion.json` shares `times_ns` with the reference), strided the same way, so robot frame i and human frame i are the same instant.
Actors: the two actor ids of the reference, in sorted order, become robot 1 and robot 2 (and human 1 and 2); the mapping is recorded.
Robot positions are MuJoCo FK (body origins) of the qpos on the model that was targeted; qpos is stored as is (base xyz, wxyz, joints in MJCF order).
The human joints are the 22 SMPL body joints of `joint-motion.json` in the SMPL order, world Z up, metres, in the same world as the robots.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from ..schema import ClipData
from . import fk
from .common import AdapterError, stride_for, stride_indices

REFERENCE_SCHEMA = "interactionbench.reference.v1"
JOINT_MOTION_SCHEMA = "interactionbench.joint-motion.v1"
SMPL22 = ("pelvis", "left_hip", "right_hip", "spine1", "left_knee", "right_knee", "spine2", "left_ankle", "right_ankle", "spine3",
          "left_foot", "right_foot", "neck", "left_collar", "right_collar", "head", "left_shoulder", "right_shoulder",
          "left_elbow", "right_elbow", "left_wrist", "right_wrist")
STAND_IN_MARK = "stand-in"   # the receipt's addon name says "STAND-IN: ..." when the Blender step was replaced


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _read_json(path, what: str) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise AdapterError(f"cannot read {what} {path}: {e}") from e
    if not isinstance(d, dict):
        raise AdapterError(f"{what} {path}: expected a JSON object")
    return d


def read_reference(path) -> dict:
    """Validated reference: {'times_ns': int array, 'actors': {id: qpos (T, nq)}, 'provenance': dict}. Exactly two actors."""
    d = _read_json(path, "reference")
    if d.get("schema") != REFERENCE_SCHEMA:
        raise AdapterError(f"{path}: schema {d.get('schema')!r}, expected {REFERENCE_SCHEMA!r}")
    times = np.asarray(d.get("times_ns"), dtype=np.int64)
    if times.ndim != 1 or len(times) < 2 or np.any(np.diff(times) <= 0):
        raise AdapterError(f"{path}: times_ns must be a strictly increasing list of at least 2 integers")
    actors = d.get("actors")
    if not isinstance(actors, dict) or len(actors) != 2:
        raise AdapterError(f"{path}: expected exactly two actors, got {None if not isinstance(actors, dict) else sorted(actors)}")
    out = {}
    for a in sorted(actors):
        q = np.asarray(actors[a].get("qpos"), dtype=np.float64)
        if q.ndim != 2 or q.shape[0] != len(times) or not np.isfinite(q).all():
            raise AdapterError(f"{path}: actor {a!r} qpos must be finite with {len(times)} rows, got {q.shape}")
        out[a] = q
    return {"times_ns": times, "actors": out, "provenance": d.get("provenance") or {}}


def read_human(import_dir, actor_ids, times_ns) -> dict:
    """The 22 SMPL joints of each actor from joint-motion.json: {id: (T,22,3)}. Times must equal the reference's."""
    d = _read_json(Path(import_dir) / "joint-motion.json", "joint motion")
    if d.get("schema") != JOINT_MOTION_SCHEMA:
        raise AdapterError(f"joint-motion.json: schema {d.get('schema')!r}, expected {JOINT_MOTION_SCHEMA!r}")
    if not np.array_equal(np.asarray(d.get("times_ns"), dtype=np.int64), times_ns):
        raise AdapterError("joint-motion.json times_ns differ from the reference's: the two do not describe the same frames")
    got = d.get("actors") or {}
    if sorted(got) != sorted(actor_ids):
        raise AdapterError(f"joint-motion.json actors {sorted(got)} differ from the reference's {sorted(actor_ids)}")
    out = {}
    for a in actor_ids:
        if tuple(got[a].get("joints", ())) != SMPL22:
            raise AdapterError(f"joint-motion.json: actor {a!r} joints are not the 22 SMPL body joints in SMPL order")
        p = np.asarray(got[a]["positions"], dtype=np.float64)
        if p.shape != (len(times_ns), 22, 3) or not np.isfinite(p).all():
            raise AdapterError(f"joint-motion.json: actor {a!r} positions have shape {p.shape}")
        out[a] = p
    return out


def read_receipt(import_dir) -> dict:
    """What the import receipt says about the extraction step; `stand_in` is True when the Blender step was replaced."""
    path = Path(import_dir) / "import-receipt.json"
    r = _read_json(path, "import receipt")
    addon = r.get("addon") or {}
    name = str(addon.get("name", addon.get("module", "")))
    return {"path": str(path), "sha256": sha256_file(path), "addon": addon, "blender": r.get("blender"), "source": r.get("source"),
            "stand_in": STAND_IN_MARK in name.lower() or STAND_IN_MARK in json.dumps(r.get("blender") or {}).lower()}


def _link_positions(model, q, cfg):
    base = tuple(cfg.emit_links) or fk.body_names(model)
    return fk.fk_links(model, q, base, dict(cfg.body_aliases), dict(cfg.derived_links))


def convert_reference(reference, model_xml, import_dir, cfg, *, clip_id, method, human_fps: float = 30.0) -> ClipData:
    """reference.json -> ClipData(source='reference'). See the module docstring."""
    ref = read_reference(reference)
    ids = sorted(ref["actors"])
    times = ref["times_ns"]
    steps = np.diff(times)
    if steps.max() - steps.min() > 2:
        raise AdapterError(f"reference times_ns are not evenly spaced (steps {steps.min()}..{steps.max()} ns)")
    fps = 1e9 / float(np.median(steps))
    st = stride_for(fps, human_fps)
    idx = stride_indices(len(times), st["stride"])
    human = read_human(import_dir, ids, times)
    model = fk.load_model(str(model_xml))
    q = {a: ref["actors"][a][idx] for a in ids}
    pos, names = zip(*[_link_positions(model, q[a], cfg) for a in ids])
    sole = [fk.foot_sole_z(model, q[a], cfg.foot_links) for a in ids] if cfg.foot_links else [None, None]
    receipt = read_receipt(import_dir)
    prov = {
        "adapter": "evalkit.adapters.ib.convert_reference", "kind": "kinematic reference",
        "reference": {"path": str(reference), "sha256": sha256_file(reference), "provenance": ref["provenance"]},
        "model": {"path": str(model_xml), "sha256": sha256_file(model_xml)},
        "import": {"dir": str(import_dir), "joint_motion_sha256": sha256_file(Path(import_dir) / "joint-motion.json"),
                   "receipt_sha256": receipt["sha256"], "addon": receipt["addon"], "blender": receipt["blender"]},
        "smplx_stand_in": receipt["stand_in"],
        "smplx_stand_in_note": ("the import used the python smplx package in place of the SMPL-X Blender add-on (see the receipt)"
                                if receipt["stand_in"] else None),
        "actor_map": {"robot1": ids[0], "robot2": ids[1], "human1": ids[0], "human2": ids[1]},
        "robot_fps_native": fps, "robot_frames_native": int(len(times)), **st,
        "resample": f"stride {st['stride']}: output frame i = native frame i*{st['stride']}" if st["stride"] > 1 else "none",
        "robot_frames_used": {"first": int(idx[0]), "last": int(idx[-1]), "n": int(len(idx))},
        "frame0_mapping": "robot and human come from the same import and share times_ns: output frame i is the same instant for both",
        "human_fps_declared": human_fps, "human_source": {"file": "joint-motion.json", "joints": list(SMPL22)},
        "fk": "mujoco mj_kinematics, body origins (xpos)",
        "link_names_source": "config emit_links" if cfg.emit_links else "all MJCF bodies except the helper bodies",
        "derived_links": {k: {"parent": v["parent"], "offset_m": list(v["offset_m"])} for k, v in cfg.derived_links.items()},
        "sole_z": ("per frame: lowest collision-sphere bottom of each foot body" if sole[0] is not None else None),
        "floor_height_m": 0.0, "floor_snap": "none", "smoothing": "none",
        "warnings": [],
    }
    return ClipData(fps=st["output_fps"], link_names=names[0], pos_r1=pos[0], pos_r2=pos[1], sole_z_r1=sole[0], sole_z_r2=sole[1],
                    qpos_r1=q[ids[0]], qpos_r2=q[ids[1]], pos_h1=human[ids[0]][idx], pos_h2=human[ids[1]][idx],
                    clip_id=str(clip_id), method=method, robot=cfg.robot, source="reference", provenance=json.dumps(prov))


def report_lines(clip) -> list:
    """Plain-text lines for the top of a report: which InteractionBench run this is, its hashes, and the stand-in warning. [] for other clips."""
    prov = json.loads(clip.provenance) if clip.provenance else {}
    if not str(prov.get("adapter", "")).startswith("evalkit.adapters.ib"):
        return []
    ident = ((prov.get("reference") or {}).get("provenance") or {}).get("retargeter", {}).get("identity", {})
    sha = lambda h: (h or "")[:16]
    out = [f"INTERACTIONBENCH RUN {clip.clip_id}/{clip.method}: {prov['kind']}; retargeter {ident.get('name', '?')} "
           f"({(ident.get('distribution') or {}).get('name', '?')} {(ident.get('distribution') or {}).get('version', '?')})"
           + (f"; outcome run id {prov['outcome']['run_id']}" if prov.get("outcome") else ""),
           f"  sha256: reference {sha(prov['reference']['sha256'])}, model {sha(prov['model']['sha256'])}, "
           f"joint-motion {sha(prov['import']['joint_motion_sha256'])}, import receipt {sha(prov['import']['receipt_sha256'])}"
           + (f", outcome database {sha(prov['outcome']['sha256'])}" if prov.get("outcome") else "")]
    if prov.get("smplx_stand_in"):
        out.append("  WARNING SMPL-X STAND-IN: " + prov["smplx_stand_in_note"] + ". Not the licensed Blender add-on; results are provisional until redone with it.")
    return out
