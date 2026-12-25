"""Make a frame-matched, labelled A/B review from two finished SDR takes."""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import tempfile


def inspect(path):
    fields = ("stream=width,height,sample_aspect_ratio,avg_frame_rate,time_base:"
              "stream_side_data=rotation:frame=best_effort_timestamp")
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        fields, "-of", "json", str(path)])
    data = json.loads(result)
    if not data.get("streams") or not data.get("frames"):
        raise ValueError(f"{path} has no decodable picture")
    stream = data["streams"][0]
    if stream.get("sample_aspect_ratio", "1:1") not in ("1:1", "N/A"):
        raise ValueError(f"Convert {path} to square pixels first")
    if any(d.get("rotation", 0) for d in stream.get("side_data_list", [])):
        raise ValueError(f"Bake display rotation into {path} first")
    fps = Fraction(stream["avg_frame_rate"])
    period = 1 / fps / Fraction(stream["time_base"])
    times = [int(f["best_effort_timestamp"]) for f in data["frames"]]
    for i, t in enumerate(times):
        if (i and t <= times[i-1]) or abs(t - times[0] - i * period) > 1:
            raise ValueError(f"Uneven timing in {path} at frame {i}")
    return stream["width"], stream["height"], fps, len(times)


def compare(args):
    a, b = [inspect(p.resolve()) for p in (args.left, args.right)]
    if a != b:
        raise ValueError(f"Different width, height, fps or frame count: {a} versus {b}")
    width, height, fps, count = a
    if width % 2 or height % 2 or width < 128:
        raise ValueError("Use even dimensions and a panel width of at least 128 px")
    out = args.output.resolve()
    if out.suffix.lower() != ".mp4" or out.exists():
        raise ValueError("Choose a new .mp4 output path")
    size = max(12, min(width // 30, height // 28))
    band = 2 * size
    font = "font='Sans':"
    if os.name == "nt":
        candidate = Path(os.environ["WINDIR"]) / "Fonts" / "arial.ttf"
        if candidate.exists():
            font = "fontfile='" + candidate.as_posix().replace(":", r"\:") + "':"
    filters = []
    with tempfile.TemporaryDirectory() as work:
        for i, label in enumerate(args.labels):
            if not label.strip() or "\n" in label or (len(label) + 2) * size > width:
                raise ValueError("Use shorter, single-line labels")
            Path(work, f"{i}.txt").write_text(label, encoding="utf-8")
            filters.append(
                f"[{i}:v:0]setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
                f"pad=iw:ih+{band}:0:{band}:color=0x141920,"
                f"drawtext={font}textfile={i}.txt:expansion=none:fontsize={size}:"
                f"fontcolor=white:x={size//2}:y=({band}-text_h)/2[p{i}]")
        filters.append("[p0][p1]hstack=inputs=2:shortest=1[v]")
        subprocess.run([
            "ffmpeg", "-v", "error", "-xerror", "-nostdin", "-n",
            "-i", str(args.left.resolve()), "-i", str(args.right.resolve()),
            "-filter_complex", ";".join(filters), "-map", "[v]", "-an",
            "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p",
            "-r", str(fps), "-movflags", "+faststart", str(out)],
            cwd=work, check=True)
    expected = (2 * width, height + band, fps, count)
    actual = inspect(out)
    if actual != expected:
        raise ValueError(f"Output failed verification: expected {expected}, got {actual}")
    print(f"{out} | {actual[0]}x{actual[1]} | {count} frames at {fps} fps | {count/float(fps):.3f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("left", "right", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--labels", nargs=2, default=["Before", "After"])
    try:
        compare(parser.parse_args())
    except (OSError, ValueError, KeyError, ZeroDivisionError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
