"""Build the wheel, install it into a clean virtual environment outside the repository, and use it from another folder: find it by its entry point, read its resources, evaluate a
run, build page data, write the user's files into a chosen folder. Nothing from the checkout is on the path (`python -I`).

Needs the network once (pip fetches numpy, PyYAML, matplotlib and mujoco into the new environment, a minute or two); when pip cannot reach an index the test is skipped with pip's message.
Set EVALKIT_WHEEL_PIP_ARGS to pass pip more options (an --index-url or --find-links of your own)."""
import json
import os
import shutil
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

import numpy as np
import pytest
import yaml

from test_ib_adapter import MODEL, T, resync, write_fixture
from test_plugin import ROBOT_YAML

ROOT = Path(__file__).resolve().parents[1]
NETWORK_WORDS = ("could not find a version", "no matching distribution", "temporary failure", "connection", "network is unreachable", "name resolution", "timed out", "max retries")

DRIVER = r'''
import json, os, sys
from importlib.metadata import entry_points, version
from pathlib import Path

job = json.loads(Path(sys.argv[1]).read_text())
import evalkit
site = Path(evalkit.__file__).resolve().parent
eps = [e for e in entry_points(group="interactionbench.evaluators") if e.name == "evalkit"]
assert len(eps) == 1 and eps[0].value == "evalkit.plugin:get_evaluator", eps
ev = eps[0].load()()
info = ev.info()
res = ev.resources()
assert all(str(Path(p).resolve()).startswith(str(site)) for p in res.values()), res               # every resource is inside the installed package
assert all(Path(p).exists() for p in res.values())
before = sorted(os.listdir("."))
out = ev.evaluate({**job["request"], "out": job["out"]})
recs = json.loads(Path(out["files"]["report.json"]).read_text())
data = ev.page_data(recs)
added = ev.call("library.add_type", {"name": "my handshake", "based_on": "handshake", "user_dir": job["user_dir"]})
types = ev.call("library.types", {"user_dir": job["user_dir"]})["types"]
print(json.dumps({"package": str(site), "version": version("interaction-eval"), "info": {k: info[k] for k in ("name", "api_version", "version", "capabilities", "schemas")},
                  "resources": sorted(res), "viewer_patch_bytes": Path(res["viewer_patch"]).stat().st_size, "files": sorted(out["files"]), "facts": out["facts"], "schema": [r["schema"] for r in recs],
                  "tables": [t["clip_id"] for t in data["tables"]], "added": added["added"], "types": [t["id"] for t in types], "cwd_changed": sorted(os.listdir(".")) != before,
                  "cwd": os.getcwd(), "metrics": len(ev.metrics())}))
'''


