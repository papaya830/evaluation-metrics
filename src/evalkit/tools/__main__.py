"""`evalkit-tool NAME [args]` (or `python -m evalkit.tools NAME [args]`): the evaluator's build and export tools, all inside the installed package.

Each tool is also a module: `python -m evalkit.tools.build_ib_page ...`. `evalkit-tool` alone lists them; `evalkit-tool --print-path` prints the folder of the tools."""
from __future__ import annotations

import importlib
import inspect
import runpy
import sys

# tool name -> module of evalkit.tools (what the old `python tools/<module>.py` ran)
TOOLS = {
    "build-demo": "build_demo",
    "build-ib-data": "build_ib_data",
    "build-ib-page": "build_ib_page",
    "build-metrics-page": "build_metrics_page",
    "build-viewer3d": "build_viewer3d",
    "build-ib-viewer3d": "build_ib_viewer3d",
    "export-gap-curves": "export_gap_curves",
    "ib-demo": "ib_demo",
    "ib-godot": "ib_godot",
    "make-composites": "make_composites2",
    "plot-metrics": "plot_metrics",
    "render-demo-frames": "render_demo_frames",
}


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--print-path"]:
        from .. import resources
        print(resources.TOOLS_DIR)
        return 0
    if not args or args[0] in ("-h", "--help") or args[0] not in TOOLS:
        print("usage: evalkit-tool NAME [args]   (NAME --help for a tool's own options)\n  " + "\n  ".join(TOOLS), file=sys.stderr if args and args[0] not in ("-h", "--help") else sys.stdout)
        return 0 if not args or args[0] in ("-h", "--help") else 2
    name, rest = args[0], args[1:]
    module = f"evalkit.tools.{TOOLS[name]}"
    mod = importlib.import_module(module)
    fn = getattr(mod, "main", None)
    if fn is None:                       # a module that is only a script (ib_godot)
        sys.argv = [name, *rest]
        runpy.run_module(module, run_name="__main__")
        return 0
    sys.argv = [name, *rest]
    return int((fn(rest) if inspect.signature(fn).parameters else fn()) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
