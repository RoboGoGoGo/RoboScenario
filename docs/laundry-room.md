# Linen & Clay laundry room

The current laundry combines complete editable CAD appliances and furniture,
native door locks and motor controls, scanned loose assets and an unpinned
terry towel. [Native rover teleoperation and physical rover/wrist cameras](laundry-rover.md)
are available in the current frontend. Manual interaction, teleoperation and
automatic robot manipulation have separate qualifications; robot textile
handling and complete navigation remain unqualified.

The current workspace renders the full native meshes with PBR materials in
saved previews, manual interaction and robot view. It retains 1,997,955 imported
visual triangles, original source maps, 4K tile/plaster finishes and explicit
steel, enamel and glass materials. Body poses, the flexible towel and camera
frusta come from the executing native model. Rendering does not replace contact
geometry or advance physics. The wrist lens has physical clearance from the
hand, with a 5 mm near plane and a checked working volume beyond the fingers.
These are authored appearance and optical settings, not measured calibration.

Open **Laundry** from the RoboScenario home page. The Assets inspector lists
21 movable objects and 13 fixture/work-surface entries. Search for an item
or select it in the live image. Selecting a loose object opens a close view,
then **Pick up**, the direction buttons, **Place** and **Drop** use the same
bounded force-handling core as the kitchen. Click in the live image to move a
held object. Objects inside storage require the appropriate door to be open.
Reset restores all objects and joints to the selected seeded state.

The screen uses the kitchen's shared workspace stylesheet and arrangement:
compact room heading, camera buttons above a full-window viewport, and a
right-hand inspector. Loose assets and expandable Fixtures have their own
lists, with search and station/camera filtering. Selecting an asset uses a saved
view until an action starts the native simulation. The selection and camera
survive a reload. The selected asset's actions stay below the scrolling list;
live status and errors stay visible at the bottom of the inspector.
**Room controls** contains seed selection, reset and the transfer check.
On a phone, the viewport stays above the inspector within the screen.
Both rooms support browser full screen and link directly to each other.

The current live room replaces the washer, dryer, folding cabinet, wall cupboard
and utility sink with editable CAD assemblies. The appliances have separate
door and drum links, an open drum cavity and native motor torque. **Spin** and
**Stop** operate the drum. Native constraints hold each door shut while its
drum runs. An opening request starts incremental braking; the live view keeps
updating, then the door unlocks after twenty native steps below 0.01 rad/s
and opens through its bounded hinge drive. An open door blocks starting the
drum. The basket cart sits clear of the dryer door.
Both appliance doors, cupboard, sink cabinet, tap and three drawers pass their
native opening/closing checks. Ongoing movement updates the live view without
holding a single long browser request open.

The original cream-towel slot now contains a blue terry towel with 625 unpinned
native shell vertices. Manual pickup applies at most 1.5 N to a small hem patch;
the towel bends, drapes, contacts the room and can be placed or dropped. It is
not welded to an invisible rigid object. MuJoCo's passive penalty contacts and
regularized sliding friction approximate support and slip; exact dry stiction
and calibrated textile properties are not established. The other linens remain
rigid, and water, heating and washing performance remain unimplemented.

The [private CAD sink liquid experiment](utility-sink-liquid.md) checks the same
bowl geometry with an explicit stopper and native DFSPH water. Its static
containment results do not enable flowing water in this room.

The current visual release is
`src/roboscenario/assets/room_detail/laundry-pbr-current.json`. Its native
robot/manual comparisons preserve complete integration state and solver caches;
the robot JPEG camera observations also match the preceding native worker
exactly. The actual workspace passes its robot/manual mode check and the full
21-asset/eight-fixture browser sweep in
`runs/laundry-pbr-workspace-browser-v4` and
`runs/laundry-pbr-assets-browser-v1`. Publication preserves all 25 saved jobs
and all room scene identities (`runs/laundry-pbr-release-v1`). The actual
published frontend also passes native
drive/arm/finger controls, corrected wrist optics, Scene/orbit views, phone
layout and manual washer opening in `runs/laundry-pbr-public-browser-v1`.
There is one active laundry renderer. The previous native presentation is retained under
Git tag `archive/rooms/2026-12-11/laundry-native-renderer` and
`runs/archives/laundry-native-renderer-20261211`.

