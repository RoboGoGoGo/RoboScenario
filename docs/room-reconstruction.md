# Captured room reconstruction and localization

The living room, bedroom and laundry share a calibrated RGB-D reconstruction
path and an executable reconstructed native candidate interface. The input
contract also accepts externally captured RGB-D with supplied metric poses.
This implementation establishes a measurable baseline for robot perception and
interaction studies; it does not establish real-world transfer or learned task
competence.

Niantic Spatial is listed in [RoboLabs](../../robolabs/README.md). Its public
[embodied AI description](https://nianticspatial.com/embodied-ai), checked
12 December 2026, describes estimating camera poses, training a Gaussian splat
and deriving an aligned collision mesh, delivered together for simulation.
Its [research listing](https://nianticspatial.com/research) covers metric
reconstruction, visual localization and scene understanding. Those are useful
architectural reference points. The pipeline here uses supplied depth and
mapping poses, TSDF fusion and a classical visual landmark map. It has no
Vega weights, Gaussian model or matching real-robot experiment.

## Implemented path

1. A capture stores aligned RGB, axial depth in metres, pinhole intrinsics,
   camera-to-world poses and explicit mapping/development/heldout splits.
   All resource bytes are checked. Simulated fixtures use native fixed-body
   masks; this is privileged supervision rather than learned segmentation.
2. Mapping frames alone enter projective TSDF fusion. Marching tetrahedra
   extracts the observed zero surface. Unknown space remains unknown.
   Fused linear RGB is exported as a triangle texture atlas with OBJ and NPZ.
3. A narrow observed voxel surface band supplies merged box collision geometry.
   This preserves room concavities without treating the room as one convex
   hull. It remains a 3 cm approximation, with authored, unmeasured friction.
4. Affine SIFT features obtain 3D landmarks from mapping RGB-D. Query inference
   accepts RGB and intrinsics only. RANSAC PnP and bounded direct RGB alignment
   estimate camera pose. RGB alignment compares several supported hypotheses
   to reduce repeated-texture confusion. Only the evaluator reads query depth
   and pose; no query pose selects candidates at inference time.
5. A separate native candidate replaces fixed original room geometry with the
   reconstruction. Moving bodies, robot joints, masses and native actuator
   parameters remain checked against their source. The candidate loads with
   the room's existing engine. Its identity differs from the original scene.
6. A falling sphere checks unassisted vertical collision support. A bounded
   gripper command is compared to an identical unchanged-control trajectory;
   synchronized before/after RGB-D bundles retain the measured actuator effect.
   This is an execution check, not a manipulation task success.

The collision probe permits a sphere to roll. Vertical support, final vertical
speed and surface-height error are recorded separately from total speed and
whether it came to rest. Dynamic robot mass, inertia, joint and actuator fields
are compared exactly; fixed-world furniture inertia is outside that comparison.
Anonymous source geoms receive deterministic names in the separate export only.
That naming pass checks compiled geometry, contact and body inertia fields
against the original model before any fixed geometry is replaced.

## Reproduce locally

The prepared development checkout uses separate existing native environments
for living room (MuJoCo 3.3.1) and bedroom/laundry (MuJoCo 4.1.0). CPU processing
uses the workbench Python with OpenCV, SciPy, NumPy and the existing Mitsuba
3.9.1 renderer library. The optional `reconstruction` dependency extra declares
the processing requirements; native engine preparation remains room-specific.

```bash
# Capture all rooms, reconstruct, evaluate reserved views, then execute candidates.
make room-reconstructions

# Reuse three captures via JSON: {"living-room":"path", "bedroom":"path", "laundry":"path"}.
# Capture paths resolve relative to that JSON file. Every output must be new.
bash scripts/reconstruct-room.sh all --captures captures.json --output runs/new-family

# Individual stages retain diagnostics independently.
bash scripts/reconstruct-room.sh scan bedroom --output runs/new-bedroom-scan
bash scripts/reconstruct-room.sh build --capture runs/new-bedroom-scan \
  --output runs/new-bedroom-reconstruction --evaluate-heldout
bash scripts/reconstruct-room.sh native bedroom \
  --surface runs/new-bedroom-reconstruction/surface --output runs/new-bedroom-native
bash scripts/reconstruct-room.sh exercise bedroom \
  --candidate runs/new-bedroom-native --output runs/new-bedroom-execution

# After developing on earlier queries, collect new reserved camera poses.
# Earlier reserved frames become explicitly marked development regressions.
bash scripts/reconstruct-room.sh scan bedroom --width 384 --height 288 \
  --validation-from runs/new-bedroom-scan --validation-seed 20261212 \
  --output runs/new-bedroom-validation
```

Each campaign attempts all three rooms even if one fails. It requires passing
artifact contents and a successful stage process, retains logs and failures,
and returns nonzero if any room fails. It never replaces a source room. The
HTML campaign inspector links to rotatable surface points, full surface files,
independent image comparisons, native checks and before/after sensor bundles.

Before selecting a local inspector release, verify the complete saved chain:

```bash
PYTHONPATH=src python scripts/check-room-reconstruction.py runs/new-family --set-current
```

Use the processing Python with the declared optional dependencies. This checks
capture hashes, mapping-only identities, source versions, every surface asset,
native source assets, candidate state/model hashes and both RGB-D bundles.
`--set-current` selects the read-only `/room-reconstructions/` inspector for the
next app start. It does not promote a reconstructed candidate as a source room
or change an active simulation.

The `ReconstructedRoom` Python class accepts the qualified native candidate
directory in the matching engine environment. `control_spec` describes raw
native actuator units, order and bounds. `observe()` returns synchronized
camera packets; `step(controls, steps=...)` validates bounds and executes native
dynamics. This is not the original high-level Cartesian action interface.

## External RGB-D input

`bash scripts/reconstruct-room.sh import-rgbd manifest.json --output runs/new-capture`
imports RGB PNG plus depth PNG/NPY and optional mask PNG. A manifest declares:

```json
{
  "schema": "roboscenario-rgbd-import-v1",
  "pose_units": "metres",
  "source": "Describe the actual capture and pose estimation",
  "frames": [{
    "id": "map-000",
    "split": "mapping",
    "rgb": "rgb/000.png",
    "depth": "depth/000.png",
    "depth_units_per_metre": 1000,
    "K": [[500, 0, 320], [0, 500, 240], [0, 0, 1]],
    "camera_to_world_cv": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
  }]
}
```

Real inputs need mapping overlap and separate query frames. Depth is axial;
zero/invalid samples become missing. Poses use CV right/down/forward, pixel
centres `(column+.5,row+.5)`, and an explicitly metric right-handed world
frame. Undistort and align physical sensors before importing. Missing masks
mean all valid depth is static; use masks to exclude people or moving objects.
No camera poses, depth or metric scale are inferred by the importer. The native
composition command targets these existing three source robots/rooms; an
arbitrary real capture exports a static layer and needs its own robot/world
registration before hybrid execution is meaningful.

## Interpretation and remaining limits

Geometry checks compare reconstructed first-hit depth at independent cameras
against captured static pixels. They require at least 75% coverage, median
error at most 4 cm and 95th-percentile error at most 12 cm. Image localization
requires translation error at most 10 cm and rotation error at most 5 degrees.
Missing surface pixels are penalized in RMSE. RGB PSNR includes missing pixels.
Feature inlier statistics describe the SIFT/PnP stage before RGB refinement.

Captured RGB bakes lighting and view-dependent effects. It is not calibrated
reflectance: native relighting may shade it twice. Thin, transparent, unseen
and movable geometry is not reconstructed reliably by this static method.
Hybrid native packs reuse installed source assets and are not portable; the
static OBJ/atlas/NPZ/MJCF layer is portable. The inspector's point view is an
inspection aid, not a full shaded mesh renderer.

Matching Niantic's claimed product capabilities still requires real deployment
captures, robust camera pose/depth estimation from ordinary imagery, learned
appearance/reconstruction, wide-view localization, scene understanding and
matched real-robot training/transfer experiments. More renderer polish alone
does not establish those capabilities. These reusable interfaces make the
experiments possible without confusing a visual demo with learned competence.

## Qualified three-room result — 12 December 2026

The selected local campaign is `runs/room-reconstruction-family-v2`. All 18
new reserved camera views pass geometry and localization acceptance. Each room
also passes native collision support and bounded causal actuator execution.

| Room | Minimum static coverage | Worst median depth error | Largest translation error | Largest rotation error |
| --- | --- | --- | --- | --- |
| living-room | 98.1% | 1.68 mm | 2.37 cm | 0.316° |
| bedroom | 97.8% | 1.52 mm | 4.33 cm | 0.525° |
| laundry | 95.9% | 1.33 mm | 0.92 cm | 0.150° |

Values describe six reserved views per room at 384 × 288 pixels, with 12
mapping frames, six development/regression frames, and a 3 cm TSDF grid.
Depth errors use supplied simulator depth and privileged static masks; they
are not estimates of physical camera accuracy.

The initial living-room run failed a reserved pose by about 49 cm because
repeated textures gave an incorrect hypothesis more feature inliers. That
run remains in `runs/room-reconstruction-family-v1`. RGB consistency across
multiple supported hypotheses corrects the retained failure. The final six
queries per room were newly captured at seeded angles, radii, heights and
targets; earlier reserved images were explicitly moved to development.

Laundry initially failed native composition because 28 fixed geoms lacked
names. The corrected export names anonymous geometry after exact compiled
physics checks. `laundry/native-attempt-1` and its log remain in the selected
campaign, with stage history in `campaign.json`. Its perception code and all
new reserved-view results remained unchanged during this export repair.

Validation: **41 tests passed, one optional native-runtime test skipped**.
The artifact verifier checked all capture/surface/model/state bytes, 2,162
unique native source resources, and six before/after RGB-D bundles. The wheel
was built, its new module bytes matched, and it imported independently. All
190 offline links resolve and nine inline scripts parse; browser interaction
was not qualified because Chromium was blocked by the sandbox. The active app
was not restarted.

[Open the offline inspector](../runs/room-reconstruction-family-v2/index.html)
and [compact qualification record](room-reconstruction-qualification.json).
The local release pointer is selected for the next app start; source rooms
remain separate from reconstructed candidates.
