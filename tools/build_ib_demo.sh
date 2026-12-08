#!/bin/bash
# Brian's results in the page: convert his reference.json files, write the reports (kinematic + physics section), build his viewer with the replays, build the page, serve it.
# Everything is written outside the repo (IB_WORK) or into site/ (gitignored); nothing is committed. Needs the lab paths below (override with env vars).
# Usage: bash tools/build_ib_demo.sh [port]     then open http://127.0.0.1:<port>/index.html (Viewer tab; the viewer needs the server, not file://)
set -e
cd "$(dirname "$0")/.."
PORT=${1:-8766}
RUNS=${RUNS:-$HOME/evalmet/ib_runs/outputs}                          # <RUNS>/<clip>/{import,g1,runs/pd} as made by InteractionBench (see brian_outputs_plan.md)
WORK=${IB_WORK:-$HOME/evalmet/ib_runs}                               # common npz and reports go here
EXP=${EXP:-$HOME/evalmet/viewer_experiment}                          # Godot 4.4.1, its web templates, and a venv with mujoco + trimesh + scipy
GODOT=${GODOT:-$EXP/godot_bin/Godot_v4.4.1-stable_linux.x86_64}
VENV_PY=${VENV_PY:-$EXP/venv/bin/python}
IB_REPO=${IB_REPO:-$HOME/IB-retarget/InteractionBench}               # read only
EVAL_PY=${EVAL_PY:-$HOME/miniconda3/envs/evalkit/bin/python}
export PYTHONDONTWRITEBYTECODE=1
mkdir -p "$WORK/common" "$WORK/reports"
for c in 377 1137; do
  "$EVAL_PY" -m evalkit convert-ib --reference "$RUNS/$c/runs/pd/reference.json" --model "$RUNS/$c/g1/g1.xml" --import-dir "$RUNS/$c/import" --clip "$c" --out "$WORK/common"
  "$EVAL_PY" -m evalkit report --clips "$WORK/common/${c}_ib_gmr.npz" --robot-config configs/robots/g1_mjlab.yaml --out "$WORK/reports/${c}_pd" --expect-f1 '' --no-plots --no-color \
    --ib-outcome "$c=$RUNS/$c/runs/pd" --ib-model "$c=$RUNS/$c/g1/g1.xml" > "$WORK/reports/${c}_pd.stdout.txt"
done
[ -d site/ib_viewer3d ] || "$VENV_PY" tools/build_ib_viewer3d.py --godot "$GODOT" --templates-home "$EXP/xdg_data" --ib-repo "$IB_REPO" --run 377="$RUNS/377" --run 1137="$RUNS/1137" --out site/ib_viewer3d
OUT=site/ib_page_$(date +%m%d_%H%M%S)
"$EVAL_PY" tools/build_ib_page.py --report 377="$WORK/reports/377_pd/report.json" --report 1137="$WORK/reports/1137_pd/report.json" --npz-dir "$WORK/common" \
  --robot-config configs/robots/g1_mjlab.yaml --viewer3d site/ib_viewer3d --out "$OUT"
echo "open http://127.0.0.1:$PORT/index.html  (Viewer tab)"
exec "$EVAL_PY" -m evalkit serve --site "$OUT" --port "$PORT"
