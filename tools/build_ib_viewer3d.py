"""Build the embedded Brian viewer (Godot web, single-threaded) with SEVERAL replays baked in: for each run of the manifest (clip x retargeter) his kinematic
reference and one replay per outcome (controller).

Replays (replay.v1 JSON, names <clip>_<method>_kinematic and <clip>_<method>_<controller>, method = ib_<retargeter>) are written at the page's frames: the reference's every `stride`-th sample
(stride from the reference rate and the human's ~30 Hz, as the adapter does), the physics run at the sampled tick nearest to each of those times.
Reference poses are MuJoCo forward kinematics of its qpos; physics poses are the outcome's own `body_poses`. Tick i = page frame i, time_s = i / fps.
The page picks one with <iframe src="viewer3d/index.html?replay=NAME">. Everything goes to <out> (must not exist); nothing is written into either repo.
Needs (not installed by this tool): a Python with mujoco, trimesh, scipy, numpy; Godot 4.4.1 and its single-threaded web templates; InteractionBench checked out.
Usage: <venv>/bin/python tools/build_ib_viewer3d.py --godot GODOT --templates-home DIR --ib-repo DIR --manifest ib_runs/manifest.json --out site/ib_viewer3d
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THIRD = ROOT / "third_party" / "ib_viewer"
HUMAN_FPS = 30.0
PRESET = """[preset.0]
name="Web"
platform="Web"
runnable=true
export_filter="all_resources"
include_filter="*.json,*.bin"
export_path="{out}/index.html"

[preset.0.options]
variant/extensions_support=false
variant/thread_support=false
vram_texture_compression/for_desktop=true
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
"""


def mesh_bodies(model, group: int):
    import mujoco
    ids = sorted({int(model.geom_bodyid[g]) for g in range(model.ngeom) if model.geom_bodyid[g] != 0 and model.geom_group[g] == group
                  and model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH})
    return ids, [model.body(b).name for b in ids]


def kept_times(reference: Path):
    """(times_ns of the kept frames, page fps, stride, actor ids): every `stride`-th sample of the reference, stride from its rate and the human's ~30 Hz."""
    import numpy as np
    ref = json.loads(reference.read_text())
    times = np.asarray(ref["times_ns"], dtype=np.int64)
    fps_native = 1e9 / float(np.median(np.diff(times)))
    stride = max(1, int(round(fps_native / HUMAN_FPS)))
    if abs(fps_native / stride - HUMAN_FPS) / HUMAN_FPS > 0.01:
        raise SystemExit(f"cannot match {fps_native} fps to {HUMAN_FPS} fps with an integer stride")
    idx = np.arange(0, len(times), stride)
    return ref, idx, times[idx], fps_native / stride, stride


def reference_frames(ref, idx, fps, model, ids, names):
    import mujoco
    actors = sorted(ref["actors"])
    data = mujoco.MjData(model)
    frames = []
    for i, k in enumerate(idx):
        poses = {}
        for j, a in enumerate(actors):
            data.qpos[:] = ref["actors"][a]["qpos"][k]
            mujoco.mj_kinematics(model, data)
            poses[f"r{j + 1}"] = {"body_poses": {n: [*map(float, data.xpos[b]), *map(float, data.xquat[b])] for n, b in zip(names, ids)}}
        frames.append({"tick": i, "time_s": i / fps, "actors": poses})
    return frames


def outcome_frames(outcome: Path, t_keep, fps, actors, names):
    """The outcome's own body_poses at the sampled tick nearest to each kept time."""
    import numpy as np
    con = sqlite3.connect(f"file:{(outcome / 'run.sqlite3').resolve()}?mode=ro&immutable=1", uri=True)
    dt = int(json.loads(con.execute("select manifest from run").fetchone()[0])["timestep_ns"])
    rows = con.execute("select tick, state from step where state is not null order by tick").fetchall()
    con.close()
    st_t = np.array([r[0] * dt for r in rows], dtype=np.int64)
    frames = []
    for i, t in enumerate(t_keep):
        s = json.loads(rows[int(np.abs(st_t - t).argmin())][1])
        frames.append({"tick": i, "time_s": i / fps, "actors": {f"r{m + 1}": {"body_poses": {n: s["actors"][a]["body_poses"][n] for n in names}} for m, a in enumerate(actors)}})
    return frames


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True, help="ib_runs/manifest.json (see tools/ib_manifest.py)")
    ap.add_argument("--mesh-group", type=int, default=2, help="MJCF geom group that holds the visual meshes (the mjlab G1: 2)")
    ap.add_argument("--godot", required=True)
    ap.add_argument("--templates-home", required=True)
    ap.add_argument("--ib-repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    sys.path.insert(0, str(THIRD))
    import mujoco
    import visuals
    import ib_manifest
    man = ib_manifest.load(a.manifest)
    with tempfile.TemporaryDirectory(prefix="ib_viewer_build_") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(Path(a.ib_repo) / "integrations" / "godot", work)
        subprocess.run(["patch", "-p3", "-d", str(work), "-i", str(THIRD / "viewer.patch")], check=True, capture_output=True)
        visuals.GROUP = a.mesh_group
        model_xml = man["runs"][0]["model"]
        visuals.export(model_xml, work / "g1.bin")
        model = mujoco.MjModel.from_xml_path(str(model_xml))
        ids, names = mesh_bodies(model, a.mesh_group)
        meta = {"replays": {}, "runs": {}}
        head = {"schema": "interactionbench.replay.v1", "execution_status": "completed", "coordinates": "right_handed_z_up_metres", "pose_layout": "xyz_qw_qx_qy_qz"}
        for r in man["runs"]:
            if r["model"].read_bytes() != model_xml.read_bytes():
                raise SystemExit(f"clip {r['clip']} {r['retargeter']}: its model differs from the first run's; one mesh file serves every replay")
            ref, idx, t_keep, fps, stride = kept_times(r["reference"])
            actors = sorted(ref["actors"])
            one = {"kinematic": reference_frames(ref, idx, fps, model, ids, names),
                   **{ctl: outcome_frames(d, t_keep, fps, actors, names) for ctl, d in r["outcomes"].items()}}
            for mode, frames in one.items():
                name = f"{r['clip']}_{r['method']}_{mode}"
                (work / f"{name}.json").write_text(json.dumps({**head, "run_id": name, "frames": frames}), encoding="utf-8")
                meta["replays"].setdefault(r["clip"], {}).setdefault(r["method"], {})[mode] = name
            prev = meta["runs"].setdefault(r["clip"], {"n_frames": len(idx), "fps": fps})
            if prev["n_frames"] != len(idx):
                raise SystemExit(f"clip {r['clip']}: the retargeters' runs have different frame counts ({prev['n_frames']} and {len(idx)})")
        out.mkdir(parents=True)
        (work / "export_presets.cfg").write_text(PRESET.format(out=out), encoding="utf-8")
        env = {**os.environ, "XDG_DATA_HOME": str(Path(a.templates_home).resolve())}
        for cmd in (["--import"], ["--export-release", "Web"]):
            subprocess.run([a.godot, "--headless", "--path", str(work), *cmd], check=True, env=env, capture_output=True)
    shutil.copy(THIRD / "LICENSE", out / "LICENSE-InteractionBench")
    (out / "viewer3d.json").write_text(json.dumps(meta), encoding="utf-8")
    print(f"wrote {out}: {sum(len(m) for c in meta['replays'].values() for m in c.values())} replays")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
