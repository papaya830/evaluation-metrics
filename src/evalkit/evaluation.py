"""Evaluate one run, or evaluate runs again with a scenario: what the plugin's `evaluate` and `apply` do (evalkit/plugin.py is the interface, this is the work).

Both take and return plain JSON-able values (paths as text), so a host in another process can call them the same way. Nothing is written outside the folder the request names;
a folder that already holds a report is refused, never overwritten. No metric value or threshold is decided here: everything goes through `run_report`, `attach_outcomes` and the
scenario and threshold files exactly as `evalkit report` does.
"""
from __future__ import annotations

import dataclasses
import json
import tempfile
from pathlib import Path

REQUEST_KEYS = {"reference", "model", "human_import", "clip", "method", "robot", "out", "scenario", "outcome", "options", "thresholds", "metrics", "keypoint_profiles", "source", "clips_config"}
REQUIRED = ("reference", "model", "human_import", "clip", "method", "robot", "out")
OPTION_KEYS = {"height_ratio", "human_fps", "floor_height_m", "theta_m_s", "contact_tolerance_cm", "plots", "theme", "plot_tau_m", "expect_f1"}
THRESHOLD_OPTIONS = {"floor_height_m": "floor.height_m", "theta_m_s": "skating.theta_m_s", "contact_tolerance_cm": "contact.tolerance_cm"}
APPLY_KEYS = {"scenario", "units", "out", "metrics", "thresholds", "scenario_name"}
UNIT_KEYS = {"npz", "robot", "column", "outcome", "model", "profiles", "options"}
CURVED = ("handshake", "hug")


class RequestError(ValueError):
    """The request is malformed or names something that does not exist."""


def _check(request, allowed: set, required: tuple, what: str) -> None:
    if not isinstance(request, dict):
        raise RequestError(f"{what} must be an object")
    unknown = sorted(set(request) - allowed)
    if unknown:
        raise RequestError(f"{what}: unknown keys {unknown}; allowed: {sorted(allowed)}")
    missing = [k for k in required if k not in request]
    if missing:
        raise RequestError(f"{what}: missing keys {missing}")


def _robot(value):
    from .robot_config import find_robot_config, load_robot_config
    p = Path(str(value))
    if p.is_file():
        return load_robot_config(p), p
    return find_robot_config(str(value)), None


def _settings(path, options: dict):
    from .thresholds import ThresholdSettings
    cli = {THRESHOLD_OPTIONS[k]: (options[k], f"CLI flag --{k.replace('_', '-')}") for k in THRESHOLD_OPTIONS if options.get(k) is not None}
    return ThresholdSettings.load(path, cli=cli)


def _run_kwargs(settings, options: dict) -> dict:
    return dict(height_ratio=options.get("height_ratio"), floor_height=settings.value("floor.height_m"), theta=settings.value("skating.theta_m_s"),
                contact_tolerance_cm=settings.value("contact.tolerance_cm"), f1_taus=tuple(settings.value("f1.taus_m")), near_ground_m=settings.value("skating.near_ground_m"),
                settings=settings)


def physics_blocks(records: list) -> dict:
    """{column: {controller: physics_ib block}} of the primary keypoint profile of report.json records."""
    profiles = {r.get("keypoint_profile") for r in records}
    primary = "anatomical" if "anatomical" in profiles else next((r.get("keypoint_profile") for r in records), None)
    return {r["variant"]: r["result"]["physics_ib"] for r in records if r.get("keypoint_profile") == primary and "physics_ib" in r["result"]}


def write_curves(out: Path, report: Path, common: Path, robot_file, scenario) -> dict:
    """gap_curves.json of a handshake or hug report: the per-frame hand gap of every column, with a candidate per simulated run (`curves.with_physics`). Other scenarios have none."""
    from .curves import with_physics
    from .tools import export_gap_curves
    if scenario.name not in CURVED:
        return {"status": "not_available", "reason": f"per-frame hand-gap curves exist for handshake and hug only, not {scenario.name}"}
    with tempfile.TemporaryDirectory(prefix="evalkit-curves-") as site:       # the exporter writes only into a new folder below its site folder
        try:
            path = export_gap_curves.export(str(report), str(common), str(Path(site) / "export"), None, str(robot_file) if robot_file else None, site=Path(site),
                                            echo=lambda _line: None, scenario=scenario)
        except (export_gap_curves.ExportError, KeyError) as error:         # e.g. a run with no interaction window has no hand gap to export
            return {"status": "not_available", "reason": f"no per-frame hand-gap curve: {type(error).__name__}: {error}"}
        curves = json.loads(Path(path).read_text(encoding="utf-8"))
    curves = with_physics(curves, physics_blocks(json.loads(report.read_text(encoding="utf-8"))))
    (out / "gap_curves.json").write_text(json.dumps(curves, allow_nan=False), encoding="utf-8")
    return {"status": "available", "file": "gap_curves.json"}


