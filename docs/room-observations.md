# Shared observations for the three household rooms

Implemented on 11 December 2026 for the current living room, bedroom and laundry.
This is a native simulated observation/control pipeline. It does not establish
Niantic-equivalent reconstruction, photographic accuracy or real-world transfer.

## Capture all three rooms

From the prepared checkout:

```sh
make room-observations ARGS="--samples 32 --denoise"
# Explicit output, preserving all earlier captures:
bash scripts/capture-room-observations.sh all \
  --output runs/my-room-observations --width 512 --height 384 --samples 48 --denoise
```

Every output directory must be new. The campaign runs each room sequentially
with its existing runtime: MuJoCo 3.3.1 for the living room and 4.1.0 for bedroom
and laundry. It continues to the other rooms if one fails, preserves per-room
logs, and returns failure if any room is incomplete. No packages are installed,
server sessions reset, demonstration datasets collected or policies trained.

Open the resulting `index.html` to inspect all rooms offline. Each room has
three synchronized views: `overview`, `rover_front` and `robot0_eye_in_hand`.
Each camera includes:

- Lossless RGB, depth/normal/object-label previews and the declared calibration.
- `geometry.npz`: axial depth in metres, world normals and native geometry,
  body, flex and skin IDs. Missing depth is NaN; missing labels are negative.
- `points.npz`: world-space points, RGB and native instance labels, back-projected
  with the same camera matrix. This is a visible-surface point cloud, not a
  reconstructed complete scene or watertight collision mesh.

The bundle retains the full native integration state, qpos/qvel/ctrl, scene lock,
engine and model identities, source hashes, appearance identity and file hashes.
Every export independently verifies its saved arrays and point-cloud/camera
correspondence. `verify_observation_bundle(path)` also checks existing bundles.

For one camera or appearance condition:

```sh
bash scripts/capture-room-observations.sh bedroom \
  --output runs/bedroom-evening --camera robot0_eye_in_hand \
  --illumination evening --samples 32 --denoise
```

`daylight`, `overcast` and `evening` change the authored window/sky radiance.
Native lamp state is retained. These profiles are reproducible appearance
conditions; they are not measured illuminance or a physical camera noise model.

## Rendering and physical alignment

The observation renderer owns a copied native model and scratch data. It reads
the complete integration state without stepping or forwarding the executing
data, then resolves every camera against that same state. Physics/control calls
and observation calls are serialized by the `RoomSensors` lock.

The current checked browser artifacts supply the architectural texture bytes,
their original resolution and metric UVs, plus CAD finish factors. The rooms
retain 8, 8 and 6 architectural surface overrides respectively. The native
rigid geometry, cloth, skins and circular rods follow the same sampled state.
Closed native cylinders include their end caps; a missing cap previously let
the independent ray probe see through the laundry hamper base.

RGB and geometric rays use the same pinhole sensor. Pixel centres are
`(column + .5, row + .5)` with a top-left image origin. Camera coordinates are
right/down/forward and world units are metres. Camera-to-world and its inverse,
focal lengths, principal point, resolution and native mount body are exported.

Observation-only clipping is explicitly 5 mm to 30 m, exposing nearby robot
geometry that the older room near plane can hide. The original clipping values
are retained in metadata. Camera mounts, native dynamics and existing live-room
observation contracts are unchanged. Sensor RGB-D is available through the new
API; this change does not silently substitute it into an existing trained policy.

Depth is the first visual surface, including glass. It is not a prediction of a
real depth sensor's returns, or distance to the simplified collision geometry.
Sparse independent native ray comparisons check rigid visual surfaces. They do
not establish measured surface accuracy or calibrated contact mechanics.

Mitsuba shading differs from Three.js. Source maps, geometry and architectural
UVs are preserved, but exact browser pixel parity is not claimed. Thin-dielectric
glass approximates glTF transmission; volume absorption and baked occlusion
semantics are not reproduced. Materials, illumination and optical mounts remain
authored rather than hardware-calibrated.

## Use the observations in a robot loop

Run Python in the room's prepared native environment with the same source and
dependency paths as the capture wrapper:

```python
from roboscenario.room_sensor_session import RoomSensors

with RoomSensors("bedroom", width=256, height=192, samples=16) as room:
    packet = room.observe()
    rgb = packet["observations"]["rover_front"]["rgb"]
    # A bounded native control request, then newly sampled RGB-D:
    packet = room.step({"arm": [0, 0, .5, 0, 0, 0], "steps": 10})
```

`control_spec` declares the real interface. Bedroom and laundry use bounded
Cartesian rover commands. The living room uses its existing 12-dimensional
robosuite composite-controller action vector and native action bounds. No common
action ordering, reward, task success or learned competence is invented.

CPU path tracing is an inspection/offline perception path. Render time is
recorded for every sample; this is not a real-time training-throughput claim.
The original fast interactive room renderers remain available.

## Validation and remaining work

The local qualification program samples all three cameras, compares their depth
with independent native ray casts, checks exact state/solver-cache preservation,
and checks five subsequent native steps against an untouched data copy. It then
executes native robot control and samples again. Run it separately for each room:

```sh
bash scripts/capture-room-observations.sh living-room --qualify --output runs/check-living
bash scripts/capture-room-observations.sh bedroom --qualify --output runs/check-bedroom
bash scripts/capture-room-observations.sh laundry --qualify --output runs/check-laundry
```

Focused tests cover metric unprojection, pixel orientation, near/far clipping,
native instance labels for cloth/rods, solid cylinder lids, source architectural
UVs, appearance identity, bundle integrity and local file-route boundaries.
The read-only Playwright check is `tests/room-observations.browser.mjs`; its
desktop/phone browser execution is currently blocked by the execution sandbox.
Route-boundary tests and visual inspection of rendered images are separate
evidence, not a successful browser run.

The [compact qualification record](room-observations-qualification.json) records
the final local artifacts and measured checks. The browser's
`/room-observations/` page reads the local
`runs/room-observations-current.json` pointer. A running app must be restarted
to load the new route; this work does not interrupt existing user sessions.

Finishing the real-to-sim comparison requires reference captures and measured
dimensions for the corresponding real living room, bedroom and laundry. Those
inputs were requested and are not available to this work yet. Subsequent work
must reconstruct and align them, separate movable/articulated objects from
static appearance, measure held-out view/geometry error, and compare learned
policies under matched budgets. Real-world transfer additionally requires
execution in those physical rooms. No such reconstruction, training or hardware
result is claimed by these simulation checks.
