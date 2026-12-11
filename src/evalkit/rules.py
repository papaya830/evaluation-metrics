"""User-defined pass/fail rules over values already stored in report.json (`evalkit summary --rules FILE`). Read-only.

The tool gives no verdict of its own: a rule is met, not met, or not evaluated, and a candidate gets "rules met N of M"
(M counts only evaluated rules). A cell that is n/a, not_run or ran is NEVER counted as met or not met. The success row of
the report is not a rule metric: it stays a built-in v1 row, listed apart.
Rules file v1 (YAML or JSON): rules_version, interaction_type, rules[] of {id, metric, must_be, value{value, unit, source}}
and an optional share_of_window{value, unit, source} (hand gap only; needs the per-frame curve, which report.json does not hold: pass it as table["curves"], see attach_curves).
evalkit/web/rules_core.js mirrors this module for the page; tests/test_rules.py runs both on the same cases.
"""
from __future__ import annotations

import math
from decimal import Decimal
import re
import textwrap

import yaml

from .curves import physics_candidate

RULES_VERSION = 1
MUST_BE = ("at_most", "at_least")
SOURCES = ("guess", "model_guess", "reported", "observed", "calibrated")
SHARE_METRICS = ("hand_gap_wrist_rr_handshake",)     # the only metric with an exported per-frame curve
SHARE_UNIT = "percent"
TOP_KEYS = ("rules_version", "interaction_type", "rules")
RULE_KEYS = ("id", "metric", "must_be", "value", "share_of_window", "hard_limit")
VALUE_KEYS = ("value", "unit", "source")
HARD_LIMIT_KEYS = VALUE_KEYS + ("origin", "scenario_file", "scenario_sha256")   # origin: who set the limit; scenario_*: the shipped file a default was adopted from
LIMIT_ORIGINS = ("reader", "default_adopted")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
SYMBOL = {"at_most": "<=", "at_least": ">="}
WORDS = {"at_most": "at most", "at_least": "at least"}


class RulesError(ValueError):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def metric_rows(table) -> dict:
    """key -> row for the rows a rule may name: every row except the built-in success group."""
    return {r["key"]: r for g in table["groups"] if g["group"] != "success" for r in g["rows"]}


def load_text(text) -> dict:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise RulesError([f"file: not valid YAML or JSON ({str(e).splitlines()[0] if str(e) else 'parse error'})"])
    return doc


def _value_block(v, path, errs, allowed=VALUE_KEYS):
    if not isinstance(v, dict):
        errs.append(f"{path}: must be a mapping with value, unit, source")
        return None
    for k in v:
        if k not in allowed:
            errs.append(f"{path}.{k}: unknown key")
    for k in VALUE_KEYS:
        if k not in v:
            errs.append(f"{path}.{k}: missing")
    if "value" in v and not _num(v["value"]):
        errs.append(f"{path}.value: must be a finite number")
    if "unit" in v and not isinstance(v["unit"], str):
        errs.append(f"{path}.unit: must be text")
    if "source" in v and v["source"] not in SOURCES:
        errs.append(f"{path}.source: must be one of {', '.join(SOURCES)}")
    return v


def _check_limit_origin(hl, path, errs):
    """origin is optional (a file without it reads as set by the reader); a default adopted by the reader names the shipped scenario file and its sha256."""
    origin = hl.get("origin", "reader")
    if origin not in LIMIT_ORIGINS:
        errs.append(f"{path}.origin: must be one of {', '.join(LIMIT_ORIGINS)}")
    if origin == "default_adopted":
        if not isinstance(hl.get("scenario_file"), str) or not NAME_RE.match(hl.get("scenario_file", "")):
            errs.append(f"{path}.scenario_file: a default adopted by the reader names the scenario file it came from")
        if not isinstance(hl.get("scenario_sha256"), str) or not SHA256_RE.match(hl.get("scenario_sha256", "")):
            errs.append(f"{path}.scenario_sha256: must be the 64 hex digits of that file's sha256")
    elif "scenario_file" in hl or "scenario_sha256" in hl:
        errs.append(f"{path}: scenario_file and scenario_sha256 belong to origin default_adopted only")


