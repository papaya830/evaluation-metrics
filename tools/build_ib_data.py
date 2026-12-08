"""From the manifest: convert each reference.json to the common npz and write one report per clip (every retargeter of the clip is a variant; every outcome
adds a physics section keyed by its controller). Output goes to <work>/common and <work>/reports/<clip>/ (outside the repo); nothing is overwritten.
Usage: python tools/build_ib_data.py --manifest ~/evalmet/ib_runs/manifest.json --work ~/evalmet/ib_runs --robot-config configs/robots/g1_mjlab.yaml
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import ib_manifest as M  # noqa: E402
from evalkit.cli import main as evalkit_main  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--robot-config", default=str(ROOT / "configs" / "robots" / "g1_mjlab.yaml"))
    a = ap.parse_args(argv)
    man, work = M.load(a.manifest), Path(a.work)
    (work / "common").mkdir(parents=True, exist_ok=True)
    clips = {}
    for r in man["runs"]:
        npz = work / "common" / f"{r['clip']}_{r['method']}.npz"
        evalkit_main(["convert-ib", "--reference", str(r["reference"]), "--model", str(r["model"]), "--import-dir", str(r["import"]), "--clip", r["clip"],
                      "--method", r["method"], "--out", str(work / "common"), "--robot-config", a.robot_config])
        clips.setdefault(r["clip"], []).append((npz, r))
    for clip, items in clips.items():
        args = ["report", "--clips", *[str(n) for n, _ in items], "--robot-config", a.robot_config, "--out", str(work / "reports" / clip), "--expect-f1", "", "--no-plots", "--no-color"]
        for _, r in items:
            for dir_ in r["outcomes"].values():
                args += ["--ib-outcome", f"{dir_},{r['model']}"]
        evalkit_main(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
