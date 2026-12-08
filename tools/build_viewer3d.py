"""Build the embedded Brian viewer (Godot web, single-threaded) for ONE clip and run: clip 377, GMR.

Writes <out>/ (index.html, index.wasm, index.pck, ...) with the replay and the robot mesh baked into the package.
Everything it makes goes to <out>; nothing is written into either repo. <out> must not exist. Needs (not installed by this tool):
  - a Python with mujoco, trimesh, scipy, numpy (the experiment venv: ~/evalmet/viewer_experiment/venv)
  - Godot 4.4.1 and its web export templates (single-threaded): --godot, --templates-home (a folder whose godot/export_templates/4.4.1.stable holds them)
  - InteractionBench checked out read-only: --ib-repo (copied, never edited)
  - the converted clip data/common/<clip>_<method>.npz (local, gitignored) and the G1 MJCF
Usage: <venv>/bin/python tools/build_viewer3d.py --godot GODOT --templates-home DIR --ib-repo DIR --out site/viewer3d_377_gmr
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THIRD = ROOT / "third_party" / "ib_viewer"
G1_XML = Path.home() / "isaac/GMR/assets/unitree_g1/g1_mocap_29dof.xml"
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


def write_replay(npz: Path, work: Path) -> int:
    """qpos of both robots -> replay.v1 JSON (body poses by MuJoCo forward kinematics) and the mesh g1.bin. Returns the frame count."""
    import mujoco
    import numpy as np

    sys.path.insert(0, str(THIRD))
    import visuals

    visuals.GROUP = 1
    visuals.export(G1_XML, work / "g1.bin")
    m = mujoco.MjModel.from_xml_path(str(G1_XML))
    d = mujoco.MjData(m)
    bodies = sorted({int(m.geom_bodyid[g]) for g in range(m.ngeom)
                     if m.geom_bodyid[g] != 0 and m.geom_group[g] == 1 and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH})
    names = [m.body(b).name for b in bodies]
    with np.load(npz, allow_pickle=False) as z:
        fps, q1, q2 = float(z["fps"]), z["qpos_r1"], z["qpos_r2"]
    frames = []
    for t in range(q1.shape[0]):
        actors = {}
        for a, q in (("r1", q1), ("r2", q2)):
            d.qpos[:] = q[t]
            mujoco.mj_kinematics(m, d)
            actors[a] = {"body_poses": {n: [*map(float, d.xpos[b]), *map(float, d.xquat[b])] for n, b in zip(names, bodies)}}
        frames.append({"tick": t, "time_s": t / fps, "actors": actors})
    doc = {"schema": "interactionbench.replay.v1", "run_id": npz.stem, "execution_status": "completed",
           "coordinates": "right_handed_z_up_metres", "pose_layout": "xyz_qw_qx_qy_qz", "frames": frames}
    (work / "replay.json").write_text(json.dumps(doc), encoding="utf-8")
    return len(frames)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--clip", default="377")
    ap.add_argument("--method", default="gmr")
    ap.add_argument("--npz-dir", default=str(ROOT / "data" / "common"))
    ap.add_argument("--godot", required=True)
    ap.add_argument("--templates-home", required=True)
    ap.add_argument("--ib-repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    npz = Path(a.npz_dir) / f"{a.clip}_{a.method}.npz"
    if not npz.is_file():
        raise SystemExit(f"no converted clip: {npz}")
    with tempfile.TemporaryDirectory(prefix="ib_viewer_build_") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(Path(a.ib_repo) / "integrations" / "godot", work)
        subprocess.run(["patch", "-p3", "-d", str(work), "-i", str(THIRD / "viewer.patch")], check=True)
        n = write_replay(npz, work)
        out.mkdir(parents=True)
        (work / "export_presets.cfg").write_text(PRESET.format(out=out), encoding="utf-8")
        env = {**os.environ, "XDG_DATA_HOME": str(Path(a.templates_home).resolve())}
        subprocess.run([a.godot, "--headless", "--path", str(work), "--import"], check=True, env=env, capture_output=True)
        subprocess.run([a.godot, "--headless", "--path", str(work), "--export-release", "Web"], check=True, env=env, capture_output=True)
    shutil.copy(THIRD / "LICENSE", out / "LICENSE-InteractionBench")
    (out / "viewer3d.json").write_text(json.dumps({"clip": a.clip, "method": a.method, "n_frames": n}), encoding="utf-8")
    print(f"wrote {out} ({n} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
