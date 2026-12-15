"""Build the page for Brian's results: clips 377 and 1137, his kinematic reference and his physics run in his viewer, driven by the page's frame counter,
with the metrics of the reports made by `evalkit report --ib-outcome` (the physics_ib block), the first fall time marked on the hand-gap chart, and labels
that say where the human motion of each run comes from.

Human provenance (human_provenance): read from each run's import receipt (evalkit.adapters.ib.human_import), never assumed. A receipt that marks the
SMPL-X step as a stand-in gives "stand-in SMPL-X ..., provisional"; one that names the add-on gives that name, as recorded (not a check that it is the
licensed add-on, so nothing is called final); one that names none gives "unknown". Each viewer, its caption and each physics card carry their own
run's label; the banner and footer say the same for every run when all runs agree, and otherwise list which run is which.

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
import re
import shutil
import sys
import time
from pathlib import Path

import yaml

from ..adapters.ib import read_receipt
from ..curves import physics_candidate
from . import build_demo as BD
from . import build_metrics_page as B
from . import export_gap_curves as G
from . import ib_manifest as M

HEAD = "InteractionBench results. "
TOL_CM = 0.01
KIN_COLORS = ["#D85A30", "#378ADD", "#6b7280"]
PHYS_COLORS = ["#8F6FD0", "#1D9E75", "#B07C2A", "#C0508F"]


def human_provenance(man: dict) -> dict:
    """{"runs": {clip: {method: label}}, "label": short page-wide label, "banner": banner text}, from each run's import receipt (module docstring)."""
    runs, groups = {}, {}
    for r in man["runs"]:
        h = read_receipt(r["import"])["human"]
        runs.setdefault(r["clip"], {})[r["method"]] = h["label"]
        groups.setdefault((h["kind"], h["tool"] if h["kind"] == "recorded" else None), []).append(f"clip {r['clip']} {M.display(r['retargeter'])}")
    if len(groups) == 1:
        kind, tool = next(iter(groups))
        if kind == "stand_in":
            return {"runs": runs, "label": "human: stand-in SMPL-X, provisional",
                    "banner": HEAD + "The human motion comes from a stand-in SMPL-X extraction (python smplx instead of the Blender add-on): provisional, not final."}
        if kind == "recorded":
            return {"runs": runs, "label": f"human: SMPL-X import by {tool} (import receipt)",
                    "banner": HEAD + f"The human motion is the SMPL-X import by {tool}, as named in each run's import receipt (not marked as a stand-in)."}
        return {"runs": runs, "label": "human: import tool not recorded (unknown)",
                "banner": HEAD + "The import receipts do not record which tool extracted the human motion: its provenance is unknown."}
    what = {"stand_in": lambda t: "stand-in SMPL-X (provisional)", "recorded": lambda t: f"SMPL-X import by {t} (as named in the receipt)",
            "unknown": lambda t: "import tool not recorded (unknown)"}
    parts = [f"{what[kind](tool)} for {', '.join(names)}" for (kind, tool), names in groups.items()]
    stand_in = any(kind == "stand_in" for kind, _ in groups)
    return {"runs": runs, "label": "human: sources differ between runs (see each viewer)",
            "banner": HEAD + "The human motion does not come from one extraction: " + "; ".join(parts) + ". Each viewer and physics card names its own run's source"
                      + ("; the stand-in runs are provisional." if stand_in else ".")}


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
            cov = (phys.get("source") or {}).get("coverage") or {}
            if cov and not cov.get("complete", True):
                # the page shows whole clips: a run that ended early (a frame more than half a sampling interval after its last state) is refused
                # here, never padded with its last pose (evalkit.ib_physics docstring)
                raise SystemExit(f"clip {cv['clip_id']} {method} controller {ctl}: the outcome {phys['source'].get('run_id')} ({cov.get('execution_status')}) has physics "
                                 f"data for frames 0..{cov['frames_observed'] - 1} of {cov['frames_total']} (states up to {cov['last_sample_s']:.3f} s, the reference "
                                 f"runs to {cov['reference_end_s']:.3f} s). The page shows whole clips only: remove this outcome from the manifest (list it under "
                                 "\"missing\" with the reason); its report.txt / report.json hold its numbers over the observed frames")
            if len(ser["physics"]) != len(kin["values"]):
                raise SystemExit(f"clip {cv['clip_id']}: the physics series has {len(ser['physics'])} frames, the kinematic curve {len(kin['values'])}")
            worst = max(abs(a - b) for a, b in zip(ser["kinematic_reference"], kin["values"]))
            if worst > TOL_CM:
                raise SystemExit(f"clip {cv['clip_id']} {method}: the physics block's kinematic series differs from the exported curve by {worst:.4f} cm; both must be the same series")
            cv["candidates"][f"{method}_physics_{ctl}"] = physics_candidate(kin, phys)
    return cv


