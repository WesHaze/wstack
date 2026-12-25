---
name: diagnose-clipping
description: Diagnose Blender surfaces that flicker, break up, bleed through or disappear with viewing distance. Separate clipping plane cuts, depth precision loss and overlapping faces in viewport and camera views.
---

# Diagnose Blender surface breakup

Reproduce the symptom at the affected distance and angle. Record the projection, shading mode, scene unit scale and clipping range. Check the affected 3D View and camera separately. A sharp moving slice suggests a clipping plane. Speckling between nearby surfaces that worsens with distance suggests depth precision loss.

## Isolate depth precision

Use [probe.py](scripts/probe.py) in a disposable background Blender session with the project, a destination, candidate and control Clip Start distances in Blender units, and optional perspective cameras and baseline distance. Match the affected view. Choose the largest control distance that leaves all required foreground visible, with the candidate between baseline and control.

Inspect each fixed-frame triplet at full resolution. Reject comparisons that cut away geometry. Look for breakup that clears as Clip Start increases. Use changed-pixel fractions to locate sensitive views. Check the same details in the original shading mode and final renderer. A Workbench improvement establishes sensitivity to the depth range, not a Blender defect.

## Correct the cause

- For precision loss, raise Clip Start within the closest required approach and limit Clip End to the farthest required content with margin. Set the range per camera and affected viewport. Check existing layouts when reopening without the saved UI.
- For sliced geometry, move the offending plane beyond the required bounds. Check viewport clipping regions separately.
- For persistent interference, inspect evaluated surfaces in section. Check duplicate faces, modifiers and instances. Split a shared surface into material regions for flush detail. Model real openings and recesses for exposed underlying parts. Preserve intentional clearances and moving interfaces.

Repeat the comparison at close and distant views, grazing angles and motion extremes. Verify the reopened result in the intended layout. Report remaining artifacts, measured changes and the tested viewing range.
