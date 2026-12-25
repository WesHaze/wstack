---
name: motion-comparison
description: Plan, capture, assemble and review matched comparison videos of gameplay, simulations, animations or Blender scenes. Use for before/after clips, A/B playtests, camera-angle studies and visual regression checks where perspective or timing matters.
---

# Compare motion from a revealing viewpoint

Decide what the viewer should be able to judge in one viewing. Pick a visible cue and the instant it matters, such as a foot sliding during contact, a silhouette disappearing against scenery, or a mechanism catching under load.

## Choose the perspective

| Question | Start here | Cross-check |
| --- | --- | --- |
| Does contact carry weight? | Fixed side view with floor and contact point in frame | Low three-quarter detail for separation, sliding or penetration |
| Where does motion originate or stall? | Locked overhead or cross-section with stable landmarks | Oblique wide view for depth and occlusion |
| Does the action read in context? | Actual gameplay or intended film camera at normal speed | Fixed observer to isolate camera motion |
| Do two camera choices tell different stories? | Replay the same recorded motion through both cameras | Match the action beat and record the intentional lens or framing change |

Frame the union of both motion envelopes, including approach and follow-through. Leave a stationary reference visible. A locked camera makes subtle drift obvious. Use an identical camera path for moving shots. Tracking each subject independently can erase differences in travel. A diagnostic cutaway should change visibility only.

## Record comparable takes

- Preserve the baseline before iterating. Record version, source, seed or cache, initial conditions, input timeline, camera transform, projection, framing, resolution, rate and frame range. Keep each take in its own directory.
- Change one thing per comparison when possible. Keep the same world clock, warm-up, input events and viewing conditions. For a camera comparison, hold the simulation fixed instead.
- Define output frame zero at the same cue. If one take responds late, keep that delay visible. For a separate pose study, align on contact and disclose each offset.
- Plan a short sequence. Show the build-up, the decisive beat at 1× and the consequence. Add a synchronized closer view or slower replay when it answers a specific question. Label time changes on both sides. Retain a clean view alongside any diagnostic colors.
- See [capture recipes](references/capture.md) for engine capture, Blender sequences, synchronized shot changes and retiming.

## Assemble and inspect

For two already aligned, square-pixel, constant-rate SDR videos, run from the skill folder with Python 3.9+, FFmpeg and ffprobe on PATH. The helper uses libx264 and drawtext.

```sh
python scripts/compare.py before.mp4 after.mp4 review.mp4 --labels "Baseline" "Revision"
```

The helper checks picture size, frame timestamps, rate and decoded count, adds labels above the image, and writes a silent side-by-side MP4. It refuses to overwrite an existing file. Resolve mismatch at capture or explicitly choose and document a shared interval. Equal frame counts alone cannot establish that the same event or camera was captured.

Inspect the encoded pair at the opening, every cut, peak action and final frame. Play the important beat at normal speed. Check stationary landmarks for framing drift and look for frozen tails, swapped labels, missing frames and unreadable details. Repeated simulation runs can diverge even with a fixed seed. Repeat disputed cases and measure the behavior separately when making quantitative claims.

Deliver the playable comparison, a timestamp worth watching and a concise observation about what changed and what remains uncertain. Mention speed changes, approximations and any mismatched capture conditions. Offline capture speed says little about interactive performance.
