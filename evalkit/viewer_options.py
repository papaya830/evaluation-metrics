"""Options for the Viewer page: methods, modes and policies (configs/viewer_options.yaml). Read-only."""
from __future__ import annotations

from pathlib import Path

import yaml

OPTIONS = Path(__file__).resolve().parents[1] / "configs" / "viewer_options.yaml"


def viewer_options(options_path=None) -> dict:
    cfg = yaml.safe_load(Path(options_path or OPTIONS).read_text(encoding="utf-8"))
    return {"methods": list(cfg["methods"]), "modes": [{"available": True, **m} for m in cfg["modes"]], "policies": cfg["policies"]}
