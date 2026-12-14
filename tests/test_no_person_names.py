"""No person's name in a built page (the placeholder "Brian" for the InteractionBench source is gone from everything the page shows or ships).

    IB_BUILT_PAGE_DIR=<folder of a built page> pytest tests/test_no_person_names.py       (the built-page tests are skipped without it)

Every file of the built page is searched, text and binary, case-insensitively, with TWO exceptions named by exact file name (below). In test_results_compare_browser.py the SVG text of an exported
chart PNG and every file of an exported "Full results (report.json)" are searched too."""
import os
import re
from pathlib import Path

import pytest

BUILT = os.environ.get("IB_BUILT_PAGE_DIR")
pytestmark = pytest.mark.skipif(not BUILT or not (Path(BUILT or "x") / "data.js").is_file(), reason="needs IB_BUILT_PAGE_DIR (a built page)")
# The only files allowed to hold the name, by exact path inside the page folder, and why. Neither may be edited:
EXCEPTIONS = {
    "viewer3d/LICENSE-InteractionBench": "InteractionBench's MIT licence text: the licence requires its copyright notice to be kept with copies of the software",
    "viewer3d/index.wasm": "the Godot engine's compiled-in third-party credits list (a contributor's name) and arbitrary byte sequences; it is the engine binary, not page text",
}


def text(name):
    return (Path(BUILT) / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["index.html", "config.js", "README.txt", "viewer3d/viewer3d.json"])
def test_the_built_files_name_no_person(name):
    assert not re.search("brian", text(name), re.I), name


@pytest.mark.parametrize("name", ["data.js", "demo.js"])
def test_the_page_data_names_no_person(name):
    t = text(name)
    assert not re.search("brian", t, re.I), [m.group(0) for m in re.finditer(".{40}brian.{40}", t, re.I)][:3]


def test_no_file_of_the_built_page_names_a_person_except_the_two_exceptions():
    found = {}
    for f in sorted(Path(BUILT).rglob("*")):
        if f.is_file():
            rel = f.relative_to(BUILT).as_posix()
            if re.search(rb"brian", f.read_bytes(), re.I) or re.search("brian", rel, re.I):
                found[rel] = True
    assert set(found) <= set(EXCEPTIONS), sorted(set(found) - set(EXCEPTIONS))
    assert set(found) == set(EXCEPTIONS), "an exception is no longer needed: remove it from EXCEPTIONS"      # the list stays exactly as long as it has to be


def test_the_page_scripts_name_no_person():
    for f in sorted((Path(BUILT) / "js").glob("*.js")):
        assert not re.search("brian", f.read_text(encoding="utf-8"), re.I), f.name


def test_the_readme_credits_interactionbench_in_the_agreed_words():
    assert "Retargeted clips and simulation outputs come from InteractionBench." in text("README.txt")
    assert "Retargeted clips and simulation outputs come from InteractionBench." in text("demo.js")      # the page's footer