def validate(doc, tables) -> dict:
    """The rules document, or RulesError listing every problem with its key path. `tables` are summary.build() tables."""
    errs = []
    if not isinstance(doc, dict):
        raise RulesError(["file: top level must be a mapping"])
    for k in doc:
        if k not in TOP_KEYS:
            errs.append(f"{k}: unknown key")
    if doc.get("rules_version") != RULES_VERSION or isinstance(doc.get("rules_version"), bool):
        errs.append(f"rules_version: must be {RULES_VERSION}")
    itype = doc.get("interaction_type")
    if not isinstance(itype, str) or not itype:
        errs.append("interaction_type: must be text such as handshake")
    rules = doc.get("rules")
    if not isinstance(rules, list):
        errs.append("rules: must be a list")
        rules = []
    same = [t for t in tables if (t.get("header") or {}).get("scenario") == itype]
    if isinstance(itype, str) and itype and not same:
        found = sorted({(t.get("header") or {}).get("scenario") for t in tables} - {None})
        errs.append(f"interaction_type: no clip of type {itype} in these reports (found: {', '.join(found) or 'none'})")
    keys = {}
    for t in same:
        for k, r in metric_rows(t).items():
            keys.setdefault(k, set()).add(r["unit"])
    seen = set()
    for i, r in enumerate(rules):
        p = f"rules[{i}]"
        if not isinstance(r, dict):
            errs.append(f"{p}: must be a mapping")
            continue
        for k in r:
            if k not in RULE_KEYS:
                errs.append(f"{p}.{k}: unknown key")
        rid = r.get("id")
        if not isinstance(rid, str) or not NAME_RE.match(rid):
            errs.append(f"{p}.id: must be letters, digits, _ . - only")
        elif rid in seen:
            errs.append(f"{p}.id: duplicate id {rid}")
        else:
            seen.add(rid)
        if r.get("must_be") not in MUST_BE:
            errs.append(f"{p}.must_be: must be one of {', '.join(MUST_BE)}")
        v = _value_block(r.get("value"), f"{p}.value", errs) if "value" in r else (errs.append(f"{p}.value: missing") or None)
        m = r.get("metric")
        if not isinstance(m, str) or not m:
            errs.append(f"{p}.metric: missing")
        elif same and m not in keys:
            errs.append(f"{p}.metric: {m} is not a metric in the data")
        elif same and isinstance(v, dict) and isinstance(v.get("unit"), str) and v["unit"] not in keys[m]:
            errs.append(f"{p}.value.unit: {v['unit']!r} differs from the unit of {m} in the data ({', '.join(repr(u) for u in sorted(keys[m]))})")
        if "hard_limit" in r:   # the automatic-fail value: same unit as the target, and PAST it (above for at_most, below for at_least)
            hl = _value_block(r["hard_limit"], f"{p}.hard_limit", errs, HARD_LIMIT_KEYS)
            if isinstance(hl, dict):
                _check_limit_origin(hl, f"{p}.hard_limit", errs)
            if isinstance(hl, dict) and isinstance(v, dict) and isinstance(hl.get("value"), (int, float)) and isinstance(v.get("value"), (int, float)):
                if hl.get("unit") != v.get("unit"):
                    errs.append(f"{p}.hard_limit.unit: must equal the unit of the target ({v.get('unit')!r})")
                if (hl["value"] < v["value"]) if r.get("must_be") == "at_most" else (hl["value"] > v["value"]):
                    errs.append(f"{p}.hard_limit.value: must be {'at least' if r.get('must_be') == 'at_most' else 'at most'} the target (past it the clip fails)")
        if "share_of_window" in r:
            s = _value_block(r["share_of_window"], f"{p}.share_of_window", errs)
            if isinstance(s, dict):
                if s.get("unit") != SHARE_UNIT:
                    errs.append(f"{p}.share_of_window.unit: must be {SHARE_UNIT}")
                if _num(s.get("value")) and not 0 < s["value"] <= 100:
                    errs.append(f"{p}.share_of_window.value: must be above 0 and at most 100")
            if isinstance(m, str) and m not in SHARE_METRICS:
                errs.append(f"{p}.share_of_window: only offered for {', '.join(SHARE_METRICS)} (the only metric with a per-frame curve)")
    if errs:
        raise RulesError(errs)
    return doc


