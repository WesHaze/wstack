---
name: blend-repack
description: Recompress editable Blender files with Zstandard and verify byte-identical decompressed contents.
---

# Repack Blender files

Give [repack.cjs](scripts/repack.cjs) the source and destination files or folders, an optional report destination and a Blender executable for dependency checks. Choose verify mode for existing copies.

Preserve relative asset layouts. Flag unresolved or redirected dependencies even when payloads match. Report byte savings and hashes. Prefer the smaller verified copy. Explain that resaving can change compression and repacking leaves scene complexity unchanged.
