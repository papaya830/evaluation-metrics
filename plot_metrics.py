#!/usr/bin/env python3
"""Make slide-style metric charts from a data file. No numbers are typed in this script.

Input: long-format CSV, one row per (clip, variant, stage, metric):
  clip,variant,stage,metric,value,unit,better,degenerate,source
  1137,gmr,kinematic,hand_gap_cm,10.61,cm,lower,0,runs_fixed/1137/g1/gmr
Columns needed: clip, variant, stage, metric, value.
Optional: unit, better (lower|higher), degenerate (0/1), source.

stage: 'kinematic' or anything starting with 'pd' (e.g. pd_pinned_root).
variant: the retargeting method (gmr, omni, ...). Colour = variant, hatch = PD stage.

Usage:
  python plot_metrics.py results.csv --out charts/            # one figure per clip
  python plot_metrics.py results.csv --clip 1137 --metrics hand_gap_cm,pen_max_cm
  python plot_metrics.py results.csv --variants gmr,omni              # keep only these variants
  python plot_metrics.py --demo --out demo_charts/            # synthetic DEMO data only
  python plot_metrics.py long.csv --layout panels --variants gmr,omni \
      --reports-dir results --pd-root ~/isaac/interhuman/runs_fixed --out charts/
      # one panel per metric, fixed variant slots, scenario header, physics group from pd_on/physics_stats.json
"""
import argparse
import csv
import json
import statistics
import sys
from collections import OrderedDict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

PALETTE = ["#d9783f", "#4f86b8", "#4c9f6b", "#8a6bb0", "#b5a13a", "#6f6f6f"]


def is_pd(stage):
    return str(stage).lower().startswith("pd")


