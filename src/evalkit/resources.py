"""Where the packaged evaluator resources live, and where writable files go.

The configs, scenario files, web pages, presets, robot profiles, tools and the third-party viewer files are package data of `evalkit`: they are found through
`importlib.resources`, never relative to a checkout, so every module finds them wherever the wheel was installed. Nothing is ever written below the package.
Writable locations are explicit:

- `site_root()`: built pages, exported curves and applied reports; `EVALKIT_SITE_ROOT`, else `./site` in the current folder;
- `user_dir()`: your own interaction types (written by the Library page); `EVALKIT_USER_DIR`, else `./configs/user` in the current folder.
Both can also be passed to the functions that write (`library.add_user_type(..., user_dir)`, `serve --user-dir`, the plugin's `call(..., {"user_dir": ...})`).
"""
from __future__ import annotations

import os
from importlib.resources import files
from pathlib import Path

PACKAGE_DIR = Path(str(files(__package__ or "evalkit")))
CONFIG_DIR = PACKAGE_DIR / "configs"
ROBOTS_DIR = CONFIG_DIR / "robots"
WEB_DIR = PACKAGE_DIR / "web"
PROTOTYPE_DIR = WEB_DIR / "metrics_prototype"
PRESETS_DIR = WEB_DIR / "presets"
TOOLS_DIR = PACKAGE_DIR / "tools"
THIRD_PARTY_DIR = PACKAGE_DIR / "third_party" / "ib_viewer"
SCENARIOS_DIR = PACKAGE_DIR / "scenarios"


def site_root() -> Path:
    """The writable folder for built pages and derived site data (see the module docstring)."""
    configured = os.environ.get("EVALKIT_SITE_ROOT")
    return Path(configured).expanduser() if configured else Path.cwd() / "site"


def user_dir() -> Path:
    """The writable folder for your own interaction types (see the module docstring)."""
    configured = os.environ.get("EVALKIT_USER_DIR")
    return Path(configured).expanduser() if configured else Path.cwd() / "configs" / "user"
