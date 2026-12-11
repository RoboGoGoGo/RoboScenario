# Geometry-bound room daylight

The opt-in `scene --render` path places an area source just outside the native
window glazing, with the window's real dimensions and world orientation. The
old detailed-snapshot renderer uses a small-room daylight coordinate inside the
enlarged living room and bedroom. The new path also removes the old artificial
ceiling softbox: a ceiling alone is not a light fixture. Window frames, furniture,
glazing and native bulb surfaces remain in the ray-traced scene.

From this prepared checkout:

```sh
bash scripts/render-room-lighting.sh living-room --render runs/living-daylight --samples 64
bash scripts/render-room-lighting.sh bedroom --render runs/bedroom-daylight --samples 64
bash scripts/render-room-lighting.sh laundry --render runs/laundry-daylight --samples 64
```

Use `--camera lounge` for the living-room sofa, or another named native camera.
The output directory must be new. `view.png` is denoised by default;
`--no-denoise` preserves raw samples. `render.json` retains the complete scene
lock, native backend/model identity, renderer source hashes, image hash, camera,
sample count and light transforms. These are native reset views with zero
simulation steps, not settled states or recorded episodes.

The wrapper reuses the prepared room runtimes. For another installation, select
`ROBOSCENARIO_NATIVE_PYTHON` and run the same script, or use
`python -m roboscenario scene ROOM --render DIRECTORY` in the matching runtime.
The optional renderer libraries come from `scripts/prepare-detail-renderer.sh`.
No new simulator installation is performed by the render command.

This is a lighting and inspection improvement for comparing environments and
perception conditions. It does not replace the qualified interactive browser
renderer or change robot sensor observations. Source geometry and native
dynamics are preserved. Daylight intensity, constant sky fill and surface
parameters remain authored; this is not measured optical or material calibration.
The existing source surface support and rigid-fabric limits still apply.

Local checks exercise both household window names, a translated and rotated
room, missing apertures and a real CPU render with exact native integration
state preservation. Inspect retained room renders before adopting this lighting
in an interactive release; that requires fresh browser and camera evidence.