def compact(phys: dict) -> dict:
    p = copy.deepcopy(phys)
    p["interaction"].pop("series_cm", None)
    (p.get("kinematic_on_sim") or {}).pop("problem_series_cm", None)   # the series live on the curve candidates; the card needs only the numbers
    return p


# Absolute machine paths in the embedded page data (a report's meta.source_file, a physics block's outcome_dir, the runs' provenance and environment records). Nothing on the page reads them;
# they only say where the builder's folders were. A path is replaced by its last component (the file or folder name). Matched in the serialized text, so a path inside a JSON string
# that holds JSON (backslash-escaped quotes) is found too.
_PATH_END = r'"\\\s,;)\]}<>'
PATH_RE = re.compile(r'(?<![\w./-])(?:/(?:home|Users|tmp|mnt|usr|opt|var|root|srv|media)/[^' + _PATH_END + r']*'
                     r'|[A-Za-z]:(?:\\\\[^' + _PATH_END + r']+)+)')       # POSIX paths under the usual roots; Windows drive paths as JSON writes them (doubled backslashes)


def scrub_paths(text: str) -> tuple:
    """(text with every absolute machine path replaced by its last component, number of paths replaced)."""
    n = 0

    def last(m):
        nonlocal n
        n += 1
        return next((x for x in reversed(re.split(r"/|\\\\", m.group(0))) if x), "path")
    return PATH_RE.sub(last, text), n


def scrub_page(out: Path) -> int:
    """Strip machine paths from the page's embedded data (data.js, demo.js, config.js); refuse to finish if one is left. Returns how many were replaced."""
    total = 0
    for name in ("data.js", "demo.js", "config.js"):
        f = out / name
        text = f.read_text(encoding="utf-8")
        new, n = scrub_paths(text)
        if re.search(r"/(?:home|Users)/", new):
            raise SystemExit(f"{f}: a machine path is left after stripping")
        if n:
            f.write_text(new, encoding="utf-8")
        total += n
    return total


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--work", required=True, help="the folder tools/build_ib_data.py wrote (common/ and reports/<clip>/report.json)")
    ap.add_argument("--robot-config", required=True)
    ap.add_argument("--viewer3d", required=True, help="folder made by tools/build_ib_viewer3d.py")
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare-landing", action="store_true", help="open on the Results tab with Viewer 1 and Viewer 2 set to the first two retargeters' kinematic runs of the first clip (for a reader who compares)")
    ap.add_argument("--strip-paths", action="store_true", help="replace every absolute machine path in data.js, demo.js and config.js by its last component (for a page that is handed to someone else)")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(BD.MANIFEST.read_text(encoding="utf-8"))
    man = M.load(a.manifest)
    work = Path(a.work)
    v3 = json.loads((Path(a.viewer3d) / "viewer3d.json").read_text(encoding="utf-8"))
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
        names[method] = f"{R}, kinematic"
        colors[method] = KIN_COLORS[k % len(KIN_COLORS)]
        for j, ctl in enumerate(man["controllers"]):
            names[f"{method}_physics_{ctl}"] = f"{R}, physics {M.display(ctl)}"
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
    kin = [m for m in methods if choices[clips[0]][m]["kinematic"] is None]
    defaults = [f"{kin[0]}:kinematic", f"{kin[1]}:kinematic"] if a.compare_landing and len(kin) > 1 else [f"{first}:kinematic", f"{first}:{first_ctl}"]
    keep = {k: cfg["clips"][k] for k in cfg["clips"] if cfg["clips"][k]["clip"] in clips}
    human = human_provenance(man)
    demo = {**{k: cfg[k] for k in ("source", "hold_frames", "success_cm", "lines", "not_in_demo")}, "clips": keep, "frames": {}, "overlay": {},
            "viewer": {"methods": methods, "modes": ["kinematic", *man["controllers"]], "defaults": defaults, "count": 2,
                       "method_label": "Retargeting", "mode_label": "Physics",
                       "method_names": {m: M.display(rid_of[m]) for m in methods}, "mode_names": {"kinematic": "None (kinematic)", **{c: M.display(c) for c in man["controllers"]}},
                       "names": names, "colors": colors, "chartLeft": 150},
            "choices": choices, "labels": names,
            # caption / label: the page-wide wording; human: each run's own (web/demo_page.js prefers it for that run's viewer and card)
            "viewer3d": {"replays": v3["replays"], "runs": v3["runs"], "caption": human["label"], "label": human["label"], "human": human["runs"]},
            **({"landing": "results"} if a.compare_landing else {}),
            "physics": physics, "banner": human["banner"], "footer": f"Retargeted clips and simulation outputs come from InteractionBench. Kinematic reference and physics runs, {human['label']}"}
    BD.finish(out, demo)
    if a.strip_paths:
        print(f"stripped {scrub_page(out)} machine paths from the page data")
    print(f"wrote {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
