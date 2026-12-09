"""Brian's InteractionBench results page, on macOS, Windows or Linux: check the inputs, build the page, serve it on this computer only.

  python tools/ib_demo.py check --manifest M --work W --ib-repo R --godot G --web-template T [--robot-config C] [--out O]
      every check below, writes nothing (no work folder, no output folder, the InteractionBench checkout untouched)
  python tools/ib_demo.py build (the same inputs) [--out O] [--serve [--port P]]
      the checks, then: reports (tools/build_ib_data.py), the Godot web viewer (tools/build_ib_viewer3d.py), the page (tools/build_ib_page.py)
  python tools/ib_demo.py serve --site O [--port P]
      serve a page that is already built: needs neither Godot, MuJoCo nor an InteractionBench checkout, only this repository's base install

Every Python step runs with THIS interpreter (sys.executable); install the web-build extra into it first: python -m pip install -e ".[ib-web]".
Inputs are explicit; nothing is looked up in a home folder. Paths may contain spaces: every program is started with an argument list, never a shell.
Relative paths given here are relative to the folder the launcher is started in; they are made absolute before any step runs (the steps run in the
repository), and --godot is resolved once to the absolute program the check ran (a path, the Godot.app bundle or a command on PATH).
The manifest's relative paths are relative to the manifest's folder (tools/ib_manifest.py). Output: --out (default <work>/build/<stamp>/page; the
viewer is built next to it in <stamp>/viewer3d), the reports in <work>/common and <work>/reports/<clip>, the step logs in <work>/build/<stamp>/.
Serving binds 127.0.0.1 only (evalkit serve has no host option).

Checks (all are run and listed; any failure stops the build before anything is written):
  Python >= 3.10 and the modules each step imports (numpy, yaml, matplotlib; mujoco, trimesh, scipy for the viewer);
  the manifest loads, its folders exist, and the lineage of every run verifies (tools/ib_manifest.verify: reference, model bundle, human import, outcomes,
  each outcome's database schema);
  the robot config loads; the work folder is (or can be) a writable folder; --out does not exist;
  --ib-repo holds integrations/godot/viewer.gd and third_party/ib_viewer/viewer.patch applies to it exactly (dry run, in memory);
  --godot reports 4.4.1.stable; --web-template is the single-threaded 4.4.1 web template (tools/ib_godot.py).
Not checked here: whether an outcome covers its whole clip (the viewer and page steps refuse one that does not, with the coverage).
"""
from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
for _p in (ROOT, TOOLS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

BASE_MODULES = ("numpy", "yaml", "matplotlib")
WEB_MODULES = ("mujoco", "trimesh", "scipy")
INSTALL_HINT = f'"{sys.executable}" -m pip install -e "{ROOT}[ib-web]"'
DEFAULT_ROBOT = ROOT / "configs" / "robots" / "g1_mjlab.yaml"


class Check:
    """A list of named results; run() records a failure instead of stopping, so one call shows everything that is missing."""

    def __init__(self, echo=print):
        self.rows, self.echo, self.values = [], echo, {}

    def run(self, name, fn):
        try:
            v = fn()
        except SystemExit as e:
            self.rows.append((name, False, str(e.code) if e.code is not None else "failed"))
            return None
        except (RuntimeError, ValueError) as e:                   # the tools' own errors (GodotError, PatchError, AdapterError) carry the reason
            self.rows.append((name, False, str(e)))
            return None
        except Exception as e:                                    # noqa: BLE001: every check reports, none crashes the list
            self.rows.append((name, False, f"{type(e).__name__}: {e}"))
            return None
        self.rows.append((name, True, v if isinstance(v, str) else ""))
        self.values[name] = v
        return v

    @property
    def ok(self) -> bool:
        return all(r[1] for r in self.rows)

    def report(self):
        for name, ok, msg in self.rows:
            self.echo(f"  [{'ok' if ok else 'FAIL'}] {name}" + (f": {msg}" if msg else ""))


def _need(ok, value, why):
    """value when ok, else SystemExit(why): lets a check be one expression."""
    if not ok:
        raise SystemExit(why)
    return value


def _modules(names):
    missing, found = [], []
    for n in names:
        try:
            m = importlib.import_module(n)
            found.append(f"{n} {getattr(m, '__version__', '?')}")
        except Exception as e:                                    # noqa: BLE001
            missing.append(f"{n} ({type(e).__name__})")
    if missing:
        raise SystemExit(f"missing in {sys.executable}: {', '.join(missing)}; install with: {INSTALL_HINT}")
    return ", ".join(found)


def _work_folder(work: Path):
    probe = work if work.exists() else next((p for p in work.parents if p.exists()), None)
    if work.exists() and not work.is_dir():
        raise SystemExit(f"{work} exists and is not a folder")
    if probe is None or not os.access(probe, os.W_OK):
        raise SystemExit(f"cannot write in {probe or work}")
    return f"{work} ({'exists' if work.exists() else 'will be created'})"


def _robot(path):
    from evalkit.robot_config import load_robot_config
    cfg = load_robot_config(path)
    return f"{path} ({cfg.robot})"


def _godot(value: str) -> str:
    """--godot as the absolute program every step runs (ib_godot.godot_executable: a path relative to the CALLER's folder, the Godot.app bundle,
    or a command on PATH), resolved here once because the steps run with the repository as their folder. When it cannot be resolved the value is
    kept as given and the Godot check reports why (nothing is built then)."""
    import ib_godot as GW
    try:
        return str(GW.godot_executable(value))
    except GW.GodotError:
        return value


def plan(a) -> dict:
    """Every input as an absolute path, resolved from the folder the launcher was started in (the steps run in the repository)."""
    work = Path(a.work).expanduser().resolve()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = work / "build" / stamp
    out = Path(a.out).expanduser().resolve() if a.out else run_dir / "page"
    return {"work": work, "manifest": Path(a.manifest).expanduser().resolve(), "robot": Path(a.robot_config).expanduser().resolve(),
            "ib_repo": Path(a.ib_repo).expanduser().resolve(), "godot": _godot(a.godot),
            "template": Path(a.web_template).expanduser().resolve(), "out": out, "viewer": run_dir / "viewer3d", "logs": run_dir}


def preflight(a, echo=print) -> tuple:
    """(ok, plan). Writes nothing."""
    import ib_godot as GW
    p = plan(a)
    c = Check(echo)
    c.run("python", lambda: _need(sys.version_info >= (3, 10), f"{sys.version.split()[0]} at {sys.executable}", "Python 3.10 or newer is needed"))
    c.run("base modules", lambda: _modules(BASE_MODULES))
    c.run("viewer modules (extra ib-web)", lambda: _modules(WEB_MODULES))
    third = [ROOT / "third_party" / "ib_viewer" / n for n in ("viewer.patch", "visuals.py", "LICENSE")]
    c.run("repository files", lambda: _need(all(f.is_file() for f in third), "third_party/ib_viewer present", f"missing {[str(f) for f in third if not f.is_file()]}"))
    M = c.run("evaluator modules", lambda: importlib.import_module("ib_manifest"))           # imports evalkit (numpy, yaml): listed, not a crash
    man = c.run("manifest", lambda: M.load(p["manifest"])) if M else None
    if man is not None:
        c.run("lineage of every run", lambda: "; ".join(f"clip {v['clip']} {v['retargeter']}: {', '.join(v['outcomes'])}" for v in M.verify(man)))
    c.run("robot config", lambda: _robot(p["robot"]))
    c.run("work folder", lambda: _work_folder(p["work"]))
    c.run("output folder", lambda: _need(not p["out"].exists(), f"{p['out']} (new)", f"{p['out']} exists; refusing to overwrite"))
    src = p["ib_repo"] / "integrations" / "godot"
    c.run("InteractionBench viewer source", lambda: _need((src / "viewer.gd").is_file(), str(src), f"{src}: no viewer.gd; --ib-repo must be an InteractionBench checkout"))
    c.run("viewer patch (dry run, nothing written)", lambda: "; ".join(GW.apply_patch(ROOT / "third_party" / "ib_viewer" / "viewer.patch", src, strip=3, dry_run=True))
          or "applies exactly")
    c.run("Godot", lambda: " ".join(map(str, GW.check_godot(p["godot"]))))
    c.run("web export template", lambda: f"{GW.check_web_template(p['template'])['path']} (single-threaded, {GW.PINNED_GODOT})")
    c.report()
    return c.ok, p


def _env():
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "MPLBACKEND": "Agg"}
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), *([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])])
    return env


