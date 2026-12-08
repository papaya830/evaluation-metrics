#!/bin/bash
# Build the demo page with Brian's viewer as the GMR pane of clip 377, then serve it. Needs the lab paths below (override with env vars).
# Writes only into site/ (gitignored): site/viewer3d_377_gmr (built once, reused), site/demo_viewer_<time> (new each run).
# Usage: bash tools/build_demo_viewer.sh [port]      then open http://127.0.0.1:<port>/index.html (the viewer needs the server, not file://)
set -e
cd "$(dirname "$0")/.."
PORT=${1:-8766}
EXP=${EXP:-$HOME/evalmet/viewer_experiment}                         # Godot 4.4.1, its web templates, and a venv with mujoco + trimesh + scipy
GODOT=${GODOT:-$EXP/godot_bin/Godot_v4.4.1-stable_linux.x86_64}
TEMPLATES=${TEMPLATES:-$EXP/xdg_data}
VENV_PY=${VENV_PY:-$EXP/venv/bin/python}
IB_REPO=${IB_REPO:-$HOME/IB-retarget/InteractionBench}               # read only
EVAL_PY=${EVAL_PY:-$HOME/miniconda3/envs/evalkit/bin/python}
export PYTHONDONTWRITEBYTECODE=1
[ -d site/viewer3d_377_gmr ] || "$VENV_PY" tools/build_viewer3d.py --godot "$GODOT" --templates-home "$TEMPLATES" --ib-repo "$IB_REPO" --out site/viewer3d_377_gmr
OUT=site/demo_viewer_$(date +%m%d_%H%M%S)
"$EVAL_PY" tools/build_demo.py --viewer3d site/viewer3d_377_gmr --frames site/demo_frames \
  --curves site/demo_gap_377b/gap_curves.json --curves site/demo_gap_1137/gap_curves.json --out "$OUT"
echo "open http://127.0.0.1:$PORT/index.html  (Viewer tab)"
exec "$EVAL_PY" -m evalkit serve --site "$OUT" --port "$PORT"
