# Explicit household scenes and portable asset packs

The product presents one current implementation per room: the spacious living
room with scanned toys/source pillows/articulated source cabinet, the spacious
bedroom with the complete CAD furniture set, native wardrobe linen and flexible
charging lead, and the spacious CAD laundry room with a native towel. There are no room
version or toy-version selectors. Plain browser links, API calls and `scene`
CLI commands resolve the current models. Recognized old layout/asset arguments
migrate to current models. Missing current qualification is reported instead of
silently selecting an older room.

The [current bedroom material release](bedroom-native-materials.md) uses the same
qualified model in the frontend, normal launcher and `scene bedroom` command.
`scene laundry` now inspects/exports the current laundry through the same
component contracts. The older wardrobe/dresser milestones below retain their
historical qualification; they are not additional public room versions.

Previous profiles were captured under annotated tags `archive/rooms/2026-12-10/*`
(the original eight retired profiles plus `before-current`). Archive commit
`d33ae334540ec2c14fd888ed8d297d3a44595e9e` contains exact native models, scene
locks/resource inventories and source snapshots. Full asset bytes are retained
in `runs/archives/rooms-before-current-20261210`, shared across portable household
packs. Laundry retains XML and source snapshots with existing local asset paths.
`archive.json` maps profiles to tags; `git-tags.json` records the tags. Tagging
did not change the dirty branch or index. Previous recordings and generation
jobs retain their original identities.
The dresser-only bedroom was subsequently retired under
`archive/rooms/2026-12-10/bedroom-rover-cad-dresser-authored`, pointing to its
already-preserved exact pack and source snapshot in that archive.

## Retained wardrobe milestone

The bedroom now replaces its earlier wardrobe with a build123d/OpenCascade
assembly: 56 solid parts, two framed doors with recessed panels, hinge barrels,
pulls with 35 mm hand clearance, three shelves, a partition and a hanging rail.
Shelf tops remain at 0.175, 1.035 and 1.695 m so existing clothing starts on its
supports. The nominal carcass is 1.10 × 0.81 × 2.26 m; depth including the handles
is 0.879 m. CAD sources use millimetres and native exports use metres. The
checked source is under `runs/asset-candidates/cad-wardrobe-v2`.

`scripts/cad_authoring.py` supplies reusable solid/mesh/mass-property exports;
`scripts/build-cad-wardrobe.py` defines this assembly in the isolated CAD
environment. `current_bedroom.py` composes it with the already checked dresser.
The existing current-bedroom URL and internal layout ID are retained; there is
no additional product selector. The archived dresser-only compiler and launcher
remain reproducible separately.

`runs/current-bedroom-wardrobe-native-v1/qualification.json` records exact native
mass/COM/inertia parity, 75 door-sweep configurations, nine storage mechanisms
over three seeds, both garments blocked behind closed doors and then retrieved
and placed on support. Native MuJoCo 3.3.1 reported no warnings. Wardrobe motion
uses bounded torque at 0.5 rad/s; the free motion observed a maximum 2.27 Nm under
the 12 Nm limit. Source density, hinge friction and damping remain assumptions.

The independent obstruction check compares identical bounded control with and
without a fixed stop. The clear door reaches about 97% open; the obstructed door
stops at about 32%, with native contacts and maximum penetration about 0.081 mm.
The web response reports measured fixture completion and does not claim a full
opening when the mechanism stops short. The test stop exists only in diagnostic
models. Full STEP roundtrips and relocated native-pack parity have separate
receipts beside the qualification. These checks generate no episodes or data.

That milestone used fixed carcasses, ideal hinges and rigid stored textiles.
The current room subsequently replaced the other furniture and added native
wardrobe linen. Robot furniture manipulation, tipping, structural bending and
material calibration remain unqualified.

## CAD dresser pilot

The current bedroom (`rover-cad-dresser` internally) replaces the dresser with a
build123d/OpenCascade assembly: 51 editable solid parts, three moving drawers,
separate visual/contact geometry, and solid-derived mass, centre of mass and
inertia at declared oak/steel densities. Other bedroom assets retain their
existing representations. The CAD environment is isolated from native MuJoCo.

Author with `scripts/build-cad-dresser.py --output <new-directory>` using
`scripts/requirements-cad.txt`; inspect/export with
`python -m roboscenario cad-asset <directory> --output <new-pack-directory>`.
STEP sources use millimetres; meshes and the runtime manifest use metres.
The portable export retains STEP files and verifies their hashes.

