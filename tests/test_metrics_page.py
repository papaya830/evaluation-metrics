"""The metrics prototype builder on a synthetic report.json (no dataset or clip files)."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from test_summary import _run

SPEC = importlib.util.spec_from_file_location("build_metrics_page", Path(__file__).resolve().parents[1] / "tools" / "build_metrics_page.py")
B = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(B)


@pytest.fixture
def report(tmp_path):
    d = tmp_path / "reports"
    d.mkdir()
    runs = [_run("gmr", 0.294, 10.2, 14.3, success=False), _run("omni", 0.154, 0.0, 0.0665, awd=0.0991)]
    p = d / "report.json"
    p.write_text(json.dumps(runs, indent=2))
    return p


def _data(html):
    m = re.search(r"const DATA = (.*?);\n", html, re.S)
    return json.loads(m.group(1)), m.group(1)


def test_builder_leaves_the_input_byte_identical_and_writes_a_new_folder(report, tmp_path):
    before = report.read_bytes()
    out = B.build_page([report], tmp_path / "out" / "page")
    assert report.read_bytes() == before and out.name == "index.html" and out.read_text().count("const DATA =") == 1


def test_refuses_to_overwrite_and_to_write_next_to_the_report(report, tmp_path):
    B.build_page([report], tmp_path / "page")
    with pytest.raises(FileExistsError):
        B.build_page([report], tmp_path / "page")
    with pytest.raises(ValueError):
        B.build_page([report], report.parent / "page2")
    assert not (report.parent / "page2").exists()


def test_default_out_is_inside_the_gitignored_site_folder(report):
    out = B.default_out([report])
    assert out.parent.name == "site" and out.name == "metrics_prototype_377"
    ignored = (Path(B.ROOT) / ".gitignore").read_text().split()
    assert "site/" in ignored


def test_embedded_data_has_every_cell_status_shape_and_no_raw_markup(tmp_path, report):
    runs = json.loads(report.read_text())
    runs[0]["variant"] = "gmr</script><img src=x onerror=alert(1)>"
    bad = tmp_path / "evil" / "report.json"
    bad.parent.mkdir()
    bad.write_text(json.dumps(runs))
    html = B.build_page([bad], tmp_path / "page").read_text()
    data, raw = _data(html)
    assert "<" not in raw and ">" not in raw and "&" not in raw
    assert "</script><img" not in html and "onerror=alert(1)>" not in html
    assert data["tables"][0]["columns"][0] == runs[0]["variant"]          # decoded back unchanged
    statuses = {c["status"] for t in data["tables"] for g in t["groups"] for r in g["rows"] for c in r["cells"]}
    assert {"ok", "na", "not_run"} <= statuses <= {"ok", "na", "not_run", "ran"}
    na = next(c for t in data["tables"] for g in t["groups"] for r in g["rows"] for c in r["cells"] if c["status"] == "na")
    assert na["value"] is None and na["reason"]                            # n/a carries a reason and no number
    assert data["clips"][0] == "377" and "1137" in data["clips"]           # clips without a report are listed (disabled in the page)


def test_template_has_no_network_storage_or_html_injection_paths():
    src = (Path(B.TEMPLATE)).read_text()
    for banned in ("fetch(", "XMLHttpRequest", "localStorage", "sessionStorage", "innerHTML", "outerHTML", "insertAdjacentHTML",
                   "http://", "https://", "<link", "src=\"", "WebSocket", "document.write"):
        assert banned not in src, banned
    assert src.count(B.TOKEN) == 1
    for word in ("ran", "not_run", "n/a", "same as", "near ceiling or nothing to find", "Not comparable with the rows above",
                 "Brian's recording is not connected", "Schematic", "prefers-color-scheme", "prefers-reduced-motion", "focus-visible",
                 "#D85A30", "#378ADD", "#report", "Show all metrics"):
        assert word in src, word


def test_every_headline_key_in_the_page_is_a_registry_key():
    from evalkit.registry import load_registry
    src = Path(B.TEMPLATE).read_text()
    keys = json.loads(re.search(r"headline: (\[.*?\])", src, re.S).group(1))
    assert len(keys) == 6 and set(keys) <= set(load_registry())
