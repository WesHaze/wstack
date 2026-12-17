---
name: blend-modularize
description: Turn repeated Blender parts into linked mesh instances (Alt+D), extract reusable assemblies from combined meshes, and rebuild segmented arches, rings or trim as continuous mesh profiles. Use for shared editing, architectural reuse and seam removal.
---

# Modularize Blender geometry

Decide which edits should propagate. A linked window can contain separate glass, bars and stone. A continuous arch needs shared vertices at every section. Joining objects alone leaves each segment capped. A single watertight solid is a separate requirement.

Use [modules.py](scripts/modules.py) inside Blender. Load it with `runpy.run_path` using its absolute path. It performs no scene edits on import. The functions below operate on explicitly supplied objects or detached geometry.

## Scope and inspect

- Use the requested live session or file. Identify the target from selection and viewport hits on several details. Trace parents, collections, mesh users and object-level material overrides. Scope hidden variants and other scenes separately.
- Record transforms, parent inverses, visibility, mesh attributes and counts. Check for animation, constraints, shape keys, drivers, library links and modifiers. Compare source and evaluated geometry separately. Preserve the source and build a candidate before committing edits.
- Count mesh datablocks once for storage, and count evaluated occurrences separately for scene workload. Distinguish objects, connected components, polygons and triangles. Smooth replacement profiles can increase triangles even when component counts drop.

## Make reusable assemblies

1. Check for whole-object matches first. `groups(objects)` returns groups of compatible static objects with identical ordered local meshes. It ignores object transforms. Inspect each group for common purpose, scale, handedness and intended edit scope. `link(group)` rechecks compatibility, shares the first mesh and returns the previous assignments for `restore(assignments)`. Existing object transforms and parents stay in place. Retain the returned assignments until verification.
2. For embedded parts, use `islands(mesh)` to get complete vertex groups. Reconstruct the assembly from material roles, placement and generator structure. Include sill, frame, glazing, lattice and arch in one reusable window. Check both ends of a proposed group. A finial on the next bay may immediately follow the last tracery segment. Never rely on polygon numbering alone.
3. Put each candidate into a consistent local frame (e.g. sill midpoint, horizontal axis, outward normal and up). Transform world vertices by the inverse frame. Compare connectivity, winding, vertex positions, material slots, UVs, shading and attributes. Use a scale-aware tolerance for candidate search and verify actual deviations. Keep mirrored, differently proportioned or differently mapped variants separate unless explicitly reconciled. The helper deliberately skips unsupported data and differently ordered meshes.
4. Stage extracted geometry and the remaining host on copies. Place the new object with its original world frame, preserving hierarchy and collection membership. Test samples for missing pieces and overlap before suppressing the corresponding source islands. Check every shared user before changing a mesh. Keep independent material variation via object slots when appropriate.

## Replace segmented runs

- Trace endpoints in a common frame across object boundaries. Match material, section, radius, tangent and construction role. Derive centres from opposing end loops. Stop at branches, genuine joints, abrupt changes or incompatible profiles. Preserve deliberate voussoirs and keystones unless the request calls for continuous stonework.
- Fit the path to the observed spring points, crown and radii. For pointed arches retain both arc centres and the apex. Preserve reveal depth, sill height and clearance. Keep intentional corners sharp. Use enough samples to meet the silhouette tolerance.
- Call `sweep(path, section, normal, closed=False)` for a simple planar centreline and an ordered, simple cross-section polygon. Supply 3D points in one local frame. Each section pair is the offset along normal cross tangent and the extrusion along the plane normal. For rings use `closed=True` and omit a repeated endpoint. Use separate sweeps for distinct mouldings. Check tight bends for self-intersection.
- The result is a detached, capped mesh with shared loops, sharp profile edges and smooth longitudinal faces. Assign material slots and UVs before use. For example, with `api = runpy.run_path(helper_path)` and `import math`:

```python
path = [(2*math.cos(i*math.pi/40), 0, 2*math.sin(i*math.pi/40))
        for i in range(41)]
profile = [(-.08, -.12), (.08, -.12), (.08, .12), (-.08, .12)]
mesh = api["sweep"](path, profile, (0, 1, 0))
```

## Verify and finish

Compare world-space bounds, surface positions, opening clearance, materials and UVs per occurrence. Check normals, manifold edges, internal caps and duplicate surfaces on new solids. Preserve intended open glass planes. Verify the number of users and test propagation on a disposable copy. Recheck arches crossing more than one object and inspect the viewport from both sides. Report unmatched variants and any changes in appearance or tolerance. Keep saving, rendering and backup removal within the user's request. Avoid global orphan purges.

Run the included checks in an isolated Blender process with `blender --background --factory-startup --python-exit-code 1 --python scripts/test_modules.py` from this skill directory.

