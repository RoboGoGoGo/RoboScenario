# Interactive bedroom and living room

Open **Living Room** or **Bedroom** from the home page, or use the **Room**
selector in the room header. Both use the kitchen's full-window viewport,
camera buttons, searchable Assets inspector, grouped fixtures and phone layout.
Selecting an asset uses saved views; an interaction starts the native simulator.
Selection and camera survive reloads. Status and errors stay visible.

## Required fidelity and next physics milestone

Owner direction: detailed, realistic assets are required; a low-poly visual
mode does not satisfy this task. Use detailed meshes, correct dimensions and
material appearance in both the room view and onboard cameras. Collision and
simulation discretizations may differ from visual meshes, but must preserve
the surfaces, openings and thin features needed for physical interaction.

Liquids, cloth and fibers require appropriate material dynamics and contact
with the robot and environment. Rigid towel shapes, water animations and
visual-only deformation do not establish those capabilities. The current
bedroom now has native wardrobe linen and a flexible charging lead; the laundry
has one native terry towel. Other fabrics remain rigid and neither current room
has integrated liquid flow. See the [current bedroom evidence](bedroom-native-materials.md)
and the [private CAD sink liquid checks](utility-sink-liquid.md).

The next backend qualification should check robot-driven pouring into a
container (contained/spilled amount and mass conservation) and cloth pickup,
draping and release (stretch, bending, self-contact, slip and penetration).
Fiber/strand manipulation requires a suitable rod or strand model where those
degrees of freedom matter. These checks should guide a reusable material and
backend integration across rooms; they are proposed work, not passed results.
Keep dataset generation off during this interactive development phase.

