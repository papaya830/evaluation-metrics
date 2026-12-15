"""No machine paths in a page that is handed to someone else (tools/build_ib_page.py --strip-paths).

The embedded data (data.js, demo.js, config.js) carried absolute paths of the builder's folders (a report's meta.source_file, a physics block's outcome_dir, the runs' provenance and
environment records). Nothing on the page reads them. With --strip-paths each one becomes its last component (the file or folder name).

    IB_BUILT_PAGE_DIR=<folder of a page built with --strip-paths> pytest tests/test_page_paths.py     (the built-page test is skipped without it)"""
import json
import os
import re
from pathlib import Path

import pytest

from evalkit.tools.build_ib_page import PATH_RE, scrub_page, scrub_paths

BUILT = os.environ.get("IB_BUILT_PAGE_DIR")


def test_paths_become_their_last_component_and_other_text_is_left_alone():
    doc = {"source_file": "/home/someone/work/common/377_ib_gmr.npz", "outcome_dir": "/home/someone/ib/outputs/377/runs/pd", "mac": "/Users/me/m/g1.xml", "win": "C:\\Users\\me\\g1.xml",
           "inner": json.dumps({"path": "/home/someone/m/g1.xml", "n": 3}), "text": "see (/home/someone/z/dir/) ok", "url": "https://example.org/home/x", "rel": "a/b/c.json", "num": 12.5}
    text, n = scrub_paths(json.dumps(doc))
    out = json.loads(text)
    assert out["source_file"] == "377_ib_gmr.npz" and out["outcome_dir"] == "pd" and out["mac"] == "g1.xml" and out["win"] == "g1.xml"
    assert json.loads(out["inner"]) == {"path": "g1.xml", "n": 3} and out["text"] == "see (dir) ok"
    assert out["url"] == doc["url"] and out["rel"] == doc["rel"] and out["num"] == 12.5               # only machine paths change
    assert n == 6 and not re.search(r"/home/|/Users/|[A-Za-z]:\\\\", text.replace(doc["url"], ""))


def test_scrub_page_rewrites_the_data_files_and_leaves_valid_javascript_data(tmp_path):
    (tmp_path / "data.js").write_text('window.EM_DATA = {"p": "/home/u/a/b.npz", "k": [1, 2]};\n', encoding="utf-8")
    (tmp_path / "demo.js").write_text('window.EM_DEMO = {"outcome_dir": "/home/u/runs/pd"};\n', encoding="utf-8")
    (tmp_path / "config.js").write_text('window.EM_CONFIG = {"a": 1};\n', encoding="utf-8")
    assert scrub_page(tmp_path) == 2
    assert 'b.npz' in (tmp_path / "data.js").read_text() and "/home/" not in (tmp_path / "demo.js").read_text()
    assert PATH_RE.search((tmp_path / "data.js").read_text()) is None


@pytest.mark.skipif(not BUILT or not (Path(BUILT or "x") / "data.js").is_file(), reason="needs IB_BUILT_PAGE_DIR (a page built with --strip-paths)")
@pytest.mark.parametrize("name", ["data.js", "demo.js", "config.js", "index.html", "viewer3d/viewer3d.json"])
def test_the_built_page_data_has_no_machine_paths(name):
    text = (Path(BUILT) / name).read_text(encoding="utf-8")
    assert "/home/" not in text and "/Users/" not in text and not re.search(r"[A-Za-z]:\\\\", text), name


@pytest.mark.skipif(not BUILT or not (Path(BUILT or "x") / "data.js").is_file(), reason="needs IB_BUILT_PAGE_DIR (a page built with --strip-paths)")
def test_the_built_page_still_names_its_runs_and_files_by_their_last_component():
    demo = (Path(BUILT) / "demo.js").read_text(encoding="utf-8")
    assert '"outcome_dir": "pd"' in demo or '"outcome_dir": "yahmp"' in demo
    assert '"source_file": "377_ib_gmr.npz"' in (Path(BUILT) / "data.js").read_text(encoding="utf-8")
