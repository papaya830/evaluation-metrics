#!/bin/bash
# Brian's results in the page: from the manifest, convert his reference.json files, write the reports (kinematic + a physics section per controller), build his viewer with
# all replays, build the page, serve it. Everything is written outside the repo (IB_WORK) or into site/ (gitignored); nothing is committed.
# Usage: bash tools/build_ib_demo.sh [port]     then open http://127.0.0.1:<port>/index.html (Viewer tab; the viewer needs the server, not file://)
set -e
cd "$(dirname "$0")/.."
PORT=${1:-8766}
WORK=${IB_WORK:-$HOME/evalmet/ib_runs}                               # holds manifest.json (which runs exist); common npz and reports are written to <WORK>/common and <WORK>/reports
MANIFEST=${MANIFEST:-$WORK/manifest.json}
EXP=${EXP:-$HOME/evalmet/viewer_experiment}                          # Godot 4.4.1, its web templates, and a venv with mujoco + trimesh + scipy
GODOT=${GODOT:-$EXP/godot_bin/Godot_v4.4.1-stable_linux.x86_64}
VENV_PY=${VENV_PY:-$EXP/venv/bin/python}
IB_REPO=${IB_REPO:-$HOME/IB-retarget/InteractionBench}               # read only
EVAL_PY=${EVAL_PY:-$HOME/miniconda3/envs/evalkit/bin/python}
export PYTHONDONTWRITEBYTECODE=1
"$EVAL_PY" tools/build_ib_data.py --manifest "$MANIFEST" --work "$WORK" > "$WORK/build_ib_data.log"
VIEWER=site/ib_viewer3d_$(date +%m%d_%H%M%S)
"$VENV_PY" tools/build_ib_viewer3d.py --godot "$GODOT" --templates-home "$EXP/xdg_data" --ib-repo "$IB_REPO" --manifest "$MANIFEST" --out "$VIEWER"
OUT=site/ib_page_$(date +%m%d_%H%M%S)
"$EVAL_PY" tools/build_ib_page.py --manifest "$MANIFEST" --work "$WORK" --robot-config configs/robots/g1_mjlab.yaml --viewer3d "$VIEWER" --out "$OUT"
echo "open http://127.0.0.1:$PORT/index.html  (Viewer tab)"
exec "$EVAL_PY" -m evalkit serve --site "$OUT" --port "$PORT"