def _series(table, metric, cand):
    """The per-frame series of `cand` for the metric the table's curves are about (the hand gap), or None. `table["curves"]` has the page's shape:
    {"metric", "candidates": {name: {"values": [...], "windows": [[start, end), ...]}}}; evalkit/web/rules_core.js reads the same."""
    cv = table.get("curves")
    c = cv and cv.get("metric") == metric and (cv.get("candidates") or {}).get(cand)
    return c if c and isinstance(c.get("values"), list) and isinstance(c.get("windows"), list) else None


def _window_frames(ser):
    for a, b in ser["windows"]:
        yield from range(a, min(b, len(ser["values"])))


def frames_past_limit(ser, limit, must_be) -> list:
    """The window frames strictly past the limit (above for at_most, below for at_least), in order: a value exactly at the limit is not past it. The one rule of the verdict and of
    every export; rules_core.js `framesPastLimit` is the same rule for the page."""
    v = ser["values"]
    return [i for i in _window_frames(ser) if (v[i] > limit if must_be == "at_most" else v[i] < limit)]


def worst_frame(ser, must_be):
    """The window frame with the largest value (at_most) or the smallest (at_least); the first of equal ones; None when the windows hold no frame."""
    v, wf = ser["values"], None
    for i in _window_frames(ser):
        if wf is None or (v[i] > v[wf] if must_be == "at_most" else v[i] < v[wf]):
            wf = i
    return wf


def _window_share(table, cand, must_be, lim):
    c = (table.get("curves") or {}).get("candidates", {}).get(cand)
    if not c or not isinstance(c.get("values"), list) or not isinstance(c.get("windows"), list):
        return None
    n = hit = 0
    for i in _window_frames(c):
        n += 1
        hit += (c["values"][i] <= lim) if must_be == "at_most" else (c["values"][i] >= lim)
    return 100 * hit / n if n else None


