"""Join the unified renders into one labelled composite per example.

Reads  : $RU/<clip>/<name>/video.mp4   with name in gmr_kin, omni_kin, gmr_pd, omni_pd
Writes : $OUT/<example>.mp4 (2x2 for hug and handshake, side by side for dance)
Labels : drawn as PNGs with PIL and overlaid, so ffmpeg needs no font or drawtext.
Run in the evalkit conda env:  python make_composites2.py   (RU=<renders folder> and OUT=<output folder> are required)
Reads videos only. Never touches npz or pkl.
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RU = Path(os.environ.get("RU", "RU-is-not-set"))      # required: the folder of the unified renders
OUT = Path(os.environ.get("OUT", "OUT-is-not-set"))   # required: the output folder
try:
    import imageio_ffmpeg
    _DEFAULT_FF = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    _DEFAULT_FF = "ffmpeg"
FF = os.environ.get("FFMPEG", _DEFAULT_FF)
W, H = 640, 360
ORANGE, BLUE = (224, 123, 84), (91, 141, 184)

LABELS = {
    "gmr_kin": ("GMR  |  kinematic", ORANGE),
    "omni_kin": ("OmniRetarget  |  kinematic", BLUE),
    "gmr_pd": ("GMR  |  PD (root pinned)", ORANGE),
    "omni_pd": ("OmniRetarget  |  PD (root pinned)", BLUE),
}


def load_font(size):
    cands = []
    try:
        import matplotlib
        cands.append(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans-Bold.ttf")
    except Exception:
        pass
    cands += [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
              Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")]
    for p in cands:
        if p.exists():
            return ImageFont.truetype(str(p), size)
    try:
        return ImageFont.load_default(size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def label_png(path, text, color):
    font = load_font(22)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    box = probe.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    img = Image.new("RGBA", (tw + 24, th + 18), color + (235,))
    ImageDraw.Draw(img).text((12, 7 - box[1]), text, font=font, fill=(255, 255, 255, 255))
    img.save(path)


def write_sidecar(out, clip, names, paths, cols):
    """<name>.panels.json: which panels the composite holds, so page captions are derived from data, not typed."""
    panels = []
    for n, p in zip(names, paths):
        method, stage = n.split("_")
        panels.append({"name": n, "method": method, "stage": "pd_pinned_root" if stage == "pd" else "kinematic",
                       "label": LABELS[n][0], "source": str(p),
                       "source_mtime": datetime.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")})
    side = {"clip": clip, "file": out.name, "columns": cols, "n_panels": len(panels), "panels": panels}
    out.with_suffix(".panels.json").write_text(json.dumps(side, indent=1))


def composite(out, clip, names, cols):
    paths = [RU / clip / n / "video.mp4" for n in names]
    missing = [p for p in paths if not p.exists()]
    if missing:
        print(f"SKIP {out.name}: missing {missing[0]}")
        return
    tmp = Path(tempfile.mkdtemp())
    pngs = []
    for n in names:
        p = tmp / f"{n}.png"
        label_png(p, *LABELS[n])
        pngs.append(p)
    n_in = len(names)
    cmd = [FF, "-y", "-loglevel", "error"]
    for p in paths:
        cmd += ["-i", str(p)]
    for p in pngs:
        cmd += ["-i", str(p)]
    parts, tags = [], []
    for i in range(n_in):
        parts.append(f"[{i}:v]fps=30,scale={W}:{H},setsar=1[s{i}]")
        parts.append(f"[s{i}][{n_in + i}:v]overlay=10:10[v{i}]")
        tags.append(f"[v{i}]")
    if cols == 2 and n_in == 4:
        layout = "0_0|w0_0|0_h0|w0_h0"
    else:
        layout = "|".join("0_0" if i == 0 else f"w{i - 1}_0" if i == 1 else "" for i in range(n_in))
    parts.append(f"{''.join(tags)}xstack=inputs={n_in}:layout={layout}:shortest=1[v]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-crf", "23", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"FAILED {out.name}\n{r.stderr[-600:]}")
    else:
        print(f"wrote {out}")
        write_sidecar(out, clip, names, paths, cols)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    composite(OUT / "hug_1137_all4.mp4", "1137", ["gmr_kin", "omni_kin", "gmr_pd", "omni_pd"], 2)
    composite(OUT / "handshake_377_all4.mp4", "377", ["gmr_kin", "omni_kin", "gmr_pd", "omni_pd"], 2)
    composite(OUT / "dance_2367_kinematic.mp4", "2367", ["gmr_kin", "omni_kin"], 2)
    for f in sorted(OUT.glob("*.mp4")):
        print(f"{f.name}  {f.stat().st_size} bytes")


if __name__ == "__main__":
    sys.exit(main())