MuJoCo documents [deformable objects](https://mujoco.readthedocs.io/en/stable/modeling.html#deformable-objects),
but its [fluid-force models](https://mujoco.readthedocs.io/en/stable/computation/fluid.html)
do not simulate liquid flow. Genesis offers candidate
[soft-material solvers](https://genesis-world.readthedocs.io/en/v1.4.0/user_guide/theory/soft_solvers.html)
and [cross-material coupling](https://genesis-world.readthedocs.io/en/v1.4.0/user_guide/theory/coupling/index.html).
Our existing Genesis adapter currently covers rigid Panda joint control with a
cube; it does not qualify fluids, cloth or their robot contact. Preserve the
working MuJoCo setup while testing a separate material-capable backend profile.

The separate [Material physics view](material-physics.md) implements native
frictional cloth shells, DFSPH liquid and a discrete elastic cord. Native Panda
cloth pickup, unsupported hold and release are qualified both in the isolated
workcell and the furnished laundry room. Liquid and cord manipulation by a robot
remain unqualified. These profiles do not replace every rigid room textile or tap.

## Original scanned toy candidate

In the development frontend, choose **Toy assets → Original 4K scans · rigid**
before **Enter robot view**, or open
`/living-room?assets=scanned#robot-view`. Availability requires the prepared local
assets and a passing separate rover contact receipt. This option preserves the
authored room and recorded task models. It creates no episode or dataset.

Four individual Google Scanned Objects retain their original 4096×4096 textures,
source UVs and every visual triangle: baby car (17,646 triangles), car-carrier
train (25,266), wooden robot (11,724) and teddy (97,684). These are attributed
CC-BY-4.0 scans by Google LLC. The pinned MuJoCo conversion provides 32 approximate
V-HACD contact hulls per asset. The full scan replaces the procedural toy and its
old child wheel bodies; retaining those wheels would mix incompatible shapes.
Whole-object declared masses are retained and robot inertia/actuator ranges are
unchanged. The scans remain rigid; wheels, hinges and plush deformation are not
qualified by this import.

The car and train each pass native rover pickup, a continuous one-second
unsupported two-pad hold at more than 19.8 cm, open-finger release to the floor,
and an exact-start open-jaw control that does not lift the toy. Evidence and all
three actual camera views are in `runs/scanned-toy-rover-rigid-contact-v3`.
The incremental live helper separately passes hold/release and restores the
manual controller binding. It plans from native mesh contacts and privileged
simulator state; it is an authored controller, not a vision or learned policy.
Drive within reach before requesting another toy.

The stricter `runs/scanned-toy-force-hold-v5` check also requires more than
0.05 N native normal force on each pad throughout the one-second hold. Both
assets pass; the final car sample measures 6.56/16.44 N and the train measures
15.35/14.74 N. Inactive proximity contacts do not count as grasps. The actual
frontend passes cancellation, retained hold, release, distinct cameras and
usable phone camera dimensions in `runs/scanned-toy-force-browser-managed-v45`.
The existing authored rover viewer also passes its frontend regression.

The scanned wooden robot also passes a real native rover drive around the floor
toys, a 19.745 cm unsupported grasp, release and an exact-start open-jaw control
whose peak lift is only 2.62 mm. Its receipt is
`runs/scanned-wooden-robot-rover-route-contact-v1`; the live pickup menu offers it
alongside the car and train. Driving to reach remains manual in the frontend.
The scanned teddy is a native rigid body but is not offered by the pickup helper.
Its attempted wider-gripper grasp loses contact after about 8 cm and remains a
retained failure. Earlier room contact
diagnostics that accidentally retained the old wheels are explicitly excluded
in `runs/scanned-toy-rover-import-diagnostic-v1/qualification.json`.

Upstream references: [Google Scanned Objects](https://research.google/pubs/google-scanned-objects-a-high-quality-dataset-of-3d-scanned-household-items/),
[pinned contact conversion](https://github.com/kevinzakka/mujoco_scanned_objects/tree/6ff8d275cebfd5b47e49685e3cfbe64b20e49a3c),
and [stock robosuite gripper models](https://robosuite.ai/docs/source/robosuite.models.grippers.html).

The separate deformable-teddy contact candidate now has an explicit experimental
2F-140 linkage correction. Its signed 1:1 relations follow the
[pinned ROS-industrial URDF](https://github.com/ros-industrial/robotiq/blob/45196f6558fe8ba9d89bc8a105396c68c3e7e892/robotiq_2f_140_gripper_visualization/urdf/robotiq_arg2f_140_model_macro.xacro).
Only the two connected distal pin pairs are excluded from internal contact.
The original coarse knuckle collision shapes also obstruct reopening; optional
convex contacts from the unchanged detailed source visuals improve that clearance.
All pad/object and other world contacts remain active. This changes neither the
cached stock robot export nor any public rover or cloth profile.

`runs/robotiq140-reference-mechanism-v3` passes native MuJoCo 4.1.0 free closure,
contact against a fixed 40 mm probe, release and reopening to 119 mm using
0.15 N·m drives. Both pads contact the probe at about 1.68 N. Exact native asset
comparisons preserve visual meshes, masses, inertias and actuator ranges; the
contact candidate changes only the four knuckle collision approximations.
This is a fixed-fixture mechanism check, not a lifted-object or robot-grasp
qualification. The full elastic teddy still needs an unsupported hold, release
and exact-start open-jaw control before any public grasp is enabled.

## Oak & Ember living room

The current live profile replaces the sofa, reading armchair and coffee table
with attributed Poly Haven furniture and 4K texture maps. The source meshes are
not decimated. Separate CoACD contact meshes preserve their physical outlines
and openings; these contacts are a new live profile and do not inherit the older
robot-trial qualification below. `scripts/prepare-room-assets.py` retains source
checksums, provenance, original texture maps and mesh UVs. The existing recorded
task models and source receipts are preserved separately.

The local live room also replaces both sofa pillows with the complete
`throw_pillows_01` models by Serhii Khromov (Poly Haven, CC0): 3,238 and 3,124
triangles with original 4K color, normal and material maps. Their visual meshes
are unchanged. Repaired physical volumes use 69 and 118 native convex pieces;
adaptive face bounds stay within 4 mm of the repaired surface. Independent
samples against the original visuals measured at most 3.97 mm overreach and
0.52 mm missing surface. Both pillows pass assisted pick, move, place, drop,
settling and exact-reset checks on MuJoCo 3.3.1 and 3.3.7 across three seeds.
These are rigid pillows; this does not qualify fabric deformation or robot
grasping. The profile is enabled only when matching local geometry and native
interaction receipts exist, and does not change the default task model.
The checked scanned-toy rover variant now uses these same pillows. Car, train
and wooden-robot holds retain 19.8 cm, 19.8 cm and 19.7 cm lifts, native release
and exact-start open-jaw controls. Native receipts are in
`runs/source-pillows-scanned-rover-contact-v1`; its browser check also covers
front/wrist/scene cameras, cancellation and the phone layout in
`runs/source-pillows-rover-browser-managed-v51-v2`. The startup button stays
disabled until the room capabilities have loaded.

The furnished room includes an upholstered three-seat sofa, walnut coffee
table, reading armchair, side table, media console and a lidded toy chest.
There are 17 independently movable objects. The six toys are a wooden car,
train, teddy bear, ball, robot and building block. The car and train have
four physical wheel hinges each. Books have separate covers, spines and page
edges; cushions have rounded upholstery and piping. The reading lamp can be
picked up and switched on or off, including while held. Select the television
and choose **Turn on** or **Turn off** to operate its native screen, power
indicator and display light. The television has no movable joint; this is a
manual power control, not a robot button-press task. Both media-console doors and the toy-chest
lid have physical joints and collision surfaces.

Select a toy and choose **Pick up**. Use the arrow buttons or click in the
live scene to move it; **Place** lowers it gently to real support and **Drop**
releases it. **Put in toy chest** applies forces along a clearance path and
lowers the toy into the chest. It opens the lid if needed while maintaining
the held object's position with forces. It then shows the chest camera.
The progress chip counts toys whose complete physical bounds are inside the
chest, have native support and low velocity. It does not count a held toy.
The support check includes the child's wheel bodies. Spherical and curved
bounds use their actual geometry instead of a rotated enclosing box.

This is manual simulator assistance. The cleanup command uses privileged
positions and fixed receiving slots. It does not execute robot joints or
establish a learned pickup or cleanup policy.

## Willow & Linen bedroom

The room includes an upholstered oak bed and quilt, two bedside cabinets,
a two-door wardrobe, three-drawer dresser, writing desk and movable desk chair.
Its 18 loose objects include two pillows, a folded throw, two wardrobe linens,
books, phone, alarm clock, slippers, tray, basket and two switchable lamps.
Textiles have rounded profiles, hems and folds but remain rigid bodies.
The live desk chair now uses an attributed, correctly sized upholstered Poly
Haven chair with 22,013 source triangles and 4K maps. Its separate contact meshes
retain a declared 3 kg mass; native lift, move, place and drop checks passed.
The live profile is separate from the older recorded robot task model.

The current room uses CAD assemblies for the bed frame, dresser, wardrobe,
desk and both bedside tables. All ten drawers and both wardrobe doors operate
through native joint forces, including the desk and two under-bed drawers.
The wardrobe linens and stored dresser notebook cannot be picked through a
closed door or drawer. The linens use separate shelves so either can be
withdrawn independently. The wardrobe sits 25 cm farther from the right wall so its right door and
handle can complete the swing with room for a hand. The desk approach and
storage-door swings are checked against the bed, room walls and furniture.

`runs/bedroom-furniture-native-v1` retains the full furniture qualification:
253 geometric configurations, 36 storage cycles across three seeds, nine
stored-item retrievals and seven 250 g drawer payloads. The current visual
export in `runs/bedroom-furniture-native-v2` preserves the native mass, joint
and contact arrays and has bit-exact reset/step parity. Its browser check covers
all twelve storage controls, garment retrieval and phone layout without creating
jobs or episodes. Mattress and textile deformation, and robot manipulation of
every furniture mechanism, remain unqualified.

## Fabric materials and native rendering

Upholstery, cushions, bedding and chair pads now use separate matte fabric
materials. Ceramics retain their own surface finish. The original procedural
weave is generated by `scripts/generate-household-fabric.py`; surface-aligned UVs
and analytic rounded-shell normals give the fabric consistent detail on curved
surfaces. The PNG is packaged in the wheel, included in robot source revision
hashes and copied into each trial's source bundle. Its content hash also enters
the model XML so new texture bytes receive new preview identities.

The bundled MuJoCo 3.3.1/Mesa software profile produced shadow speckling.
OSMesa launches now default to `MESA_EXTENSION_OVERRIDE=-GL_ARB_clip_control`,
including the renderer probe. Explicit user overrides, including an empty value,
are preserved. This was checked with real native renders and live kitchen/room
interaction. See [Mesa's extension override](https://docs.mesa3d.org/envvars.html#mesa-extension-override)
and [the MuJoCo 3.3.1 shadow path](https://github.com/google-deepmind/mujoco/blob/3.3.1/src/render/render_gl3.c#L1120).
The fabric remains rigid simulation geometry.

`runs/household-quality-material-v1/summary.json` indexes the packaged texture,
208 local tests, 40 native tests, all 35 live loose assets, 12 storage joints,
three lamps, cleanup, mobile layout and the repeated kitchen interaction check.
That material checkpoint also passed **90/90** recommended robot asset
trials, **24/24** storage actions and **6/6 each** train/ball placements. All
126 state/action/reward/timing/outcome trajectories match their prior physical
baseline exactly; images intentionally differ. Five combined robot storage
opening/retrieval tasks remain blocked. The recorded ball placement and its
4 Hz camera cadence also pass through the browser.

## Television and held-lamp checkpoint

`runs/household-quality-device-v1/summary.json` indexes the current device profile:
210 local tests, 42 native tests, browser checks of all 35 movable assets,
12 storage joints, three lamps switched while held, television power, cleanup
and phone layout. Native TV renders verify off/on/off image restoration with
unchanged joint positions and other lamps. A real screen test signal, indicator
and light change together; no external media is streamed.

The earlier device profile repeated **90/90** recommended asset trials, **24/24**
storage actions and **6/6 each** train/ball placements with no physics errors.
All 126 executed native trajectories remain identical to the prior material
profile. Five combined storage-opening/retrieval tasks are still blocked, so
the all-assets audit correctly retains an overall failure. The camera audit
checks 120 static furniture visibility samples; it is not 120 new robot trials.

## Experimental mobile robot

Open `/living-room#robot-view`, or choose **Enter robot view** above the room,
for direct, unrecorded mobile robot control. The two panes show separate native
cameras: **Front camera** is fixed to a mast on the rover's moving base, looking
forward and 28° down with a 75° vertical field of view; **Wrist camera** is
attached to the robot hand and follows arm motion. **External scene** switches
the large pane to an overview with drag/orbit/zoom. **Rover front** returns to
the onboard view. Scene presets and asset focus also select the external view.
Scene controls leave both onboard camera mounts unchanged. The front sensor
mount is visual geometry with zero mass and no contact response, independent
of the torso and arm. Recorded task models remain unchanged.

Choose **Drive base** for WASD translation and Q/E turning, or **Move arm** for
WASD translation, R/F height and Q/E wrist yaw. Z/C rolls the wrist and T/G
tilts it. Space toggles the gripper. The on-screen buttons provide the same
controls on touch devices. Choose one of the six floor toys and **Grasp toy**,
or select it under **Assets → Grasp with rover**, for a scripted grasp in the
current scene. Drive within arm reach first. The helper checks arm paths, closes
the native fingers and lifts 20 cm; completion requires opposing finger contacts
and an unsupported lift. It reports obstruction, reach or grip failures. It does
not move the toy directly, navigate the rover automatically, reset the room or
record a trial. **Cancel grasp** restores manual control while keeping the
current gripper command. After pickup, drive/move the arm and open the gripper
to release. **Reset robot room** restores the starting scene;
**End robot view** closes the native session. Leaving the page also ends it.
This viewer keeps only the current camera pair in memory and creates no saved
episode, run job or dataset. Movement stops when control input expires or the
camera renderer stalls. The live mobile viewer currently covers the living room;
the other rooms retain their existing interaction controls.

`tests/household-live.browser.mjs` checks the actual front/wrist bindings, base,
arm and gripper movement, reset, external scene switching/orbit and phone layout. Set
`ROBOSCENARIO_TEST_URL` to a running local server. It also verifies that no run
jobs are created; screenshots are optional via `ROBOSCENARIO_TEST_OUTPUT`.
Set `ROBOSCENARIO_LIVE_GRASP_TEST=1` to include live cancellation, a car grasp,
contact/lift measurements, retained grip and release without recording an episode.
`tests/test_household_cameras.py` checks native camera transforms under separate
base and arm motion without stepping or recording an episode.

The separate [mobile toy-delivery probe](household-mobile-probes.md) tests the
same car/train assets with a UR5e, Panda gripper and actuated planar Omron base.
It preserves native contact, lift, transport, release and basket-support
measurements. Its results and limits are separate from the stationary Panda
browser tasks and manual cleanup controls.

## Native validation

Run from the RoboScenario checkout with its existing MuJoCo environment:

```sh
MUJOCO_GL=disable bash scripts/open-living-room.sh audit --output runs/living-room-audit-new
MUJOCO_GL=disable bash scripts/open-bedroom.sh audit --output runs/bedroom-audit-new
python3 scripts/render-household-rooms.py
```

Use new output paths for repeated audits. The preview helper publishes six
camera images per room into directories keyed by the exact model XML hash;
the browser serves only a matching, complete receipt. The shared launcher
uses the existing EGL probe and local OSMesa fallback.

The local `runs/living-room-qualified-v12` and `runs/bedroom-qualified-v11`
receipts cover seeds 4101/4111/4127 and 5101/5113/5129. Each object is tested
from the same restored state for pickup/place, pickup/move/place and
pickup/drop, with native support before and after. Stored objects also test
the closed-storage gate. Across both rooms this is 315 object trials,
36 fixture open/close checks, nine lamp checks and three complete six-toy
cleanup sequences, with all six toys retained at the end. These seeds vary
toy starting positions in one furnished floor plan per room; they are not
new layouts or a cross-robot transfer result.

`tests/test_domestic.py` checks native cleanup from a closed chest, the sphere
bounds invariant, closed wardrobe retrieval, catalog integrity and API session
lifecycle. `tests/household-rooms.browser.mjs` exercises all 35 loose objects,
12 articulated fixtures, three lamps, cleanup feedback, image selection,
persisted selection and phone layout. Browser receipts and screenshots are
under `runs/household-rooms-browser-v7`.

The original furniture and object geometry was authored here. The detailed live
furniture imports are listed with their CC0 sources in `NOTICE` and packaged
manifests under `assets/room_detail`. Wood finish textures
are read from the existing RoboCasa installation when available, with plain
material fallbacks.
The source installation and attribution context are recorded in
[Kitchen asset sources](kitchen-suites.md#kitchen-asset-sources-and-licenses).
These are approximate household models, not measured physical replicas.
Room linens still use rigid geometry. The live bedroom phone now carries a
50 cm native elastic charging lead with 80 rod segments, bending, torsion and
contact through the existing MuJoCo 3.3 cable plugin. Its free-end connector
has rounded visual geometry and separate physical contact shapes. Picking up
the phone pulls the cable through native dynamics; placing it requires contact
on the handset itself, so a supported lead cannot falsely mark the phone as
supported. Native pickup, sideways pulling, placement, inextensible segment
lengths and reset pass without warnings. These are exploratory mechanical
parameters, not a calibrated electrical cable or a robot grasp. Recorded task
models remain unchanged.

The live bedside clock retains the source model's 8,985 triangles and full 4K
atlas, including its separate second, minute and hour hand meshes. Three small
native velocity actuators turn the hands at their simulation-time rates; they
remain attached while the clock is picked up and placed. Its declared 220 g
total mass is retained, with inertia inferred from volume-weighted contact
hulls and small authored hand inertias. Neither the drive nor the mass/inertia
parameters are hardware calibration. The glass uses an authored transparent
appearance profile. Its 96-hull rigid exterior contact is approximate: the
requested CoACD threshold was not reached, and fine case/handle cavities are
not qualified for insertion. Full visual geometry is preserved.

The separate [material workbench](material-physics.md) has a qualified scripted
Panda towel pinch/hold/lower/release sequence and liquid/cord fixtures. Those
results do not establish deformable room linens or liquid flow from room taps.
Separate native Panda robot trials also run
through **Room controls → Robot trial**; they do not use the manual object-force
controls described above. [Robot trial evidence and limits](robot-household-tasks.md).


The living room also offers **Room controls → Clean up all six toys**, a
separate scripted UR5e/Omron mobile run with a preset-open chest. Six complete
seeded runs pass all six pickups, carries, released placements and the final
simultaneous settling check. It includes native live camera progress, stop and
reload recovery, final-frame display and recorded playback. See the
[mobile cleanup qualification and limits](household-mobile-probes.md#qualified-six-toy-cleanup-and-browser-action).
This does not qualify combined lid opening/retrieval or learned control.
