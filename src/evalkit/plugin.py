"""evalkit as a plugin of InteractionBench: one object, found through the entry point group `interactionbench.evaluators`, that a host calls instead of importing evalkit internals.

    [project.entry-points."interactionbench.evaluators"]
    evalkit = "evalkit.plugin:get_evaluator"

The host loads it (`importlib.metadata.entry_points(group="interactionbench.evaluators")`), checks `API_VERSION[0]` and then uses only these members:

    info()            identity (name, version, code digest, runtime), the schemas it writes and reads, what this installation can do
    metrics()         the metrics it knows: key, stage, unit, scope, origin, status
    evaluate(request) one run -> its report files and facts (evalkit.evaluation.evaluate_run)
    apply(job)        runs again with a scenario (evalkit.evaluation.apply_job)
    page_data(records) the data of the metrics page for report.json records
    resources()       the folders of the packaged pages, configs, scenarios and viewer patch (importlib.resources, never a checkout path)
    call(op, payload) the smaller services: scenario.check, scenario.build, library.types, library.add_type, site.export, overview.build

Arguments and results are plain JSON values (paths as text). The API version is (major, minor): a minor version only adds members and keys; a host that wants a newer minor than
the plugin has asks `info()` first. Metric values, thresholds and report keys are the plugin's: a host never recomputes them.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from functools import lru_cache
from pathlib import Path

from . import resources as RS

API_VERSION = (1, 0)
NAME = "evalkit"
DISTRIBUTION = "interaction-eval"
ENTRY_POINT_GROUP = "interactionbench.evaluators"
PER_FRAME_METRICS = ("hand_gap_wrist_rr_handshake", "hand_gap_wrist_min4_hug")      # the metrics whose per-frame series the page and the rules read (gap_curves.json)
CAPABILITY_MODULES = {"simulation": ("mujoco",), "web_build": ("mujoco", "trimesh", "scipy"), "video": ("PIL", "imageio_ffmpeg")}


class PluginError(ValueError):
    """A call the plugin cannot answer: an unknown operation, a malformed payload."""


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(DISTRIBUTION)
    except PackageNotFoundError:
        return "0+unknown"


@lru_cache(maxsize=1)
def code_sha256() -> str:
    """A digest of every `.py`, `.yaml` and `.json` file of the package outside `web/` (the metrics, adapters, scenarios, thresholds and configs: whatever decides a number).
    The web pages and the viewer patch are not in it; a change there is a change of `resources()`, not of a metric."""
    digest = hashlib.sha256()
    for path in sorted(RS.PACKAGE_DIR.rglob("*")):
        rel = path.relative_to(RS.PACKAGE_DIR)
        if not path.is_file() or "__pycache__" in rel.parts or rel.parts[0] == "web" or path.suffix not in (".py", ".yaml", ".json"):
            continue
        digest.update(f"{rel.as_posix()}\0".encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def capabilities() -> dict:
    """What this installation can do: "available", or "not_available: <module>" naming the first missing module of the extra."""
    out = {}
    for name, modules in CAPABILITY_MODULES.items():
        missing = next((m for m in modules if importlib.util.find_spec(m) is None), None)
        out[name] = "available" if missing is None else f"not_available: {missing}"
    return out


def _runtime() -> dict:
    from importlib.metadata import PackageNotFoundError, version
    out = {}
    for dist in ("numpy", "PyYAML", "matplotlib", "mujoco", "trimesh", "scipy"):
        try:
            out[dist] = version(dist)
        except PackageNotFoundError:
            out[dist] = None
    return out


def schemas() -> dict:
    """The versioned formats: what the host may rely on."""
    from .schemas import FAMILIES, RULES_VERSION, schema_id
    from .scenarios.scenario import SCENARIO_KEYS
    where = {"report": "the `schema` and `schema_version` keys of every record of report.json", "physics_ib": "each block of `result.physics_ib` in a report.json record",
             "gap_curves": "gap_curves.json", "page_data": "the dict `page_data()` returns, embedded in the page"}
    return {**{f: {"id": schema_id(f), "version": FAMILIES[f][1], "where": where[f]} for f in FAMILIES},
            "rules": {"rules_version": RULES_VERSION}, "thresholds": {"thresholds_version": 1}, "scenario_keys": list(SCENARIO_KEYS)}


def identity() -> dict:
    """What produced a result: written beside every evaluation as evaluator.json."""
    return {"name": NAME, "distribution": DISTRIBUTION, "version": _version(), "api_version": list(API_VERSION), "code_sha256": code_sha256(),
            "code_sha256_covers": ".py, .yaml and .json files of the package outside web/", "runtime": _runtime(), "schemas": schemas()}


def _only(payload, allowed: set, what: str, required: tuple = ()) -> dict:
    if not isinstance(payload, dict):
        raise PluginError(f"{what}: the payload must be an object")
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise PluginError(f"{what}: unknown keys {unknown}; allowed: {sorted(allowed)}")
    missing = [k for k in required if k not in payload]
    if missing:
        raise PluginError(f"{what}: missing keys {missing}")
    return payload


def _check_scenario(p):
    from .cli_util import to_jsonable
    from .scenario_check import check_clip
    p = _only(p, {"clip", "npz", "clips_config", "scenario"}, "scenario.check", ("clip", "npz"))
    return to_jsonable(check_clip(str(p["clip"]), p["npz"], p.get("clips_config"), scenario=p.get("scenario")))


def _build_scenario(p):
    from .scenarios.builder import scenario_yaml, sentence
    p = _only(p, {"choices"}, "scenario.build", ("choices",))
    try:
        return {"yaml": scenario_yaml(p["choices"]), "sentence": sentence(p["choices"])}
    except (KeyError, TypeError) as error:
        raise PluginError(f"scenario.build: the choices are incomplete or malformed ({error})") from error


def _library_types(p):
    from .cli_util import to_jsonable
    from .library import library_data
    p = _only(p, {"user_dir"}, "library.types")
    return to_jsonable({"types": library_data(user_dir=p.get("user_dir") or RS.user_dir())["types"]})


def _add_type(p):
    from .library import add_user_type, library_data
    p = _only(p, {"name", "based_on", "user_dir"}, "library.add_type", ("name", "based_on"))
    user_dir = p.get("user_dir") or RS.user_dir()
    added = add_user_type(p["name"], p["based_on"], user_dir)
    return {"added": added["id"], "types": library_data(user_dir=user_dir)["types"]}


def _export_site(p):
    from .site import export_site
    keys = {"report_dirs", "out", "videos_dir", "videos_config", "npz_dir", "robot_config", "metrics", "index", "runs_root", "charts_dir", "composites_dir"}
    p = _only(p, keys, "site.export", ("report_dirs", "out"))
    kwargs = {k: v for k, v in p.items() if k not in ("report_dirs", "out")}
    manifest = export_site(p["report_dirs"], p["out"], echo=lambda _l: None, **kwargs)
    return {"out": str(p["out"]), "manifest": str(manifest)}


def _build_overview(p):
    from .overview_site import build_overview
    p = _only(p, {"manifest", "out", "runs_root", "npz_dir", "clips_config", "charts_dir", "composites_dir"}, "overview.build", ("manifest", "out"))
    kwargs = {k: v for k, v in p.items() if k not in ("manifest", "out")}
    data = build_overview(p["manifest"], p["out"], echo=lambda _l: None, **kwargs)
    return {"out": str(p["out"]), "file": str(data)}


OPERATIONS = {"scenario.check": _check_scenario, "scenario.build": _build_scenario, "library.types": _library_types, "library.add_type": _add_type,
              "site.export": _export_site, "overview.build": _build_overview}


class Evaluator:
    """The object `get_evaluator()` returns (see the module docstring)."""
    api_version = API_VERSION

    def info(self) -> dict:
        return {**identity(), "capabilities": capabilities(), "operations": sorted(OPERATIONS)}

    def metrics(self) -> list:
        from .registry import load_registry
        return [{"key": k, "stage": r["stage"], "unit": r["unit"], "scope": r["scope"], "origin": r["origin"], "status": r["status"], "source_required": r["source_required"],
                 "verified_against_paper": r["verified_against_paper"], "definition": r["definition"], "per_frame": k in PER_FRAME_METRICS} for k, r in load_registry().items()]

    def evaluate(self, request: dict) -> dict:
        from .evaluation import evaluate_run
        return evaluate_run(request)

    def apply(self, job: dict) -> dict:
        from .evaluation import apply_job
        return apply_job(job)

    def page_data(self, records: list) -> dict:
        from .cli_util import to_jsonable
        from .page_data import page_data_from_records
        return to_jsonable(page_data_from_records(records))

    def resources(self) -> dict:
        return {"package": str(RS.PACKAGE_DIR), "configs": str(RS.CONFIG_DIR), "robots": str(RS.ROBOTS_DIR), "scenarios": str(RS.SCENARIOS_DIR), "web": str(RS.WEB_DIR),
                "prototype": str(RS.PROTOTYPE_DIR), "presets": str(RS.PRESETS_DIR), "tools": str(RS.TOOLS_DIR), "third_party": str(RS.THIRD_PARTY_DIR),
                "viewer_patch": str(RS.THIRD_PARTY_DIR / "viewer.patch")}

    def call(self, operation: str, payload: dict | None = None) -> dict:
        if operation not in OPERATIONS:
            raise PluginError(f"unknown operation {operation!r}; operations: {sorted(OPERATIONS)}")
        return OPERATIONS[operation]({} if payload is None else payload)


def get_evaluator() -> Evaluator:
    """The entry point of the group `interactionbench.evaluators`."""
    return Evaluator()


def _dump(value) -> str:   # for `python -m evalkit.plugin`: the identity a host would read
    return json.dumps(value, indent=1, sort_keys=True)


if __name__ == "__main__":
    print(_dump(get_evaluator().info()))
