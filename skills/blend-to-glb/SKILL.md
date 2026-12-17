---
name: blend-to-glb
description: Export static Blender scenes for web viewers and verify GLB geometry, shared meshes and gzip delivery.
---

# Export web models

Confirm the frame, visibility and exclusions. Use [export.py](scripts/export.py) in disposable background Blender with a project or scene, optional source override or reduced copy, destination and basename. It preserves float32 positions and shared meshes, checks decoded attributes and transforms, then verifies reimport counts and gzip.

Use the native exporter for animation or complex materials. Bake unsupported shading on a copy. Compare close-ups in the intended viewer and disclose differences from viewport colors, optional JPEG tints, lighting and procedural shading.

For independent checks, give [check_glb.py](scripts/check_glb.py) static embedded triangle files or folders and optional gzip and report destinations. Validate GPU instancing and animation separately.

Deliver raw GLB for viewer uploads. Serve precompressed bytes at the GLB URL with model/gltf-binary, gzip content encoding and Vary on Accept-Encoding when negotiating. Report transfer sizes, stored and expanded triangle counts, and measured viewer performance separately.
