# RoboScenario

## Project target

**Turn a scene and a robot into tasks you can run, score and replay.**
[RoboAssets](https://github.com/RoboGoGoGo/RoboAssets) supplies reusable
objects, mechanisms, robots and furnished rooms. RoboScenario imports the
assembly, sets up each attempt and defines what counts as success.
The same scene can support many instructions and starting states.

Open the [scene workspace](#open-the-task-workspace) to record and replay a
task with its cameras, joint state, instruction and actions. Use
`./roboscenario tasks` to list controllers before recording. To try a
single scene, follow the [VLA collection guide](docs/vla-generation.md).
Run `make vla` to check the whole catalog. The [recording guide](docs/robot-sensors.md)
describes each controller and the data available to a learner.

## Collect kitchen demonstrations

Choose **Refrigerator** under **Counter setup** in Home kitchen.
Use **Shelf view** to inspect the groceries. The Mobile Panda opens the
door, retrieves [milk](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=100#monitor),
[a tomato](http://localhost:8766/?scene=home_kitchen&task=fetch_tomato_right&seed=100#monitor)
or [a baby food jar](http://localhost:8766/?scene=home_kitchen&task=fetch_jar_left&seed=101#monitor),
then drives to the dining table and places the requested item beside the
napkin dispenser. The [refrigerator guide](docs/kitchen.md#refrigerator)
covers all 14 instructions. Change **Shelf contents** to bring
[a lime to the bowl](http://localhost:8766/?scene=home_kitchen&task=fetch_lime_bowl&seed=100#monitor),
deliver a plum or choose between
[an egg](http://localhost:8766/?scene=home_kitchen&task=fetch_egg_left&seed=101#monitor)
and a tomato paste tin.

Choose **Stacked pantry items** in Home kitchen to
[reverse a stack](http://localhost:8766/?scene=home_kitchen&task=invert_jar_left&seed=100#monitor)
or [rebuild it on the right](http://localhost:8766/?scene=home_kitchen&task=rebuild_jar_right&seed=100#monitor).
The [pantry guide](docs/kitchen.md#stacked-pantry-items) covers unstacking,
single-finger sliding and placing an item temporarily to free the gripper.

Use **Storage transfers** to [restock the refrigerator](http://localhost:8766/?scene=home_kitchen&task=stow_fridge_jar_left&seed=100#monitor)
or move a grocery between the island and an open drawer or cabinet.
The [storage guide](docs/kitchen.md#storage-transfers) covers both directions.

Use **Island shuttle** to [exchange a jar for a tin](http://localhost:8766/?scene=home_kitchen&task=exchange_jar_tin&seed=100#monitor)
across the aisle. From the same start the robot can bring the tin back
alone or build a stack on either work surface. See the
[shuttle collection guide](docs/kitchen.md#island-shuttle) for the six item arrangements.

Select **Drive to island** in Home kitchen for
[mobile deliveries](http://localhost:8766/?scene=home_kitchen&task=deliver_tomato_bowl#monitor).
The Mobile Panda grasps a tomato, egg, lime or plum, backs away from the
coffee counter, turns around and sets the food on the island by the cup or bowl.
See [Drive to island](docs/kitchen.md#drive-to-island) for collection and scoring.

In [Home kitchen](http://localhost:8766/?scene=home_kitchen&task=egg_bowl&items=tomato,egg)
choose **Open counter** under **Counter setup** to
[slide a tomato](http://localhost:8766/?scene=home_kitchen&task=slide_tomato#monitor),
[swap two items](http://localhost:8766/?scene=home_kitchen&task=swap_egg#monitor)
or [stack a tin on a jar](http://localhost:8766/?scene=home_kitchen&task=stack_tin#monitor).
The [open counter guide](docs/kitchen.md#open-counter) covers all five skills.

Use **Bowl** or **Cutting board** for ingredient transfers.
Choose one or two of tomato, egg, lime and plum. The bowl offers pickups
and transfers. The [cutting board](http://localhost:8766/?scene=home_kitchen&task=tomato_then_egg#monitor)
offers left and right placements and two-object transfers in either order.
See [ingredient batches](docs/kitchen.md#change-counter-items) to collect
multiple starts and replay them in the same workspace.

Select **Coffee cups** to use the cortado mug and porcelain cup. The RoboAssets Mobile Panda can lift
either object, place either in front of the grinder, or place the mug
in front of the coffee beans. Both objects participate in the simulation.
The wheeled base stays parked.

```sh
make run
make vla VLA_TASK=kitchen BATCH=runs/kitchen-choice-01 \
  ARGS="--paired --first-seed 100 --train 12 --workers 4"
make vla VLA_TASK=kitchen-qualify BATCH=runs/kitchen-choice-01
make vla VLA_TASK=kitchen-export BATCH=runs/kitchen-choice-01
```

The [two-cup pilot](docs/kitchen.md#compare-two-cups) runs five commands
and two controls from each of twelve starts. Select **Batch cameras** and
filter **Activity** by seed. Compare a command at seeds 100 and 101 to
see the cups switch sides. Use **Render HD** for the synchronized room,
onboard, front and wrist grid. See [remote monitoring](docs/kitchen.md#watch-collection-in-a-browser)
for SSH access and the [collection plan](docs/kitchen-collection-plan.md)
for the learning experiment and reserved combination.

## Discover tasks and collect data

```sh
./roboscenario tasks
./roboscenario tasks --scene home_kitchen
./roboscenario tasks --json > tasks.json
```

The workspace, task list and `make vla` use the same manipulation catalog.
Home kitchen has 169 commands across storage transfers (56), refrigerator retrieval (14), island delivery (8),
island shuttle (16), stacked pantry items (16),
open counter (26), cutting board (20), bowl (8)
and coffee cups (5). Galley and Corner have two single-mug
commands each. The SCARA bench supports four relay transfers. These
177 combinations reuse skills and objects. Island and refrigerator deliveries
move the kitchen base during recording.

The [Home Kitchen composite task plan](docs/kitchen-composite-tasks.md)
compares these commands with RoboCasa365 and proposes a continuous
three-fruit retrieval as the next activity.

Use `./roboscenario tasks --diagnostics` for the older controller tests
and proposed interactions. Saved diagnostic links and raw captures remain
available. The workspace excludes these tests from VLA exports.

[Open the workspace](#open-the-task-workspace) · [Run a physics batch](#run-shared-robophysics-scenes) · [Supply controls](#supply-your-own-actions) · [Generate VLA data](#generate-vision-language-action-data) · [Build a curriculum](#build-a-curriculum)

## How RoboScenario manages tasks

An **asset** defines how a drawer can move. A **scenario** places the
cabinet, robot and cameras. A **task** says which drawer to open and
how far. An **episode** records one attempt at that task.

| Step | What RoboScenario does | Example |
| --- | --- | --- |
| Build the scene | Reuse a furnished layout or place objects and check support | [Load an apartment](#use-a-furnished-room) or [generate a storage room](#generate-a-storage-room) |
| Define the task | Give a specific part a named goal and a measurable success rule | `open_bank_drawer_1` passes at 80% of that drawer's travel |
| Set up attempts | Choose a supported robot, controller and camera, then restore the starting state for each command | Ask the [SCARA](#transfer-relays-with-the-scara) to move either relay to either target or keep still |
| Record and score | Save observations and actions. Check the physical outcome independently of the controller | A weak grip leaves the relay on the table. Keep the failure for diagnosis |
| Plan practice | Use development failures to propose variations and keep test cases separate | [Vary item mass after a drop](#try-the-laundry-evaluator) |

These examples use separate workflows. The storage room test moves joints
directly. The SCARA moves relays through simulated contact. A new asset
still needs a compatible controller and a test of reach and grasp.
See [where assets, robots and tasks fit](MISSION.md#what-belongs-in-each-project).

**Research goal.** Start from a scan of an unfamiliar workspace, generate
tasks with less manual work and use failures to choose what to practice
next. Measure whether the robot improves on new layouts and retains earlier
skills. See the [mission](MISSION.md) and [roadmap](docs/roadmap.md).

## Choose an experiment

| Goal | Starting point | Requirements |
| --- | --- | --- |
| Compare actions in many small scenes | Push a ball or operate a powered tap | Python 3.11 or 3.12, Git and a CPU |
| Inspect tasks in an existing room | [Check a drawer in a furnished apartment](#use-a-furnished-room) | `assets` extra and a CPU |
| Compare mobile robot commands | [Dock, wait or keep still](#compare-mobile-robot-commands) | `assets` extra and a CPU |
| Check how braking affects a load | [Run the café experiment](#check-whether-the-café-load-shifts) | `assets` extra and a CPU |
| Transfer an object with an imported arm | [Move a relay with the SCARA](#transfer-relays-with-the-scara) | `assets` extra and a CPU |
| Grasp and move a mug | [Record the kitchen arm](#open-the-task-workspace) | `asset-camera` extra for recording |
| Generate and score candidate exercises | USD laundry curriculum | OpenUSD, NumPy and a prepared stage |

The first six routes run on a CPU without a graphics driver, an external
simulator, room downloads or a trained model.

## Open the task workspace

Run these commands from a checkout with Python 3.11 or 3.12 and Git.
The launcher prepares an isolated environment with RoboAssets and RoboGraphics.
Building the renderer from source needs Rust and Cargo. Recording images needs
a compatible graphics device and driver, including a Vulkan loader on Linux.
A sibling RoboGraphics checkout can supply its local toolchain and loader.

```sh
make setup
make run
```

Open [RoboScenario on localhost](http://localhost:8766/) or
[127.0.0.1:8766](http://127.0.0.1:8766/). Use **Scenes** to choose an
environment and **Objects** to inspect its parts. Drag to orbit, scroll
to zoom, or choose the top view. Browsers without WebGL 2 use a plan view.
The preview camera and task markers are for inspection only.

Scenes with batch collection have a green dot. Their progress and camera
recordings appear on the same page as the 3D view and task controls.
Select the preview strip or **Batch cameras** to jump to the player.
Select the scene name to return to its controls.
For a remote server, start `make run ARGS=--no-browser` there, then keep
`make run REMOTE=user@host` open on your computer to forward the workspace.

| Try this | What to check |
| --- | --- |
| [Home kitchen](http://localhost:8766/?scene=home_kitchen) | Select **Lift the mug** or **Porcelain cup by grinder**. Keep the start seed fixed to compare the two commands. Check the front and wrist cameras. |
| [Galley kitchen](http://localhost:8766/?scene=galley_kitchen) and [Corner kitchen](http://localhost:8766/?scene=corner_kitchen) | Repeat a command with the same robot and coffee station in another layout. |
| [SCARA relay bench](http://localhost:8766/?scene=scara_relays) | Choose either relay and either target. Inspect the lift, transfer and release. |

Select **Run trial & record**. Each run starts at the original placement.
Choose **Policy**, **Demo**, **Compare** or **VLA** above the same timeline.
The stream selector isolates a camera, LiDAR scan or instrument readings.
**Render HD** creates the presentation frames from saved motion on demand.
Use **Copy link** to reopen the trial, mode and tick on this machine.
**Trial history** opens the current scene's saved trials. Select **All scenes**
to search across rooms or **Standalone sensor recordings** for CLI captures. See [recording and verification](docs/robot-sensors.md).

Use `make run ARGS=--no-browser` on a headless host, `make foreground`
for terminal logs and `make stop` to stop the background workspace.
Set `PORT=8767` on each command to use a different port. A new launcher
reuses a compatible server or replaces an outdated one after checking
the workspace, process ID and startup record.

The base runtime needs RoboPhysics and NumPy. The workspace uses the
`asset-camera` extra.
To use an existing Python environment, set `PYTHON` to its interpreter
with the desired packages installed.

## Use a furnished room

RoboAssets supplies the default layout. RoboScenario keeps every placement
and proposes tasks for individual instances. List the layouts, inspect a
room and test one drawer from a checkout.

```sh
python -m pip install -e '.[assets]'
roboscenario room
roboscenario room robot_cafe
roboscenario room hotel_robot_lobby
roboscenario room studio_apartment --payload-kg 0.5
roboscenario room studio_apartment --probe night_drawers.drawer_0_1 --effort 20
roboscenario room studio_lounge --probe low_credenza.drawer_0_1 --effort 20
```

RoboAssets supplies robots and matched docks in `vacuum_apartment`,
`robot_cafe`, `hybrid_meeting_room`, `hotel_robot_lobby` and `delivery_warehouse`. Look under
`approaches` for their instance names and any objects riding on the robot.
The warehouse has two independent pairs. The café keeps both cups and both
food items as separate bodies. RoboScenario uses metres and radians.

By default, each joint gets a goal of 80% travel. A payload limit adds
10 cm lift goals for free objects within the limit, excluding drive robots.
For the studio apartment,
0.5 kg adds the television remote alongside two drawers and a door.
The heavier furniture stays in the simulation. A mass check alone cannot
tell whether a robot can reach or grasp an object.

The probe runs 150 steps at 2 ms with zero effort, resets the world,
checks the full starting state and repeats with the requested joint
effort. Use newtons for slides and newton metres for hinges.

| Drawer | Rest | With 20 N | Required travel | Result |
| --- | ---: | ---: | ---: | --- |
| Apartment nightstand | 0 mm | 283.5 mm | 226.8 mm | Pass |
| Lounge credenza | 0 mm | 90.0 mm | 252.0 mm | Fail |

These measurements test direct joint motion in the furnished scene.
They count as diagnostics only. A robot demonstration requires a controller
to achieve the goal through contact.

```python
from roboscenario.asset_room import from_environment

room = from_environment("studio_apartment", payload_kg=0.5)
world = room.world()
for task in room.tasks:
    print(task.component, task.description, task.success(world))
```

### Import a RoboAssets assembly

Use the installed catalog, pass placements directly or read a local copy of
[environments.zip](https://github.com/RoboGoGoGo/RoboAssets/blob/d8c4cab1f5685067177b50afbceab9fdff3324ac/docs/environments.zip).
The archive has its own list of rooms. RoboScenario reads the metric index
and native GGG models inside it, including collision shapes and interaction
points. The viewer meshes are unnecessary.

```sh
roboscenario room --archive environments.zip
roboscenario room studio_apartment --archive environments.zip --payload-kg 0.5
```

```python
from roboscenario.asset_inputs import approaches, load_layout, mobile_robot
from roboscenario.asset_room import from_placements

places = load_layout("robot_cafe")
cafe = from_placements("robot_cafe", places)
for robot, dock, cargo in approaches(cafe):
    print(robot.name, dock.name, [item.name for item in cargo])

vacuum = mobile_robot("vacuum_robot")  # Or pass an inline .ggg file or a RoboAssets Asset.
```

Keep the supplied instance names when passing a modified assembly. They
identify the robot, station and payload in the RoboAssets approach records.
An imported robot still needs a compatible controller and an outcome check.

### Save a room with its physical properties

Use a RoboAssets checkout that provides `simulation_asset` and `save_layout`.
For sibling checkouts, run the following from the RoboScenario directory
in your Python environment to use the local source versions.

```sh
export PYTHONPATH="$PWD/src:$PWD/../roboassets/src:$PWD/../robophysics:${PYTHONPATH}"
```

```python
import roboassets as ra
from roboscenario.asset_room import from_environment

places = ra.place_environment("robot_cafe")
ra.save_layout("cafe.zip", "robot_cafe", places)  # creates a new file
room = from_environment("robot_cafe", archive="cafe.zip")
espresso = next(p for p in room.places if p.name == "espresso_machine")
assert espresso.asset.drive.kind == "pump"
world = room.world()
```

Each placement keeps its mass, friction, collision geometry, joints and any
embedded springs or powered drive. The loader checks the recorded SHA-256
digest before using each definition. Copies with different calibrations can
share a catalog ID. Each instance starts with independent RoboPhysics state.
Existing archives without digests still load their original models.
For generated rooms, a fixture ID selects its functional model when available.
Passing an explicit `ra.Asset` preserves your choice of detail and calibration.

### Mount an articulated arm

Use the joint tree from RoboAssets for a `scara_pick_robot`,
`six_axis_robot` or `cartesian_gantry_robot`. The importer loads its
URDF in memory, including estimated inertias, position limits, speed limits
and effort limits. The mounting position is in metres and yaw is in radians.

```python
from roboscenario.asset_arm import fixed_arm

arm = fixed_arm("scara_pick_robot", center=(0, 0, 0.76))
print(arm.physics.joint_names, arm.coordinates("pick"))
print(arm.points("pick")["left_contact"])
```

To operate an arm already in a room, pass its placement name to
`mount_arm`. This works with catalog rooms and rooms loaded from an archive.
It replaces the stationary robot geometry in the physics world with the
mounted joint tree. All other placements keep their original properties.

```python
from roboscenario.asset_room import from_environment

room = from_environment("slide_assembly")
session = room.mount_arm("scara_pick_robot")
print(session.arm.physics.joint_names)
state = session.step({"shoulder": 1.0})
print(state["arm.q"], session.points()["left_contact"])
session.world.reset()
```

Each call applies one tick of joint efforts in N for slides and N m for
rotary joints. Omitted joints receive zero effort, so gravity can still
move them. Invalid joint names and out-of-range efforts are rejected.
Use `session.points()` for live robot sites. The original room describes
the rest assembly.

The installed RoboAssets rig must match the saved robot. By default one fixed
arm uses four contact spheres per parallel jaw pad. For contact on other parts,
pass `link_contacts=True` to `mount_arm` or `connect`. This also supports open
joint trees without parallel jaws, including gantries and bimanual arms.
RoboPhysics uses enclosing spheres for boxes and cylinders, so contact may
start early. Part friction comes from the asset. Compatible pads keep their
four probes. Suction adhesion and delta closed chains are unsupported.

The example below needs the local RoboPhysics and RoboAssets revisions with
named probes and arm-only worlds. From this checkout, set
`PYTHONPATH=src:../robophysics:../roboassets/src` for Python. The older pinned
engine supports the default pad mode and checks efforts through `session.step`.
The local engine also checks direct world actions and restored commands.

```python
import roboassets as ra
from roboassets.catalog import STEEL
from roboscenario.asset_arm import fixed_arm

arm = fixed_arm("scara_pick_robot")
rail = ra.Part("rail", (-0.05, 0.245, 0.37), (0.08, 0.02, 0.05), STEEL)
stop = ra.Place("stop", ra.Asset("barrier", (rail,)))
session = arm.connect(
    [arm.base, stop], link_contacts=True, self_contacts=[("left_pad", "right_pad")]
)
for _ in range(40):
    session.step({"shoulder": 8.0})
for event in session.contact_events():
    print(event["receiver_name"], event["other_name"], event["impulse_Ns"])
```

Here the shoulder hits the rail. The impulse acts on the receiver. Read
`contact_events()` each tick to retain transient contacts. Select robot
self-contact explicitly with pairs of part names from `session.contact_parts`.
Adjacent housings can overlap by design. A training episode also needs
synchronized camera frames, task instructions and scoring.

## Robot cameras and LiDAR

Use `./roboscenario sensors list tray_service_robot` to discover the installed
sensor profiles. [Record and verify synchronized RGB-D and planar LiDAR](docs/robot-sensors.md)
from SCARA and mobile trials. The capture includes motion, calibration and
visibility checks. Only requested camera streams require a graphics device.

## Transfer relays with the SCARA

RoboAssets supplies the SCARA, a work table and two 46 g relays. RoboScenario
mounts the base on the tabletop and defines two target regions in metres.
Each trial resets to the same full state. Select either relay and either
destination, or ask the arm to hold still.

```sh
./roboscenario scara collect runs/relays
./roboscenario scara replay runs/relays
```

Expect five passes and one intentional failure. Each of the four
transfers uses a 3 N closing limit per jaw. The hold also passes. Repeating
the left-to-left transfer at 0.05 N per jaw leaves the relay on the table.
The replay checks all six attempts, including the failed grasp.

Use a fresh directory for each recording. `manifest.json` stores the
robot description hash, starting state, joint order, targets, instructions
and scores. Each numbered `.npz` stores the applied efforts, joint states,
relay motion and contact forces. Replay runs the saved efforts through
the simulator and compares every state and score. Use the same simulation
environment for exact comparisons.

For a single command add `--goal right-left` to `collect`. To change its
controller add `--grip-n 1` or provide `--efforts actions.npy` with a
1,325 × 6 array in the recorded joint order. In Python, use the same
bench to compare attempts directly.

```python
from roboscenario.scara import RelayBench

bench = RelayBench()
print(bench.targets)
result, trace = bench.execute("right-left")
print(result)
weak, _ = bench.execute("right-left", grip_n=0.05)
print(weak)
assert bench.execute("hold")[0]["passed"]
```

The scripted controller uses known poses, joint state and inverse dynamics.
It applies six joint efforts at 250 Hz. RoboPhysics solves the arm and
both free bodies together. The contact model samples the finger pads and
table. Other links and self-collisions are outside this test.

A transfer needs at least 100 ms of two-sided grip while the requested
relay is 80 mm above its start. The other relay must stay within 2 mm of
its start with no appreciable rotation. In the final 100 ms the selected
relay must rest on the table within 15 mm of its target, clear of the
gripper. The hold check covers the entire trajectory. Use
`bench.execute("right-left", efforts=trace["effort"])` to supply the
1,325 joint effort vectors directly.

## Compare mobile robot commands

RoboScenario turns each RoboAssets robot and dock pair into three tasks.
Run them from the same placement with independent wheel commands.

```sh
./roboscenario mobile list
./roboscenario mobile collect runs/docking
./roboscenario mobile replay runs/docking
```

The five rooms with chargers include six approaches. Expect 18 passing
reference attempts and six intentional failures. Each failed approach
stops 5 cm short of the requested dock. Use a fresh output directory
for each collection. To select one robot, add
`--room delivery_warehouse --robot floor_scrubber_robot` to `collect`.

`attempts.json` stores every initial placement and model hash, the wheel
increments, robot positions and scores. Both warehouse robots share one
recorded starting scene. Replay checks the file hash, rebuilds the rooms
and compares all observations and outcomes. Archive runs need the same
`--archive` input for collection and replay.

```python
from roboscenario.asset_room import from_environment
from roboscenario.mobile import GOALS, lanes

room = from_environment("delivery_warehouse")
for lane in lanes(room):
    for goal in GOALS:
        actions = lane.script(goal)
        trial = lane.execute(goal, actions)
        print(trial["instruction"], trial["passed"], trial["terminal_gaps_m"])
```

| Goal | Check |
| --- | --- |
| `dock` | Both charging pads end within 2 mm of their matching contacts |
| `wait` | Stop 100 mm before the contacts, within 2 mm, without overshooting that range |
| `hold` | Stay within 2 mm of the start throughout the attempt |

Supply your own sequence of `[left, right]` wheel increments in radians
to `lane.execute`. This first test covers straight approaches, so each pair
must be equal. Negative angles back the robot toward its station. The
reference controller uses the known distance and wheel geometry. Leaving
the checked lane fails the attempt, even if the robot returns.

```sh
printf '[[0, 0], [0, 0]]\n' > hold.json
./roboscenario mobile collect runs/hold --room vacuum_apartment \
  --robot vacuum_robot --goal hold --actions hold.json
./roboscenario mobile replay runs/hold
```

This is a **kinematic check**. RoboScenario checks the swept bounds of
individual parts against the room and assumes the payload stays in place
on its carrier. RoboAssets computes poses from wheel rotation without slip.
These results measure alignment only. They provide no evidence about
motor forces, electrical charging or payload stability.

### Check whether the café load shifts

| Café at the start | After gentle braking | After abrupt braking |
| --- | --- | --- |
| ![A loaded tray robot in the café facing away from its dock](docs/cafe-room.png) | ![The two cups remain near the middle of the tray](docs/cafe-gentle.png) | ![Both cups have shifted toward the rear of the tray](docs/cafe-abrupt.png) |

The loaded café task adds four independent rigid bodies. Two approaches
start from the same full payload state, reach the same dock and peak at
0.871 m/s. One brakes for a second and the other brakes for 60 ms.

```sh
./roboscenario mobile collect runs/cafe --room robot_cafe --tray-hz 100
./roboscenario mobile replay runs/cafe
```

This records a gentle approach, a 10 cm standoff, a stationary trial
and an abrupt approach. All four should pass alignment. The last should
fail with `unstable_payload`. The four trials share one room and one
initial physics state. The CLI accepts `--tray-hz 100` or `--tray-hz 200`.
For supplied wheel sequences, finish at rest and allow time to settle.

The `payload` record in each attempt stores the initial checkpoint and
base accelerations. Each item has a position, rotation and velocity at
the start and after every step. Per-step vertical support impulses are
in N·s. Replay compares every sample on the same numerical runtime.

```python
from roboscenario.asset_room import from_environment
from roboscenario.mobile import lanes
from roboscenario.tray import TrayExperiment

experiment = TrayExperiment(next(lanes(from_environment("robot_cafe"))))
for abrupt in (False, True):
    wheels = experiment.script("dock", abrupt=abrupt)
    trial = experiment.execute("dock", wheels)
    print(trial["alignment_passed"], trial["passed"], trial["failure"])
    for name, item in trial["payload"]["items"].items():
        print(name, round(item["peak_shift_m"] * 1000, 2), "mm")
```

| Braking time | Largest shift at 100 Hz | Largest shift at 200 Hz | Alignment | Loaded task |
| --- | ---: | ---: | --- | --- |
| 1 s | 0.11 mm | 0.05 mm | Pass | Pass |
| 60 ms | 43.2 mm | 45.4 mm | Pass | Fail |

The task allows each item to shift at most 20 mm and tilt at most 5°.
Each must have upward support during the final 50 ms and finish moving
at most 20 mm/s relative to the carrier. These are task settings for
this experiment. Pass `hz=200` to `TrayExperiment` to halve the timestep.

RoboAssets provides the carrier geometry, masses and friction estimates.
The base follows the prescribed straight path. RoboPhysics computes
contact and gravity in a frame translating with the base, applying
`-mass × base_acceleration` to each item. The test isolates the tray and
its load. It leaves out other room contacts, wheel traction and motor
limits. The abrupt brake is a stress test. Its feasibility on a real
robot remains unknown.

### Export synchronized café cameras

The optional `asset-camera` extra builds RoboGraphics with Rust and
requires a supported graphics adapter. Render the recording above with
the following checkout command.

```sh
./roboscenario mobile camera runs/cafe runs/cafe-views
```

The exporter verifies the source recording, then renders a fixed room
camera and a second camera that follows the upper tray. Both are external
views. The four reference trials give 176 paired samples at 10 Hz, including
the initial and final states. Each sample contains two 320 × 200 views.

- `observations/000/00000.npz` contains `rgb`, axial `depth_m` with NaN
  for missing pixels, and wheel increments since the previous image.
  The first image has no previous controls.
- `evaluation/000/00000.npz` stores the matching instance masks. Use these
  for evaluation. Keep them and the source scores outside policy inputs.
- `manifest.json` maps frames to source ticks, commands, camera calibrations,
  hashes and instance names. Camera axes point right, down and forward.

The café images above are frames from the simulated trials, rendered
with [RoboGraphics](https://github.com/RoboGoGoGo/RoboGraphics) from
[RoboAssets](https://github.com/RoboGoGoGo/RoboAssets) models by the
RoboGoGoGo contributors. See [content licensing](LICENSING.md).

## Generate a storage room

![Six storage units, a table and loose objects after two simulated joint commands](docs/asset-room.png)

Run the seeded generator with the optional [RoboAssets](https://github.com/RoboGoGoGo/RoboAssets) package. It builds a 5 × 4 metre room with a doorway, six storage modules, eleven independent joints and a table supporting up to eight free objects. A seed determines the furniture order, finishes, small objects and placement. The generator checks front clearance, support footprints and initial overlaps. The floor is a collision plane and the shell has an open top.

```sh
python -m pip install '.[assets]'
python examples/asset_room.py --seed 12 --open
```

To render, install the optional Rust-backed renderer and Pillow, then choose a new output path.

```sh
python -m pip install 'robographics[demo] @ git+https://github.com/RoboGoGoGo/RoboGraphics.git'
python examples/asset_room.py --seed 12 --open --output storage.png
```

```python
from roboscenario.asset_room import generate

room = generate(42, count=4)
world = room.world(iterations=16)
goal = next(t for t in room.tasks if t.name == "open_bank_drawer_1")
print(goal.description)
assert not goal.success(world)
world.step({world.key(goal.component, "effort"): 25}, steps=80)
assert goal.success(world)
world.reset()
assert not goal.success(world)
```

Opening goals require 80% of joint travel. Lift goals require 10 cm of vertical displacement. Use `generate(42, table_height=0.95)` to change the working height in metres. RoboAssets places each object on the tabletop and the lift threshold follows its starting position. Each reads simulated state and can be checked independently. The example applies efforts directly to fixtures. It does not evaluate robot reach or grasp success. [The layout tests](tests/test_asset_room.py) check 100 seeds, invalid placements and task reset.

### Assemble a room from individual assets

RoboAssets owns each object's dimensions, appearance and mechanism. RoboScenario places complete objects and creates tasks from their joint and body names. Change the fixtures or object pool without editing the room generator.

```python
import roboassets as ra
from roboscenario.asset_room import generate

room = generate(
    42,
    fixtures={"store": ra.sideboard(width=0.70), "linen": ra.dishwasher()},
    item_kinds=("vase", "book", "thermos", "sponge"),
)
world = room.world()
world.step({world.key("store.right_door", "effort"): 12}, steps=160)
assert next(t for t in room.tasks if t.component == "store.right_door").success(world)
```

Use IDs from the [RoboAssets catalog](https://github.com/RoboGoGoGo/RoboAssets/blob/main/docs/catalog.md) directly. Explicit item pools use the catalog finishes. The default pool retains its original color variation.

```python
from roboscenario.asset_room import generate

room = generate(
    7,
    fixtures={"store": "split_locker", "linen": "parts_drawers"},
    item_kinds=("apple", "tea_tin", "honey_jar", "soup_bowl"),
)
assert any(t.component == "store.door_1" for t in room.tasks)
```

Wall slots are `cold`, `bank`, `store`, `trays`, `linen` and `pantry`. A custom fixture can also be an `ra.assemble(...)` result. The generator retains the seed and checks each fixture's swept bounds. Oversized assets can exceed the wall spacing or overlap on the table grid. The default room keeps its original object pool and eleven joints.

### Follow handles and read labels in a camera frame

![Four printed objects on a table after opening the drawer in the background](docs/asset-camera.jpg)

The [camera example](examples/asset_camera.py) simulates a drawer opening, then saves the RGB image, a 16-bit instance mask and JSON with visible text regions and 3D interaction points. Install the camera extra with a Rust toolchain and a supported graphics adapter. Use a new output directory.

```sh
python -m pip install '.[asset-camera]'
python examples/asset_camera.py capture
```

```python
import roboassets as ra
from roboscenario.asset_room import generate

carton = ra.reference("milk_carton", language="fr", texts={"label": "LAIT ENTIER"})
room = generate(42, count=2, item_kinds=(carton,), fixtures={"store": ra.reference("drawer")})
world = room.world()
world.step({world.key("store.drawer_0", "effort"): 25}, steps=100)
print(room.interaction_points(world)["store.handle"])
view = room.visuals(label_resolution=512, background=("item_1",))
view.update(world)
```

Use `view.annotations(frame)` to read visible print regions. Match the returned `instance` to pixels in the mask. An annotation gives the source text of a visible panel even if some letters are occluded. The world positions from `room.interaction_points(world)` include hidden sites and use metres. Background objects keep their physics. Set `label_resolution=0` to omit all printing.

### Test a different grip in the same scene

Keep the blade fixed and change the grip. The drawer target follows the moving tray. Use explicit L1 models to keep compound contact on the tool. Check larger combinations against the available placement space.

```python
import roboassets as ra
from roboscenario.asset_room import generate

for grip in ("palm", "tee", "loop", "raised"):
    tool = ra.load("dough_scraper_" + grip, fidelity="L1")
    room = generate(42, count=1, item_kinds=(tool,), fixtures={"store": "cutlery_feet_pullout"})
    world = room.world()
    world.step({world.key("store.drawer", "effort"): 18}, steps=160)
    points = room.interaction_points(world)
    print(grip, points["item_0.grip"], points["item_0.tip"], points["store.floor"])
```

`ra.designs(component="dough_scraper")` lists all compatible grips. See the [illustrated component catalog](https://github.com/RoboGoGoGo/RoboAssets#swap-a-grip-while-keeping-the-same-working-end).

### Vary one product across sizes

The optional `assets` install includes 5,513 catalog presets from 1,113 base definitions and 2,640 modular assemblies. To test size transfer, keep the seed and placement fixed and change the object in the same table slot. Each size has its own geometry and mass. The generator checks the selected size against the available space.

```python
import roboassets as ra
from roboscenario.asset_room import generate

for entry in ra.search("salad_bowl", family="mixing_bowls"):
    room = generate(
        42, count=1, item_kinds=(entry.name,),
        fixtures={"store": "toy_chest_420mm"},
        detail_near=("item_0", 0.20),
    )
    print(entry.name, room.objects[0].asset.radial.capacity * 1e6, "mL")
```

### Choose detail around a manipulation target

```python
import roboassets as ra
from roboscenario.asset_room import generate

room = generate(
    42, count=3,
    fixtures={"cold": ra.load("refrigerator", fidelity="L2")},
    item_kinds=("cup",),
    detail_near=("item_0", 0.20),
)
world = room.world(fixture_contacts=True)
state = world.step(steps=2)
print(state[world.key("cold.inside", "temperature")])
```

`detail_near` selects eligible cylindrical and multi-part box items by distance in metres from a named item's initial placement. The selected cup has an open interior. Distant items retain fast proxies. Selection happens once when building the room, so contact geometry and center of mass stay fixed throughout an episode. Lift thresholds use the actual initial center of mass. Pass a free `ra.Asset` in `item_kinds` to preserve a specific L0 or L1 model, including fitted mass and friction. Use the dedicated RoboAssets solvers for L3 materials.

To operate an appliance, resolve a [GGG catalog](https://github.com/RoboGoGoGo/RoboAssets/blob/main/docs/ggg.md) entry before building the room. The index distinguishes an adjustable fan from a rigid prop and a fixed-speed device. The selected asset remains usable after closing the catalog. The example turns on a fan, adjusts its dial, and reads airflow in m³/s and target temperature in kelvin.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from roboassets import ggg
from roboscenario.asset_room import generate

with TemporaryDirectory() as tmp:
    dest = Path(tmp) / "catalog"
    ggg.build_catalog(dest, [
        ("home/fan", ggg.recipe(reference="cooling_fan")),
        ("home/filter", ggg.recipe(reference="air_purifier")),
        ("home/prop", ggg.recipe(design="cooling_fan")),
    ])
    with ggg.Catalog(dest) as library:
        key = next(library.search("cool air", interaction="turn"))
        fan = library[key]

room = generate(42, count=1, item_kinds=("custard_flan",), fixtures={"store": fan})
world = room.world()
power = world.key("store.control", "effort")
dial = world.key("store.dial", "effort")
world.step({power: 4, dial: 2}, steps=10)
world.step({power: 0}, steps=80)
state = world.step({dial: 0}, steps=60)
print(state[world.key("store.air", "flow")], state[world.key("store.target", "temperature")])
```

The fan exchanges heat with a modeled target. The flan uses a rigid collider on the table. For an independent deformation simulation, use [RoboAssets material models](https://github.com/RoboGoGoGo/RoboAssets#compress-food-and-lift-clothing). The [appliance guide](https://github.com/RoboGoGoGo/RoboAssets#operate-appliances-and-electronics) also covers burners, push buttons, timers and screw drives.

For a gripper task, enable the paired drive on a wall fixture and give only the nearest fork pin detailed contact. Driving one jaw moves both. The other two pins keep their single collision proxies.

```python
import roboassets as ra
from roboscenario.asset_room import generate

room = generate(
    42, count=3, item_kinds=("fork_pin",),
    fixtures={"store": ra.load("parallel_gripper", fidelity="L2")},
    detail_near=("item_0", 0.20),
)
assert [p.asset.compound for p in room.objects] == [True, False, False]
world = room.world()
state = world.step({world.key("store.left", "effort"): 1.0}, steps=30)
print(state[world.key("store.right", "q")])
```

The fixture starts by the wall and the pins start on the table. Moving a pin into the jaws requires a separate controller. Browse [RoboAssets](https://github.com/RoboGoGoGo/RoboAssets#explore-300-new-task-objects) for other tools, latches, valves and switches.

## Generate robot tasks

### Run shared RoboPhysics scenes

Use Python 3.12 and Git. The base package depends directly on
[RoboPhysics](https://github.com/RoboGoGoGo/RoboPhysics), which installs NumPy.
The collector runs independently of RoboGoGoGo.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install "git+https://github.com/RoboGoGoGo/RoboScenario.git"
python -m roboscenario physics collect runs/push --worlds 16 --camera-lane 1
python -m roboscenario physics replay runs/push
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.
Choose a fresh output directory for each collection. The collector
preserves existing recordings.

The first command after installation runs 16 independent copies of a
sliding robot and a ball. Each copy is called a lane. You get the sensor
trajectory for every lane and synchronized images for lane 1. A default
CPU run produced 25 transitions per lane and one final success.

| Field | How to interpret it |
| --- | --- |
| `steps` | Control intervals per world, excluding the reset observation |
| `worlds` | Number of independent simulations in the batch |
| `camera_lane` | Zero-based index of the world whose images were saved |
| `final_successes` | Lanes inside the goal tolerance at the final sample, or null without an evaluator |
| `verified` | Collection reports false until a separate replay check reports true |

A verified batch can include failed attempts. The replay checks whether
the recorded actions reproduce the observations and scores.

### Import recorded actions

To reuse a control sequence from [RoboPhysics](https://github.com/RoboGoGoGo/RoboPhysics#interactive-3d-viewer),
supply its `actions.json` for the same task and seed. For example, a
gripper recording made with seed 42 needs one control vector per step.
The collector infers the horizon from the JSON length.

```sh
python -m roboscenario physics collect runs/jaws --example gripper --worlds 1 --seed 42 --actions actions.json
python -m roboscenario physics replay runs/jaws
```

### Supply your own actions

To compare controllers, keep the scene fixed and supply an array shaped
`(steps, worlds, controls)`. This example leaves lane 0 idle and applies
2 N to the robot in lane 1 for 12 intervals.

```python
import numpy as np

actions = np.zeros((12, 2, 1))
actions[:, 1, 0] = 2.0
np.save("commands.npy", actions)
```

```sh
python -m roboscenario physics collect runs/commands --example push --worlds 2 --steps 12 --actions commands.npy --camera-lane 1
python -m roboscenario physics replay runs/commands
```

The robot receives commands at 25 Hz. After 0.48 s the first ball is
still at x = 0.095 m. The second reaches x ≈ 0.225 m, inside the target
interval of 0.20 to 0.24 m. The two lanes share the same physical model
and differ in the applied action.

### Read a recording

A completed collection contains `manifest.json` and `trajectory.npz`.
The manifest records the configuration, scene and model identifiers,
seed, device, software versions, action source, camera order, outcomes
and SHA-256 of the trajectory. This example reads the two-lane recording.

```python
import json
from pathlib import Path

import numpy as np

run = Path("runs/commands")
manifest = json.loads((run / "manifest.json").read_text())
x = manifest["environment"]["state_names"].index("ball.0")
with np.load(run / "trajectory.npz", allow_pickle=False) as data:
    print(data["state"][-1, :, x].round(3).tolist())  # [0.095, 0.225]
    print(data["success"][-1].tolist())              # [False, True]
    print(data["camera_0_rgb"].shape)                # (13, 96, 128, 3)
```

For `T` controls in each of `N` worlds, action `i` connects samples `i` and
`i + 1`. The leading observation is the reset state.

| Array | Shape | Contents |
| --- | --- | --- |
| `timestamp` | T+1 | Seconds since reset |
| `state` | (T+1, N, S) | Sensors in manifest order |
| `action` | (T, N, A) | Applied controls in physical units |
| `reward` | (T, N) | Negative absolute target error, zero without a goal |
| `success` | (T, N) | Boolean outcomes when a goal is present |
| `camera_0_rgb` | (T+1, H, W, 3) | RGB bytes from the selected lane |
| `camera_0_depth` | (T+1, H, W) | Optical depth in metres |
| `camera_0_instance` | (T+1, H, W) | Integer labels with background ID zero |

The collector buffers samples on the host. Use `--no-images` for a
numeric-only run. For online control, step `robophysics.tasks.TaskBatch`
directly and choose new actions from the current observations.

### Share a task or run on CUDA

The task JSON from [RoboGoGoGo](https://github.com/RoboGoGoGo/RoboGoGoGo)
also works here. To create a configuration with just the base install,
use the packaged station example. It includes joint sensors, a scale,
motor current, temperature and handle contact.

```python
import json
from pathlib import Path
from robophysics.tasks import example

task = example("station")
Path("station.json").write_text(json.dumps(task, indent=2), encoding="utf-8")
```

```sh
python -m roboscenario physics collect runs/station --config station.json --worlds 64 --steps 12 --camera-lane 1
python -m roboscenario physics replay runs/station
```

On a supported NVIDIA host, install the CUDA extra and select the device
at collection time. Replay on the same device and software stack.

```sh
python -m pip install "roboscenario[physics-cuda] @ git+https://github.com/RoboGoGoGo/RoboScenario.git"
python -m roboscenario physics collect runs/gpu --example push --worlds 512 --device cuda
python -m roboscenario physics replay runs/gpu
```

In the [recorded CPU and CUDA checks](docs/physics.md), a 512-world push
run replayed exactly on an RTX A6000. Across 64 stations for 12 intervals,
all success flags and images from lane 1 agreed across devices. The
largest absolute sensor difference was below 10⁻¹¹ in the respective
channel units. These results apply to the tested scenes and settings.

## Generate vision-language-action data

Use **VLA ZIP** in a passing manipulation trial with RGB and joint efforts.
For a complete catalog run, use a new destination directory.

```sh
make vla ARGS="--output runs/scene-vla"
```

This starts or reuses the workspace, records missing examples, checks the
downloadable observations, commands and replay clocks, and writes a local
index plus one ZIP per task. Use `ARGS="--scene home_kitchen"` to limit a run.
The [recording guide](docs/robot-sensors.md) covers independent simulation
verification and the distinction between tracking and actuation.
See the [VLA collection guide](docs/vla-generation.md) for task selection, quality checks and proposed household experiments.

## Build a curriculum

[Build and score a curriculum](docs/curriculum.md) from a USD Physics scene.
The offline workflow generates candidate transfers and joint motions, records
rejected bindings and proposes new variations from development failures.

For a regression check, replay the same task IDs and seeds with both policy
versions. Record simulator errors explicitly. The report rejects comparisons
with different observed case sets. Check the schedule separately for trials
missing from every version. Keep held-out rooms outside curriculum selection.

### Try the laundry evaluator

Use a prepared laundry stage and a Python environment with NumPy and
OpenUSD. The following offline test uses synthetic observations. It
tests the scoring rules without running a simulator.

```sh
out=runs/curriculum
mkdir -p "$out"
./roboscenario curriculum build runs/usd/laundry/room.usdc \
  --room laundry --split development --robot examples/curriculum/robot.json \
  --seed 17 --level 2 -o "$out/laundry.json"
for case in valid wrong outside held closed timeout error; do
  ./roboscenario curriculum fixture "$out/laundry.json" practice_block "$case" -o "$out/$case.json"
  ./roboscenario curriculum score "$out/laundry.json" "$out/$case.json"
done
./roboscenario curriculum next "$out/laundry.json" \
  --episodes "$out/valid.json" "$out/outside.json" -o "$out/next.json"
```

The valid case opens the washer, releases the requested item inside and
keeps it supported and settled for five samples. Wrong item, outside,
still held, closed access and timeout each score as a failure. The error
fixture produces an invalid trial. The next plan retains the successful
condition and proposes mass variations after the drop outside.

## Recover earlier experiments

The [December 2026 documentation](https://github.com/RoboGoGoGo/RoboScenario/tree/1df2c4c9cc49bb542f69e0b0442953cc75b3a0e3/docs)
preserves the earlier task composer, household room servers, conversion
tools and experiments. To reproduce one, use its matching implementation
in a separate checkout.

```sh
git worktree add --detach ../RoboScenario-archive 1df2c4c9cc49bb542f69e0b0442953cc75b3a0e3
```

Local recordings, generated stages and installed environments stay in
their original directories. Copy the inputs you need to the separate
checkout before running archived scripts.

## Test the collectors

Run `make test` and `make lint` from the checkout. The first run prepares
the development packages in an isolated environment. To check the
physics collector and the scene recording workflow together, run

```sh
make test ARGS="tests/test_physics.py tests/test_scene_trials.py"
```

When [reporting an issue](https://github.com/RoboGoGoGo/RoboScenario/issues),
include the command, seed, solver frequency, package versions, scene
identifier and first mismatched channel or frame. Keep original recordings
intact so a new run can be compared with them.

## Reference and licenses

- [Recordings, controls and replay](docs/physics.md)
- [Curriculum generation and scoring](docs/curriculum.md)
- [Project responsibilities](MISSION.md#what-belongs-in-each-project)
- [Research milestones](docs/roadmap.md)

See [licensing and attribution](LICENSING.md) and [NOTICE](NOTICE).
Third-party assets and frameworks retain their own licenses.
