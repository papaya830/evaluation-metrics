"""Build the embedded Brian viewer (Godot web, single-threaded) for ONE clip and run: clip 377, GMR.

Writes <out>/ (index.html, index.wasm, index.pck, ...) with the replay and the robot mesh baked into the package.
Everything it makes goes to <out>; nothing is written into either repo. <out> must not exist. Needs (not installed by this tool):
  - a Python with mujoco, trimesh, scipy, numpy (the experiment venv: ~/evalmet/viewer_experiment/venv)
  - Godot 4.4.1 and its single-threaded web template: --godot, --web-template web_nothreads_release.zip (or the legacy --templates-home DIR, a folder
    whose godot/export_templates/4.4.1.stable holds them); both are checked (tools/ib_godot.py) before anything is built
  - InteractionBench checked out read-only: --ib-repo (copied; the copy is patched in Python, no Unix `patch` needed)
  - the converted clip data/common/<clip>_<method>.npz (local, gitignored) and the G1 MJCF (--model; the old developer default path is used only when it exists)
Usage: python tools/build_viewer3d.py --godot GODOT --web-template web_nothreads_release.zip --ib-repo DIR --model g1_mocap_29dof.xml --out site/viewer3d_377_gmr
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THIRD = ROOT / "third_party" / "ib_viewer"
sys.path.insert(0, str(ROOT / "tools"))
import ib_godot as GW  # noqa: E402

LEGACY_G1_XML = Path.home() / "isaac/GMR/assets/unitree_g1/g1_mocap_29dof.xml"   # the original developer's layout; used only when --model is not given and it exists


def write_replay(npz: Path, work: Path, g1_xml: Path) -> int:
    """qpos of both robots -> replay.v1 JSON (body poses by MuJoCo forward kinematics) and the mesh g1.bin. Returns the frame count."""
    import mujoco
    import numpy as np

    sys.path.insert(0, str(THIRD))
    import visuals

    visuals.GROUP = 1
    visuals.export(g1_xml, work / "g1.bin")
    m = mujoco.MjModel.from_xml_path(str(g1_xml))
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
    ap.add_argument("--web-template", help=f"path to {GW.TEMPLATE_NAME} of the Godot {GW.PINNED_GODOT} export templates")
    ap.add_argument("--templates-home", help="LEGACY: an XDG data folder holding godot/export_templates/4.4.1.stable/ (use --web-template)")
    ap.add_argument("--model", help="the G1 MJCF whose visual meshes (group 1) are drawn")
    ap.add_argument("--ib-repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    npz = Path(a.npz_dir) / f"{a.clip}_{a.method}.npz"
    if not npz.is_file():
        raise SystemExit(f"no converted clip: {npz}")
    g1_xml = Path(a.model) if a.model else LEGACY_G1_XML
    if not g1_xml.is_file():
        raise SystemExit(f"model not found: {g1_xml}; pass --model")
    if not (a.web_template or a.templates_home):
        raise SystemExit(f"give --web-template (the {GW.TEMPLATE_NAME} of the Godot {GW.PINNED_GODOT} export templates)")
    src = Path(a.ib_repo) / "integrations" / "godot"
    try:
        godot, _ = GW.check_godot(a.godot)
        template = Path(GW.check_web_template(a.web_template or GW.legacy_template(a.templates_home))["path"])
        GW.apply_patch(THIRD / "viewer.patch", src, strip=3, dry_run=True)
    except (GW.GodotError, GW.PatchError) as e:
        raise SystemExit(str(e))
    with tempfile.TemporaryDirectory(prefix="ib_viewer_build_") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(src, work)
        GW.apply_patch(THIRD / "viewer.patch", work, strip=3)                           # the copy is patched; the checkout is never written
        n = write_replay(npz, work, g1_xml)
        out.mkdir(parents=True)
        try:
            GW.export_web(godot, work, out, template)
        except GW.GodotError as e:
            raise SystemExit(str(e))
    shutil.copy(THIRD / "LICENSE", out / "LICENSE-InteractionBench")
    (out / "viewer3d.json").write_text(json.dumps({"clip": a.clip, "method": a.method, "n_frames": n}), encoding="utf-8")
    print(f"wrote {out} ({n} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
