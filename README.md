# RoboScenario

## Project target

**Turn a scene and a robot into tasks you can run, score and replay.**
[RoboAssets](https://github.com/RoboGoGoGo/RoboAssets) supplies reusable
objects, mechanisms and room layouts. RoboScenario arranges the scene,
pairs it with a supported robot and defines what counts as success.
The same scene can support many instructions and starting states.

In the example below, a scripted Panda arm tries different commands from
the same recorded start in [RoboPhysics](https://github.com/RoboGoGoGo/RoboPhysics).

![Three simulated attempts from the same starting state. Red goes to blue, green goes to orange, and a weak grip misses the transfer.](docs/matched-trials.gif)

*One layout, three independent attempts.* The first two commands select
different packages and destinations. In the third, a weaker grip leaves
the red package on the table. These views were rendered from the recorded
robot and package poses for layout 9250. The training images are 96 × 96.
[Reproduce all 48 attempts across eight layouts](#one-layout-six-attempts).

[Quickstart](#run-shared-robophysics-scenes) · [Custom controls](#supply-your-own-actions) · [Recordings](#read-a-recording) · [Panda](#collect-matched-panda-transfers) · [Mugs](#collect-and-replay-mug-transfers) · [Drawers](#collect-and-replay-drawer-interactions) · [Curriculum](#build-a-curriculum) · [Isaac Sim](#start-on-the-gpu-server)

## How RoboScenario manages tasks

An **asset** defines how a drawer can move. A **scenario** places the
cabinet, robot and cameras. A **task** says which drawer to open and
how far. An **episode** records one attempt at that task.

| Step | What RoboScenario does | Example |
| --- | --- | --- |
| Build the scene | Reuse a furnished layout or place objects and check support | [Load an apartment](#use-a-furnished-room) or [generate a storage room](#generate-a-storage-room) |
| Define the task | Give a specific part a named goal and a measurable success rule | `open_bank_drawer_1` passes at 80% of that drawer's travel |
| Set up attempts | Choose a supported robot, controller and camera, then restore the starting state for each command | Ask the [Panda](#one-layout-six-attempts) to move red to blue, move green to orange or keep still |
| Record and score | Save observations and actions. Check the physical outcome independently of the controller | A weak grip leaves the package on the table. Keep the failure for diagnosis |
| Plan practice | Use development failures to propose variations and keep test cases separate | [Vary item mass after a drop](#try-the-laundry-evaluator) or [reserve a package and target pairing](#reserve-layouts-and-objectdestination-pairs) |

These examples use separate workflows. The storage room test moves joints
directly. The Panda collector runs a robot in a prepared scene. A new asset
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
| Collect matched RGB, depth, joint and contact trajectories | Panda package transfers | `panda` extra, CPU and built-in robot |
| Change the geometry or grasp strategy | Mug and drawer experiments | `panda` extra and local LIBERO assets |
| Generate and score candidate exercises | USD laundry curriculum | OpenUSD, NumPy and a prepared stage |
| Explore a household room interactively | Isaac Sim and WebRTC | Prepared USD assets and a compatible GPU host |

The first three routes run on a CPU without a graphics driver, an external
simulator, room downloads or a trained model.

## Use a furnished room

RoboAssets supplies the default layout. RoboScenario keeps every placement
and proposes tasks for individual instances. List the layouts, inspect a
room and test one drawer from a checkout.

```sh
python -m pip install -e '.[assets]'
roboscenario room
roboscenario room studio_apartment --payload-kg 0.5
roboscenario room studio_apartment --probe night_drawers.drawer_0_1 --effort 20
roboscenario room studio_lounge --probe low_credenza.drawer_0_1 --effort 20
```

By default, each joint gets a goal of 80% travel. A payload limit adds
10 cm lift goals for free objects within the limit. For the apartment,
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

### Collect a 3D viewer run

Choose `door`, `drawer` or `gripper` for a contact task. Open the gripper
demo, select **Save actions** and place the downloaded `actions.json` in
your working directory. Close the server with Ctrl+C. Run the collector
on that action sequence with the same scene and seed.

```sh
python -m robophysics.viewer gripper --seed 42
python -m roboscenario physics collect runs/jaws --example gripper --worlds 1 --seed 42 --actions actions.json
python -m roboscenario physics replay runs/jaws
```

The viewer records one control vector per step. The collector infers the
horizon from the JSON length. The original demo brings the pads to about
2 N each. A zero drive leaves them open.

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

## Collect from a source checkout

Use a checkout for the following collectors and experiment scripts.
The `panda` extra adds compiled CPU kernels. Allow time for compilation
on the first run. The optional `app` extra enables browser integrations.

```sh
git clone https://github.com/RoboGoGoGo/RoboScenario.git
cd RoboScenario
python -m pip install -e '.[panda]'
```

### One layout, six attempts

The animation at the top comes from this two-package collection.
A balanced set of four layouts per split swaps both package order
and target order. Set the physical train and test split before looking
at the outcomes.

```sh
export OPENBLAS_NUM_THREADS=1
roboscenario panda collect runs/choice --two-packages --compliant-pads --seed 9250 --train 4 --test 4 --size 96 --workers 4
roboscenario panda audit runs/choice --replay --replay-workers 4
```

Each layout has four object and destination pairs, one keep-still
instruction and a weak-grip control. The teacher uses privileged geometry.
The simulator scores actual motion, contact, release and settling.

| Recorded result for seed 9250 | Training layouts | Reserved layouts |
| --- | ---: | ---: |
| Successful transfers | 16 / 16 | 16 / 16 |
| Successful keep-still trials | 4 / 4 | 4 / 4 |
| Weak grips that failed to transfer | 4 / 4 | 4 / 4 |
| Eligible demonstrations for fitting | 20 | 0 |

The 48 recordings included eight failures and zero simulation errors.
On layout 9250 the red-to-blue attempt lifted the payload by 79.8 mm.
The weak grip lifted it by 0 mm. All six episodes shared one recorded
start hash. Verify the pairing before treating a collection as matched.

```python
import json
from pathlib import Path

manifest = json.loads(Path("runs/choice/manifest.json").read_text())
rows = list(manifest["episodes"].values())
matched = [row for row in rows if row["case"] == "layout-9250"]
assert len(matched) == 6 and len({row["start"] for row in matched}) == 1
eligible = [row for row in rows if row["split"] == "train"
            and row["status"] == "success" and not row["control"]]
print(len(eligible))  # 20
```

Use the RGB frame and instruction for the visual baseline. Keep simulator
poses, instance labels, contact measurements and teacher metadata out of
its inputs. [RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy) fits a
trajectory policy to these demonstrations and evaluates it against a
per-instruction baseline on the reserved layouts.

### Reserve layouts and object–destination pairs

Use a development split to decide what to practice before measuring performance
on fresh layouts. To test an unseen combination, reserve a transfer such as
green to orange across every layout.

```sh
roboscenario panda collect runs/split --two-packages --compliant-pads --size 96 \
  --seed 18000 --train 1 --development 1 --test 1 --reserve-goal green-orange --workers 4
roboscenario panda audit runs/split --replay --replay-workers 4
```

The example schedules 18 separate attempts. The simulator resets once per
attempt. Layout 18000 is for training, 18001 for development and 18002 for
testing. The reserved pair always has episode split `test`, including on the
first two layouts. Use the **episode split** to filter demonstrations and
feedback. Use the **layout split** to distinguish a new pairing on a familiar
layout from a pairing on a new layout. Keep weak controls and failed attempts
out of imitation data. Score policy attempts separately from the teacher.

Withholding a pair requires a learner that supports
unseen combinations. The standard all-command training recipe above expects
demonstrations for every command. For larger studies, multiples of four
layouts per split balance left/right placement. Set both options before
collection and keep them unchanged on resume.

### Collect matched Panda transfers

Use Python 3.12. RoboPhysics provides the built-in arm, CPU dynamics and
camera. This path requires no GPU, display or external simulator.

```sh
python -m pip install -e '.[panda]'
roboscenario panda collect runs/transfers --train 8 --test 3 --seed 42
roboscenario panda audit runs/transfers --replay
```

Each layout samples the package position, width, mass, friction and two
destinations. The target colors exchange sides on alternating seeds.
The camera excludes simulator tracking markers. The robot starts above
the table with open fingers. It executes
two separate placements, a keep-still command and a weak-grip control from
the same recorded initial state. Markers indicate drop zones. Each trial gets its own
verdict from the observed lift, contacts, release and settled pose. A teacher
uses privileged start and goal geometry to issue Cartesian targets and
closing forces. Contact dynamics determine whether the transfer succeeds.

The collector writes `manifest.json` before execution and updates it after
each attempt. Use the same command with `--resume` to recover interrupted
work. The audit checks file hashes, timing, matched physical and camera
starts, physical splits and verdicts. Replay also compares every recorded
state and effort with a fresh dynamics run. For native recordings it
regenerates every RGB, axial depth and instance image and requires an
exact match. Legacy RGB-only datasets retain dynamics replay. Start a
new directory to collect with the native camera.
Use `--replay --replay-workers 4` to split the verified archives across
four independent CPU processes. Each worker runs complete trajectories
and checks every channel. Set `OPENBLAS_NUM_THREADS=1` to avoid
competing linear algebra thread pools.

To parallelize collection, use `--workers 4`. Each worker owns its robot
state and camera. Workers write separate archives and the parent
updates the manifest in schedule order. The default is one worker. Worker counts can
change on resume. The audit requires identical initial RGB and physical
state hashes across all commands for each layout.

Use `--compliant-pads` during collection for a per-contact normal spring
of 40,000 N/m and damping of 20 N s/m. The manifest stores both values in
`pad_compliance`. Audits and policy rollouts read them from the manifest.
Specify the same option when resuming. Omitting it keeps rigid contact.
These values model pad deformation and require physical calibration.
Use `--finite-pads` instead to combine the same springs with 2 mm radius
friction disks at each probe. Sliding and twist share one friction bound.
The manifest records the radius and prevents mixing contact models on resume.

Use `--link-collisions` to include arm, wrist and finger housing contacts
and a finite workbench. Each frame records `link_loads` with 17 rows in
model order and four normal load channels in N for payloads, fixtures,
the plane and self contact. The bench has instance ID 1000. The score
rejects 0.05 N or more of unintended structural, non-pad or self load in
any control interval. The audit binds these settings and checks replay.

Each NPZ contains 93 RGB, depth, instance and robot observations aligned with 92
actions at 25 Hz. Each action drives 20 solver steps at 500 Hz by default.
Use `--physics-hz 1000` or `--physics-hz 2000` for 40 or 80 steps per
action. The manifest binds the timestep and substep count to the dataset.
Replay uses the recorded rate. `effort` contains the nine applied joint
commands at each substep. Only successful, non-control training
episodes qualify for imitation. The manifest records camera intrinsics
and pose. Depth is float32 in metres along the optical axis. Instance IDs
are uint16 with 1 for table, 2 and 3 for blue and orange, 10 and 11 for
red and green, and 100 plus the link index for robot surfaces. Zero is
background in both channels. Keep labels, `object`, `rotation`, `velocity`,
`angular_momentum`, contact forces and privileged scene metadata out of
learner inputs. Retain test layouts for fresh evaluation.

For object selection, add `--two-packages` to `collect` and use a fresh
directory. Each group of four seeds covers both orders of the red and
green packages and both orders of the blue and orange targets. Each start
has four transfers, keep-still and a weak red-to-blue grip. Both packages
are dynamic. An otherwise successful transfer fails if the other package
moves 1 mm, rotates 2 degrees or receives 0.05 N of pad or package contact
averaged over any control interval. The same limits apply to both packages
for keep-still. Motion is measured at 25 Hz.

The additional `body_*` arrays contain privileged traces for red at index
zero and green at index one. Force channels are left finger, right finger,
table and other package. The original single-object fields describe red.
The audit checks both objects and replays their trajectories with `--replay`.

### Collect and replay mug transfers

Use the local LIBERO `turbosquid_objects` directory. The collector reads
the collision OBJ files for porcelain, red coffee and white/yellow mugs.
The CPU renderer uses these same meshes and colors each payload red.

```sh
python -m pip install -e '.[panda]'
python -m roboscenario.panda_mug path/to/turbosquid_objects runs/mugs --train 1 --test 1 --workers 4
python -m roboscenario.panda_mug path/to/turbosquid_objects runs/mugs --train 1 --test 1 --workers 4 --verify
```

Counts are per mesh. Each draw varies position, mass and friction.
Four attempts start from identical joint, object and sensor states.
The teacher uses annotated rim or handle grasp points. A weak grip
repeats the rim approach. A separate instruction asks the arm to stay
still. Only the robot actuators can move the payload. The transfer
requires a sustained lift, contact with both fingers, a 90 mm move
along positive Y, less than 20 mm placement error, limited tilt and
a stable upright release. Archives retain failures and controls.
Use only the declared learner input channels for inference.

With seed 12000 and the counts above, the rim transfers and holds
each succeeded on six layouts. The handle and weak attempts all
failed. Repeating at 1000 Hz in a fresh directory preserved the
24 verdicts. Rim placement error changed by up to 1.28 mm. Handle
failures were sensitive to timestep, with differences up to 83.1 mm.
These are simulated outcomes for known geometry and scripted commands.

### Collect and replay drawer interactions

Use Python 3.12 and a local LIBERO white cabinet asset. The collector
imports the top drawer only. The surrounding cabinet is omitted. Each
layout varies the drawer pose and travel remaining before closure.

```sh
python -m pip install -e '.[panda]'
python -m roboscenario.panda_drawer path/to/white_cabinet.xml runs/drawers --workers 4
python -m roboscenario.panda_drawer path/to/white_cabinet.xml runs/drawers --workers 4 --verify
```

Each start produces three independent episodes. A teacher uses the
fixture origin and initial tool position to push and withdraw. The
other attempts hold still or push beyond the intended position.
The drawer moves through physical contact alone. The score checks
travel, final position, release, payload disturbance and peak 40 ms
mean contact load. The 25 N selection threshold is specific to this
simulation. It has no hardware safety interpretation.

The manifest declares the learner channels and reserved split. Keep
control episodes, failures and errors separate from positive training
examples. Replay checks initial states, archive hashes, sensor frames,
controls, joint states, loads and verdicts. Use a fresh output directory
and `--hz 1000` to check timestep sensitivity.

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
tests the scoring rules without requiring a live Isaac Sim session.

```sh
export PYTHON=runs/usd-build/bin/python
out=runs/curriculum
mkdir -p "$out"
./roboscenario curriculum build runs/isaac/laundry/room.usdc \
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

## Current implementation

The room viewer is a separate workflow from the data collectors above.
It requires generated assets outside Git. Check [assets and recovery](#assets-and-recovery)
before installing the GPU runtime.

The checkout targets NVIDIA Isaac Sim 6.0.1. One server process opens
a USD room and streams the Isaac viewport over WebRTC. Choose the living room,
bedroom or laundry, each with or without the mobile manipulator.

## Start on the GPU server

For Linux x86-64 servers with limited system disk space, use NVIDIA’s
[standalone release](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/download.html).
After accepting the [NVIDIA terms](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/common/NVIDIA_Omniverse_License_Agreement.html),
run from the RoboScenario checkout.

```sh
ISAAC_RUNTIME=standalone ACCEPT_EULA=Y make foreground
```

This downloads the official ZIP into `~/.local/share/roboscenario`, verifies
NVIDIA’s published checksum, extracts it there and starts WebRTC streaming.
Rerun to resume an interrupted download. Ctrl+C stops the foreground process.
For a background service, export `ISAAC_RUNTIME=standalone` and use
`make run` and `make stop` with a user systemd session.
Use `ISAAC_HOME` for an existing installation. Keep streaming ports private.
The standalone launcher advertises the configured IP to WebRTC. Configure the
host firewall separately to restrict incoming connections.

### Docker option

For Ubuntu hosts using Docker with native CDI, run `bash isaac/setup-gpu.sh`
from this module if the NVIDIA Container Toolkit is missing. This uses sudo
for package installation and CDI refresh. It tests the cached image without
downloading another image or restarting Docker.

The default Docker mode requires space on the container storage volume and
NVIDIA Container Toolkit. From the module directory, review the
[NVIDIA terms](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/common/NVIDIA_Omniverse_License_Agreement.html)
and [container instructions](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/install_container.html).
Only set `ACCEPT_EULA=Y` if you accept those terms.

```sh
make setup
make check
ACCEPT_EULA=Y make run ROOM=living-room
docker logs -f roboscenario-isaac
```

Docker background launches also start the [NVIDIA web viewer](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/install_container.html).
Open http://127.0.0.1:8766 in Chrome or Edge on the server. The first launch
builds a separate viewer image from NVIDIA’s versioned Dockerfile and requires
internet access. With Isaac already running, use `make web` in this module to
attach the viewer. Use `make web-stop` to stop only the viewer or `WEB=0`
to skip it on launch. The viewer uses the same IP as the Isaac container.
For another computer, launch Isaac with `ISAAC_STREAM_IP` set to the server's
trusted LAN IPv4 address and use the printed URL. Keep HTTP and streaming
ports private. The browser shows the Isaac viewport and its room controls.

For an offline preview with the archived render folders present, run
`python3 isaac/preview.py` and open `runs/room-preview.html` locally.

Alternatively, connect the [Isaac Sim WebRTC client](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/manual_livestream_clients.html)
to 127.0.0.1 on the server. For a client on a trusted LAN, pass
`ISAAC_STREAM_IP=<server-LAN-address>` to `make run`. Isaac uses Docker host networking for WebRTC.
The advertised IP does not restrict listening interfaces. Limit TCP 49100 and
UDP 47998 to trusted clients with the host firewall. The viewer publishes HTTP
on the advertised address. Forwarding only port 8766 over SSH or VS Code
loads the page but leaves the signaling and media connections unavailable.
Use a trusted LAN or VPN and open only one viewer tab. After upgrading from
bridge networking, recreate the containers with `make stop` followed by
`ACCEPT_EULA=Y make run`. The launcher waits up to five minutes for a startup
message before launching the viewer. For a longer first load, check
`docker logs -f roboscenario-isaac` and retry `make web` once loaded.
Use `make foreground` for attached logs and `make stop` to stop the container.
Stop the archived app first if it still occupies port 8766.

Choose a room in the RoboScenario panel, select a camera, then use the joint
sliders. Targets are relative to the saved pose. Use `ROOM=bedroom-robot` or
`ROOM=laundry-robot` to start in those rooms with the rover.

## Migration status

The six local stages in `runs/isaac/` passed OpenUSD 26.8 checks for source
identity, geometry transforms, camera positions, physics descriptors, joint
alignment, mesh indices and asset references. Isaac Sim startup, rendering,
streaming, collisions, manipulation and performance still need a GPU host test.
The launcher requests GPU PhysX. No other simulator runs alongside it.

Cloth and the phone cord retain their initial visual shapes only. Rigid contacts
use USD shapes and convex hulls. Materials, lighting and drives are approximations.
Appliance interlocks, powered drums, autonomous robot controllers and the old
object action menus have not been ported. Do not use these stages as equivalent
research fixtures without testing them.

## Assets and recovery

The generated USD stages and textures stay outside Git. Copy the whole
`runs/isaac/` directory when moving the checkout. On the prepared source
workstation, `make isaac-build` regenerates the stages with the existing
MuJoCo environments and assets once. `make isaac-validate` reruns the offline
checks against the local snapshots. Neither builder is needed to stream rooms.

The prior source is tagged `archive/2026-12-12/pre-isaac-sim`. To see its
instructions, run `git show archive/2026-12-12/pre-isaac-sim:README.md`.
During migration, `make stop` checks the previous managed server on port 8766
first. A verified previous server can be stopped without Docker. If it is
already gone, the command checks this checkout’s Isaac container. Existing recordings, batch commands
and source assets remain available for reproducibility.

## Test the collectors

Run the focused checks from a checkout with the Panda extra installed.

```sh
python -m pip install pytest
python -m pytest -q tests/test_physics.py tests/test_panda_physics.py
```

When [reporting an issue](https://github.com/RoboGoGoGo/RoboScenario/issues),
include the command, seed, solver frequency, package versions, scene
identifier and first mismatched channel or frame. Keep original recordings
intact so a new run can be compared with them.

## Details and licenses

- [Scene and asset packs](docs/native-scene-packs.md)
- [Robot tasks and results](docs/robot-household-tasks.md)
- [Asset sources](docs/asset-integrations.md) and [NOTICE](NOTICE)
- [ManiSkill teachers](docs/maniskill-teachers.md)
- [Scene-system design proposal](docs/scene-system-redesign.md)
- [Research review](docs/review.md)

Code and documentation use [Apache-2.0](LICENSE). Third-party assets and frameworks retain
their own licenses.
