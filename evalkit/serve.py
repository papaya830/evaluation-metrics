"""`python -m evalkit serve`: a LOCAL static server for an exported site plus one bounded endpoint, POST /api/validate.

Binds to 127.0.0.1 only (the host option is not offered). /api/validate takes {"choices": {...}, "clip": "377"}, builds the
scenario with the same code as `evalkit new-scenario`, and runs the check-scenarios detector on the HUMAN reference of one
clip. It writes nothing. Bounds: request body <= 10 kB, clip must be listed in configs/clips.yaml and have a converted npz,
the computation gets 20 s, Host must be 127.0.0.1/localhost (blocks DNS-rebinding pages).
"""
from __future__ import annotations

import json
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .cli_util import to_jsonable
from .scenario_check import check_clip
from .scenarios.builder import scenario_yaml, sentence
from .scenarios.scenario import load_clip_defaults

HOST = "127.0.0.1"
MAX_BODY = 10_000
TIMEOUT_S = 20.0


def validate_request(payload: dict, npz_dir="data/common", clips_config=None, method="omni") -> dict:
    """Pure part of the endpoint (also what the tests call). Raises ValueError for a bad request."""
    if not isinstance(payload, dict):
        raise ValueError("body must be a JSON object")
    clip = str(payload.get("clip", ""))
    if clip not in load_clip_defaults(clips_config):
        raise ValueError(f"clip {clip!r} is not listed in the clips config")
    npz = Path(npz_dir) / f"{clip}_{method}.npz"
    if not npz.is_file():
        raise ValueError(f"no converted clip for {clip} ({npz})")
    text = scenario_yaml(payload.get("choices"))              # ValueError on bad choices
    with tempfile.TemporaryDirectory() as d:                  # check_clip loads a YAML path; the file is removed right after
        p = Path(d) / "scenario.yaml"
        p.write_text(text)
        r = check_clip(clip, npz, clips_config, scenario=str(p))
    return to_jsonable({"clip": clip, "sentence": sentence(payload["choices"]), "windows": r.get("windows", []), "trigger": r["trigger"],
                        "success": r["success"], "flags": r["flags"], "n_frames": r["n_frames"], "fps": r["fps"],
                        "scope": "human reference only; the robot is not involved"})


class Handler(SimpleHTTPRequestHandler):
    npz_dir, clips_config = "data/common", None

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._host_ok():
            return self._json(403, {"error": "Host must be 127.0.0.1 or localhost"})
        super().do_GET()

    do_HEAD = do_GET

    def do_POST(self):
        if not self._host_ok():
            return self._json(403, {"error": "Host must be 127.0.0.1 or localhost"})
        if self.path != "/api/validate":
            return self._json(404, {"error": "unknown endpoint"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._json(413, {"error": f"body must be 1..{MAX_BODY} bytes"})
        try:
            payload = json.loads(self.rfile.read(n))
        except ValueError:
            return self._json(400, {"error": "body is not JSON"})
        box = {}

        def work():
            try:
                box["ok"] = validate_request(payload, self.npz_dir, self.clips_config)
            except ValueError as e:
                box["err"] = str(e)
            except Exception as e:                                  # noqa: BLE001: report, never crash the server
                box["err"] = f"internal error: {type(e).__name__}: {e}"

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(TIMEOUT_S)
        if t.is_alive():
            return self._json(504, {"error": f"check took longer than {TIMEOUT_S:g} s"})
        return self._json(200, box["ok"]) if "ok" in box else self._json(400, {"error": box["err"]})

    def log_message(self, fmt, *args):
        pass


def make_server(site, port=8765, npz_dir="data/common", clips_config=None) -> ThreadingHTTPServer:
    h = type("H", (Handler,), {"npz_dir": npz_dir, "clips_config": clips_config})
    return ThreadingHTTPServer((HOST, port), partial(h, directory=str(site)))


def serve(site, port=8765, npz_dir="data/common", clips_config=None, echo=print):
    srv = make_server(site, port, npz_dir, clips_config)
    echo(f"serving {site} at http://{HOST}:{srv.server_address[1]}/ (local only; Ctrl-C to stop)\n"
         f"  scenario builder: http://{HOST}:{srv.server_address[1]}/builder.html")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        echo("stopped")
    finally:
        srv.server_close()
