"""Read the manifest of InteractionBench runs the Brian page may show (see tools/build_ib_data.py). Paths in it are relative to the manifest.

A run is one clip with one retargeter; it has one reference.json (every outcome folder carries a byte-identical copy of it) and one or more outcomes
(one per controller). The NAMES of the retargeter and of each controller are read from the saved metadata (the reference's provenance, the outcome's
manifest), never typed here: the manifest only says where the folders are.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

# how a saved id is shown to the reader; an id that is not listed is shown upper-cased
DISPLAY = {"gmr": "GMR", "omni": "OmniRetarget", "pd": "PD", "yahmp": "YAHMP"}


def display(name: str) -> str:
    return DISPLAY.get(name, str(name).upper())


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def retargeter_of(reference: Path) -> str:
    doc = json.loads(Path(reference).read_text(encoding="utf-8"))
    name = (((doc.get("provenance") or {}).get("retargeter") or {}).get("identity") or {}).get("name")
    if not name:
        raise SystemExit(f"{reference}: the reference does not record its retargeter")
    return str(name)


def controller_of(outcome: Path) -> str:
    con = sqlite3.connect(f"file:{Path(outcome).resolve() / 'run.sqlite3'}?mode=ro&immutable=1", uri=True)
    try:
        man = json.loads(con.execute("select manifest from run").fetchone()[0])
    finally:
        con.close()
    name = ((man.get("setup") or {}).get("controller") or {}).get("name")
    if not name:
        raise SystemExit(f"{outcome}: the outcome does not record its controller")
    return str(name)


def load(path) -> dict:
    path = Path(path).resolve()
    doc = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    runs = []
    for r in doc["runs"]:
        outcomes = [(base / o).resolve() for o in r["outcomes"]]
        refs = {sha256(o / "reference.json") for o in outcomes}
        if len(refs) != 1:
            raise SystemExit(f"clip {r['clip']} {r['retargeter']}: its outcomes do not share one reference.json")
        reference = outcomes[0] / "reference.json"
        ret = retargeter_of(reference)
        if ret != r["retargeter"]:
            raise SystemExit(f"clip {r['clip']}: the manifest says {r['retargeter']!r}, the reference's provenance says {ret!r}")
        ctls = [controller_of(o) for o in outcomes]
        if len(set(ctls)) != len(ctls):
            raise SystemExit(f"clip {r['clip']} {ret}: two outcomes with the same controller {ctls}")
        runs.append({"clip": str(r["clip"]), "retargeter": ret, "method": "ib_" + ret, "import": (base / r["import"]).resolve(), "model": (base / r["model"]).resolve(),
                     "reference": reference, "outcomes": dict(zip(ctls, outcomes))})
    return {"retargeters": list(doc["retargeters"]), "controllers": list(doc["controllers"]), "runs": runs, "missing": dict(doc.get("missing") or {}), "base": base}