def load(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            try:
                r["value"] = float(r["value"])
            except (KeyError, ValueError):
                r["value"] = float("nan")
            r["degenerate"] = str(r.get("degenerate", "0")).strip().lower() in ("1", "true", "yes")
            rows.append(r)
    missing = {"clip", "variant", "stage", "metric", "value"} - set(rows[0].keys() if rows else [])
    if missing:
        sys.exit(f"CSV is missing columns: {sorted(missing)}")
    return rows


def warn_pd_equals_kinematic(rows):
    """A PD bar identical to its kinematic bar usually means PD was never scored."""
    idx = {(r["clip"], r["variant"], r["metric"], is_pd(r["stage"])): r["value"] for r in rows}
    for (clip, var, met, pd), v in idx.items():
        if pd and (clip, var, met, False) in idx and idx[(clip, var, met, False)] == v:
            print(f"WARNING: clip {clip} {var} {met}: PD value equals kinematic value ({v}). "
                  f"Check the PD number was computed from physics output, not the reference.")


def draw_clip(rows, clip, metrics, out_dir, title_note=""):
    sub = [r for r in rows if r["clip"] == clip and (not metrics or r["metric"] in metrics)]
    if not sub:
        print(f"no rows for clip {clip}")
        return None
    metric_list = list(OrderedDict.fromkeys(r["metric"] for r in sub))
    # bars: (variant, is_pd) in stable order
    bars = list(OrderedDict.fromkeys((r["variant"], is_pd(r["stage"])) for r in sub))
    variants = list(OrderedDict.fromkeys(b[0] for b in bars))
    colour = {v: PALETTE[i % len(PALETTE)] for i, v in enumerate(variants)}

    n = len(metric_list)
    cols = min(n, 3)
    nrows = -(-n // cols)
    fig, axes = plt.subplots(nrows, cols, figsize=(4.6 * cols, 3.9 * nrows), squeeze=False)
    for ax in axes.flat[n:]:
        ax.axis("off")

    for ax, met in zip(axes.flat, metric_list):
        mrows = [r for r in sub if r["metric"] == met]
        unit = next((r.get("unit") for r in mrows if r.get("unit")), "")
        better = next((r.get("better") for r in mrows if r.get("better")), "")
        arrow = {"lower": "lower is better", "higher": "higher is better"}.get(better, "")
        lookup = {(r["variant"], is_pd(r["stage"])): r for r in mrows}
        xs, vals = [], []
        for i, b in enumerate(bars):
            r = lookup.get(b)
            if r is None:
                continue
            h = "//" if b[1] else ""
            if r["degenerate"]:
                ax.bar(i, 0.0, color="none")
                ax.text(i, 0, "degenerate", rotation=90, ha="center", va="bottom", fontsize=8, color="#555")
                continue
            ax.bar(i, r["value"], color=colour[b[0]], hatch=h, edgecolor="white", linewidth=0.8)
            ax.annotate(f"{r['value']:.2f}", (i, r["value"]), ha="center", va="bottom",
                        fontsize=8, xytext=(0, 2), textcoords="offset points")
            vals.append(r["value"])
        ax.set_xticks(range(len(bars)))
        ax.set_xticklabels([("PD\n" if b[1] else "kin\n") + b[0] for b in bars], fontsize=7)
        ax.set_title(f"{met}" + (f" ({unit})" if unit else "") + (f"\n{arrow}" if arrow else ""), fontsize=10)
        if vals:
            ax.set_ylim(min(0, min(vals)) * 1.15, max(max(vals), 0) * 1.2 + 1e-9)
        ax.spines[["top", "right"]].set_visible(False)

    handles = [Patch(facecolor=colour[v], label=v) for v in variants]
    if any(b[1] for b in bars):
        handles += [Patch(facecolor="#bbb", label="kinematic"),
                    Patch(facecolor="#bbb", hatch="//", edgecolor="white", label="PD")]
    fig.legend(handles=handles, loc="upper right", fontsize=8, frameon=False)
    sources = sorted({r.get("source", "") for r in sub if r.get("source")})
    foot = "Values read from the data file; none typed. " + (f"Sources: {', '.join(sources)}" if sources else "")
    fig.suptitle(f"Clip {clip}: metrics by retargeting method {title_note}", fontsize=12, x=0.02, ha="left")
    fig.text(0.02, 0.005, foot[:200], fontsize=7, color="#555")
    fig.tight_layout(rect=(0, 0.03, 0.9 if len(handles) > 4 else 1, 0.95))
    out = Path(out_dir) / f"metrics_clip_{clip}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# --layout panels: one panel per metric, fixed variant slots, scenario header, physics group. Every plotted number is read
# from the long CSV, report.json or physics_stats.json; the structure below (slot order, colours) holds no results.
SLOTS = [("gmr", False), ("omni", False), ("gmr", True), ("omni", True)]     # (method, is_pd): gmr kin, omni kin, gmr PD, omni PD
METHOD_COLOUR = {"gmr": PALETTE[0], "omni": PALETTE[1]}
PHYSICS_PANELS = [  # (key, label, unit, better)
    ("max_depth_cm", "max_depth_cm", "cm", "lower"),
    ("median_force_n_excl_frame0", "median force_n, frame 0 excluded", "N", "lower"),
    ("track_rms_rad_mean", "track_rms_rad_mean", "rad", "lower"),
]


def slot_label(slot):
    return f"{slot[0]}\n{'PD' if slot[1] else 'kin'}"


def scenario_header(reports_dir, clip, method):
    """Header lines from the clip's report.json (primary 'anatomical' profile, first plotted method)."""
    recs = json.loads((Path(reports_dir) / clip / "report.json").read_text())
    rec = next((r for r in recs if r["variant"] == method and r.get("keypoint_profile") == "anatomical"), None)
    if rec is None:
        return [f"scenario: no report.json record for {clip}/{method}"], {}
    sc, meta = rec["result"]["scenario"], rec["result"]["meta"]
    fps, T = meta["fps"], meta["n_frames"]
    wins = sc["windows"]
    if wins:
        wtxt = "; ".join(f"frames {a}-{b - 1} = {a / fps:.2f}-{(b - 1) / fps:.2f} s" for a, b in wins)
        if wins == [[0, T]]:
            wtxt += " (the whole clip)"
        if wins[-1][1] == T and wins != [[0, T]]:
            wtxt += " (last window runs to the end of the clip)"
    else:
        wtxt = "none (no contact pairs)" if not sc["contact_pairs"] else "none found"
    trig = (f"tau {sc['tau_m']} m, k {sc['k_frames']} frames, margin {sc['margin_m']} m, hysteresis {sc['hysteresis']}"
            if sc["contact_pairs"] else "none (no contact pairs)")
    succ = sc["success"]
    stxt = "none" if succ["type"] == "none" else ", ".join(f"{k} {v}" for k, v in succ.items())
    lines = [f"scenario: {sc['scenario']}{'' if sc['tuned'] else ' (UNTUNED stub)'}   fps {fps}, {T} frames ({method} record)",
             f"human window: {wtxt}",
             f"trigger: {trig}     success rule: {stxt}"]
    return lines, {"scenario": sc["scenario"], "windows": wins, "fps": fps, "n_frames": T}


def read_physics(pd_root, clip, method):
    """{key: value} from <pd_root>/<clip>/g1/<method>/pd_on/physics_stats.json, or None if the file is absent."""
    f = Path(pd_root) / clip / "g1" / method / "pd_on" / "physics_stats.json"
    if not f.exists():
        return None, str(f)
    d = json.loads(f.read_text())
    force = d["per_frame"]["force_n"]
    return {"max_depth_cm": d["max_depth_cm"],
            "median_force_n_excl_frame0": statistics.median(force[1:]),
            "track_rms_rad_mean": d["track_rms_rad_mean"]}, str(f)


def _empty_slot(ax, i):
    ax.text(i, 0.5, "not run", transform=ax.get_xaxis_transform(), rotation=90, ha="center", va="center", fontsize=8, color="#777")


def _style_axes(ax, title):
    ax.set_title(title, fontsize=9)
    ax.set_xticks(range(len(SLOTS)))
    ax.set_xticklabels([slot_label(s) for s in SLOTS], fontsize=7)
    ax.set_xlim(-0.6, len(SLOTS) - 0.4)
    ax.spines[["top", "right"]].set_visible(False)


def draw_panels(rows, clip, metrics, out_dir, reports_dir, pd_root, methods):
    sub = [r for r in rows if r["clip"] == clip and (not metrics or r["metric"] in metrics)]
    metric_list = list(OrderedDict.fromkeys(r["metric"] for r in sub))
    if not metric_list:
        print(f"no rows for clip {clip}")
        return None
    slots = [s for s in SLOTS if s[0] in methods]
    header, hmeta = scenario_header(reports_dir, clip, methods[0])
    out_rows = []                                              # every plotted / not-run number goes to the CSV beside the PNG
    n, cols = len(metric_list), 3
    nrows = -(-n // cols)
    fig = plt.figure(figsize=(4.6 * cols, 0.95 + 3.1 * nrows + 3.4))
    head, top, bottom = fig.subfigures(3, 1, height_ratios=[0.95, 3.1 * nrows, 3.4], hspace=0.0)
    head.text(0.01, 0.92, f"Clip {clip}", fontsize=13, ha="left", va="top")
    for i, line in enumerate(header):
        head.text(0.01, 0.62 - 0.22 * i, line, fontsize=8, ha="left", va="top", family="monospace")
    axes = top.subplots(nrows, cols, squeeze=False, gridspec_kw={"hspace": 0.6, "wspace": 0.3, "left": 0.05, "right": 0.98, "top": 0.93, "bottom": 0.06})
    for ax in axes.flat[n:]:
        ax.axis("off")
    for ax, met in zip(axes.flat, metric_list):
        mrows = [r for r in sub if r["metric"] == met]
        unit = next((r.get("unit") for r in mrows if r.get("unit")), "")
        better = next((r.get("better") for r in mrows if r.get("better")), "")
        note = {"lower": "lower is better", "higher": "higher is better"}.get(better, "no direction")
        title = f"{met} ({unit})\n{note}" if unit else f"{met}\n{note}"
        lookup = {(r["variant"], is_pd(r["stage"])): r for r in mrows}
        present = [lookup[s] for s in slots if s in lookup]
        _style_axes(ax, title)
        if present and all(r["degenerate"] for r in present):
            ax.set_facecolor("#e4e4e4")
            ax.patch.set_hatch("//")
            ax.patch.set_edgecolor("#b8b8b8")
            ax.set_yticks([])
            ax.text(0.5, 0.5, "degenerate on this clip", transform=ax.transAxes, ha="center", va="center", fontsize=9,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.85))
            for s in slots:
                r = lookup.get(s)
                out_rows.append(_csv_row("kinematic_panels", clip, met, s, r, unit, better, "degenerate" if r else "not run"))
            continue
        vals = []
        for i, s in enumerate(SLOTS):
            r = lookup.get(s)
            if s not in slots or r is None:
                if s in slots:
                    _empty_slot(ax, i)
                    out_rows.append(_csv_row("kinematic_panels", clip, met, s, None, unit, better, "not run"))
                continue
            if r["degenerate"]:
                ax.text(i, 0.5, "degenerate", transform=ax.get_xaxis_transform(), rotation=90, ha="center", va="center", fontsize=8, color="#555")
                out_rows.append(_csv_row("kinematic_panels", clip, met, s, r, unit, better, "degenerate"))
                continue
            ax.bar(i, r["value"], color=METHOD_COLOUR[s[0]], hatch="//" if s[1] else "", edgecolor="white", linewidth=0.8)
            ax.annotate(f"{r['value']:.3g}", (i, r["value"]), ha="center", va="bottom", fontsize=8, xytext=(0, 2), textcoords="offset points")
            vals.append(r["value"])
            out_rows.append(_csv_row("kinematic_panels", clip, met, s, r, unit, better, "plotted"))
        if vals:
            ax.set_ylim(min(0, min(vals)) * 1.15, max(max(vals), 0) * 1.2 + 1e-9)
    # physics group (PD variants only, root pinned)
    bottom.text(0.01, 0.97, "Physics mode (root pinned)", fontsize=11, ha="left", va="top")
    phys, srcs = {}, {}
    for m in methods:
        phys[m], srcs[m] = read_physics(pd_root, clip, m)
    paxes = bottom.subplots(1, len(PHYSICS_PANELS), gridspec_kw={"top": 0.70, "bottom": 0.20, "wspace": 0.3, "left": 0.05, "right": 0.98})
    for ax, (key, label, unit, better) in zip(paxes, PHYSICS_PANELS):
        _style_axes(ax, f"{label} ({unit})\n{better} is better")
        vals = []
        for i, s in enumerate(SLOTS):
            if s not in slots:
                continue
            if not s[1]:
                continue
            d = phys[s[0]]
            if d is None:
                _empty_slot(ax, i)
                out_rows.append({"panel_group": "physics_pinned_root", "clip": clip, "metric": key, "variant": s[0], "stage": "pd_pinned_root",
                                 "value": "", "unit": unit, "better": better, "degenerate": "", "status": "not run", "source": srcs[s[0]]})
                continue
            ax.bar(i, d[key], color=METHOD_COLOUR[s[0]], hatch="//", edgecolor="white", linewidth=0.8)
            ax.annotate(f"{d[key]:.3g}", (i, d[key]), ha="center", va="bottom", fontsize=8, xytext=(0, 2), textcoords="offset points")
            vals.append(d[key])
            out_rows.append({"panel_group": "physics_pinned_root", "clip": clip, "metric": key, "variant": s[0], "stage": "pd_pinned_root",
                             "value": repr(float(d[key])), "unit": unit, "better": better, "degenerate": 0, "status": "plotted", "source": srcs[s[0]]})
        if vals:
            ax.set_ylim(0, max(vals) * 1.2 if max(vals) > 0 else 1)
    bottom.text(0.01, 0.03, "PD runs pin the root of both robots to the reference: fall rate and global tracking error are 0 by construction "
                "(not plotted). Median force excludes frame 0 (possible pin-snap artifact).", fontsize=7, color="#555")
    handles = [Patch(facecolor=METHOD_COLOUR[m], label=m) for m in methods]
    handles += [Patch(facecolor="#bbb", label="kinematic"), Patch(facecolor="#bbb", hatch="//", edgecolor="white", label="PD (root pinned)")]
    fig.legend(handles=handles, loc="upper right", fontsize=8, frameon=False)
    out = Path(out_dir) / f"panels_clip_{clip}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    cols_ = ["panel_group", "clip", "metric", "variant", "stage", "value", "unit", "better", "degenerate", "status", "source"]
    with open(out.with_suffix(".csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols_)
        w.writeheader()
        w.writerows(out_rows)
    return out


def _csv_row(group, clip, met, slot, r, unit, better, status):
    return {"panel_group": group, "clip": clip, "metric": met, "variant": slot[0], "stage": "pd_pinned_root" if slot[1] else "kinematic",
            "value": "" if r is None or r["value"] != r["value"] else repr(float(r["value"])), "unit": unit, "better": better,
            "degenerate": "" if r is None else int(r["degenerate"]), "status": status, "source": (r or {}).get("source", "")}


def demo_rows():
    """SYNTHETIC numbers for testing the layout only. Not results."""
    import random
    random.seed(0)
    rows = []
    for clip in ("DEMO-A", "DEMO-B"):
        for var, base in (("method1", 10), ("method2", 4)):
            for stage in ("kinematic", "pd_pinned_root"):
                for met, unit, better, scale in (("hand_gap_cm", "cm", "lower", 1.0),
                                                 ("pen_max_cm", "cm", "lower", 0.8),
                                                 ("contact_f1", "", "higher", 0.08)):
                    v = (base * scale if scale > 0.5 else 1 - base * scale) * random.uniform(0.9, 1.1)
                    rows.append(dict(clip=clip, variant=var, stage=stage, metric=met, value=v, unit=unit,
                                     better=better, degenerate=(met == "contact_f1" and clip == "DEMO-B"),
                                     source="SYNTHETIC DEMO"))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?")
    ap.add_argument("--out", default="charts")
    ap.add_argument("--clip")
    ap.add_argument("--metrics", default="")
    ap.add_argument("--variants", default="all", help="comma list of variants to keep (default: all)")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--layout", choices=("bars", "panels"), default="bars",
                    help="bars = the original grouped layout (default); panels = one panel per metric + physics group")
    ap.add_argument("--reports-dir", default="results", help="panels: results/<clip>/report.json supplies the scenario header")
    ap.add_argument("--pd-root", default=None, help="panels: runs root holding <clip>/g1/<method>/pd_on/physics_stats.json")
    a = ap.parse_args()
    rows = demo_rows() if a.demo else (load(a.csv) if a.csv else sys.exit("give a CSV or --demo"))
    if a.variants != "all":
        keep = [v for v in a.variants.split(",") if v]
        absent = sorted(set(keep) - {r["variant"] for r in rows})
        if absent:
            print(f"WARNING: variants not in the data: {absent}")
        rows = [r for r in rows if r["variant"] in keep]
        if not rows:
            sys.exit("no rows left after --variants")
    warn_pd_equals_kinematic(rows)
    metrics = [m for m in a.metrics.split(",") if m]
    clips = [a.clip] if a.clip else list(OrderedDict.fromkeys(r["clip"] for r in rows))
    if a.layout == "panels":
        if not a.pd_root:
            sys.exit("--layout panels needs --pd-root")
        methods = [v for v in (a.variants.split(",") if a.variants != "all" else ["gmr", "omni"]) if v in METHOD_COLOUR]
        for c in clips:
            out = draw_panels(rows, c, metrics, a.out, a.reports_dir, a.pd_root, methods)
            if out:
                print("wrote", out, "and", out.with_suffix(".csv"))
        return
    for c in clips:
        out = draw_clip(rows, c, metrics, a.out, "(DEMO DATA)" if a.demo else "")
        if out:
            print("wrote", out)


if __name__ == "__main__":
    main()