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
"""
import argparse
import csv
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
    for c in clips:
        out = draw_clip(rows, c, metrics, a.out, "(DEMO DATA)" if a.demo else "")
        if out:
            print("wrote", out)


if __name__ == "__main__":
    main()