def _listing(out: Path) -> dict:
    return {p.relative_to(out).as_posix(): str(p) for p in sorted(out.rglob("*")) if p.is_file()}


def evaluate_run(request: dict) -> dict:
    """Evaluate one run: its reference clip (and, with `outcome`, its simulated run) under a scenario. -> {"files": {name: path}, "facts": {...}, "report_schema": id}.

    request: reference (reference.json), model (robot MJCF), human_import (the import folder), clip, method, robot (a YAML file or a robot name), out (a folder that holds no report),
    and optionally scenario (a built-in name or a YAML file; default: the clips config's choice for the clip), outcome (a recorded run folder: adds the `physics_ib` section),
    thresholds (a thresholds config file), metrics (keys or presets), keypoint_profiles, source (a label), clips_config,
    options {height_ratio, human_fps, floor_height_m, theta_m_s, contact_tolerance_cm, plots, theme, plot_tau_m, expect_f1 "metric@tau=value"}."""
    _check(request, REQUEST_KEYS, REQUIRED, "evaluate request")
    options = dict(request.get("options") or {})
    unknown = sorted(set(options) - OPTION_KEYS)
    if unknown:
        raise RequestError(f"evaluate request: unknown options {unknown}; allowed: {sorted(OPTION_KEYS)}")
    from .adapters.ib import convert_reference, report_lines
    from .io import save_npz
    from .registry import DEFAULT_SELECTION, resolve
    from .report import run_report
    from .report_workflow import limits_by_model, report_text, write_outputs
    from .scenarios.scenario import load_scenario, scenario_for_clip
    from .schemas import REPORT_SCHEMA_ID
    from .summary import make_style, read_records, summary_json, summary_text
    out = Path(request["out"])
    if (out / "report.json").exists():
        raise RequestError(f"{out} already holds a report; evaluate into a new folder")
    cfg, robot_file = _robot(request["robot"])
    clip = convert_reference(request["reference"], request["model"], request["human_import"], cfg, clip_id=str(request["clip"]), method=str(request["method"]),
                             human_fps=float(options.get("human_fps", 30.0)))
    if request.get("scenario"):
        scn, origin = load_scenario(request["scenario"]), f"scenario {request['scenario']}"
    else:
        scn, origin = scenario_for_clip(str(request["clip"]), request.get("clips_config"))
    settings = _settings(request.get("thresholds"), options)
    runs = run_report([clip], scn, cfg, list(request["keypoint_profiles"]) if request.get("keypoint_profiles") else None,
                      source_files=[str(request.get("source") or Path(str(request["reference"])).name)], **_run_kwargs(settings, options))
    physics = {"status": "not_requested", "reason": "no outcome was given"}
    physics_part = ""
    if request.get("outcome"):
        from .ib_physics import attach_outcomes, physics_text
        attach_outcomes(runs, [clip], [(str(request["outcome"]), str(request["model"]))], lambda prof: cfg.with_profile(prof), lambda _c: scn, settings)
        physics_part, physics = physics_text(runs), {"status": "available"}
    keys = resolve(request.get("metrics") or DEFAULT_SELECTION)
    expect = None
    if options.get("expect_f1"):
        m, rest = options["expect_f1"].split("@")
        t, v = rest.split("=")
        expect = (m, float(t), float(v))
    out.mkdir(parents=True, exist_ok=True)
    text = report_text(runs, keys, origins=[f"SCENARIO: {origin}", *report_lines(clip)], physics_part=physics_part, expect=expect, limits=limits_by_model({"model": request["model"]}))
    written = write_outputs(runs, out, keys, text, plots=bool(options.get("plots", False)), theme=options.get("theme"), plot_tau=float(options.get("plot_tau_m", 0.2)))
    report = written[1]
    from .export_long import export_long
    export_long(str(report), str(out / "metrics_long.csv"), request.get("metrics"), echo=lambda _l: None)
    records = read_records([report])
    (out / "summary.txt").write_text(summary_text(records, make_style(None, True)) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(summary_json(records) + "\n", encoding="utf-8")
    common = out / "common"
    save_npz(clip, common / f"{clip.clip_id}_{clip.method}.npz")
    curves = write_curves(out, report, common, robot_file, scn)
    blocks = physics_blocks(records)
    if blocks and physics["status"] == "available":
        physics["coverage"] = next(((b.get("source") or {}).get("coverage") for per in blocks.values() for b in per.values()), None)
    from . import plugin
    (out / "evaluator.json").write_text(json.dumps(plugin.identity(), indent=1, allow_nan=False), encoding="utf-8")
    facts = {"scenario": scn.name, "scenario_origin": origin, "metrics": list(keys), "profiles": sorted({r.profile for r in runs}), "physics": physics, "curves": curves,
             "clip": {"frames": int(clip.n_frames), "fps": float(clip.fps)}, "robot": cfg.robot, "settings": {k: settings.value(k) for k in THRESHOLD_OPTIONS.values()}}
    return {"files": _listing(out), "facts": json.loads(json.dumps(facts, default=str, allow_nan=False)), "report_schema": REPORT_SCHEMA_ID}


def apply_job(job: dict) -> dict:
    """Evaluate runs again with a scenario (the Rules page's Apply). -> {"files", "records", "curves", "report_schema"}.

    job: scenario (a scenario document of the Rules page, checked against the scenario keys, or a built-in name / YAML file), units [{npz (a converted clip), robot (YAML file or name),
    column (the label the run gets), outcome + model (optional: adds the physics section), profiles, options}], out (a folder that holds no report), and optionally metrics,
    thresholds (a thresholds config file) and scenario_name (the interaction type the document is evaluated as)."""
    _check(job, APPLY_KEYS, ("scenario", "units", "out"), "apply job")
    if not isinstance(job["units"], list) or not job["units"]:
        raise RequestError("apply job: units must be a non-empty list")
    from .io import load_npz, save_npz
    from .report import json_records, run_report, write_json
    from .scenarios.scenario import load_scenario, scenario_from_dict
    from .schemas import REPORT_SCHEMA_ID
    out = Path(job["out"])
    if (out / "report.json").exists():
        raise RequestError(f"{out} already holds a report; apply into a new folder")
    if isinstance(job["scenario"], dict):
        document = json.loads(json.dumps(job["scenario"], allow_nan=False))
        if job.get("scenario_name"):
            document["name"] = job["scenario_name"]
        scn = scenario_from_dict(document)
    else:
        scn = load_scenario(job["scenario"])
    runs, clips, robot_files = [], [], {}
    for i, unit in enumerate(job["units"]):
        _check(unit, UNIT_KEYS, ("npz", "robot", "column"), f"apply job unit {i}")
        options = dict(unit.get("options") or {})
        cfg, robot_file = _robot(unit["robot"])
        clip = dataclasses.replace(load_npz(unit["npz"]), method=str(unit["column"]))
        settings = _settings(job.get("thresholds"), options)
        profiles = [p for p in (unit.get("profiles") or cfg.profile_names()) if p in cfg.profile_names()] or None
        unit_runs = run_report([clip], scn, cfg, profiles, source_files=[str(unit["npz"])], **_run_kwargs(settings, options))
        if unit.get("outcome"):
            from .ib_physics import attach_outcomes
            attach_outcomes(unit_runs, [clip], [(str(unit["outcome"]), str(unit["model"]))], lambda prof, cfg=cfg: cfg.with_profile(prof), lambda _c: scn, settings)
        runs += unit_runs
        clips.append(clip)
        robot_files[clip.method] = robot_file
    out.mkdir(parents=True, exist_ok=True)
    report = write_json(out / "report.json", runs)
    common = out / "common"
    for c in clips:
        save_npz(c, common / f"{c.clip_id}_{c.method}.npz")
    curves = write_curves(out, report, common, next(iter(robot_files.values())) if len(set(map(str, robot_files.values()))) == 1 else None, scn) if len({str(c.clip_id) for c in clips}) == 1 else \
        {"status": "not_available", "reason": "the units hold more than one clip; per-frame curves are exported for one clip"}
    return {"files": _listing(out), "records": json_records(runs), "curves": curves, "report_schema": REPORT_SCHEMA_ID}