def step(name, script, args, log: Path, echo=print) -> None:
    """Run one tool with this interpreter; its output goes to `log`. On failure the last lines are shown."""
    cmd = [sys.executable, str(TOOLS / script), *map(str, args)]
    echo(f"== {name}: {script} (log {log})")
    with open(log, "w", encoding="utf-8") as f:
        cp = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=_env(), cwd=str(ROOT))
    if cp.returncode != 0:
        tail = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-15:]
        raise SystemExit(f"{name} failed (exit {cp.returncode}); the end of {log}:\n" + "\n".join("  " + ln for ln in tail))


def serve_site(site, port: int, echo=print) -> int:
    site = Path(site).expanduser().resolve()
    if not (site / "index.html").is_file():
        raise SystemExit(f"{site}: no index.html; pass the folder `ib_demo.py build` wrote (--out)")
    if not (site / "viewer3d" / "index.html").is_file():
        echo(f"note: {site} has no viewer3d/index.html; the 3D panes will fall back to a note")
    from evalkit.serve import HOST, serve
    echo(f"open http://{HOST}:{port}/index.html  (Viewer tab). The WebAssembly viewer needs this server; it does not load from file://")
    serve(site, port, echo=echo)
    return 0


def add_inputs(sp):
    sp.add_argument("--manifest", required=True, help="the manifest.json of the runs (tools/ib_manifest.py); relative paths in it are relative to it")
    sp.add_argument("--work", required=True, help="folder for the converted clips, the reports and the build logs (created if missing)")
    sp.add_argument("--ib-repo", required=True, help="an InteractionBench checkout (read only)")
    sp.add_argument("--godot", required=True, help="Godot 4.4.1 (macOS: Godot.app; Windows: Godot_v4.4.1-stable_win64_console.exe)")
    sp.add_argument("--web-template", required=True, help="web_nothreads_release.zip from the Godot 4.4.1 export templates")
    sp.add_argument("--robot-config", default=str(DEFAULT_ROBOT), help="default: configs/robots/g1_mjlab.yaml")
    sp.add_argument("--out", help="the page folder to write (must not exist); default <work>/build/<stamp>/page")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n", 1)[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    add_inputs(sub.add_parser("check", help="check every input; write nothing"))
    b = sub.add_parser("build", help="check, then build the reports, the viewer and the page")
    add_inputs(b)
    b.add_argument("--serve", action="store_true", help="serve the page when it is built")
    b.add_argument("--port", type=int, default=8766)
    s = sub.add_parser("serve", help="serve an already built page (127.0.0.1 only)")
    s.add_argument("--site", required=True), s.add_argument("--port", type=int, default=8766)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        return serve_site(a.site, a.port)
    print(f"checks ({'nothing is written' if a.cmd == 'check' else 'before anything is written'}):")
    ok, p = preflight(a)
    if not ok:
        print("\nsome checks failed; fix them and run `check` again (nothing was written).")
        return 1
    if a.cmd == "check":
        print("\nall checks passed; `build` with the same arguments makes the page.")
        return 0
    p["logs"].mkdir(parents=True, exist_ok=False)
    step("reports", "build_ib_data.py", ["--manifest", p["manifest"], "--work", p["work"], "--robot-config", p["robot"]], p["logs"] / "build_ib_data.log")
    step("viewer", "build_ib_viewer3d.py", ["--manifest", p["manifest"], "--godot", p["godot"], "--web-template", p["template"], "--ib-repo", p["ib_repo"],
                                            "--out", p["viewer"]], p["logs"] / "build_ib_viewer3d.log")
    step("page", "build_ib_page.py", ["--manifest", p["manifest"], "--work", p["work"], "--robot-config", p["robot"], "--viewer3d", p["viewer"], "--out", p["out"]],
         p["logs"] / "build_ib_page.log")
    print(f"wrote {p['out']}\nserve it later with: \"{sys.executable}\" \"{TOOLS / 'ib_demo.py'}\" serve --site \"{p['out']}\" --port {a.port}")
    return serve_site(p["out"], a.port) if a.serve else 0


if __name__ == "__main__":
    raise SystemExit(main())
