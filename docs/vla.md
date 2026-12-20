# Record Panda vision, language and action together

For the current scene workspace, see [recording and replay](robot-sensors.md).
This guide covers variable-length Panda paths and the original fixed-length transfers.

Use `make vla VLA_TASK=package` in a RoboScenario checkout, or `make roboscenario/vla VLA_TASK=package`
from the parent repository. This CPU example runs separate instructions
from the same physical start, replays each attempt and records two
calibrated views. It needs the Panda extra. The checkout launcher prepares
it on first use.

![Front and wrist images with the next control and measured outcome](vla-recordings.png)

Run `make run` and open [VLA recordings](http://localhost:8766/vla). The
workspace lists local exports under `runs/workspace/vla/<run>`. Select a
layout and scrub to frame 30. Switch between the first transfer and **Weak
grip**. Both have the same instruction and starting state. Compare the
closing force and the measured lift. Select **Cameras** to see how the
wrist moves relative to the fixed camera. Click an image for its original
RGB frame. A copied frame link works on a host with the same local dataset.

## Generate paths in Python

Run `./roboscenario tasks` to list goal IDs. The [collection guide](vla-generation.md)
shows how to select goals, reserve an ordered instruction and check
whether the same motion passes other instructions.

From a checkout, run the [editable script](../examples/generate_paths.py).

```sh
./roboscenario python examples/generate_paths.py runs/workspace/vla/routes --workers 2
./roboscenario vla audit-paths runs/workspace/vla/routes --workers 2
```

The script checks its own output. Run the second command to verify an
existing recording without importing or executing the original script.
The simulator repeats the saved commands and checks each state, effort,
image, calibration matrix and measurement against the archive.

In the [workspace](http://localhost:8766/vla), select a dataset, layout
and path seed. Open **Path** to compare the measured tool path with
the target above the table and through time. Scrubbing moves the dots
in both plots. **Download commands** saves the full list of actions
as JSON. For the default script's first red-to-blue path you can run
the downloaded file again in Python.

```python
import json
from pathlib import Path
from roboscenario import PandaScene

scene = PandaScene(seed=6200, goal="red-blue")
commands = json.loads(Path("layout-6200-red-blue-p0-actions.json").read_text())
scene.follow(commands)
print(scene.score())
```

Match the original layout, goal and physics settings to reproduce an
attempt. Changing a seed or command gives a new physical experiment.

### Continue from a recorded frame

Use `load_path` with a dataset from `generate_paths` or `scene.save`.
The episode ID and frame are in the workspace URL. This example changes
the grip just before the fingers close.

```python
from roboscenario import load_path

scene, remaining = load_path("runs/workspace/vla/routes",
                             "layout-6200-red-blue-p0", frame=16)
print(scene.instruction, scene.steps)
remaining[remaining[:, 3] > 0, 3] = 0.5
for action in remaining:
    observation = scene.step(action)
print(scene.score())
scene.save("runs/workspace/vla/edited-grip")
```

To start with a frame you can see, pause a Python recording in the
workspace and select **Path → Download Python at frame …**. Run
`./roboscenario python /path/to/download.py` from the checkout. The
script points to the local recording and selected controller. Set
`LIBERO_ASSETS` for mugs and drawers. If your workspace is elsewhere,
edit `workspace` in the script. The script writes nothing by default.

The simulator resets with the stored rig, layout and goal and replays
the first 16 commands. It checks the observations, efforts and physical
states through frame 16 before returning. The first remaining command
is action 16. At the last frame the returned array has zero rows. The
saved attempt includes the original prefix and your new motion.
Editing the returned controls leaves the old recording untouched.

Pass `asset=` for a mug or drawer. Pass `policy="runs/workspace/policies/<run>"`
to continue from a recorded controller's actions on the same dataset.
No controller or model code is required. The returned controls are for
editing demonstrations and inspections. Keep them out of learner inputs.
Held-out layouts and reserved goals retain their exclusions when saving.
Use `audit_paths` to check an entire dataset independently.

### Generate a batch with your own controller

You can also collect directly from a notebook or a Python program.

```python
from roboscenario import generate_paths

def drive(scene, seed):
    if scene.goal == "still":
        scene.hold(steps=40)
        return
    path = scene.sample_path(seed)
    if seed % 3 == 2:
        path[path[:, 3] > 0, 3] = 0.5
    scene.follow(path)

stats = generate_paths("runs/workspace/vla/force-study", seed=8000,
                       train=4, development=1, test=2, paths=3,
                       goals=["red-blue", "green-blue", "still"], program=drive)
print(stats)
```

The program runs from a fresh reset for each attempt. Here the third
path tests a weak grip. Physical failures remain available for review.
The reader excludes them from positive demonstrations. Use `scene.step`
to choose controls online, `scene.move_to` for smooth XYZ waypoints or
`scene.follow` for a precomputed array. A path needs six or more controls
so the scorer can check settling. Mug recordings need 58 controls to
cover the original lift check at frames 42 through 57. A completed interactive run can be
saved separately with `scene.save(folder, split="train")`.

The layout seed advances once per layout, first for train, then development
and finally test. The path seeds start at `path_seed` (default zero) and
advance by `paths` per layout. All transfer instructions on that layout
use the same sequence of path seeds. A hold runs once. Use `views=` to
supply a sequence of camera mounts. The default is front and wrist at
96 × 96 pixels, 25 Hz control and 500 Hz physics.

RoboScenario writes `plan.json` before executing the first command.
`trajectories/` contains time, RGB, joint positions and velocities, tool
position and action. `evaluation/` holds depth, instance masks, camera
poses, executed efforts and physical object states. The resulting
`roboscenario.panda-paths/1` manifest records the actual control count
per attempt. `TrainingSet` and the workspace accept these recordings
alongside the fixed-duration VLA exports. Each attempt has one extra
observation after the final action.

Use a fresh directory or pass `resume=True` with an identical plan.
After an interruption or a Python exception, inspect `progress.json`.
The run becomes visible in the workspace once every attempt has a
physical result. Resume replays completed paths and retries missing or
errored attempts. A script can set `program_id` to identify a version
including any external controller settings. By default the writer records
the callable name and a digest of its source when available. For multiple
workers use a top-level function and guard the call with
`if __name__ == "__main__":`.

### Check whether the sampled routes differ

Run `./roboscenario vla diversity runs/workspace/vla/force-study` or
call `roboscenario.vla.path_diversity(folder)`. This reads the measured
tool positions for successful training movements. It excludes holds,
reserved combinations, other splits and failures. Use `audit_paths` first
to reproduce the simulation and scores.

Each layout and goal has a separate baseline, the first successful
training path in sampling order. Each additional route contributes one
comparison. The report counts exact repeats of any earlier control
sequence in the group. It also reports the peak distance between the
measured tool paths at 101 equal fractions of their respective travel.
For example, adding a pause on an unchanged curve leaves the geometric
separation at zero, even if the command sequences differ. The minimum,
median and maximum are in millimetres. With no comparable pair the
result is `null`. This checks spatial variation. It cannot establish
that the variation improves learning.

## Which project owns the camera?

| Choice | Owner |
| --- | --- |
| Physical lens housing, robot link or socket, and the mount's local position | RoboAssets for authored assets |
| Which views the learner gets, world cameras, lens offsets, field of view, sample rate and synchronization | RoboScenario |
| Joint transforms, dynamics and the native Panda pinhole renderer | RoboPhysics |
| Model preprocessing, fitting and evaluation on reserved cases | RoboPolicy or another learner |

A room may have a fixed sensor mount. A wrist mount follows its parent
link. An external observation camera can change between experiments without
changing the room. Keep the rig fixed across paired commands. A camera
aimed at whichever object the teacher selected would leak the answer.

All three task families use the native RoboPhysics Panda. Its **front**
camera is the original external view. Its **wrist** camera is a virtual
pinhole fixed to `right_hand`, with the eye 82 mm along local X and 35 mm
along local Z. It adds no mass or collision shape. Its 86° vertical field
of view shows the closing fingers. Neither camera tracks a target object.
The orbit camera in the task workspace is only for browsing.

## Generate and verify

The default run makes one training layout, one development layout and one
test layout, starting at seed 9250. Each layout produces four transfers,
one keep-still request and one weak-grip control. Green to orange is
reserved for testing on every layout. Use the **episode split** when
selecting demonstrations. A test command can start on a training layout.

For a balanced example, swap package order and target sides independently
over four layouts per split. From a RoboScenario checkout run

```sh
make vla VLA_TASK=package VLA_WORKERS=4 ARGS="--seed 9400 --train 4 --development 4 --test 4"
```

The command prints two new directories. The source lives in
`runs/vla-source/<run>` and the VLA export in `runs/workspace/vla/<run>`.
For an existing [native Panda collection](../README.md#collect-matched-panda-transfers),
use the individual steps below. Choose a fresh destination. To include
this export in the browser, replace `runs/paired` throughout with
`runs/workspace/vla/paired` and refresh the page.

```sh
./roboscenario vla export runs/choice runs/paired --workers 2
./roboscenario vla audit runs/choice runs/paired --workers 2
./roboscenario vla coverage runs/paired --min-pixels 8
```

Export checks the source schedule, file hashes, dynamics, original camera
frames and physical outcomes before publishing the manifest. A simulation
error or an incomplete collection blocks export. For package trials use
the original `panda collect` command with `--resume` to retry missing or
errored attempts. Audit independently
regenerates the views and compares every exported array and the metadata.
Keep the source files for this check.

### Measured recording check

The seed 9400 run at 128 × 128 produced 72 attempts, 60 successes, 12
failed weak grips and zero simulation errors. Of those, 16 successes
qualified for training, including four keep-still demonstrations.
That gives 1,472 pre-action samples. The remaining successes are reserved.

The visibility check uses instance labels for evaluation only. It counts
a part as visible if at least eight pixels belong to it in a view. The
table covers the 1,104 pre-action frames from the 12 eligible training
transfers. Terminal frames and keep-still episodes are excluded.

| Visible in the same frame | Front | Wrist |
| --- | ---: | ---: |
| Requested package and destination | 1,104 | 1,104 |
| Requested package and both fingers | 923 | 1,104 |

A camera can show a label without resolving a grasp. Test front-only,
wrist-only and paired policies on the same physical splits before drawing
conclusions about learning or transfer.

### Find a gap in the camera view

![Camera directions and the missed finger during a package transfer](vla-cameras.png)

Open **Cameras** on a successful training movement. The bar under each
view compares the requested object and both fingers on the same frame.
Teal means all three labels cover at least eight pixels each. Amber means
one or more labels fall below that threshold. **Next gap** jumps to the
start of the next amber interval and wraps back to the first. In layout
9400, red to blue, the fixed view drops below the threshold for one
finger at frames 57 through 67. The wrist view stays clear.

The bars omit the terminal frame, keep-still requests, controls, failed
attempts and reserved trials. **Copy frame link** preserves the active
tab. **Download camera rig** saves the ordered camera definitions as JSON.
Use that file with `--rig` to reproduce the images or adjust one mount
while keeping the other settings and physical attempts unchanged.

## Use the same cameras on mugs and drawers

If you have local LIBERO assets, set `LIBERO_ASSETS` to the absolute path
of the directory containing `turbosquid_objects` and `articulated_objects`.
Run the same Python controller on each task from the RoboScenario checkout.

```sh
./roboscenario python examples/generate_paths.py --task mug --train 3 --test 3 \
  --asset "$LIBERO_ASSETS/turbosquid_objects" --workers 2
./roboscenario python examples/generate_paths.py --task drawer \
  --asset "$LIBERO_ASSETS/articulated_objects/white_cabinet.xml" --workers 2
```

`PandaScene` and `generate_paths` accept the same `task=` and `asset=`.
Pass `asset=` to `audit_paths` or `--asset` to `vla audit-paths`.
The plan records the hashes of the required files. Replay checks the
hashes before executing controls. The dataset contains no asset paths.

| Task | Goals | What `sample_path` varies |
| --- | --- | --- |
| `transfer` | Four color pairs and `still` | Approach, carry, clearance and grip |
| `sort` | Transfer goals, two lifts, two returns and four ordered pairs | Same variations per grasp, with a raised transit between transfers |
| `mug` | `rim`, `hold` | Approach, clearance, carry and grip on a mesh-specific rim |
| `drawer` | `close`, `hold` | Push duration and lateral approach, with a controlled return |

`scene.reference_path()` gives the original scripted teacher commands.
For mugs the Python API counts layouts across all shapes, cycling by seed.
Set `mesh=` to `porcelain_mug`, `red_coffee_mug` or `white_yellow_mug` to
fix the shape. For drawers it loads the nine fixed box colliders of
the LIBERO cabinet base along with the top slider. A fixed reference
matters because two open drawers can have the same visible position
and different closed positions. Use `cabinet=False` to isolate the slider.

### Original matched control collections

From the parent repository run the following commands.

```sh
make roboscenario/vla VLA_TASK=mug VLA_WORKERS=3 \
  VLA_ASSET="$LIBERO_ASSETS/turbosquid_objects" \
  ARGS="--seed 12406 --train 1 --test 1"
make roboscenario/vla VLA_TASK=drawer VLA_WORKERS=3 \
  VLA_ASSET="$LIBERO_ASSETS/articulated_objects/white_cabinet.xml" \
  ARGS="--seed 11404 --train 2 --test 2"
```

These runs use local collision geometry in RoboPhysics. They do not run
the LIBERO benchmark. Mugs use three collision meshes and a shared red
material. The original drawer collector imports only the moving top
drawer to preserve its recorded scenes. For the original mug collector, one
requested training layout generates one layout **per mesh**. Each split
uses distinct initial states. The same three shapes occur in both splits.

| Recorded trial | Attempts | Successes | Eligible episodes | Training steps |
| --- | ---: | ---: | ---: | ---: |
| Mug transfer, rim and control grasps, hold | 24 | 12 | 6 | 552 |
| Drawer close, overtravel and hold | 12 | 8 | 4 | 368 |

Open **VLA recordings** and switch datasets. In layout 12406 the rim
grasp lifted the mug 73.7 mm. The handle grasp tilted it 90.2° and failed.
In layout 11404 the drawer moved 58.4 mm and stopped 0.9 mm short of zero.
The overtravel attempt reached +10 mm and failed to release. Handle,
weak-grip and overtravel attempts are controls regardless of their outcomes.

At eight pixels per label, both views showed the mug and both fingers on
all 276 eligible movement steps. Across 184 drawer steps the front camera
showed the drawer on 184 and both fingers on 163. The wrist camera showed
the drawer on 78 and both fingers on 184. A wrist view alone loses context
on this setup. Keep-still attempts are excluded from these visibility counts.

For existing [mug](../README.md#collect-and-replay-mug-transfers) or
[drawer](../README.md#collect-and-replay-drawer-interactions) recordings,
pass the original directory or XML as `--asset` to both export and audit.
For example, from a RoboScenario checkout run

```sh
./roboscenario panda-mug "$LIBERO_ASSETS/turbosquid_objects" runs/mugs --workers 3
./roboscenario vla export runs/mugs runs/workspace/vla/mugs \
  --asset "$LIBERO_ASSETS/turbosquid_objects" --workers 3
./roboscenario vla audit runs/mugs runs/workspace/vla/mugs \
  --asset "$LIBERO_ASSETS/turbosquid_objects" --workers 3
```

The training reader and browser need only the exported data. Both tasks
use 96 × 96 images. Use `ARGS="--size 96"` for package collection to match
that resolution when combining tasks. Each task retains its own split and
outcome checks. Exporting a depth-enabled source still keeps depth outside
the RGB training inputs.

## Read training samples

```python
from roboscenario.vla import training_samples

stream = training_samples("runs/paired", chunk_size=16, views=["front", "wrist"])
sample = next(stream)
inputs = sample["inputs"]
print(inputs["instruction"], inputs["rgb"]["wrist"].shape)
print(inputs["q"].shape, inputs["v"].shape, inputs["tcp"].shape)
print(sample["action"].shape, sample["action_mask"].sum())
```

The reader checks the schedule, calibration and training file hashes.
Only successful, non-control training episodes contribute. Each sample
contains the current RGB images, nine joint positions, nine velocities,
the three-dimensional tool center point and the instruction. The first
seven joints are angular and the two fingers are linear. State and action
samples are float32. RGB stays uint8.

At 25 Hz, observation `t` precedes action `t`. The next observation follows
40 ms later. Actions contain **absolute world XYZ targets in metres and
signed closing force in newtons per finger**. Positive closes the gripper.
These are native Panda commands. A learner configured for joint torques or
end-effector deltas needs an explicit controller adapter.

A sample starts an action chunk at `t`. Exclude false entries of
`action_mask` from the loss. Padding uses zeros and never crosses an
episode boundary. The terminal observation has no action label.

| File | Contents |
| --- | --- |
| `manifest.json` | Schedule, instruction, control flag, splits, measured outcomes, source and start hashes, camera calibration and units |
| `trajectories/<episode>.npz` | `rgb` in time × view × height × width × 3 order, `time`, `q`, `v` and `tcp` for 93 observations, `action` for 92 intervals |
| `evaluation/<episode>.npz` | Axial `depth_m`, `instance` and `camera_to_world_cv` for every observation and view |

Camera coordinates are right, down, forward with integer pixel centers.
The 4 × 4 matrix maps metric camera coordinates into world coordinates.
Depth and instance zero denote background. Teacher geometry, masks, forces,
outcomes, camera poses and future observations stay outside learner inputs.

### Train on multiple tasks

Use the same resolution and camera mounts across collections. Run
`./roboscenario vla mix` on their export directories to check every eligible
trajectory and print the manifest hashes and exact training membership.
This check needs neither the original meshes nor the evaluation files.
For example, with 96 × 96 collections in the following directories, run

```sh
./roboscenario vla mix runs/packages runs/mugs runs/drawers --views front wrist
```

```python
from roboscenario.vla import TrainingSet

data = TrainingSet(["runs/packages", "runs/mugs", "runs/drawers"], views=["front", "wrist"])
print(data.summary()["training_steps"])
first = data[0]
print(first["inputs"]["rgb"]["front"].shape, first["action"].shape)
sample = next(data.samples(chunk_size=16))
```

Each index loads one successful demonstration with one pre-action
observation per command. Use the actual sequence length for Python paths. For a causal policy use `samples()`, or slice the inputs up
to the current step before predicting. Keep the full sequence for action
targets. The training set checks all splits for duplicate layouts, repeated
starts and conflicting reserved goals before yielding any samples. This
also prevents counting two camera exports of one physical trial twice.
The `sort` and `transfer` profiles share the same bench. The reader rejects
a mix with different reservations, since a single transfer held out by one
plan could be a training example or part of a sequence in the other.
Only the selected views have to match, in the supplied order. A checkpoint
can store `data.summary()` to record exactly which demonstrations it saw.

## Test a policy on the same starts

For a worked example, see the [sampled path study](path-study.md).
It fits a controller on the generated trajectories and compares camera
inputs on held-out layouts.

Run a separate simulation for each requested action. This example keeps
the hand still so that only the hold checks should pass. Replace
`hold_factory` with a constructor for your policy. It is called once per
instruction so recurrent state cannot cross resets.

```python
import numpy as np
from roboscenario.panda_rollout import evaluate, replay

def hold_factory():
    return lambda observation: np.r_[observation["tcp"], 0.]

source = "runs/vla-source/packages"
dataset = "runs/workspace/vla/packages"
run = "runs/workspace/policies/hold-packages"
result = evaluate(source, dataset, run, factory=hold_factory, name="Hold",
                  views=["front", "wrist"], split="test")
print(result)
assert result == replay(source, dataset, run, factory=hold_factory)
```

Use your collection and export directories. Supply the same `asset=`
as for export on mug and drawer trials. The policy sees fresh copies of
the instruction, selected RGB frames, `q`, `v` and `tcp` at each query.
Return one control or a chunk with shape `[steps, 4]`. With
`replan_every=8` the simulator executes the first eight controls and
asks again. With `replan_every=92` it executes up to 92 controls before asking again.
Pass the model file's `checkpoint_sha256` to identify a particular fit.
Use a picklable factory and a main guard for `workers` greater than one.

The requested split must match both the layout and command. Test scores
therefore exclude reserved combinations on familiar layouts. The report
separates familiar movements, reserved combinations and hold requests.
All non-control commands count, even if the original teacher failed. The
evaluator verifies the reset and both camera starts before inference.
It scores the new motion with the same task checks used for collection.
It records inference and simulation errors separately, with no success
credit. The full traces contain privileged evaluation channels and stay
outside the training export.

To verify the recorded actions, states, efforts, all camera streams and
measurements without loading model code, use
`./roboscenario vla replay-policy SOURCE DATASET RUN`. Pass `--asset`
for LIBERO geometry. This verifies execution. The Python `factory=`
option also checks that policy inference reproduces those actions.

For a self-contained Python path dataset the source argument goes
away. Use `evaluate(dataset, run, factory=hold_factory, name="Hold")`,
`replay(dataset, run)` or `./roboscenario vla replay-policy DATASET RUN`.
The evaluator tests each distinct layout and instruction once, even
if the controller collected many paths for it. It runs 200 controls for
ordered sorts and 92 for other goals, at 25 Hz independently of each
teacher's duration. This avoids revealing
the teacher's stopping time. The first sampled path identifies the
common reset. No demonstration controls enter the policy.

For a comparison without image input, pass `views=[]` to `evaluate`.
The policy receives an empty RGB dictionary plus the instruction and
robot state. The trace retains all cameras for inspection and replay.

Open **VLA recordings** at `/vla` to compare controllers. Put each run in
`runs/workspace/policies/<name>` and its dataset in `runs/workspace/vla/<dataset>`.
The **Controller** menu lists runs matching the dataset digest and reset
identities. Pick a test layout, pause and switch between **Recorded paths**
and a policy. The viewer keeps the instruction and frame when available.
If you start from a training layout it selects a layout the policy ran.
Check the layout and start ID before comparing. The summary reports the
images given to the policy, even if more cameras recorded the trial.
Errors count toward the total and have no playable trace. **Copy frame link**
includes the policy run. **Path** downloads that controller's commands.

## Try another placement

Use `make vla VLA_TASK=package VLA_RIG=/absolute/path/to/views.json` for a fresh collection.
Pass `--rig views.json` to `./roboscenario vla export` to render different
cameras from the same recorded states. The file is an ordered list.
This example keeps the wrist and moves the external camera to one side.

```json
[
  {"name":"side","parent":"world","eye_m":[0.69,-0.32,0.88],"target_m":[0.315,0,0.36],"up":[0,0,1],"fovy_deg":45},
  {"name":"wrist","parent":"right_hand","eye_m":[0.082,0,0.035],"target_m":[0,0,0.132],"up":[-1,0,0],"fovy_deg":86}
]
```

A parent is `world` or a Panda link. The eye, look-at point and up vector
are all local to that frame. The default near plane is 5 mm. Compare
visibility on training cases before using held-out results. Changing
views reuses the same physical attempts and does not add new demonstrations.

For RoboAssets joint trees, use the authored site position and the axes of
the moving part. The example below chooses a virtual optical direction in
that frame. The site's position alone cannot specify lens direction or roll.

```python
from roboassets import robots
from roboscenario.camera_rig import View, asset_site_pose, camera_pose

robot = robots.load_robot("rg_mobile_duo")
view = View("wrist", "left_wrist_camera", (0, 0, 0), (0, -1, 0), (0, 0, 1), 75)
parent = asset_site_pose(robot, view.parent, positions=robot.poses["inspect"])
camera = view.camera(128, parent)
print(camera_pose(camera))
```

Pass the robot's world transform as `root=` when it is placed in a room.
This helper resolves the mount. The VLA exporter currently supports
native Panda package, mug and drawer trials.