`runs/cad-bedroom-native-v1/qualification.json` records MuJoCo 3.3.1 checks across
three bedroom seeds, all nine storage mechanisms, supported loose assets, loaded
notebook travel and imported mass/COM/inertia parity. The current bedroom is
available only while checked local asset and implementation hashes match.
The root furniture is fixed and drawer guides are ideal prismatic joints;
friction/density are authored assumptions. Robot manipulation, furniture tipping,
rail-bearing internals and measured material calibration remain unqualified.
No episodes or training data are generated by these checks.

The first scene-system migration is implemented for the living room and bedroom.
It wraps existing native geometry with explicit profiles, verified source assets,
component definitions and portable resources. It does not establish improved
physical fidelity or replace existing recorded task bindings.

## Inspect and export without generating data

```sh
./roboscenario scene living-room --components
./roboscenario scene bedroom
./roboscenario scene living-room
./roboscenario scene living-room --assets scanned --source-pillows \
  --output /tmp/scanned-living-room-pack
```

These commands resolve geometry and assets without starting a simulator, stepping
physics, recording episodes or creating Workspace jobs. The output directory must
be new. The scanned assets and source pillows require their prepared local packs.
The component registry publishes one environment and 25 body assets per room.
Articulated children stay within their parent asset, including storage mechanisms.
Root-level architecture and global native settings remain in the environment.

The existing SDK component/provider interfaces carry the definitions. Compilation
does not advertise robot-task capabilities or invent a generation task/binding.
This initial compiler preserves native identifiers and fixed placements; arbitrary
multi-instance asset naming and a general layout solver remain future work.

## Robot-sized layouts

The living room and bedroom now offer a 6.8 × 6.4 m layout, compared with the
original 4.8 × 4.6 m footprint. Laundry offers 6.1 × 5.4 m, compared with
4.1 × 3.4 m. Browser, API and scene CLI defaults use the current spacious rooms.
Earlier rooms are archived and the layout selector is removed. Low-level
historical recipes remain for reproducing archived checks and recordings.

Bundled `layouts/*-rover.json` files define the floor, furniture groups and cameras.
Furniture meshes, joint geometry, physical properties and robot size are retained.
Supported objects move with their furniture. Laundry grows to the front and right,
keeping the existing work line and object-transfer coordinates. Scene identities
include the selected layout and its authoring provenance. Matching saved camera
previews are selected by the actual native XML hash.

The layout definitions target 1.3 m circulation and a 1.6 m turning zone. Those
are design targets, not certified clearance throughout each room. Native checks
establish supported objects and door/drawer cycles across three seeds in each
living room and bedroom; a real rover follows a route and completes a full turn
in the living room. The turning check uses the full robot geometry, 25 mm planning
clearance and 73 headings, with native contact checks at the 20 Hz control rate.
It does not certify every physics substep or every possible arm configuration.
Laundry checks cover manual fixture actuation and rigid-block transfer across
three seeds. They do not qualify mobile-robot navigation or deformable cloth in
the larger laundry room. Existing robot recordings and material profiles retain
their original room geometry.

The local evidence is under `runs/rover-room-layout-qualification-v1`: native
checks, browser results/screenshots, exact layout/source snapshots and hashes.
`runs/scene-packs/living-room-scanned-rover-v1` is the larger portable source-asset
room. Relocating it preserves all 18 compared native arrays and gives bit-exact
positions and velocities over 100 native steps in MuJoCo 3.3.1. The larger-room
local test set passed 30 checks, with one opt-in native basket-opening check skipped.
The final laundry browser check picks and places all 21 loose assets, operates
eight fixture controls, and checks the selected-asset inspector on a phone.
These are manual native interaction checks, not robot manipulation trials.

## Full-source articulated storage

