"""Build the local metrics prototype page from report.json files.

Read-only on the inputs: it reuses `evalkit.summary` (the same data as `evalkit summary --json`), embeds the result as a
JS object in web/metrics_prototype/index.html and writes <out>/index.html. No server, no network: the page opens from file://.
Usage: python tools/build_metrics_page.py results/377/report.json [more report.json ...] [--out site/metrics_prototype_377]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from evalkit import summary as S  # noqa: E402

TEMPLATE = ROOT / "web" / "metrics_prototype" / "index.html"
TOKEN = "/*__METRICS_DATA__*/null"
DEFAULT_PARENT = ROOT / "site"          # gitignored


def known_clips() -> list:
    cfg = yaml.safe_load((ROOT / "configs" / "clips.yaml").read_text()) or {}
    return [str(c) for c in (cfg.get("clips") or {})]


def page_data(report_paths) -> dict:
    tables = S.build(S.read_records(report_paths))
    ids = [t["clip_id"] for t in tables]
    return {"tables": tables, "clips": ids + [c for c in known_clips() if c not in ids]}


def embed(data) -> str:
    """JSON that is safe inside a <script> block: no raw <, > or &, ASCII only."""
    return json.dumps(data, allow_nan=False, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def default_out(report_paths) -> Path:
    ids = "_".join(t["clip_id"] for t in S.build(S.read_records(report_paths)))
    return DEFAULT_PARENT / f"metrics_prototype_{ids}"


def build_page(report_paths, out, template=TEMPLATE) -> Path:
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    for p in report_paths:
        if out.resolve() == Path(p).resolve().parent or Path(p).resolve().parent in out.resolve().parents:
            raise ValueError(f"refusing to write next to or under the folder of {p}")
    html = Path(template).read_text(encoding="utf-8")
    if html.count(TOKEN) != 1:
        raise ValueError(f"template must contain {TOKEN} exactly once")
    page = html.replace(TOKEN, embed(page_data(report_paths)))
    out.mkdir(parents=True)
    with open(out / "index.html", "x", encoding="utf-8") as fh:
        fh.write(page)
    return out / "index.html"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("reports", nargs="+", help="report.json file(s); only read")
    ap.add_argument("--out", help="new folder to create (default: site/metrics_prototype_<clips>); an existing folder is refused")
    a = ap.parse_args(argv)
    try:
        path = build_page(a.reports, a.out or default_out(a.reports))
    except (OSError, ValueError) as e:
        raise SystemExit(f"build_metrics_page: {e}")
    print(f"wrote {path}\nopen it from file:// in a browser (no server needed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
