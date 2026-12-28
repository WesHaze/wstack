---
name: spatial-validation
description: Verify 3D fit, alignment, clearance and occlusion across viewpoints and poses in any renderer. Use for attachments, assemblies and moving parts.
metadata:
  version: "1.0.0"
---

# Validate spatial relationships

Identify what must touch, align, overlap, clear or conceal what. Derive tolerances from the design and scene scale.

Measure the assembled geometry in a common coordinate system. Check mating surfaces, insertion depth, axis offset and angular error. Use a section through hidden joints to distinguish intended engagement from interference.

Choose views that expose each failure in the final renderer.

- Look along the mating axis for centering and across it for seating depth.
- Inspect from opposite oblique angles for gaps and skew.
- Sweep past grazing angles and behind the joint. Predict which surface should hide each edge and verify the transition.

Exercise the working range of motion and zoom. Inspect intermediate poses where clearance is smallest or visibility changes.

Compare measurements with matched captures. If they disagree, trace the same landmarks through export, runtime transforms, projection and depth testing. Report geometric fit and rendered behavior separately, with evidence and any unverified conditions.
