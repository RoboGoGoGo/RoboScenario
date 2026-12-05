# Native workcells and authored worlds

RoboScenario authors a bounded world, executes a supported robot program and
records the native observations/actions. RoboGoGoGo remains the execution and
episode boundary; RoboPolicy remains the learner. No new trajectory format or
physics engine is introduced.

## Supported robot programs

| Recipe | Native embodiment / controls | Cameras | Physical outcome |
| --- | --- | --- | --- |
| `workcell-pick-place-v1` | One Panda, 7 world-frame OSC pose/gripper controls | Overview, task, wrist | Grasp, lift >8 cm, place inside the blue tray, release, retreat and settle |
| `dual-panda-pot-lift-v1` | Two Pandas in parallel, 14 controls: arm 0 then arm 1 | Overview, task, both wrists | Both native grasps, pot lift ≥10 cm, upright cosine >0.94 and settling |
| `panda-red-block-lift-v1` | Original Panda Lift binding, 7 controls | Task, wrist | Original contact/height/settling validator |

New workcell outcomes require five consecutive valid steps with object linear
speed below 0.03 m/s. The place validator remembers actual grasp and lift before
accepting placement. The dual program aligns the finger closing axes to the pot
handles and controls both arms through the native controller. Programs never
attach objects or change their poses during a rollout.

The new public `robogogogo.environments` entry point is named `roboscenario`.
Saved configurations reopen through Core's `make_environment` when this package
and its simulator extras are installed. **The same independent validators run
for scripted teachers and externally supplied policies.** This does not
register a new scene card or dataset in the RoboGoGoGo browser automatically.

This two-Panda binding is separate from the original RG Mobile Duo design and
the proposed ALOHA/AgileX integration. Those robot descriptions do not acquire a
qualified native controller by sharing the words “dual arm”.

## Browser workflow

1. Select robot/task, then open **Build your world**.
2. Choose the room and layout seed. Add a prop from the palette; drag it on the
   table plan or edit its X/Y position, color and mass. Keyboard arrows move a
   focused prop by 1 cm. The plan is a top-down layout editor; the native camera
   viewport shows the resulting three-dimensional physical world.
3. **Preview environment** applies the draft and renders at 512×512. Switch the
   main/detail menus between overview, task and available wrist streams.
4. Generate a bounded batch and watch actual native camera frames and stages.
   Default recording is 256×256, independently selectable up to 512×512.
5. Inspect recordings, or use **Use this scene** to copy a previous run into a new
   draft. Existing recordings/configurations remain immutable.

Drafts survive refresh in local browser storage. Save/load world JSON to move a
world between machines or commit an explicit configuration. Invalid worlds are
rejected before a run is created. Changing a draft does not move bodies in an
active simulation; preview/generate creates a new native scene.

The layout editor reserves a central task workspace and bounds props to the
existing table. It is not an unrestricted CAD editor or obstacle-aware planner.
Arbitrary meshes, task rewrites, teleoperation and free-orbit cameras are not
provided. Props add physical/context variation; these programs manipulate their
declared block/pot, not every object in the palette.

## World JSON: `roboscenario-world-v1`

```json
{
  "schema": "roboscenario-world-v1",
  "room": "lab",
  "variation": 0.015,
  "objects": [
    {
      "id": "milk_carton",
      "kind": "milk",
      "color": "blue",
      "position": [0.29, -0.29],
      "mass": 0.12
    }
  ]
}
```

- Positions are XY metres in the native table/world frame; table top Z is 0.8 m.
  Shapes determine resting height. No user-provided executable code or URL is
  loaded from world JSON.
- Room is `lab` or `warehouse`; the physical back wall, stock shelving and robot
  workcell are procedurally assembled. It is not a different task/robot benchmark.
- `variation`: finite 0–0.025 m. An independent seeded sampler jitters dynamic
  prop XY positions. Fixed trays/barriers remain fixed. Native task placement,
  yaw and robot initialization also use the episode seed.
