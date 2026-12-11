"""The report text and the report files, shared by `evalkit report` and the plugin's `evaluate` (what the command line did inline)."""
from __future__ import annotations

from pathlib import Path


def report_text(runs, keys, *, origins=(), physics_part: str = "", expect=None, existing=None, limits=None, only_selected: bool = False) -> str:
    """The text of report.txt: provenance lines, the selected-metrics table, the full tables (or only the warnings), the physics part and the references footer.
    `expect`: (metric, tau, value) of an expected F1; `existing`: {method: metrics.json of the run}; `limits`: {model name: joint limits} for the observations."""
    from .metric_tags import metrics_text
    from .report import (comparison_tables, hand_gap_text, hug_diagnostics_text, observations_text, pdf_wrist_text, penetration_text, reproduction_text,
                         summary_table, warnings_text)
    from .selection import not_run_reasons, references_footer, selected_table
    sel = [selected_table(runs, keys), *[f"not run: {k}: {why} ({', '.join(who)})" for (k, why), who in not_run_reasons(runs, keys).items()]]
    full = [summary_table(runs), hand_gap_text(runs), warnings_text(runs), reproduction_text(runs, expect), hug_diagnostics_text(runs, existing or {}),
            pdf_wrist_text(runs, expect=expect, tau=expect[1] if expect else 0.2), penetration_text(runs, existing or {}), comparison_tables(runs),
            observations_text(runs, limits or {}), metrics_text()]
    scn_names = sorted({r.result["meta"]["scenario"] for r in runs})
    parts = [*origins, "\n".join(sel), *([warnings_text(runs)] if only_selected else full), physics_part, references_footer(keys, scn_names)]
    return "\n\n".join(p for p in parts if p)


def write_outputs(runs, out, keys, text: str, *, plots: bool = True, theme=None, plot_tau: float = 0.2) -> list:
    """Write report.txt, report.json, report.csv, the hug human CSVs and (when `plots`) the plots into the folder `out`. Returns the paths written, report.txt first."""
    from .report import write_csv, write_hug_human_csv, write_json
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.txt").write_text(text + "\n")
    jpath = write_json(out / "report.json", runs)
    written = [jpath, write_csv(out / "report.csv", runs), *write_hug_human_csv(out, runs)]
    if plots:
        from .plots import make_all_plots
        written += make_all_plots(runs, out, theme=theme, tau=plot_tau, json_path=jpath, metrics=keys)
    return [out / "report.txt", *written]


def limits_by_model(paths: dict) -> dict:
    """{label: {joint: [lo, hi]}} for the cross-model observation lines (INFERRED comparisons); a path that is not a file is left out."""
    from .adapters import fk
    out = {}
    for label, p in paths.items():
        if p and Path(p).is_file():
            ji = fk.joint_info(fk.load_model(p))
            out[label] = {n: [float(lo), float(hi)] for n, lo, hi in zip(ji["names"], ji["lower"], ji["upper"])}
    return out
