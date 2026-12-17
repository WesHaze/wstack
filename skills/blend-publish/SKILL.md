---
name: blend-publish
description: Optimize, verify, publish or roll back the abbey, castle or animated snow globe on models.wesselhaze.com independently of the Astro website. Use for Egmond web model releases and delivery checks.
---

# Publish an Egmond model

Work in the root of WesHaze/wesselhaze.com (usually ~/Desktop/Projects/history/site). Confirm the checkout contains tools/models/publish.mjs and its dedicated wesselhaze-models configuration. Read README.md and tools/models/README.md. Use Node 24 and run npm ci in a new checkout.

1. Identify the scene and release. Use abbey for the daylight scene, castle for Slot op den Hoef or globe for the four-file winter bundle. Read https://models.wesselhaze.com/catalogue.json and record the old active version. Avoid concurrent releases.
2. For existing optimized inputs, put just the intended files in work/optimized. For a new Blender export, follow tools/models/README.md on saved copies using blend-reduce and blend-to-glb. Respect the user's Blender session, camera and render instructions. Run npm ci --prefix tools/models once and npm run models -- SCENE. Never upload Blender files, source exports or working directories.
3. Run npm run release -- check SCENE and report sizes. Stop here for a dry run. For an authorized release choose an unused increasing vN and run npm run release -- publish SCENE vN. This stages new files, verifies hashes, and switches the catalogue. Do not deploy the website for a model-only change.
4. Run npm run release -- verify and npm run smoke -- https://wesselhaze.com. Check the relevant controls. Report active versions and any failures. If the new scene fails, restore the previous version with npm run release -- rollback SCENE OLD_VERSION and verify again. If interrupted before promotion, check the live catalogue before retrying the same version with identical bytes.

Use the logged-in Wrangler CLI. Keep models static-only, public and immutable. Never add a paid service, dynamic handler or public write route as part of a model release.