The native interactive parent release is
`src/roboscenario/assets/room_detail/laundry-latches-current.json`, extending
the checked assets in `laundry-current.json`. Its two native locks withstand
a 14 N·m opening disturbance in both complete CAD appliances and the furnished
room. This is an authored equality-lock approximation; a detailed bolt
mechanism and measured break load are not established. Drum contents are
currently qualified for the rigid practice block; other contents are gated.

Native evidence is in `runs/appliance-door-latches-v3`,
`runs/laundry-door-latches-v1` and `runs/appliance-incremental-latches-v1`.
The full-room check retains exact original physical fields and bit-exact
inactive native state across 250 steps. The actual browser spin → brake →
unlock → open paths pass for both appliances in `runs/laundry-latches-browser-v1`.
Opening requests returned an initial braking frame in 1.686 and 1.672 wall
seconds on the checked CPU. These timings do not establish real-time physics.
The published worker, model/source identities, native lock/unlock controls
and unchanged job history pass in
`runs/laundry-latches-release-v1/browser-current`. All 25 saved jobs were
preserved; no new jobs or episodes were created.

`runs/laundry-furniture-cloth-native-v1` retains its three-seed qualification,
10 fixture cycles, loaded drum contact, interlock and native towel checks.
The maximum sampled textile edge strain in those handling checks is 1.54%.
The separate 21-slot rigid control run passes pickup and supported placement.
Selection/gating and portable-component fixes retain the original physics
evidence through explicit source comparisons, byte-identical native XML and
bit-exact reset/step parity. Browser checks cover the actual live controls,
towel handling, held rigid props and phone layout without creating jobs.
The current portable scene pack is
`runs/scene-packs/current-laundry-latches-v1`; independent loading preserves
its scene lock, native physical fields, constraints and textile geometry.
It retains all 324 source resources. The preceding room and full asset bytes
are archived in `runs/archives/laundry-cad-before-latches-20261211`, with Git
tag `archive/rooms/2026-12-11/laundry-cad-control-interlock`.
These are local checkout profiles and retained diagnostic artifacts.

The archived task room is an original procedural MuJoCo model. Its front loader has a
circular physical opening, a revolute door with collision surfaces, and a
load surface inside the drum. The basket has a physical floor and walls.
The live buttons use bounded forces and torque. They do not control a robot
or produce robot demonstrations, and the practice block is rigid. The room
does not simulate fabric, washer cycles, or water.

The separate **Panda cloth experiment** link opens a retained furnished-laundry fixture in
the material runtime with a free flexible towel and native Panda contact.
This authored controller passes a paired grasp/hold/release check with an
open-jaw comparison: 20.2 cm mean lift, 1.5 seconds clear of room supports and
1.69% peak strain. It lowers and releases inside the finite room floor, with
the towel supported by the floor and hamper base. Scene and mounted Wrist
views, pause/reset and detailed snapshots are available. The other room linens
remain rigid, and washer water/cycles remain unimplemented. It is separate from
the current CAD room; robot handling in that current room is not yet qualified.
This is one fixed
robot/material/room profile, not a learned policy or general laundry skill.
See [native material qualification](material-physics.md) for sources and limits.

The asset revision adds individually modeled detergent jugs with handles and
ribbed caps, a softener bottle, a trigger spray, a powder tin, a scoop, a soap
bar, a bristled brush, four folded linens, a rolled towel and two dryer balls.
The folded and rolled linens have rigid physical shapes. Visual meshes,
material details and collision geometry are separate. The baskets, hamper,
drying rack and basket cart are complete movable physical bodies.

The furnished revision adds a second front-loading appliance, an open utility
sink with tap, a drying rack, a folding station, a supply shelf, a cupboard
with interior shelves, a wheeled basket stand and a floor hamper.
The washer and dryer doors, wall cupboard, sink cabinet, three folding
drawers and tap lever each have their own physical joint. Worktops and the
supply shelf are fixed surfaces that can be selected and inspected.
Six station cameras and orbit/zoom controls let users inspect the room.
The tap control moves its lever. It does not simulate flowing water.