def pip(py, *args):
    extra = os.environ.get("EVALKIT_WHEEL_PIP_ARGS", "").split()
    p = subprocess.run([str(py), "-m", "pip", *args, *extra], capture_output=True, text=True, timeout=900)
    if p.returncode != 0:
        if any(w in (p.stdout + p.stderr).lower() for w in NETWORK_WORDS):
            pytest.skip("pip cannot reach a package index here: " + (p.stderr.strip().splitlines() or ["?"])[-1])
        raise AssertionError(f"pip {' '.join(args)} failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    return p


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    work = tmp_path_factory.mktemp("build")
    src = work / "src_copy"
    src.mkdir()
    shutil.copytree(ROOT / "src", src / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    shutil.copy(ROOT / "pyproject.toml", src / "pyproject.toml")
    dist = work / "dist"
    flags = ["--no-build-isolation"] if __import__("importlib.util").util.find_spec("setuptools") else []
    p = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", *flags, "-w", str(dist), str(src)], capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        pytest.skip("cannot build a wheel here: " + (p.stderr.strip().splitlines() or ["?"])[-1])
    return next(dist.glob("interaction_eval-*.whl"))


def test_the_wheel_holds_the_resources_the_package_reads(wheel):
    names = set(zipfile.ZipFile(wheel).namelist())
    for need in ("evalkit/configs/thresholds.yaml", "evalkit/configs/robots/g1_mjlab.yaml", "evalkit/scenarios/handshake.yaml", "evalkit/scenarios/builder_spec.json",
                 "evalkit/web/rules_core.js", "evalkit/web/demo_page.js", "evalkit/web/index.html", "evalkit/web/metrics_prototype/index.html", "evalkit/web/metrics_prototype/js/47_results_page.js",
                 "evalkit/web/metrics_prototype/css/page.css", "evalkit/web/metrics_prototype/config/metrics.json", "evalkit/web/presets/hug.json",
                 "evalkit/third_party/ib_viewer/viewer.patch", "evalkit/third_party/ib_viewer/LICENSE", "evalkit/third_party/ib_viewer/visuals.py", "evalkit/tools/ib_godot.py",
                 "evalkit/plugin.py", "evalkit/resources.py"):
        assert need in names, need
    assert not [n for n in names if n.startswith(("tests/", "data/", "results/", "site/"))]
    meta = next(n for n in names if n.endswith("entry_points.txt"))
    text = zipfile.ZipFile(wheel).read(meta).decode()
    assert "[interactionbench.evaluators]" in text and "evalkit = evalkit.plugin:get_evaluator" in text and "evalkit-tool = evalkit.tools.__main__:main" in text


def test_the_installed_wheel_is_found_by_entry_point_and_evaluates_from_another_folder(wheel, tmp_path):
    env_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True, clear=True).create(env_dir)
    py = env_dir / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    pip(py, "install", "--quiet", str(wheel), "mujoco")
    d = write_fixture(tmp_path)
    jm_file = d / "import" / "joint-motion.json"
    jm = json.loads(jm_file.read_text())
    for i, actor in enumerate(jm["actors"].values()):
        pos = np.zeros((T, 22, 3)); pos[:, :, 0] = i * 0.05; pos[:, :, 2] = 1.0; pos[:, 15, 2] = 1.7; pos[:, 10:12, 2] = 0.05
        actor["positions"] = pos.tolist()
    jm_file.write_text(json.dumps(jm))
    resync(d)
    robot = tmp_path / "mini.yaml"
    robot.write_text(yaml.safe_dump(ROBOT_YAML))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    job = {"request": {"reference": str(d / "reference.json"), "model": str(d / MODEL), "human_import": str(d / "import"), "clip": "999", "method": "ib_gmr", "robot": str(robot),
                       "scenario": "handshake"},
           "out": str(tmp_path / "evaluation"), "user_dir": str(tmp_path / "my_types")}
    (tmp_path / "job.json").write_text(json.dumps(job))
    (tmp_path / "driver.py").write_text(DRIVER)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    p = subprocess.run([str(py), "-I", str(tmp_path / "driver.py"), str(tmp_path / "job.json")], capture_output=True, text=True, cwd=elsewhere, env=env, timeout=600)
    assert p.returncode == 0, p.stderr[-3000:]
    r = json.loads(p.stdout.strip().splitlines()[-1])
    assert str(env_dir) in r["package"] and str(ROOT) not in r["package"]                       # the installed copy, not the checkout
    assert r["info"]["name"] == "evalkit" and r["info"]["api_version"] == [1, 0] and r["info"]["schemas"]["report"]["id"] == "interaction-eval.report.v1"
    assert {"configs", "web", "prototype", "scenarios", "viewer_patch", "tools"} <= set(r["resources"]) and r["viewer_patch_bytes"] > 1000
    assert {"report.json", "report.txt", "summary.json", "evaluator.json", "common/999_ib_gmr.npz"} <= set(r["files"])
    assert r["facts"]["scenario"] == "handshake" and r["schema"] and set(r["schema"]) == {"interaction-eval.report.v1"} and r["tables"] == ["999"]
    assert r["added"] in r["types"] and (tmp_path / "my_types" / "interaction_types.yaml").is_file()   # the user's file went to the folder it was given
    assert r["cwd_changed"] is False and not list(elsewhere.iterdir())                                 # and nothing was written into the working folder
    assert r["metrics"] > 10
    scripts = env_dir / ("Scripts" if os.name == "nt" else "bin")
    tool = subprocess.run([str(scripts / "evalkit-tool"), "--print-path"], capture_output=True, text=True, cwd=elsewhere, env=env, timeout=120)
    assert tool.returncode == 0 and Path(tool.stdout.strip()).is_dir() and str(env_dir) in tool.stdout
    cli = subprocess.run([str(scripts / "evalkit"), "list-metrics"], capture_output=True, text=True, cwd=elsewhere, env=env, timeout=120)
    assert cli.returncode == 0 and "hand_gap_wrist_rr_handshake" in cli.stdout
