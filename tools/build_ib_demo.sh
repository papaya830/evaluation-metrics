#!/usr/bin/env bash
# LEGACY entrypoint, kept so old habits still work on macOS and Linux. It only forwards to the portable launcher tools/ib_demo.py
# (which also runs on Windows: see README "InteractionBench page (Brian's results)"). Nothing here assumes a home-folder layout:
# every input is given explicitly through these variables, and every Python step runs with $PYTHON (the one with ".[ib-web]" installed).
#   IB_WORK       work folder (reports, converted clips, build logs)             required
#   MANIFEST      manifest.json of the runs                                       default $IB_WORK/manifest.json
#   IB_REPO       InteractionBench checkout (read only)                           required
#   GODOT         Godot 4.4.1 executable (macOS: Godot.app)                       required
#   WEB_TEMPLATE  web_nothreads_release.zip of the Godot 4.4.1 export templates   required
#   PYTHON        the Python to use                                               default python3
# Usage: IB_WORK=... IB_REPO=... GODOT=... WEB_TEMPLATE=... bash tools/build_ib_demo.sh [port]   then open http://127.0.0.1:<port>/index.html
set -euo pipefail
: "${IB_WORK:?set IB_WORK (the work folder); see tools/ib_demo.py --help}"
: "${IB_REPO:?set IB_REPO (an InteractionBench checkout)}"
: "${GODOT:?set GODOT (the Godot 4.4.1 executable)}"
: "${WEB_TEMPLATE:?set WEB_TEMPLATE (web_nothreads_release.zip of Godot 4.4.1)}"
exec "${PYTHON:-python3}" "$(dirname "$0")/ib_demo.py" build --manifest "${MANIFEST:-$IB_WORK/manifest.json}" --work "$IB_WORK" \
  --ib-repo "$IB_REPO" --godot "$GODOT" --web-template "$WEB_TEMPLATE" --serve --port "${1:-8766}"
