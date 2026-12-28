---
name: visual-check
description: Establish visual baselines and verify changes in apps, games, simulations and animation. Use for visual regressions, 3D fit and occlusion, motion, interaction and camera comparisons.
metadata:
  version: "3.1.0"
---

# Verify visual changes

Before editing, capture a reproducible baseline. Record the starting state, inputs, timing, view and known defects.

When references are available, establish a labeled reference set and compare the implementation against it from matched perspectives.

Choose viewpoints and moments that expose failure. Inspect the actual output at intended size and speed. Check fit, clearance and occlusion from opposing and grazing angles. Follow motion through contact, transitions and recovery.

Compare revisions under matched conditions. Isolate the change and preserve response delays. Check measurements against what you see.

Check media support with `scripts/media.py doctor`. Use `scripts/media.py --help` for capture, extraction, encoding, annotation and comparison. Label variants, viewpoints and timing. Preserve clean originals.

Link the decisive evidence. Separate observations from explanations and state what remains unverified. Keep the accepted result as the next baseline and retire superseded temporary artifacts you created.
