"""Build the page for Brian's results: clips 377 and 1137, his kinematic reference and his physics run in his viewer, driven by the page's frame counter,
with the metrics of the reports made by `evalkit report --ib-outcome` (the physics_ib block), the first fall time marked on the hand-gap chart, and every
label saying that the SMPL-X human is a stand-in and the results are provisional.

Read-only on the inputs. Writes a NEW folder: the demo page (tools/build_demo.py machinery) + viewer3d/ (tools/build_ib_viewer3d.py) + demo.js.
The page must be served (`python -m evalkit serve --site <folder>`): the viewer is a WebAssembly build and does not load from file://.
Usage: python tools/build_ib_page.py --report 377=R/377_pd/report.json --report 1137=R/1137_pd/report.json --npz-dir ib_runs/common \\
         --robot-config configs/robots/g1_mjlab.yaml --viewer3d site/ib_viewer3d --out site/ib_page
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_demo as BD  # noqa: E402
import build_metrics_page as B  # noqa: E402
import export_gap_curves as G  # noqa: E402

LABEL = "stand-in SMPL-X, provisional"
BANNER = "Brian's results (InteractionBench). The human motion comes from a stand-in SMPL-X extraction (python smplx instead of the Blender add-on): provisional, not final."
CAPTION = LABEL
METHOD = "ib_gmr"
TOL_CM = 0.01


def physics_record(report: Path) -> dict:
    recs = json.loads(report.read_text(encoding="utf-8"))
    rec = next((r for r in recs if r.get("keypoint_profile") == "anatomical" and r["variant"] == METHOD), None)
    if rec is None or "physics_ib" not in rec["result"]:
        raise SystemExit(f"{report}: no {METHOD} record with a physics_ib block (run `evalkit report --ib-outcome ...`)")
    return rec["result"]["physics_ib"]


def with_physics_curve(curves: dict, phys: dict) -> dict:
    """Add the candidate '<method>_physics' (hand gap of the simulated robots) and the first fall time to a gap-curves document."""
    cv = copy.deepcopy(curves)
    kin = cv["candidates"][METHOD]
    ser = phys["interaction"]["series_cm"]
    if len(ser["physics"]) != len(kin["values"]):
        raise SystemExit(f"clip {cv['clip_id']}: the physics series has {len(ser['physics'])} frames, the kinematic curve {len(kin['values'])}")
    worst = max(abs(a - b) for a, b in zip(ser["kinematic_reference"], kin["values"]))
    if worst > TOL_CM:
        raise SystemExit(f"clip {cv['clip_id']}: the physics block's kinematic series differs from the exported curve by {worst:.4f} cm; both must be the same series")
    cv["candidates"][METHOD + "_physics"] = {**kin, "values": [round(float(v), 4) for v in ser["physics"]], "pair_idx": None,
                                              "fall_s": phys["fall"]["first_fall_time_s"], "fall_frame": phys["fall"]["first_fall_frame"]}
    return cv


def compact(phys: dict) -> dict:
    p = copy.deepcopy(phys)
    p["interaction"].pop("series_cm", None)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="append", required=True, metavar="CLIP=report.json")
    ap.add_argument("--npz-dir", required=True)
    ap.add_argument("--robot-config", required=True)
    ap.add_argument("--viewer3d", required=True, help="folder made by tools/build_ib_viewer3d.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(BD.MANIFEST.read_text(encoding="utf-8"))
    reports = {k: Path(v) for k, v in (x.split("=", 1) for x in a.report)}
    v3 = json.loads((Path(a.viewer3d) / "viewer3d.json").read_text())
    stamp = time.strftime("%m%d_%H%M%S")
    curve_files, physics = [], {}
    for clip, rep in reports.items():
        phys = physics_record(rep)
        tmp = G.export(str(rep), a.npz_dir, str(G.SITE / f"ib_curves_{stamp}_{clip}"), None, a.robot_config)
        cv = with_physics_curve(json.loads(Path(tmp).read_text(encoding="utf-8")), phys)
        path = Path(tmp).with_name("gap_curves_with_physics.json")
        path.write_text(json.dumps(cv), encoding="utf-8")
        curve_files.append(path)
        physics[clip] = compact(phys)
    out = Path(a.out)
    B.build_page(list(reports.values()), out, curves=curve_files)
    shutil.copytree(a.viewer3d, out / "viewer3d")
    keep = {k: cfg["clips"][k] for k in cfg["clips"] if cfg["clips"][k]["clip"] in reports}
    demo = {**{k: cfg[k] for k in ("source", "hold_frames", "success_cm", "lines", "not_in_demo")}, "clips": keep, "frames": {}, "overlay": {},
            "viewer": {"methods": [METHOD], "modes": ["kinematic", "physics"], "defaults": [f"{METHOD}:kinematic", f"{METHOD}:physics"], "count": 2,
                       "mode_names": {"kinematic": "Kinematic reference (his retargeter)", "physics": "Physics run (his simulator, PD)"},
                       "names": {METHOD: "Brian ref", METHOD + "_physics": "Brian physics"},   # short: the chart rows are narrow; the label sits under the chart title and on every pane
                       "colors": {METHOD: "#D85A30", METHOD + "_physics": "#8F6FD0"}},
            "viewer3d": {"method": METHOD, "replays": v3["replays"], "runs": v3["runs"], "caption": CAPTION, "label": LABEL},
            "physics": physics, "banner": BANNER, "footer": f"Brian's results: kinematic reference and physics run, {LABEL}"}
    BD.finish(out, demo)
    print(f"wrote {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
