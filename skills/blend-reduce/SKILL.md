---
name: blend-reduce
description: Reduce duplicate Blender geometry and planar terrain, then verify the saved mesh against its source.
---

# Reduce geometry conservatively

Choose the source revision, scene, frame and tolerances. For storage goals, measure lossless compression first.

Use [reduce.py](scripts/reduce.py) in background Blender with a project or source file, optional input override, destination, basename and comparison report. Scan repeated faces to identify candidates. Select box prefixes or a plain row-major terrain grid and its width. Confirm duplicate parts share the same semantic and animation roles. Preserve seams, shape keys, linked instances and material overrides.

Run reduction to save and verify a copy, or verification alone on an existing derivative. Review the reopened scene checks, oriented triangle records, expected multiplicity changes and planar boundaries. Check modifiers, procedural instances, curves and animation separately. Compare matched camera renders at fixed lighting, engine, samples and seed when appearance matters.

For an independent audit, give [inventory.py](scripts/inventory.py) the source followed by candidate files or folders and an optional report destination. Distinguish stored, active-scene and expanded counts. Report deviations and untested effects. Compare file sizes under identical compression settings.
