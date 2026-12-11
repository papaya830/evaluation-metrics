"""Data for the overview / drill-down page: `overview_data.js` (window.OVERVIEW) written next to the site manifest.

Everything is read from existing outputs; nothing is typed here and no metric is recomputed:
  - per-frame human and robot hand-gap series and gap/contact definitions: the site manifest (run_arrays, already computed from the converted clips)
  - scenario, window and pass/fail of the scenario check: check_clip on the HUMAN reference (same code as `check-scenarios`)
  - which files exist: Path.is_file() on runs_fixed/<clip>/g1/<method>/ (existence only; no pkl or npz is opened)
  - key metrics: the rows of charts/grouped_clip_<clip>.csv (written by plot_metrics.py), chart images copied as they are
  - composite video: <name>.mp4 + <name>.panels.json written by make_composites2.py
Per-frame series for PD runs are NOT exported: PD simulation states are not saved (only physics_stats.json), so PD rows say so.
"""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from .cli_util import to_jsonable
from .scenario_check import check_clip
from .scenarios.scenario import load_clip_defaults

METHODS = ("gmr", "omni")
DISPLAY = {"gmr": "GMR", "omni": "OmniRetarget"}
KIN_FILES = ("p1.pkl", "p2.pkl", "meta.json", "video.mp4")
PD_FILES = ("pd_scored/physics_stats.json", "pd_scored/pd_trajectory.npz", "pd_scored/video.mp4")
PD_NOTE = ("PD runs pin the root of both robots to the reference at every substep: fall rate, mutual fall rate and global tracking "
           "error are NOT APPLICABLE (not 0). PD per-frame series are not exported (simulation states are not saved).")


def _files(base: Path, names) -> dict:
    return {n: (base / n).is_file() for n in names}


def _check(clip, npz_dir, clips_config, method="omni"):
    npz = Path(npz_dir) / f"{clip}_{method}.npz"
    if not npz.is_file():
        return {"status": "missing", "reason": f"{npz} not found"}
    r = check_clip(clip, npz, clips_config)
    s = r["success"]
    sh = r.get("sanity_human")
    return {"status": "flag" if r["flags"] else "ok", "flags": r["flags"], "trigger": r["trigger"], "tuned": r["tuned"],
            "windows": r.get("windows", []), "n_frames": r["n_frames"], "fps": r["fps"], "origin": r["origin"],
            "success": {k: s.get(k) for k in ("type", "success", "longest_run_frames", "dist_m", "min_frames") if k in s},
            "reach_sanity_pass": None if sh is None else sh["pass"], "tau_m": r["params"]["tau_m"],
            "scope": "human reference only (evalkit check-scenarios)"}


def _grouped(charts_dir, clip, out: Path):
    csv_path = Path(charts_dir) / f"grouped_clip_{clip}.csv"
    if not csv_path.is_file():
        return None
    rows = [{k: r[k] for k in ("group", "metric_label", "metric", "variant", "value", "unit", "better", "degenerate", "status")}
            for r in csv.DictReader(csv_path.open())]
    imgs = {}
    for ext in ("png", "svg"):
        src = Path(charts_dir) / f"grouped_clip_{clip}.{ext}"
        if src.is_file():
            dst = out / "charts" / src.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            imgs[ext] = f"charts/{src.name}"
    return {"rows": rows, "images": imgs, "source": f"charts/grouped_clip_{clip}.csv"}


def _composites(composites_dir, out: Path) -> dict:
    found = {}
    if composites_dir and Path(composites_dir).is_dir():
        for side in sorted(Path(composites_dir).glob("*.panels.json")):
            info = json.loads(side.read_text())
            mp4 = side.with_name(info["file"])
            if mp4.is_file():
                dst = out / "videos" / "composites" / mp4.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(mp4, dst)
                found[str(info["clip"])] = {"video": f"videos/composites/{mp4.name}", "n_panels": info["n_panels"], "columns": info["columns"],
                                            "panels": [{k: p[k] for k in ("method", "stage", "label")} for p in info["panels"]]}
    return found


def build_overview(manifest: dict, out, runs_root=None, npz_dir="data/common", clips_config=None, charts_dir=None, composites_dir=None,
                   echo=print) -> Path:
    out = Path(out)
    comps = _composites(composites_dir, out)
    clips = {}
    for clip, entry in load_clip_defaults(clips_config).items():
        m = manifest["clips"].get(clip)
        c = {"scenario": entry["scenario"], "in_manifest": m is not None, "check": _check(clip, npz_dir, clips_config)}
        methods = {}
        for meth in METHODS:
            base = Path(runs_root) / clip / "g1" / meth if runs_root else None
            run = next((r for r in (m or {"runs": []})["runs"] if r["id"] == f"{meth}/kinematic"), None)
            kin = {"scored": run is not None, "files": _files(base, KIN_FILES) if base else None}
            pd = {"files": _files(base, PD_FILES) if base else None, "root_pinned": True}
            pd["present"] = bool(base and pd["files"]["pd_scored/physics_stats.json"])
            methods[meth] = {"display": DISPLAY[meth], "kinematic": kin, "pd": pd}
        c["methods"] = methods
        if m:
            c["series"] = {"fps": m["fps"], "frames": m["frames"], "human": m["human"], "gap_definition": m.get("gap_definition"),
                           "contact_definition": m.get("contact_definition"),
                           "runs": {r["method"]: {"gap_cm": r["frames"]["gap_cm"], "n_frames": r["n_frames"]} for r in m["runs"] if r["stage"] == "kinematic"}}
        c["grouped"] = _grouped(charts_dir, clip, out) if charts_dir else None
        c["composite"] = comps.get(clip)
        for what, ok in (("series", m is not None), ("grouped", c["grouped"]), ("composite", c["composite"])):
            if not ok:
                echo(f"overview: clip {clip}: no {what}")
        clips[clip] = c
    data = {"clips": clips, "pd_note": PD_NOTE, "display": DISPLAY,
            "sources": "manifest.json (per-frame), check-scenarios on the human, file existence in runs_fixed, charts/grouped_clip_*.csv"}
    path = out / "overview_data.js"
    path.write_text("window.OVERVIEW = " + json.dumps(to_jsonable(data), allow_nan=False) + ";\n")
    return path