def evaluate(doc, table) -> dict:
    """{'columns', 'rows': [{'rule', 'cells': [{'status': met|not met|fails|not evaluated, 'value', 'reason', ...}]}], 'counts': [{'met', 'evaluated', 'not_evaluated'}]}

    A table with `curves` (the hand gap's per-frame series, see `_series`) is read the way the page reads it: the worst window frame, and a hard limit fails the run when ANY window frame
    is strictly past it (`first_frame`, `first_value`, `frames_past_limit`); the share of the window comes from the series. Without curves a hard limit is checked on the whole-clip number."""
    rows = metric_rows(table)
    with_limit = any("hard_limit" in r for r in doc["rules"])   # counts gets a `fails` key only then, so the older shape is unchanged
    out_rows, counts = [], [dict(met=0, evaluated=0, not_evaluated=0, **({"fails": 0} if with_limit else {})) for _ in table["columns"]]
    for rule in doc["rules"]:
        row = rows.get(rule["metric"])
        cells = []
        for i, col in enumerate(table["columns"]):
            if row is None:
                c = {"status": "not evaluated", "value": None, "reason": f"{rule['metric']} is not in this report"}
            else:
                cell = row["cells"][i]
                if cell["status"] != "ok" or cell["value"] is None:
                    why = cell.get("reason") or "no value computed"
                    c = {"status": "not evaluated", "value": None, "reason": {"na": "n/a: ", "not_run": "not run: ", "ran": ""}.get(cell["status"], "") + why}
                elif "share_of_window" in rule:
                    sh = _window_share(table, col, rule["must_be"], rule["value"]["value"])
                    if sh is None:
                        c = {"status": "not evaluated", "value": None, "reason": "share of window needs the per-frame curve, which report.json does not hold (the page has it)"}
                    else:
                        c = {"status": "met" if sh >= rule["share_of_window"]["value"] else "not met", "value": sh, "reason": "", "share": True}
                else:
                    lim, v = rule["value"]["value"], cell["value"]
                    ok = v <= lim if rule["must_be"] == "at_most" else v >= lim
                    c = {"status": "met" if ok else "not met", "value": v, "reason": ""}
                    ser = _series(table, rule["metric"], col)
                    if ser:   # the worst frame of the window
                        wf = worst_frame(ser, rule["must_be"])
                        if wf is not None:
                            c["worst_frame"], c["worst_value"] = wf, ser["values"][wf]
                    if "hard_limit" in rule:   # past the hard limit: the clip fails
                        hl = rule["hard_limit"]["value"]
                        probe = c["worst_value"] if "worst_value" in c else v
                        if ser:   # per-frame: the frames past the limit, the first of them is where it was crossed
                            past = frames_past_limit(ser, hl, rule["must_be"])
                            if past:
                                c.update(status="fails", value=probe, limit=hl, first_frame=past[0], first_value=ser["values"][past[0]], frames_past_limit=len(past))
                        elif probe > hl if rule["must_be"] == "at_most" else probe < hl:
                            c.update(status="fails", value=probe, limit=hl)
            cells.append(c)
            k = counts[i]
            if c["status"] == "not evaluated":
                k["not_evaluated"] += 1
            else:
                k["evaluated"] += 1
                k["met"] += c["status"] == "met"
                if "fails" in k:
                    k["fails"] += c["status"] == "fails"
        out_rows.append({"rule": rule, "cells": cells})
    return {"clip_id": table["clip_id"], "columns": table["columns"], "rows": out_rows, "counts": counts}


PHYSICS = "_physics_"


def evaluate_physics(doc, table) -> list:
    """The simulated runs of the hand-gap curve (candidate "<column>_physics_<controller>") against the reader's hard limit: [{column, controller, candidate, cells}]. Only the limit result is
    judged ("fails", "within limit", "no limit set"): no physics value is compared with a target. rules_core.js `evaluatePhysics` is the same."""
    cv, out = table.get("curves"), []
    if not cv:
        return out
    for key, ser in (cv.get("candidates") or {}).items():
        at = key.find(PHYSICS)
        if at < 0 or key[:at] not in table["columns"] or not isinstance(ser.get("values"), list) or not isinstance(ser.get("windows"), list):
            continue
        cells = []
        for rule in doc["rules"]:
            if rule["metric"] != cv.get("metric") or "share_of_window" in rule:
                continue
            c = {"rule": rule, "status": "within limit" if "hard_limit" in rule else "no limit set"}
            wf = worst_frame(ser, rule["must_be"])
            if wf is not None:
                c["worst_frame"], c["worst_value"] = wf, ser["values"][wf]
            if "hard_limit" in rule:
                past = frames_past_limit(ser, rule["hard_limit"]["value"], rule["must_be"])
                if past:
                    c.update(status="fails", first_frame=past[0], first_value=ser["values"][past[0]], frames_past_limit=len(past))
            cells.append(c)
        out.append({"column": key[:at], "controller": key[at + len(PHYSICS):], "candidate": key, "cells": cells})
    return out


STATE = {"met": "meets target", "not met": "does not meet target", "fails": "fails", "not evaluated": "not evaluated"}


def _limit_fields(rule) -> dict:
    hl = rule.get("hard_limit")
    return {"hard_limit": hl["value"] if hl else None, "hard_limit_origin": hl.get("origin", "reader") if hl else "none", "hard_limit_basis": hl["source"] if hl else None,
            "hard_limit_scenario": f"{hl['scenario_file']} sha256 {hl['scenario_sha256']}" if hl and hl.get("scenario_sha256") else None}