- Up to 16 props; distinct lowercase identifiers, selected `kind`/`color`, finite
  position, mass 0.01–1 kg (default 0.08). Fixed fixtures ignore mass.
- Bounds and pairwise clearance include the shape footprint and jitter margins.
  Props must remain outside the reserved task rectangle. Valid placements do not
  establish collision-free robot paths for every authored world.
- Procedural palette: block, cylinder, sphere, long brick, sorting tray, barrier.
  Shapes have native collision geometry. Dynamic inertia is computed analytically.
- Textured palette: milk, bread, cereal, can, bottle. These use robosuite's installed
  XML/mesh/texture assets. Their original appearance is preserved; color is only
  a plan marker and its editor is disabled. Physical mass is explicit; inertia is
  a declared bounding-box approximation. No third-party assets are copied here.

The world object is embedded in `Scenario.world` and in
`TaskConfig.kwargs.world`. `schema`, room, extents and supported asset identifiers
are validated by `World.from_dict`. Save source configurations under `examples/`
or your experiment configuration directory; generated worlds/episodes belong in
ignored `runs/` or a chosen data directory. `scenario.json` hashes the actual
program/validator/world-authoring source, while episode metadata retains the
sampled props, native seed, binding and privileged teacher parameters.

## Data and policy compatibility

All recipes produce existing `robogogogo-workbench-episode-v1` ZIP archives with
T+1 observations and T native actions. The new single-arm state is 8D EEF
pose/gripper; dual-arm state is 16D, arm 0 then arm 1. Actions are 7D/14D, also
arm ordered, with explicit binding slices in task metadata. RGB streams are
upright, named and synchronized. Additional extrinsic/intrinsic calibration and
non-camera sensors remain future work.

`export-policy` uses RoboPolicy's existing `robopolicy-dataset-v1` contract and
hash validation. Both split seeds must be disjoint, and each needs at least one
successful demonstration. Failures remain in the index/archives. Contracts
include embodiment, state/actions, cameras and world configuration; incompatible
world configurations or robot recipes are not silently merged.

RoboPolicy's current convenience `load_frames` chooses **agentview** for its RGB
input. All three/four camera streams remain in the original archives; this work
does not claim a multi-camera-trained policy. Learner state excludes target
poses; the scripted teacher uses privileged simulator state. No policy training,
general object manipulation or sim-to-real performance is established here.


## Scanned objects and selectable targets

The palette now also contains ten pinned YCB scans (21 types in total); see
[asset integration and source review](asset-integrations.md). Use **Produce
bench** or **Pantry packing** for a ready-made draft of physical scan props.
Changing the preset replaces draft props, while completed runs remain intact.

`Scenario.target` is an optional palette identifier, default `block`. It is
separate from world props. Single-arm pick-and-place currently accepts
`ycb_strawberry`, `ycb_lemon` and `ycb_orange`; the original recipe and dual-arm
pot task retain their fixed targets. The saved native TaskConfig includes a
non-default target in `kwargs.target`, making object identity part of its
portable observation/action contract. Selected scan source hashes are also locked
in `kwargs.asset_lock`; a conflicting installed provider is rejected before
native execution. World-only JSON stores the prop layout;
the job configuration stores task/target as well.

The scan teacher uses a separate declared motion profile: slower translation,
a geometry-dependent pinch height, remeasured grasp offsets and physical
seating feedback. It still uses actual native controller actions and contacts.
The command-aware placement validator is `grasp-lift-place-release-v2`:
in addition to physical grasp/lift/goal/clearance/settling checks, its final
success requires an opening command. Accidental drops with a still-closed
command are not accepted. Historical v1 episodes retain their original evidence.

Mass/friction and scan inertia are assigned simulator approximations, not
calibrated object dynamics. A convex-hull scan is not a qualified hollow cup,
articulated object or deformable item. Teachers can fail on new geometry/layouts;
failed episodes remain available. These object variants do not establish
learned-policy transfer, unseen-task competence or sim-to-real performance.
