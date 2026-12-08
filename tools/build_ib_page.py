"""Build the page for Brian's results: clips 377 and 1137, his kinematic reference and his physics run in his viewer, driven by the page's frame counter,
with the metrics of the reports made by `evalkit report --ib-outcome` (the physics_ib block), the first fall time marked on the hand-gap chart, and every
label saying that the SMPL-X human is a stand-in and the results are provisional.

Choices on the page: Retargeting (the retargeters of the manifest) and Physics (none = kinematic, then one entry per controller). The names of the
retargeter and the controller of every run are read from its saved metadata (tools/ib_manifest.py); a choice without data is disabled and says why.
Read-only on the inputs. Writes a NEW folder: the demo page (tools/build_demo.py machinery) + viewer3d/ (tools/build_ib_viewer3d.py) + demo.js.
The page must be served (`python -m evalkit serve --site <folder>`): the viewer is a WebAssembly build and does not load from file://.
Usage: python tools/build_ib_page.py --manifest ib_runs/manifest.json --work ib_runs --robot-config configs/robots/g1_mjlab.yaml --viewer3d site/ib_viewer3d --out site/ib_page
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
import ib_manifest as M  # noqa: E402

LABEL = "stand-in SMPL-X, provisional"
BANNER = "Brian's results (InteractionBench). The human motion comes from a stand-in SMPL-X extraction (python smplx instead of the Blender add-on): provisional, not final."
TOL_CM = 0.01
KIN_COLORS = ["#D85A30", "#378ADD", "#6b7280"]
PHYS_COLORS = ["#8F6FD0", "#1D9E75", "#B07C2A", "#C0508F"]


def physics_blocks(report: Path) -> dict:
    """{method: {controller: physics block}} from the anatomical records of one report."""
    out = {}
    for r in json.loads(report.read_text(encoding="utf-8")):
        if r.get("keypoint_profile") == "anatomical" and "physics_ib" in r["result"]:
            out[r["variant"]] = r["result"]["physics_ib"]
    return out


def with_physics_curves(curves: dict, blocks: dict) -> dict:
    """Add a candidate '<method>_physics_<controller>' (hand gap of the simulated robots) with its first fall time, for every outcome of every method."""
    cv = copy.deepcopy(curves)
    for method, per_ctl in blocks.items():
        kin = cv["candidates"][method]
        for ctl, phys in per_ctl.items():
            ser = phys["interaction"]["series_cm"]
            if len(ser["physics"]) != len(kin["values"]):
                raise SystemExit(f"clip {cv['clip_id']}: the physics series has {len(ser['physics'])} frames, the kinematic curve {len(kin['values'])}")
            worst = max(abs(a - b) for a, b in zip(ser["kinematic_reference"], kin["values"]))
            if worst > TOL_CM:
                raise SystemExit(f"clip {cv['clip_id']} {method}: the physics block's kinematic series differs from the exported curve by {worst:.4f} cm; both must be the same series")
            cv["candidates"][f"{method}_physics_{ctl}"] = {**kin, "values": [round(float(v), 4) for v in ser["physics"]], "pair_idx": None,
                                                          "fall_s": phys["fall"]["first_fall_time_s"], "fall_frame": phys["fall"]["first_fall_frame"]}
    return cv


def compact(phys: dict) -> dict:
    p = copy.deepcopy(phys)
    p["interaction"].pop("series_cm", None)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--work", required=True, help="the folder tools/build_ib_data.py wrote (common/ and reports/<clip>/report.json)")
    ap.add_argument("--robot-config", required=True)
    ap.add_argument("--viewer3d", required=True, help="folder made by tools/build_ib_viewer3d.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(BD.MANIFEST.read_text(encoding="utf-8"))
    man = M.load(a.manifest)
    work = Path(a.work)
    v3 = json.loads((Path(a.viewer3d) / "viewer3d.json").read_text())
    clips = list(dict.fromkeys(r["clip"] for r in man["runs"]))
    stamp = time.strftime("%m%d_%H%M%S")
    reports, curve_files, physics = [], [], {}
    for clip in clips:
        rep = work / "reports" / clip / "report.json"
        blocks = physics_blocks(rep)
        tmp = G.export(str(rep), str(work / "common"), str(G.SITE / f"ib_curves_{stamp}_{clip}"), None, a.robot_config)
        cv = with_physics_curves(json.loads(Path(tmp).read_text(encoding="utf-8")), blocks)
        path = Path(tmp).with_name("gap_curves_with_physics.json")
        path.write_text(json.dumps(cv), encoding="utf-8")
        reports.append(rep); curve_files.append(path)
        physics[clip] = {m: {c: compact(b) for c, b in per.items()} for m, per in blocks.items()}
    out = Path(a.out)
    B.build_page(reports, out, curves=curve_files)
    shutil.copytree(a.viewer3d, out / "viewer3d")
    # names and choices. Ids come from the manifest's lists and from the runs' metadata; the reader's names are M.display(id).
    methods = ["ib_" + rid for rid in man["retargeters"]]
    rid_of = {"ib_" + rid: rid for rid in man["retargeters"]}
    names, colors, choices = {}, {}, {}
    for k, method in enumerate(methods):
        R = M.display(rid_of[method])
        names[method] = f"Brian {R}, kinematic"
        colors[method] = KIN_COLORS[k % len(KIN_COLORS)]
        for j, ctl in enumerate(man["controllers"]):
            names[f"{method}_physics_{ctl}"] = f"Brian {R}, physics {M.display(ctl)}"
            colors[f"{method}_physics_{ctl}"] = PHYS_COLORS[(k * len(man["controllers"]) + j) % len(PHYS_COLORS)]
    have = {(r["clip"], r["method"]): r for r in man["runs"]}
    for clip in clips:
        for method in methods:
            rid, R = rid_of[method], M.display(rid_of[method])
            run = have.get((clip, method))
            if run is None:
                why = man["missing"].get(rid) or f"no {R} run for clip {clip}"
                choices.setdefault(clip, {})[method] = {m: why for m in ["kinematic", *man["controllers"]]}
            else:
                choices.setdefault(clip, {})[method] = {"kinematic": None, **{c: (None if c in run["outcomes"] else f"no {M.display(c)} run of {R} for clip {clip}") for c in man["controllers"]}}
    first = next(m for m in methods if any(v is None for v in choices[clips[0]][m].values()))
    first_ctl = next(c for c in man["controllers"] if choices[clips[0]][first][c] is None)
    keep = {k: cfg["clips"][k] for k in cfg["clips"] if cfg["clips"][k]["clip"] in clips}
    demo = {**{k: cfg[k] for k in ("source", "hold_frames", "success_cm", "lines", "not_in_demo")}, "clips": keep, "frames": {}, "overlay": {},
            "viewer": {"methods": methods, "modes": ["kinematic", *man["controllers"]], "defaults": [f"{first}:kinematic", f"{first}:{first_ctl}"], "count": 2,
                       "method_label": "Retargeting", "mode_label": "Physics",
                       "method_names": {m: M.display(rid_of[m]) for m in methods}, "mode_names": {"kinematic": "None (kinematic)", **{c: M.display(c) for c in man["controllers"]}},
                       "names": names, "colors": colors, "chartLeft": 150},
            "choices": choices, "labels": names,
            "viewer3d": {"replays": v3["replays"], "runs": v3["runs"], "caption": LABEL, "label": LABEL},
            "physics": physics, "banner": BANNER, "footer": f"Brian's results: kinematic reference and physics runs, {LABEL}"}
    BD.finish(out, demo)
    print(f"wrote {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
