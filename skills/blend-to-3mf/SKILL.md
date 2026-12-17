---
name: blend-to-3mf
description: Prepare scaled 3MF assemblies from static Blender meshes, verify geometry and diagnose slicer compatibility.
---

# Prepare a print assembly

Use [prepare.py](scripts/prepare.py) in background Blender with the project or scene, optional source override, scale denominator, destination and basename. Review the selection before exporting. Confirm included parts, exclusions and physical dimensions.

Inspect the verified assembly for cavities, intersections, disconnected regions and unresolved surfaces. Review deduplication and winding changes against the intended structure. Check bed fit, first-layer contact and minimum feature size.

## Diagnose slicer issues

- If the slicer rejects surface labels, request a diagnostic copy during preparation or use [compatibility.py](scripts/compatibility.py) with the original assembly and a separate destination. Relabeling leaves open geometry unchanged. Inspect automatic fills and omissions.
- For independent audits, give [check_assembly.py](scripts/check_assembly.py) assemblies or folders, optional matching copies and an optional report. Check build and component transforms separately for external assemblies.
- Record slicer version, bed, orientation, nozzle, line width, layer height, supports, triangle count, status and warnings per slice. Compare supported and unsupported layers for gaps, floating parts, fragile tips and support removal. Distinguish import, slicing, preview and physical testing.