def verdicts(doc, table) -> list:
    """One entry per column: every target with its state, value, hard limit with its origin and basis, first frame past the limit and worst frame, and a count of each state; a column that has
    simulated runs gains `physics`, one entry per run with its limit result. This is `passing_targets` of a report.json record; rules_core.js `verdicts` is the same."""
    res, phys = evaluate(doc, table), evaluate_physics(doc, table)
    out = []
    for i, column in enumerate(table["columns"]):
        targets = []
        for r in res["rows"]:
            c, v = r["cells"][i], r["rule"]["value"]
            targets.append({"id": r["rule"]["id"], "metric": r["rule"]["metric"], "must_be": r["rule"]["must_be"], "target": v["value"], "unit": v["unit"], "state": STATE[c["status"]],
                            **_limit_fields(r["rule"]), "first_frame_past_limit": c.get("first_frame"), "frames_past_limit": c.get("frames_past_limit"),
                            "value": c.get("value"), "worst_frame": c.get("worst_frame"), "worst_value": c.get("worst_value")})
        n = lambda s: sum(t["state"] == s for t in targets)  # noqa: E731
        entry = {"column": column, "targets": targets, "counts": {"meets_target": n("meets target"), "does_not_meet_target": n("does not meet target"), "fails": n("fails"), "not_evaluated": n("not evaluated")}}
        physics = [{"controller": q["controller"], "candidate": q["candidate"],
                    "targets": [{"id": c["rule"]["id"], "metric": c["rule"]["metric"], "must_be": c["rule"]["must_be"], "target": c["rule"]["value"]["value"], "unit": c["rule"]["value"]["unit"],
                                 **_limit_fields(c["rule"]), "state": c["status"], "first_frame_past_limit": c.get("first_frame"), "frames_past_limit": c.get("frames_past_limit"),
                                 "worst_frame": c.get("worst_frame"), "worst_value": c.get("worst_value")} for c in q["cells"]]} for q in phys if q["column"] == column]
        if physics:
            entry["physics"] = physics
        out.append(entry)
    return out


def attach_curves(tables, curves, records=()) -> None:
    """Give each table the per-frame hand-gap series that `evaluate` needs (table["curves"]), as the page has them. `curves` is a list of gap_curves.json documents
    (tools/export_gap_curves.py, one per clip: the kinematic series of every column and the metric they belong to). For every simulated run of `records` (report.json records with a
    `physics_ib` block, primary keypoint profile) the series is read from the block (`interaction.series_cm.physics`, rounded to 4 decimals as the page does) and added as
    "<column>_physics_<controller>" with the window of its kinematic series; a candidate the document already holds is kept. A table whose clip has no curves document is left as it is."""
    from .schemas import check as check_schema
    for c in curves:
        check_schema(c, "gap_curves", "gap_curves.json")
    by_clip = {str(c["clip_id"]): c for c in curves}
    profiles = {r.get("keypoint_profile") for r in records}
    primary = "anatomical" if "anatomical" in profiles else next((r.get("keypoint_profile") for r in records), None)
    for t in tables:
        doc = by_clip.get(str(t["clip_id"]))
        if not doc:
            continue
        cv = {"metric": doc["metric"], "candidates": {k: dict(v) for k, v in doc["candidates"].items()}}
        for r in records:
            blocks = (r.get("result") or {}).get("physics_ib")
            kin = cv["candidates"].get(r.get("variant"))
            if str(r.get("clip_id")) != str(t["clip_id"]) or r.get("keypoint_profile") != primary or not blocks or kin is None:
                continue
            for ctl, b in blocks.items():
                cv["candidates"].setdefault(f"{r['variant']}{PHYSICS}{ctl}", physics_candidate(kin, b))
        t["curves"] = cv


