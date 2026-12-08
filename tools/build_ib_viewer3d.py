"""Build the embedded Brian viewer (Godot web, single-threaded) with SEVERAL replays baked in: for each clip his kinematic reference and his physics run.

Replays (replay.v1 JSON, names <clip>_reference and <clip>_physics) are written at the page's frames: the reference's every `stride`-th sample
(stride from the reference rate and the human's ~30 Hz, as the adapter does), the physics run at the sampled tick nearest to each of those times.
Reference poses are MuJoCo forward kinematics of its qpos; physics poses are the outcome's own `body_poses`. Tick i = page frame i, time_s = i / fps.
The page picks one with <iframe src="viewer3d/index.html?replay=NAME">. Everything goes to <out> (must not exist); nothing is written into either repo.
Needs (not installed by this tool): a Python with mujoco, trimesh, scipy, numpy; Godot 4.4.1 and its single-threaded web templates; InteractionBench checked out.
Usage: <venv>/bin/python tools/build_ib_viewer3d.py --godot GODOT --templates-home DIR --ib-repo DIR --run 377=OUTPUTS/377 --run 1137=OUTPUTS/1137 --out site/ib_viewer3d
  where OUTPUTS/<clip> holds g1/g1.xml and runs/<id>/{reference.json,run.sqlite3} (--run-id, default pd)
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


def write_replays(clip: str, base: Path, run_id: str, work: Path, model, ids, names) -> dict:
    import mujoco
    import numpy as np
    ref = json.loads((base / "runs" / run_id / "reference.json").read_text())
    times = np.asarray(ref["times_ns"], dtype=np.int64)
    fps_native = 1e9 / float(np.median(np.diff(times)))
    stride = max(1, int(round(fps_native / HUMAN_FPS)))
    if abs(fps_native / stride - HUMAN_FPS) / HUMAN_FPS > 0.01:
        raise SystemExit(f"cannot match {fps_native} fps to {HUMAN_FPS} fps with an integer stride")
    idx = np.arange(0, len(times), stride)
    fps = fps_native / stride
    actors = sorted(ref["actors"])
    data = mujoco.MjData(model)
    ref_frames = []
    for i, k in enumerate(idx):
        poses = {}
        for a in actors:
            data.qpos[:] = ref["actors"][a]["qpos"][k]
            mujoco.mj_kinematics(model, data)
            poses[a] = {"body_poses": {n: [*map(float, data.xpos[b]), *map(float, data.xquat[b])] for n, b in zip(names, ids)}}
        ref_frames.append({"tick": i, "time_s": i / fps, "actors": {f"r{j + 1}": poses[a] for j, a in enumerate(actors)}})
    con = sqlite3.connect(f"file:{(base / 'runs' / run_id / 'run.sqlite3').resolve()}?mode=ro&immutable=1", uri=True)
    man = json.loads(con.execute("select manifest from run").fetchone()[0])
    dt = int(man["timestep_ns"])
    rows = con.execute("select tick, state from step where state is not null order by tick").fetchall()
    st_t = np.array([r[0] * dt for r in rows], dtype=np.int64)
    phys_frames = []
    for i, k in enumerate(idx):
        j = int(np.abs(st_t - times[k]).argmin())
        s = json.loads(rows[j][1])
        phys_frames.append({"tick": i, "time_s": i / fps, "actors": {f"r{m + 1}": {"body_poses": {n: s["actors"][a]["body_poses"][n] for n in names}} for m, a in enumerate(actors)}})
    con.close()
    head = {"schema": "interactionbench.replay.v1", "execution_status": "completed", "coordinates": "right_handed_z_up_metres", "pose_layout": "xyz_qw_qx_qy_qz"}
    for kind, frames in (("reference", ref_frames), ("physics", phys_frames)):
        (work / f"{clip}_{kind}.json").write_text(json.dumps({**head, "run_id": f"{clip}_{kind}", "frames": frames}), encoding="utf-8")
    return {"n_frames": len(idx), "fps": fps, "stride": stride}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="append", required=True, metavar="CLIP=DIR")
    ap.add_argument("--run-id", default="pd")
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
    runs = dict(x.split("=", 1) for x in a.run)
    with tempfile.TemporaryDirectory(prefix="ib_viewer_build_") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(Path(a.ib_repo) / "integrations" / "godot", work)
        subprocess.run(["patch", "-p3", "-d", str(work), "-i", str(THIRD / "viewer.patch")], check=True, capture_output=True)
        visuals.GROUP = a.mesh_group
        model_xml = Path(next(iter(runs.values()))) / "g1" / "g1.xml"
        visuals.export(model_xml, work / "g1.bin")
        model = mujoco.MjModel.from_xml_path(str(model_xml))
        ids, names = mesh_bodies(model, a.mesh_group)
        meta = {"method": "ib_gmr", "replays": {}, "runs": {}}
        for clip, d in runs.items():
            if Path(d, "g1", "g1.xml").read_bytes() != model_xml.read_bytes():
                raise SystemExit(f"clip {clip}: its g1.xml differs from the first clip's; one mesh file serves every replay")
            meta["runs"][clip] = write_replays(clip, Path(d), a.run_id, work, model, ids, names)
            meta["replays"][clip] = {"kinematic": f"{clip}_reference", "physics": f"{clip}_physics"}
        out.mkdir(parents=True)
        (work / "export_presets.cfg").write_text(PRESET.format(out=out), encoding="utf-8")
        env = {**os.environ, "XDG_DATA_HOME": str(Path(a.templates_home).resolve())}
        for cmd in (["--import"], ["--export-release", "Web"]):
            subprocess.run([a.godot, "--headless", "--path", str(work), *cmd], check=True, env=env, capture_output=True)
    shutil.copy(THIRD / "LICENSE", out / "LICENSE-InteractionBench")
    (out / "viewer3d.json").write_text(json.dumps(meta), encoding="utf-8")
    print(f"wrote {out}: replays {sorted(n for v in meta['replays'].values() for n in v.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