## Detailed live profile

The current live profile keeps the original recorded-task model separate.
Its shelf basket retains the Poly Haven woven model's 22,276 source triangles
and original 4K material maps, without visual decimation. A tapered, rounded
physical shell leaves the opening clear. An independent dropped block reaches
its floor and remains inside while the basket is picked up and placed back
on the shelf. The basket's native mass is 350 g.

The original softener and spray slots retain their API identifiers and now
display **Bleach bottle** and **Multi-purpose cleaner**, matching their source
models. They retain 4,052 and 6,792 source triangles, respectively, and full 4K
color, normal and roughness/metalness maps. Separate CoACD contacts preserve
their declared 240 g and 220 g masses, with geometry-derived inertia. These
are rigid containers; fluid contents, cap removal and dispensing are not
qualified. Source authors, CC0 licenses and checksums are in their packaged
manifests and `NOTICE`. The original task models and inventory remain intact.

The live window is a glazed opening, and a physical ceiling closes the room.
Cameras and native lights stay below it. **Save snapshot** and **Save current
view** export the displayed detailed canvas without a simulator step or
recording. The preceding CPU path tracer remains available to the native
fallback, but is no longer the current detailed-view workflow. Lighting and
mechanical parameters are authored approximations rather than measured
calibration. Software-rendered native commands take about one to two seconds
in the qualification run; real-time teleoperation is not established.

The woven-basket revision passes 189 independent asset interactions, 24 fixture
checks and all three washer-transfer sequences. Its exact model XML and
diagnostics are retained in `runs/laundry-detailed-wicker-interaction-v1`.
The final cleaning-container revision also passes all 189 asset interactions,
24 fixture checks and three washer-transfer sequences, retained separately in
`runs/laundry-cleaning-containers-interaction-v1`. Its complete browser audit
covers all 21 movable objects, all eight articulated fixtures, image selection
and the phone layout; receipts are in
`runs/laundry-cleaning-containers-browser-v1`. The detailed-snapshot workflow
also passes. These manual native-contact results do not establish robot
manipulation of the basket, bottles or appliances.

## Local reproduction

From the RoboScenario checkout, using the existing native MuJoCo environment:

```sh
bash scripts/open-laundry-room.sh audit --output runs/laundry-audit
python3 scripts/render-laundry-assets.py
```

The first command does not need graphics. The second saves the six browser
camera views, using the same EGL/OSMesa renderer selection as the kitchen.
Use fresh output paths for repeated trials. The browser uses the
images in a `runs/laundry-assets-preview-<model-hash>` directory.

The seeded audit passed at 3101, 3109 and 3119. Each run checked the closed-door
gate, an actual opening of about 104°, supported storage after opening, full
withdrawal from the washer, physical support by the basket floor, and a
closed door with the block still settled in the basket. The three seeds vary
the block pose in one room, not the floor plan. The local receipts are under
`runs/laundry-v2-qualified`. The furnished-room audit also opens and closes
the dryer and storage doors with the transferred block retained in the basket.
The full asset audit in `runs/laundry-assets-qualified-v2` checks every loose
asset from the same restored state for each seed. It includes direct
pickup/place, pickup/move/place, pickup/drop, closed-storage gates and all
eight articulated fixtures. This is 189 independent object interactions and
24 fixture checks. The three washer-to-basket sequences are scored separately.
All passed. The original sources and dimensions are authored here. They are approximate
household models, not product scans or measured physical replicas.

The browser audit in `tests/laundry-assets.browser.mjs` exercises every loose
asset's pickup/place controls, the eight fixture controls, image selection,
saved selection on reload, keyboard tab switching and the 390-pixel phone
layout. The shared-layout revision's screenshots and local result are under
`runs/laundry-kitchen-layout-browser`.

To make this a robot transfer experiment, bind an arm and run the articulation,
retrieval and placement checks from a native closed-door reset. Keep the
manual checks separate and compare against the kitchen with the same
score, then use a held-out fixture or room arrangement.
