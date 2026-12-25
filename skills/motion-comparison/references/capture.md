# Capture recipes

## Game or simulation

Reuse a replay, benchmark scene or temporary capture harness that calls the real update and render paths. Fix the simulation step and script inputs by tick. Set time-based effects, camera shake, interpolation and random seeds consistently. If viewpoint affects simulation detail or culling, replay recorded transforms or hold the simulation focus and detail settings fixed when moving the observer.

For each shot, record a row like the following. Both variants use the same rows.

| Output frames at 30 fps | Source ticks at 60 Hz | View | Speed |
| --- | --- | --- | --- |
| 0–89 | 0–356, step 4 | Locked wide approach | 2× |
| 90–209 | 360–598, step 2 | Same view through impact | 1× |
| 210–269 | 420–479, step 1 | Side detail replay | 0.5× |

For local output index i, sample source time t0 + i × speed / output_fps. Compute each position from the start to avoid accumulating rounding errors. Step through all intervening simulation ticks. For fractional samples use existing render interpolation or choose a compatible rate. A replay that goes backward needs a restored state or a fresh deterministic run. Keep temporal effects warmed up and reset history at cuts when appropriate.

Write numbered frames or pipe raw frames with explicit width, height, channel order and playback rate into FFmpeg. Check orientation and the first few frames before recording a whole run. For interactive stutter analysis use real-time timestamps and frame-time telemetry instead of fixed-step offline playback.

## Blender

Use the saved render camera or a temporary camera in a working copy. Match world transform, lens, sensor fit, shift, clipping, orthographic scale where relevant, aspect and render percentage. Check camera markers, constraints and animated lens keys across the interval. Use a shared camera rig for alternative scenes. For camera studies, reuse the same animation and cache.

Set consistent frame rate including fps_base, shutter, color management and exposure. Use separate simulation caches for changed physics. Bake or evaluate sequentially from the required start frame so both takes have a valid history. Use the same render mode for both sides. Identify viewport previews as such.

This example assumes an active render camera, 30 fps, a prepared scene and 120 consecutive frames. Run it once per variant with a fresh output folder and the appropriate file. Blender evaluates command-line options in order.

```sh
blender -b before.blend -o //review/before/f_#### -F PNG -s 1 -e 120 -a
```

From the blend file's directory, encode the display-ready opaque sequence. Confirm that it ends on frame 120 without gaps. Use the actual scene rate, for instance 24000/1001 for fractional playback. Apply the intended display transform to scene-linear EXRs before using this SDR recipe.

```sh
ffmpeg -n -framerate 30 -start_number 1 -i review/before/f_%04d.png -frames:v 120 -c:v libx264 -crf 15 -pix_fmt yuv420p review/before.mp4
```

For fast checks, render a representative matched range first. Keep generated files separate from the source scene. When a comparison requires sound, preserve a chosen reference mix or supply solo takes alongside the silent comparison.
