"""The basis and the origin of every threshold a result used.

basis  (what the value rests on): guess | reported | observed | calibrated, plus a source text. For a scenario's thresholds it is read from the scenario
       file (`basis:`); for the others from configs/thresholds.yaml. A value with no stated basis is a `guess` whose source says so; it is never
       silently promoted.
origin (where the value used came from): "default" = read from a shipped file, with its name and sha256; "user" = anything else (a CLI flag, a
       clips.yaml override, a scenario file the user wrote or edited, the Rules page), with a `from` text.
Both are written into report.json (meta.thresholds) beside the value. Nothing here changes a threshold or a metric value.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

BASES = ("guess", "reported", "observed", "calibrated")
GLOBALS_PATH = Path(__file__).resolve().parents[1] / "configs" / "thresholds.yaml"
NOT_STATED = "not stated in the scenario file: a value without a source"
_cache = {}


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_basis(key: str, info) -> dict:
    """{basis, source} of one threshold as written in a file; ValueError for a basis outside the vocabulary."""
    if not isinstance(info, dict) or info.get("basis") not in BASES:
        raise ValueError(f"basis of {key!r} must be {{basis: one of {', '.join(BASES)}; source: text}}, got {info!r}")
    src = str(info.get("source") or "").strip()
    if not src:
        raise ValueError(f"basis of {key!r} needs a source text")
    return {"basis": info["basis"], "source": src}


def default_basis(source: str = NOT_STATED) -> dict:
    return {"basis": "guess", "source": source}


def load_global_basis(path=None) -> dict:
    """key -> {name, unit, basis, source, defined_in, changeable} from configs/thresholds.yaml."""
    p = Path(path or GLOBALS_PATH)
    key = str(p.resolve())
    if key not in _cache:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        _cache[key] = {k: {**check_basis(k, v), "name": v.get("name", k), "unit": v.get("unit", ""), "defined_in": v.get("defined_in", ""),
                           "changeable": v.get("changeable", "")} for k, v in (doc.get("thresholds") or {}).items()}
    return _cache[key]


def origin_default(file: str, sha256: str, defined_in: str = None) -> dict:
    o = {"kind": "default", "from": "shipped default", "file": file, "sha256": sha256, "equals_shipped_default": True}
    if defined_in:
        o["defined_in"] = defined_in
    return o


def origin_user(source: str, file: str = None, sha256: str = None, equals_shipped_default=None) -> dict:
    return {"kind": "user", "from": source, "file": file, "sha256": sha256, "equals_shipped_default": equals_shipped_default}


def entry(value, unit: str, basis: dict, origin: dict, name: str = None, changeable: str = None) -> dict:
    out = {"value": value, "unit": unit, "basis": basis["basis"], "basis_source": basis["source"], "origin": origin}
    if name:
        out["name"] = name
    if changeable:
        out["changeable"] = changeable
    return out


def global_entry(key: str, value, user_from: str = None, default_value=None, check_default: bool = False) -> dict:
    """The record of one non-scenario threshold. user_from: where a non-default value came from (a CLI flag, 'caller argument'); with check_default,
    a value that differs from default_value is a user value even when nobody said where it came from."""
    info = load_global_basis()[key]
    if user_from is None and check_default and default_value is not None and _differs(value, default_value):
        user_from = "caller argument (differs from the shipped default)"
    if user_from is not None:
        origin = origin_user(user_from, equals_shipped_default=(not _differs(value, default_value)) if default_value is not None else None)
    else:
        origin = origin_default(GLOBALS_PATH.relative_to(GLOBALS_PATH.parents[1]).as_posix(), sha256_file(GLOBALS_PATH), info["defined_in"])
    return entry(value, info["unit"], info, origin, info["name"], info["changeable"])


def _differs(a, b) -> bool:
    try:
        return list(a) != list(b)
    except TypeError:
        return a != b


def threshold_phrase(value, unit: str, origin: dict) -> str:
    """'at default threshold 0.3 m' for a shipped value, 'at user threshold 0.25 m' for a value the user set; the label a yes/no carries."""
    kind = "user" if (origin or {}).get("kind") == "user" else "default"
    return f"at {kind} threshold {format_value(value)}{(' ' + unit) if unit else ''}"


def summarize(entries: dict) -> dict:
    """{guess: n, reported: n, observed: n, calibrated: n, total: n, user: n} over a dict of threshold records."""
    out = {b: 0 for b in BASES}
    for e in entries.values():
        out[e["basis"]] += 1
    out["total"] = sum(out[b] for b in BASES)
    out["user"] = sum(1 for e in entries.values() if (e.get("origin") or {}).get("kind") == "user")
    return out


def summary_text(counts: dict) -> str:
    return ", ".join(f"{b}: {counts[b]}" for b in BASES)


# which thresholds each registry metric depends on (the long CSV names them beside the value). "success.*" and "window" expand to the keys a result holds.
WINDOW_KEYS = ("trigger.tau_m", "trigger.k_frames", "trigger.margin_m")
METRIC_THRESHOLDS = {
    "foot_skating_duration": ("skating.theta_m_s", "skating.near_ground_m"), "foot_skating_max_velocity": ("skating.near_ground_m",),
    "foot_penetration_duration": ("floor.height_m",), "foot_penetration_max_depth": ("floor.height_m",), "penetration_duration_tol_1cm": ("floor.height_m",),
    "true_sole_foot_height": ("floor.height_m",), "sphere_inter_robot_penetration": ("contact.tolerance_cm",),
    "contact_prf1": ("f1.taus_m",), "contact_prf1_in_window": ("f1.taus_m", "window"),
    "task_success": ("success.*", "window"), "wrist_in_torso_share": ("torso_box.depth_m", "window"), "wrist_to_torso_box_distance": ("torso_box.depth_m", "window"),
    "hand_gap": ("window",), "hand_gap_wrist_min4_hug": ("window",), "hand_gap_wrist_rr_handshake": ("window",),
    "hand_gap_handbody_min4_hug": ("window",), "hand_gap_handbody_rr_handshake": ("window",)}
NOT_RECORDED = "not recorded"


def format_value(v) -> str:
    """A threshold value as text, the same way web/metrics_prototype/js/00_core.js writes it: 30.0 -> '30', 0.35 -> '0.35', a list as '[0.2, 0.35]'."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(format_value(x) for x in v) + "]"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def keys_for_metric(metric_key: str, thresholds: dict) -> list:
    out = []
    for k in METRIC_THRESHOLDS.get(metric_key, ()):
        out += (list(WINDOW_KEYS) if k == "window" else [x for x in thresholds if x.startswith("success.")] if k == "success.*" else [k])
    return [k for k in out if k in thresholds]


def describe_for_metric(metric_key: str, thresholds) -> tuple:
    """(threshold text, basis text, origin text) for one metric, aligned item by item ('; '-separated), for the CSV exports. A metric with no
    threshold gives ('', '', ''); a metric that has some but whose report recorded none gives 'not recorded' in all three."""
    if metric_key not in METRIC_THRESHOLDS:
        return "", "", ""
    if not thresholds:
        return NOT_RECORDED, NOT_RECORDED, NOT_RECORDED
    ks = keys_for_metric(metric_key, thresholds)
    return ("; ".join(f"{k}={format_value(thresholds[k]['value'])}{(' ' + thresholds[k]['unit']) if thresholds[k]['unit'] else ''}" for k in ks),
            "; ".join(thresholds[k]["basis"] for k in ks), "; ".join(thresholds[k]["origin"]["kind"] for k in ks))
