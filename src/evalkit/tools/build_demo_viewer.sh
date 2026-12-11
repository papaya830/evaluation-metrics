#!/bin/bash
# Build the demo page with Brian's viewer as the GMR pane of clip 377, then serve it. Needs the settings below (all required, no defaults).
# Writes only into site/ (gitignored): site/viewer3d_377_gmr (built once, reused), site/demo_viewer_<time> (new each run).
# Usage: bash build_demo_viewer.sh (evalkit/tools folder: `evalkit-tool --print-path`) [port]      then open http://127.0.0.1:<port>/index.html (the viewer needs the server, not file://)
set -e
# run it from the folder that holds site/ and results/ (your working folder)
PORT=${1:-8766}
GODOT=${GODOT:?set GODOT to the Godot 4.4.1 program}
TEMPLATES=${TEMPLATES:?set TEMPLATES to the folder whose godot/export_templates/4.4.1.stable holds the web template}
VENV_PY=${VENV_PY:?set VENV_PY to a Python with mujoco, trimesh and scipy (pip install "interaction-eval[ib-web]")}
IB_REPO=${IB_REPO:?set IB_REPO to an InteractionBench checkout (read only)}
EVAL_PY=${EVAL_PY:?set EVAL_PY to the Python of this repository environment}
export PYTHONDONTWRITEBYTECODE=1
[ -d site/viewer3d_377_gmr ] || "$VENV_PY" -m evalkit.tools.build_viewer3d --godot "$GODOT" --templates-home "$TEMPLATES" --ib-repo "$IB_REPO" --out site/viewer3d_377_gmr
OUT=site/demo_viewer_$(date +%m%d_%H%M%S)
"$EVAL_PY" -m evalkit.tools.build_demo --viewer3d site/viewer3d_377_gmr --frames site/demo_frames \
  --curves site/demo_gap_377b/gap_curves.json --curves site/demo_gap_1137/gap_curves.json --out "$OUT"
echo "open http://127.0.0.1:$PORT/index.html  (Viewer tab)"
exec "$EVAL_PY" -m evalkit serve --site "$OUT" --port "$PORT"
