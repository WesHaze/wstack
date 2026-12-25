"""Compare perspective camera near planes in a disposable Blender process."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np


def arguments():
    parser = argparse.ArgumentParser(
        description="Background Blender, after --. Render Workbench PNG triplets and report.json in a new directory. Changes stay in memory."
    )
    parser.add_argument("destination", type=Path)
    parser.add_argument("candidate", type=float, help="Intermediate Clip Start in Blender units")
    parser.add_argument("control", type=float, help="Largest safe Clip Start in Blender units")
    parser.add_argument("--baseline", type=float, help="Initial Clip Start, defaults to each camera's current value")
    parser.add_argument("--camera", action="append", help="Camera object name, repeatable. Defaults to active camera")
    parser.add_argument("--threshold", type=int, default=20, help="Count pixels exceeding this RGB channel delta on a 0-255 scale (default 20)")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not 0 <= args.threshold <= 255:
        parser.error("Threshold must be between 0 and 255")
    return args


def pixels(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        data = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(data)
        return np.rint(data.reshape(-1, 4)[:, :3] * 255).astype(np.int16)
    finally:
        bpy.data.images.remove(image)


def probe(scene, source, args, index):
    if source is None or source.type != "CAMERA" or source.data.type != "PERSP":
        raise ValueError("Select a perspective camera")
    evaluated = source.evaluated_get(bpy.context.evaluated_depsgraph_get())
    data = evaluated.data.copy()
    data.animation_data_clear()
    camera = bpy.data.objects.new("Depth probe", data)
    scene.collection.objects.link(camera)
    camera.matrix_world = evaluated.matrix_world.copy()
    scene.camera = camera
    start = data.clip_start if args.baseline is None else args.baseline
    if not 0 < start < args.candidate < args.control < data.clip_end:
        raise ValueError(f"{source.name} requires 0 < baseline ({start:g}) < candidate < control < Clip End ({data.clip_end:g})")
    result = dict(camera=source.name, clip_end=data.clip_end, matrix=[list(row) for row in camera.matrix_world], lens=data.lens)
    for label, near in [("control", args.control), ("baseline", start), ("candidate", args.candidate)]:
        data.clip_start = near
        if not math.isclose(data.clip_start, near, rel_tol=1e-6):
            raise ValueError(f"Blender clamped Clip Start {near:g} to {data.clip_start:g}")
        path = args.destination / f"{index:02d}-{label}.png"
        bpy.ops.render.render()
        bpy.data.images["Render Result"].save_render(str(path), scene=scene)
        record = result[label] = dict(file=path.name, clip_start=data.clip_start)
        rgb = pixels(path)
        if label == "control":
            control = rgb
        else:
            changed = np.any(np.abs(rgb - control) > args.threshold, axis=1)
            record["changed_fraction_vs_control"] = float(changed.mean())
    return result


def main():
    args = arguments()
    scene = bpy.context.scene
    cameras = [scene.objects[name] for name in args.camera] if args.camera else [scene.camera]
    args.destination = args.destination.resolve()
    args.destination.mkdir(parents=True, exist_ok=False)
    render = scene.render
    render.engine = "BLENDER_WORKBENCH"
    render.use_multiview = render.use_sequencer = render.use_compositing = False
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    scene.display.render_aa = "8"
    report = dict(blender=bpy.app.version_string, frame=scene.frame_current,
                  unit_scale=scene.unit_settings.scale_length, threshold=args.threshold,
                  views=[probe(scene, cam, args, i) for i, cam in enumerate(cameras, 1)])
    (args.destination / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
