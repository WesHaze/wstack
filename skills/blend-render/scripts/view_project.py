"""Shared paths, settings and manifest checks for the render skill."""
import argparse
import hashlib
import json
import struct
from pathlib import Path


def parser_for(description):
    parser = argparse.ArgumentParser(description=description, epilog=(
        "Project settings resolve relative to the JSON file. Set source, name and output. "
        "render supports frames (count), size [width, height] and overrides keyed by frame. "
        "gallery supports file, details (suffix and label pairs), town, year, painting, "
        "credit, ref, intro and links (local file and label pairs)."))
    parser.add_argument("project", type=Path, help="Directory with model.json, JSON file or .blend scene")
    parser.add_argument("--input", type=Path, help="Override source file")
    parser.add_argument("--out", type=Path, help="View directory (default output/Views)")
    parser.add_argument("--name", help="Output basename")
    return parser


def resolve(parser, argv):
    args = parser.parse_args(argv)
    config = args.project.resolve(strict=True)
    if config.is_dir():
        config /= "model.json"
    cfg = {} if config.suffix.lower() == ".blend" else json.loads(config.read_text(encoding="utf8"))
    args.root = config.parent
    args.source = (args.input or (args.root / cfg["source"] if cfg else config)).resolve(strict=True)
    args.name = args.name or cfg.get("name", args.source.stem)
    if not args.name or Path(args.name).name != args.name or args.name in (".", ".."):
        parser.error("Choose a basename")
    args.folder = (args.out or args.root / cfg.get("output", "output") / "Views").resolve()
    args.render = cfg.get("render", {})
    args.gallery = cfg.get("gallery", {})
    return args


def digest(path):
    with path.open("rb") as stream:
        sha = hashlib.sha256()
        for block in iter(lambda: stream.read(1024*1024), b""):
            sha.update(block)
        return sha.hexdigest()


def dimensions(path):
    with path.open("rb") as stream:
        header = stream.read(24)
    if header[:8] != bytes.fromhex("89504e470d0a1a0a"):
        raise ValueError(f"Invalid PNG: {path}")
    return struct.unpack(">II", header[16:])


def checked_manifest(args, source_hash):
    meta = json.loads((args.folder / "cameras.json").read_text(encoding="utf8"))
    if meta["sha256"] != source_hash:
        raise ValueError("Source changed. Choose a fresh destination.")
    seen = set()
    for row in meta["views"]:
        frame = row["frame"]
        if frame in seen:
            raise ValueError(f"Duplicate frame {frame}")
        seen.add(frame)
        path = args.folder / row["file"]
        if digest(path) != row["sha256"]:
            raise ValueError(f"Image changed: {path}")
    return meta

