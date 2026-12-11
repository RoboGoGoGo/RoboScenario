# Scene, asset and physics redesign

Design review: 10 December 2026. **Proposed architecture and migration; not an
implemented replacement or a claim of upstream fidelity.** Interactive development
keeps episode collection, dataset generation and training off.

The first [native scene-pack migration](native-scene-packs.md) now implements
explicit living-room/bedroom profiles, source-resource checks, portable export
and frontend asset inspection. The broader architecture and acceptance program
below remain proposed work.

The next implemented step adds explicit, larger robot layouts for living room,
bedroom and laundry, with native fixture/support checks and a real living-room
rover route/turn. [Layout scope and evidence](native-scene-packs.md#robot-sized-layouts).

An optional [source-cabinet room profile](native-scene-packs.md#full-source-articulated-storage)
retains the original Poly Haven cabinet's five visual parts, 2227 triangles and
4K maps. Its two drawers and two doors use bounded native forces. Follow-up
checks cover loaded drawers in the furnished room, full opening sweeps, both toy
profiles across three seeds, and a real rover route and full turn. Source bytes,
implementation locks and independent native checks gate the local frontend
option. Masses, friction, stiffness and running clearances are authored assumptions;
robot manipulation of the cabinet remains unqualified. Initial jammed and soft
contact models remain preserved. The taller drawer cabinet still exceeds the
current contact piece budget; it is not a completed asset.

The objective is a reusable environment foundation for robots that operate across
rooms, objects, bodies and sensors. A first room provides an integration test;
completion requires reuse in another layout and environment. This follows the
parent project's [mission](../../../MISSION.md).

## CAD-backed asset authoring

The current rooms still need substantial asset replacement. An inventory of the
resolved models on 10 December finds 10 imported source assets among 26 living-room
components in the source-cabinet profile, two among 25 bedroom components, and
three among 29 top-level laundry bodies. Asset origin is only one part of quality:
the large remaining furniture, consistent surface materials, room architecture
and physical interaction models all need review. Default live rendering also
uses the fast native renderer; detailed surface maps are consumed separately by
the snapshot renderer.

Use CAD assemblies as authoring sources for rigid manufactured objects: storage,
appliances, handles, furniture frames and their mechanisms. Preserve separate
rigid links, real panel thickness, openings, named joint frames and limits.
Compute mass, centre of mass and inertia from solids and declared materials,
with measured properties taking precedence. Keep values such as joint friction,
seal resistance and damping explicitly authored or measured. A geometry import
does not supply those physical properties automatically.

The implemented dresser pilot follows CAD assembly → explicit asset manifest → detailed visual
meshes plus separately authored contacts → native MJCF → existing SDK asset and
room components → native interaction qualification. Retain editable CAD and
source hashes beside the exported pack. STEP-only imports require an articulation
sidecar whenever joint information is absent. Existing exporters such as
[onshape-to-robot](https://onshape-to-robot.readthedocs.io/en/latest/) already
support MJCF; its [assembly conventions](https://onshape-to-robot.readthedocs.io/en/latest/design.html)
describe named links, degrees of freedom, frames and joint limits. Our pilot uses
build123d/OpenCascade solids and a separate runtime importer; CAD dependencies
stay outside the simulator environment. The current bedroom now includes the
CAD dresser and wardrobe, with mass-property parity, sampled door clearances,
loaded storage/retrieval and an independent obstruction test. The current bedroom
also replaces the bed frame, desk and both bedside tables with CAD assemblies;
its twelve storage joints pass the browser controls. The native baseline covers
253 geometric configurations, 36 storage cycles, nine stored-item retrievals
and seven 250 g drawer payloads. The current visual export preserves the checked
mass, joint and contact arrays and passes bit-exact reset/step comparisons.
The [current bedroom material release](bedroom-native-materials.md) now adds an
unpinned native wardrobe linen shell and a native elastic charging lead, with
fresh manual asset/browser checks and preserved fixture evidence. Other textiles
and sleeping surfaces remain rigid; furniture import does not establish robot
manipulation of every fixture.

The complete laundry CAD candidate now includes both appliances, the folding
cabinet, wall cupboard and utility sink. A native unpinned towel shell and
force-limited manual hem handling run in its MuJoCo 4.1 worker. This candidate
is now the current laundry frontend after combined contact, interlock,
control and browser checks passed across its declared scope. Its whole scene pack passes an
independent native load with portable resource paths. This is still incomplete
room-wide material coverage: the other linens remain rigid and liquid flow,
heating and washing are not implemented.

A [private liquid/contact experiment](utility-sink-liquid.md) reuses that sink's
full CAD bowl and an explicit drain stopper. Static containment passes at two
particle spacings and two timesteps. This remains separate from faucet flow,
laundry-room integration and robot pouring.

Use scanned or artist-authored surfaces for textiles, food and wear, with an
appropriate deformable or fluid model where the interaction requires one.
Detailed appearance, rigid-body mechanics and deformable/material behaviour
retain separate acceptance evidence. Prioritize a coherent bedroom asset set
(bed frame, wardrobe, dresser and desk) and the laundry appliance assemblies.
Acceptance includes loaded storage, full joint travel, apertures, support,
collision/contact fidelity and actual robot interaction where offered.

The exact project called “RoboSim2” remains unresolved. New exact-name searches
found older unrelated simulators, including
[Robosim II](https://github.com/jimspr/robosim). A project URL was requested.
The provisional RoboTwin review below is not confirmation of that name.

## Recommendation

Build an asset-centered scene system on the existing component/provider contracts.
Keep the RoboCasa kitchen integration. Bring living room, bedroom and laundry
authoring onto the same scene-resolution path. Separate render representations,
contact geometry and mechanical models within each asset package, then compose
those packages into constraint-checked layouts. Bind the same resolved scene to
interactive control, robot execution and independent physical evaluation.

Retain the current scenes, recorded models, diagnostic failures and runtime
profiles while migrating. Changing an asset or its contact representation creates
a new identity and requires new interaction evidence. New engine or renderer
names alone do not improve a model's dimensions, articulation or contact geometry.

## References inspected

The owner named “robosim2” and “robocase365.” RoboCasa365 is identified with
confidence. RoboTwin 2.0 is a **provisional** interpretation of the first name;
confirmation was requested. Its observations below remain useful as a separate
reference, without assuming it was the intended project.

Public source files were inspected at exact revisions:

| Project | Reviewed revision | Implementation entry points |
| --- | --- | --- |
| RoboCasa / RoboCasa365 | `8471065f52d088a0070d310c0d6ed599d099089e` | [scene builder](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/models/scenes/scene_builder.py), [fixture interface](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/models/fixtures/fixture.py), [asset preparation](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/scripts/asset_scripts/README.md) |
| RoboTwin 2.0 | `11702113eb0ef07d57222e2de88770d020b925c5` | [scene setup](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/envs/_base_task.py), [asset loaders](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/envs/utils/create_actor.py), [functional/contact frames](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/envs/utils/actor_utils.py) |

This was source inspection, not a fresh execution of either upstream framework.
Source files and checksums are inventoried in
[the review manifest](scene-system-reference-review.json). The existing local
RoboCasa vendor checkout is `e1e5355827e76b937255d252d053017e9a225bbd`;
it was read but not updated to the reviewed upstream revision.

### What their implementations teach us

**RoboCasa:** layouts specify fixture arrangements and relative alignment; styles
select appearance and fixture variants. `KitchenArena` passes them through the
scene builder. Fixtures expose named placement/interior regions, sites and joint
state. Task classes refer to those fixtures and sample objects into regions.
The asset pipeline retains raw inputs, processed visual meshes, collision meshes
and MJCF; moving bodies and joints require explicit preparation. These are useful
patterns for extending our scene authoring beyond kitchens.

**RoboTwin:** object loaders separate visual and collision inputs and support
URDF articulations. Object metadata defines contact, functional and target frames;
articulated annotations name the owning link. The base task configures SAPIEN,
native stepping, cameras, lighting and optional randomization. Its renderer setup
selects ray tracing, 32 samples, path depth 8 and OIDN. This is a useful reference
for interaction annotations and consistent observation rendering, while its
tabletop task organization is not a ready-made whole-home scene system.

**Physics limits matter in both directions.** RoboCasa's
[sink update](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/models/fixtures/sink.py)
changes the size/opacity of a water site from faucet joint state. It does not
establish liquid flow, filling or spilling. RoboTwin's
[actor wrapper](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/envs/utils/actor_utils.py)
defaults dynamic actor mass to 0.01 kg; its
[microwave task](https://github.com/RoboTwin-Platform/RoboTwin/blob/11702113eb0ef07d57222e2de88770d020b925c5/envs/open_microwave.py)
also explicitly sets 0.01 kg and zero damping/stiffness. These settings support
particular task implementations; they are not measured household dynamics.
Copy their useful structures, then validate physical assumptions for our tasks.

## Current RoboScenario audit

| Finding | Code/evidence | Consequence |
| --- | --- | --- |
| Kitchen authoring already builds on RoboCasa | `kitchen.py`, `kitchen_styles.py`, kitchen suite examples | Preserve and adapt this integration rather than rebuild kitchen infrastructure. |
| A component registry already exists | `platform.py`, `providers.py`, shared SDK schemas | Extend it. A parallel scene or asset registry would introduce a second authority. |
| Household recipes and detailed replacements take separate paths | `domestic_model.py`, `room_detail.py`, `scanned_room_detail.py`, `laundry_detail.py` | A changed live room need not be the same model evaluated by an older robot task. |
| Room geometry and furniture placement remain largely embedded in Python | `domestic_model.py` (1,000 lines at review), `laundry_model.py` | Layout changes require code edits; asset reuse and constraints are inconsistent. |
| Some interaction is direct simulator assistance | `domestic.py`, `laundry_hands.py`, household room documentation | Manual pick/move behavior cannot qualify a robot's grasp or retrieval ability. |
| Several candidates depend on checkout-local experiment paths | `source_pillow_detail.py`, `scanned_room_detail.py`, `soft_scan_scene.py`, `material_robot_assets.py` | A working development machine does not establish a portable package install. |
| Detailed appearance is currently a separate snapshot path | `room_pbr.py`, `domestic.py` | Normal/roughness detail in an offline snapshot does not establish the appearance or speed of onboard live observations. |
| Runtime profiles use incompatible native versions | `pyproject.toml`: rigid sim MuJoCo 3.3.7, materials MuJoCo 4.1.0 | Preserve worker isolation; installing both extras together is not a deployment strategy. |
| Material successes are narrow | Material receipts below | A probe indentation or pouring fixture does not establish full-room robot manipulation. |

Reviewed retained browser evidence includes
`runs/source-pillows-browser-managed-v49/household/living-room-overview.png`
and `runs/source-pillows-rover-browser-managed-v51-v2/scanned-held.png`.
The room still mixes detailed source furniture with simpler architecture and
props. Sparse dressing, material response, lighting and camera presentation also
contribute to the basic appearance. Triangle counts and 4K textures alone do not
address those issues. These are archived observations, not a new live-server audit.

Retained material evidence establishes important limits:

- `runs/scanned-soft-local-fine-cg-contact-v1/qualification.json`: local probe
  indentation/recovery passes, taking about 442 wall seconds for the declared
  6.7 simulated seconds including control. It explicitly excludes robot plush
  grasp, real-time performance and material calibration.
- The 10/20/40 kPa Robotiq140 soft-grasp candidates remain failed, with
  `qualified_robot_grasp: false`. Increasing stiffness has not solved the grasp.
- `runs/source-pillows-scanned-rover-contact-v1/qualification.json` qualifies
  three rigid scanned-toy grasps in that exact room variant. It excludes pillow
  and plush grasp/deformation claims.
- `runs/desk-lamp-full-native-linkage-v6/qualification.json` checks linkage and
  visual parity, but explicitly leaves collision, wire dynamics, robot
  manipulation and public-profile enablement unqualified.

## Proposed system

```text
Existing SDK component references + installed providers
          |
          +-- Asset packages: visuals, mechanics, contacts, interaction frames
          +-- Room definitions: architecture, layout, style, placement constraints
          +-- Robot + sensor rig + task requirements
          |
      Scene compiler / resolver
          |
      Resolved scene lock + backend-specific native model
          |
      Native simulation worker owned by the execution platform
          +-- Interactive controls and robot actions
          +-- State snapshots -> live renderer / inspection renderer
          +-- Independent physical outcome evaluator
```

### 1. Make each asset a reusable physical component

An asset package must describe the following, with exact resource hashes:

| Area | Required contents |
| --- | --- |
| Source | Provider, author, artifact-specific license, source revision/checksums, units, axis convention and import transform. |
| Visual representation | Complete meshes and UVs, original texture resources, color-space and normal-map conventions, physical dimensions and material assignments. No default low-poly visual mode. |
| Mechanical representation | Links, joints, limits, COM, mass, inertia, damping, friction and actuation where relevant; each value identified as measured, inferred or authored. |
| Contact representation | Per-link convex pieces, appropriate shells/volumes or other native geometry; declared error bounds and necessary openings, cavities, handles and thin features. |
| Interaction semantics | Link-local handles, buttons, grasp regions, support surfaces, container interiors, access gates and approach clearances. Candidate grasp frames are annotations, not guaranteed grasps. |
| Supported profiles | Explicit backend/model variants and their limitations, such as rigid scan, articulated toy, textile shell or elastic volume. |
| Evidence | Checks tied to exact asset, native model, runtime, robot/controller and scene identities; appearance, contact, dynamics and task competence remain separate. |

For a refrigerator, the package includes the cabinet, independent doors/drawers,
real hinge axes, travel limits, handles, shelves, interior volumes and required
door-sweep space. For a toy car, a rigid scan and a wheel-articulated mechanism
are distinct physical profiles. A detailed lamp needs collision geometry for its
moving parts as well as the visible linkage. A bottle intended for pouring needs
an open physical vessel and coupled liquid dynamics.

Static architecture still participates in contact and support. Movable objects,
storage and appliances receive the interactions appropriate to their actual
mechanisms. An asset is complete only against its declared role and supported
operations; a generic “interactive” flag is insufficient.

Use the existing `asset` component's `visual`, `collision`, `physics` and
`resources` fields for provider-validated payloads. The v1 SDK rejects arbitrary
new top-level asset fields. Keep link/affordance details within a versioned
provider payload initially; introduce shared SDK schema extensions deliberately
if other providers need the same semantics. Preserve old references and locks.

### 2. Compose rooms from architecture, layout and style

Room data should select architecture, fixture instances, movable props, material
palette, lighting and supported robot work areas. Layout constraints include
support relations, wall alignment, door/drawer swept volumes, walking/driving
clearance, gripper access, storage insertion paths and camera mounts.

Resolve these before native execution, then check actual native geometry and
settling. A geometrically clear floor plan does not prove the robot can reach a
handle; check the declared robot at relevant mechanism states. A changed fixture
variant can alter dimensions and force rechecking even when only the style changed.

Translate existing RoboCasa layouts/styles through its native authoring interface.
Generalize equivalent room concepts for the other rooms without forcing kitchen
appliance assumptions onto beds, wardrobes or toys. Publish environment components
through existing providers; keep provider scene definitions as hashed resources.
An interactive scene can resolve without constructing a generation job or
inventing train/validation seed ranges.

### 3. Use one scene identity across viewing and execution

Resolve exact asset/profile revisions, placements, robot, sensors, physics
parameters and renderer material assignments once. The live viewer and robot
task binding consume that lock. Remove implicit visual replacement chains from
the new path. Unsupported combinations fail resolution with a concrete reason.

Retain explicit legacy bindings to reproduce earlier experiments. Do not compare
their results to a replacement model as if only the controller changed. A common
compiled model should be reused within the same backend; a cross-engine compiler
produces its own native-model identity and requires separate validation.

### 4. Select physics by the required interaction

| Model family | Initial direction | Required evidence before expansion |
| --- | --- | --- |
| Rigid objects and articulated fixtures | Retain working MuJoCo/robosuite/RoboCasa profiles; improve asset mechanics and contacts first. | Stable support; clear apertures; plausible mass/inertia/friction; native grasp, hold, release and fixture operation. |
| Towels, garments and bedding | Reuse qualified MuJoCo 4.1 shell/contact work through an isolated material binding. | Robot pickup/release, drape, slip, strain, bending and self-contact in the actual target room. |
| Cords and fibers | Reuse native rod/strand representation where its supported mechanics apply. | Robot contact, entanglement/contact limits, strain and stable release; existing clamp fixture is insufficient. |
| Plush and pillows | Keep rigid and deformable profiles distinct. Investigate textile shell and filling behavior with suitable volume meshes. | No inversions, localized deformation, unsupported grip/release, paired no-grasp control, material evidence and measured computational cost. |
| Liquids | Continue separate Genesis liquid-solver investigation with an explicitly coupled robot/vessel model. | Conservation, contained/spilled amount, boundary penetration, resolution/timestep sensitivity and robot-driven pouring. |

Do not split one interacting physical world between engines without an actual
two-way coupling implementation. Copying poses or visual surfaces is not coupling.
Avoid replacing every backend at once. Keep native workers and pinned environments
separate, with capability checks before scene launch. The existing ManiSkill path
does not establish SAPIEN support for our custom household scenes.

### 5. Make appearance consistent in the real observation path

Art-direct rooms as coherent interiors: architecture, furniture scale, material
palette, practical lighting and plausible object placement. Improve the live
camera output used for interaction as well as inspection snapshots. Material
assets supply base color, roughness, metalness and normal data to each supported
renderer with explicit conversion rules.

Renderers consume the actual native state, including articulation and deformation.
They do not advance physics to obtain an image. Bind front/rover and wrist cameras
to physical robot links; keep Scene as an explicitly external inspection camera.
Keep calibration, clipping, exposure and optical-frame conventions explicit.

Preserve the CPU-compatible interaction path. Qualify a GPU rendering path on
suitable hardware before promising an interactive rate. Report frame latency and
physics real-time factor separately. The present multi-second CPU path-traced
snapshot is useful for inspection but cannot establish live PBR performance.

### 6. Separate task outcomes from helpers

Tasks describe independent physical success conditions. Programs/controllers
attempt them through native robot actions. Picking up an object by applying
direct forces remains an explicit manipulation tool; it cannot satisfy a robot
grasp check. Privileged grasp annotations and native-state planners remain
identified as authored helpers, with learned/vision-only policies evaluated under
their actual observation limits.

## Package boundaries and migration

The existing SDK contracts, registry, provider loading and Core execution remain
the authority. Proposed internal modules can be introduced incrementally:

| Area | Proposed responsibility | Existing integration |
| --- | --- | --- |
| `asset_pipeline/` | Source import, resource resolution, geometry/mechanics validation and package assembly | Adapt current preparers and `assets.py`; migrate cache lookup away from `runs/`. |
| `scene/` | Architecture/layout/style descriptions, constraint resolution, scene locks | Extend environment providers and current kitchen compilation. |
| `backends/` | Compile resolved descriptions to supported native profiles | Use existing bindings and Core environment adapters; no second execution platform. |
| `interaction/` | Asset semantics, robot controller bindings and independent outcome checks | Reuse existing native controllers and distinguish manual tools. |
| `rendering/` | State extraction and shared material/camera bindings | Adapt `room_pbr.py` and existing native rendering. |
| App/API | Start sessions and expose resolved scene capabilities/state | Keep browser concerns outside asset/physics construction. |

These are proposed ownership boundaries, not a request for an immediate bulk
file move. Add compatibility adapters and migrate one physical representation at
a time. Store releasable assets in versioned packs with a relocatable,
content-addressed cache and offline resolution after preparation. Qualification
evidence may travel with a pack but must name its exact scope and dependencies;
checkout-local `runs` directories remain preserved research evidence.

## Delivery order and acceptance

1. **Unify scene identity and inventory.** Adapt the current detailed living-room
   assets and authored fixtures into the existing provider model. Expose exact
   visual/contact/mechanism coverage. Browser and headless execution must resolve
   the same native scene, robot and camera identities without generating data.
2. **Rebuild complete asset families and room appearance.** Start with storage,
   manipulable rigid props and furniture, including source-quality architecture,
   coherent materials and useful lighting. Check a container opening and native
   object insertion, a moving lid/door, and a real robot grasp/release in the room.
   Review front, wrist and external frames at matched states. Finish an explicit
   room asset inventory rather than using a single successful prop as room completion.
3. **Reuse the pipeline in bedroom and laundry.** Author distinct layouts using
   the same asset/fixture interfaces. Check bed/wardrobe access, drawers, appliance
   door travel and rover routes. Preserve and adapt the kitchen integration in
   parallel; passing a kitchen fixture does not certify a bedroom mechanism.
4. **Integrate materials by interaction.** Transfer the qualified towel controller
   to declared room assets first. Continue liquid and plush work as isolated
   candidates until contact, conservation/deformation and performance pass.
   Complete shell/filling mechanics and physical topology before promoting a plush
   robot grasp; stiffness tuning alone has failed.
5. **Qualify reuse and packaging.** Independently instantiate another layout and
   object variant, then another supported robot/sensor binding. Recheck contacts
   and task outcomes. Install the released package and asset packs outside this
   checkout. This establishes reusable environment capability; learned transfer
   and RSI require subsequent learning evidence under the project mission.

Acceptance uses separate dimensions: visual review, geometric/contact fidelity,
mechanism behavior, material dynamics, robot task outcome, portability and measured
runtime. Tolerances must be declared for the operation and object scale; there is
no single millimeter threshold that certifies every handle, cloth or room.
Use meaningful physical tests and retained failures, including unsupported hold,
release, no-grasp controls and stored-object access with closed gates. Rendering
and reset checks preserve full native state where appropriate. All checks are
local commands; no GitHub Actions files are introduced.

## Scope of this review

This review records the inspected implementations, local audit and proposed
design. Its subsequent [first migration](native-scene-packs.md) preserves the
existing native geometry while making profiles, resources and identities explicit.
The complete scene compiler, mechanical asset families, material integration and
cross-room/robot acceptance remain work to do.