The current living room includes the original
[Poly Haven painted wooden cabinet](https://polyhaven.com/a/painted_wooden_cabinet)
to the larger living room. It retains all five visual parts, 2227 original
triangles and 4K source maps, including normal and roughness maps for detailed
snapshots. The cabinet is one articulated asset component in the existing SDK
registry. Its two drawers and two doors also appear as selectable native
fixtures. Existing component names/kinds and the original room locks are retained.

```sh
./roboscenario scene living-room --components
```

Open `/living-room`. Source bytes, mechanism checks and furnished-room checks
must match their implementation locks. Both authored and scanned toys were
checked with the source cabinet; scanned toys are the current product.
Missing checks produce an availability error instead of an older room.

The source mechanism uses authored masses, damping, friction and rigid contact
stiffness. A 1.5 mm running clearance shrinks moving contact proxies around their
bounds; visual meshes and pivots retain the source geometry. The maximum contact
vertex displacement is 2.60 mm. This is an authored proxy approximation, not
measured manufacturing clearance or material calibration. Native checks retain
the original jammed model and the soft-contact failure.

In the furnished room, seven moving fixtures open and close across three reset
seeds for each toy profile. Geometry checks sample 150 storage configurations per
profile, including each joint's full range and all storage open. They use
independent separating-plane bounds, conservative floor half-spaces and native
queries on unresolved overlaps; reported margins are conservative bounds, not
exact clearances. An initial floor query contradicted the compiled mesh bounds;
its diagnostic is retained alongside the corrected check. See the
[native distance-query documentation](https://mujoco.readthedocs.io/en/3.3.0/computation/index.html#geom-distance)
for API background.

Two 80 g blocks remain supported through 27 cm drawer motion at an authored
8 cm/s target speed in the actual furnished model and its 2 ms timestep. The
maximum measured storage penetration in that check is 1.66 mm. A native rover
also drives the reserved route and completes a full turn in the cabinet layout.
These checks do not qualify robot manipulation of the cabinet or general
navigation throughout the room. They create diagnostic metrics and camera
previews; episode collection, dataset generation and training remain off.

Furnished-room evidence is under `runs/living-room-source-storage-manual-v4`.
The standalone mechanism evidence remains separately preserved under
`runs/asset-candidates/painted-storage-mechanism-check-v1`.

## Pack contents and identity

- `model.xml`: native model with relative, content-addressed resource paths.
- `resources/`: meshes, textures and original prepared source files, including PBR
  maps that the fast renderer does not consume.
- `scene.json`: exact scene lock and existing-registry component definitions.

The scene identity covers the profile, portable native model, resource bytes,
component references and authoring provenance. Moving a pack preserves that
identity. A changed file, parameter or source/profile lock fails matching.
Hashes establish identity, not publisher authenticity. Actual native model hashes
are reported separately; robot models include the robot, controller/model setup
and mounted cameras, whereas the shared room identity describes room contents.

```python
import mujoco
from roboscenario.scene_bundle import load_scene

scene = load_scene("/path/to/scanned-living-room-pack")
model = mujoco.MjModel.from_xml_string(scene.xml)
```

This loading path uses the exported resources and needs no original asset folders
or scene-authoring checkout. Use the appropriate native runtime for the model.
The general scene compiler imports no simulator; the existing registry/provider
validation uses the SDK dependencies already supplied by the app. Isolated
household launchers load the prepared SDK dependencies without upgrading MuJoCo.

## Interactive views

Open `/living-room`, `/bedroom` or `/laundry`. Old layout/asset URL parameters
are cleared after loading the current room. Manual and robot living-room views
use the same current asset profile. Hash-matched previews and the inspector
identify the actual model, source and physical scope.

Manual and robot viewers use the same explicit room-profile processor. Their
responses carry `scene_identity` and a separate `native_model_sha256`. The checked
scanned/source-pillow variant resolves to the same room identity in both viewers.
Legacy authored-view defaults retain their existing pillow choices; compare full
profiles, including `source_pillows`, before treating two scenes as identical.
Existing recorded robot trials retain their own earlier model identities.

Read-only endpoints:

```text
GET /api/living-room
GET /api/living-room/scene
GET /api/bedroom/scene
GET /api/laundry
```

The `/scene` response contains the lock and the existing registry's component
catalog for that scene. It runs no physics. Unsupported room/profile selections
are rejected. The current scanned assets still require the pre-existing
local qualification receipts. Packaging itself grants no grasp qualification.

## Validation

Local tests check moved packs with original resources absent, byte-change and
profile-change rejection, map verification, existing-registry compatibility,
articulated-child retention and native state parity. Real browser checks cover
manual scanned pickup/release, matching manual/robot room identities, mounted
front/wrist cameras, migrated old links, phone layout and unchanged saved jobs.
These checks validate this migration. Scene appearance, mechanical completeness,
material calibration, full-room robot task coverage and performance remain
separate acceptance obligations in the [redesign](scene-system-redesign.md).