def with_passing_targets(doc, records, tables) -> list:
    """The report.json records, each gaining the new key `passing_targets` (`verdicts` of its column) when the rules apply to its clip; every other key is unchanged."""
    out = []
    for rec in records:
        t = next((t for t in tables if str(t["clip_id"]) == str(rec["clip_id"]) and (t.get("header") or {}).get("scenario") == doc["interaction_type"] and rec["variant"] in t["columns"]), None)
        out.append(rec if t is None or not doc["rules"] else {**rec, "passing_targets": verdicts(doc, t)[t["columns"].index(rec["variant"])]})
    return out


def evaluate_all(doc, tables) -> list:
    return [evaluate(doc, t) for t in tables if (t.get("header") or {}).get("scenario") == doc["interaction_type"]]


def rule_text(rule) -> str:
    v = rule["value"]
    s = f"{rule['metric']} {WORDS[rule['must_be']]} {v['value']:g} {v['unit']}".rstrip() + f" [{v['source']}]"
    if "hard_limit" in rule:
        s += f"; fails past {rule['hard_limit']['value']:g} {rule['hard_limit']['unit']} [{rule['hard_limit']['source']}]"
    if "share_of_window" in rule:
        s += f" for at least {rule['share_of_window']['value']:g}% of the window [{rule['share_of_window']['source']}]"
    return s


def count_text(k) -> str:
    return f"rules met {k['met']} of {k['evaluated']}" + f" ({k['not_evaluated']} not evaluated)" if k["not_evaluated"] else f"rules met {k['met']} of {k['evaluated']}"


def render(doc, results, skipped=(), width=88) -> str:
    L = [f"Rules: interaction type {doc['interaction_type']}, rules_version {doc['rules_version']}",
         "Your rules, evaluated over values stored in report.json. The tool gives no overall verdict."]
    for sk in skipped:
        L.append(f"skipped clip {sk['clip_id']} (scenario {sk['scenario']})")
    for res in results:
        cols = res["columns"]
        L += ["", f"clip {res['clip_id']}   " + "   ".join(cols)]
        for r in res["rows"]:
            L += textwrap.wrap(f"{r['rule']['id']}: " + rule_text(r["rule"]), width, initial_indent="  ", subsequent_indent="      ")
            for col, c in zip(cols, r["cells"]):
                if c["status"] == "not evaluated":
                    L += textwrap.wrap(f"{col}: not evaluated: {c['reason']}", width, initial_indent="      ", subsequent_indent="        ")
                else:
                    L.append(f"      {col}: {c['status']} ({c['value']:.3g})" + (f"; first past the limit at frame {c['first_frame']}, worst frame {c['worst_frame']}" if "first_frame" in c else ""))
        L.append("  " + "; ".join(f"{col}: {count_text(k)}" for col, k in zip(cols, res["counts"])))
    return "\n".join(L)


# ---- file text: the same block style the page exports ------------------------------------------------------------

def _num_text(x) -> str:
    """Plain decimal, never an exponent (YAML 1.1 reads 1e-05 as text)."""
    return str(int(x)) if float(x).is_integer() else format(Decimal(repr(float(x))), "f")


def _vtext(v) -> str:
    out = "{value: %s, unit: %s, source: %s" % (_num_text(v["value"]), v["unit"] if v["unit"] != "" else "''", v["source"])
    for k in HARD_LIMIT_KEYS[len(VALUE_KEYS):]:   # only a hard limit carries these
        if k in v:
            out += f", {k}: {v[k]}"
    return out + "}"


def dump(doc) -> str:
    L = [f"rules_version: {doc['rules_version']}", f"interaction_type: {doc['interaction_type']}", "rules:" if doc["rules"] else "rules: []"]
    for r in doc["rules"]:
        L += [f"  - id: {r['id']}", f"    metric: {r['metric']}", f"    must_be: {r['must_be']}", f"    value: {_vtext(r['value'])}"]
        if "hard_limit" in r:
            L.append(f"    hard_limit: {_vtext(r['hard_limit'])}")
        if "share_of_window" in r:
            L.append(f"    share_of_window: {_vtext(r['share_of_window'])}")
    return "\n".join(L) + "\n"
