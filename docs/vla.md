# Record Panda vision, language and action together

Use `make vla` in a RoboScenario checkout, or `make roboscenario/vla`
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

The current transfer task uses the native RoboPhysics Panda. Its **front**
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
make vla VLA_WORKERS=4 ARGS="--seed 9400 --train 4 --development 4 --test 4"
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
frames and physical outcomes before rendering. A simulation error or an
incomplete collection blocks export. Use the original `panda collect` command
with `--resume` to retry missing or errored attempts. Audit independently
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

## Try another placement

Pass `--rig views.json` to export a different set of cameras from the same
recorded states. The file is an ordered list. This example keeps the wrist
and moves the external camera to one side.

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
This helper resolves the mount. The VLA exporter currently executes
the native Panda transfer task family only.
