# Collect kitchen demonstrations

Prepare a sequence offline from the checkout. The read-only
[workspace](../README.md#open-the-task-workspace) lists completed recordings.

```sh
make vla ARGS="--seed 102 --output runs/pairs"
make vla ARGS="--task lift --object pot_lid --seed 2000 --output runs/pairs"
make vla ARGS="--task put --seed 200 --output runs/pairs"
make vla ARGS="--task uncover_pot --seed 1640 --output runs/pairs"
make vla ARGS="--task place_lid --seed 1905 --output runs/pairs"
make vla ARGS="--task place_lid_on_counter --seed 2105 --output runs/pairs"
make vla ARGS="--task replace_lid --seed 2200 --rounds 1 --output runs/pairs"
make vla ARGS="--task put_tomato_in_bowl --seed 2300 --rounds 1 --output runs/pairs"
make vla ARGS="--task put_mug_in_sink --seed 2400 --rounds 1 --output runs/pairs"
make vla ARGS="--task put_utensil_in_drawer --seed 2503 --rounds 1 --output runs/pairs"
make vla ARGS="--task put_plate_in_dishwasher --seed 2600 --rounds 1 --output runs/pairs"
make vla ARGS="--task put_bottle_in_fridge --seed 2700 --rounds 1 --output runs/pairs"
make vla ARGS="--task open --seed 690 --output runs/pairs"
make vla ARGS="--task close --seed 813 --output runs/pairs"
make vla ARGS="--task open_cabinet --seed 1100 --output runs/pairs"
make vla ARGS="--task close_cabinet --seed 1130 --output runs/pairs"
make vla ARGS="--task open_microwave --seed 1300 --output runs/pairs"
make vla ARGS="--task close_microwave --seed 1310 --output runs/pairs"
make vla ARGS="--task open_dishwasher --seed 1410 --output runs/pairs"
make vla ARGS="--task close_dishwasher --seed 1420 --output runs/pairs"
make vla ARGS="--task open_oven --seed 1440 --output runs/pairs"
make vla ARGS="--task close_oven --seed 1450 --output runs/pairs"
```

The default batch has three recordings. The [arm-only placements](kitchen.md#arm-only-placements)
above use one reviewed seed each. For these tasks and bare counter placements,
the collector can skip layouts without a suitable work area, allowing up to
one kitchen cycle per requested recording.
The collector skips repeats until it has used every compatible kitchen
template, target and size in its respective cycle. Cold storage uses
generous and grand layouts. For a single trial, pass `--rounds 1`.
With `--object`, the collector keeps that target and varies the layout and
size. Use `--task lift --object pot_lid` for straight lid lifts and
`--task place_lid_on_counter` to set a lid down on the bare worktop. The default
lift shuffle keeps the original six-object sequence for reproducible replays.

### Extended lifts

Use `./roboscenario tasks --json` to find lift targets with `scope` set to
`extended`. Select one by its RoboAssets ID. The last column gives a tested
starting seed for a single recording.

| Object | Catalog ID | Seed |
| --- | --- | ---: |
| Small spoon | `robocasa_lightwheel_wooden_spoon_woodenspoon003` | 342 |
| Cinnamon jar | `robocasa_lightwheel_cinnamon_cinnamon004` | 342 |
| Cinnamon jar | `robocasa_lightwheel_cinnamon_cinnamon012` | 346 |
| Turmeric jar | `robocasa_lightwheel_turmeric_turmeric010` | 344 |
| Paprika jar | `robocasa_lightwheel_paprika_paprika002` | 346 |
| Drinking glass | `robocasa_lightwheel_glass_cup_glasscup023` | 345 |
| Juice container | `robocasa_lightwheel_juice_juice006` | 344 |
| Mustard bottle | `robocasa_lightwheel_mustard_mustard006` | 345 |

```sh
make vla ARGS="--task lift --object robocasa_lightwheel_juice_juice006 --seed 344 --rounds 1 --output runs/pairs"
```

The spoon uses the shared RoboAssets pack and a 12-section contact model
for the handle and bowl. The seven containers use the [local RoboCasa
import](../README.md#add-an-extended-model-to-a-kitchen) and box contacts.
All eight use textured meshes and estimated masses. The recording and VLA
manifest retain the model ID, file hashes, contact description and source
under `design.extended_model`. These models are credited to Lightwheel AI
via RoboCasa365 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Keep that credit and disclose modifications when sharing. Check the
individual source notice for other Extended models.

### Review recordings

Review the motion before including a new task in training. Verify that the
fixture belongs in the scene, the gripper touches the intended surface and
the result is visible from a policy camera. A successful simulator score
alone cannot establish those properties.

Each round prints a JSON summary with the actual seed, recipe, object,
supporting cabinet, pickup or handle coordinates in meters, recording ID, outcome
and VLA eligibility. Put recordings also include the destination. Drawer closing recordings include the
initial slide extension in `initial_opening_m`. These
setup fields travel with the VLA manifest. Use the **Failed** filter to
review unsuccessful attempts.

Each recording lives in `runs/workspace/pickups/episodes/<id>`. With
`--output`, each eligible recording also writes `<id>.zip` in the chosen folder.
Omit that option to export from a replay. Collection renders a four-camera
1080p demonstration and a looping gallery preview by default. Pass
`--no-demo` to skip those renders. The Python recorder `tasks.record` has the
same default and accepts `demo=False` for data-only runs. Both options export
the same policy channels. **Demo · 1080p** shows Room, Onboard, Front and Wrist.
In a shared link, `mode=demo` opens these views and `mode=policy` opens the two
original RGB-D cameras.

To add the four views, MP4s and preview to an existing policy-only recording,
use the saved trial ID. Run this in the checkout’s asset-camera environment.

```python
from pathlib import Path
from roboscenario import workspace_runs

workspace_runs.ensure_kitchen_demo(Path("runs/workspace/pickups"), trial_id)
```

This uses the saved scene, camera poses and trajectory. The trial ID, policy
observations, control commands and capture hashes stay unchanged. Refresh the
viewer after rendering. An existing demo is never overwritten.

The VLA manifest lists the policy `cameras` and, for versioned captures, the
`runtime` that produced the observations. New samples contain `onboard_rgb`,
`onboard_depth_m`, `wrist_rgb`, `wrist_depth_m`, `q` and `v`. Earlier exports
can have `front_*` in place of `onboard_*`. Keep the two mounts distinct when
training or comparing policies. The gallery’s camera filter reads the saved
channels, so it also works for captures made before runtime tracking.

New kitchen captures render a 64-pixel border around each policy camera to
keep clipping artifacts out of the image. RGB, depth and instance labels use
the same center crop. The saved calibration and 224 × 160 sensor window stay
unchanged. When depth falls outside 0.01–10 m, the renderer tries a wider
border, then odd magnification factors with the center subpixel on the
original ray. It keeps the complete frame with fewer invalid depths.
Replay reads the saved overscan and depth limits. Older captures preserve
their original retry settings.

## Robot action output

Each new kitchen VLA ZIP includes `active_actions.npy`, one row per 4 ms
control tick. Read `manifest.json` for the `action_mode`, the column order in
`active_joints` and the corresponding full-command columns in `active_indices`.
The `action_groups` field lists the joints of the base, torso, arm and gripper.

| Action mode | Columns | Output at each tick |
| --- | --- | --- |
| `arm_only`, `torso_locked: true` | 9 | Seven joint torques and two finger forces for straight lid lifts and fixed-torso placements |
| `arm_only`, torso available | 10 | Torso force, seven joint torques, two finger forces |
| `arm_and_base` | 12 | Left and right wheel torques followed by the same ten outputs |

Forces are in newtons and torques are in newton metres. A parked wheel can
have holding torque. Use `active_joints` to identify the commanded joints.
Straight lid lifts and fixed-torso placements require zero wheel and torso efforts throughout the recording.
The full 12-channel efforts in `actions/*.npy` remain available for exact replay.
Use the trial ID from the gallery link or the `episode` field in a
recordings report. The checkout looks under `runs/workspace/pickups/episodes`.
You can also supply the episode directory in another workspace or a native
VLA ZIP from the gallery.

```sh
make replay ARGS="$TRIAL_ID"
./roboscenario task replay "runs/other-workspace/pickups/episodes/$TRIAL_ID"
./roboscenario task replay "runs/pairs/$TRIAL_ID.zip"
```

Direct replay checks the stored file hashes for the source, capture, replay,
trajectory and policy observations. It uses each observation's preceding
motor commands and checks the terminal joint state as well. A ZIP includes
only observations with a following command, so its count is one lower.
Neither path needs to export a fresh copy. Use `recordings --verify-files`
to check the evaluation frames too.

This runs the saved 250 Hz commands from reset with the teacher disabled.
It checks the registered RoboAssets and RoboPhysics commits, kitchen design,
joint order, active columns, observed joint positions and velocities, task
outcome and saved milestones. It also checks the saved pickup and destination
coordinates against the reset before applying the first command. For early recordings,
the recorded RoboScenario revision restores the original caddy and spoon
positions, cup and tin dimensions, tea chest clearance, and tin and jug
masses and grasp heights. New tasks use the revised fixtures and props.
Replay leaves the ZIP and gallery untouched.
For older recordings the checkout launcher looks for a previously installed
environment with both the recorded RoboAssets and RoboPhysics commits.
Replay uses the current task code and verifies the results. If neither the
cache nor the current stack matches, set `PYTHON` to an environment with those
original packages. The launcher never installs code named in a recording.
New recordings keep using the current stack. The gallery can still play
saved images without re-simulation.
The command verifies physics and joint observations. It does not render or
compare RGB-D images.

### Repeat a saved request in the current kitchen

Set `TRIAL_ID` to the ID in a gallery link or the recordings report. Run
this from the RoboScenario checkout with both recordings in the same workspace.

```sh
make vla ARGS="--repeat-trial $TRIAL_ID --output runs/pairs"
```

The source must be a passed, VLA-ready Mobile Panda recording. The command
checks its manifests, playback and trajectory hashes. Use
`./roboscenario recordings --verify-files` for a separate audit of the
original camera files. The teacher uses the current generator, the exact task,
target and seed, and any explicitly pinned kitchen, specimen or substitutions.
Unpinned choices can change. A blocked placement stops this request. It never
advances to another seed. Omit `--output` to skip the ZIP or add `--no-demo` to
skip the HD views.

The attempt receives its own ID, sensor frames, commands and score. A
review-only result exits with status 1 and has no VLA ZIP. The new summary,
source manifest and eligible VLA manifest include `repeat_of` with the
original trial ID, capture SHA-256 and RoboAssets revision. In the gallery,
**Repeated from** and **New recordings** link the two eligible trials while
they share a workspace and the source ID and capture hash match. A link
preserves the playback tick. Progress may differ at the same tick.

### Interpret the recorded motion

For straight-line episodes, `base_travel_m` gives net forward travel.
For routes with turns, it gives the distance driven, including reverse travel. Lid placements
also include `placement_side` and the trivet origin `destination_position_m` in
world coordinates. These fields describe the recording and stay outside the
policy observation.

For a VLA ZIP extracted to `episode`, read the active commands paired with the
first observation as follows.

```python
import json
from pathlib import Path
import numpy as np

root = Path("episode")
meta = json.loads((root / "manifest.json").read_text())
active = np.load(root / meta["active_actions"], allow_pickle=False)
pair = meta["pairs"][0]
command = active[pair["tick"]:pair["end_tick"]]
print(meta["action_mode"], meta["active_joints"], command.shape)
```

## Export a LeRobot v3 dataset

Use Python 3.12. The checkout launcher installs the optional LeRobot dependencies
on first use. For an existing environment, install `.[assets,lerobot]` and set
`PYTHON` to its interpreter. Choose one input and a new output directory.

```sh
make lerobot ARGS="--output runs/lerobot-v3"
./roboscenario lerobot --workspace runs/other-workspace --output runs/other-training
./roboscenario lerobot --pairs runs/pairs --output runs/from-pairs
```

To export just the [100 kitchen activities](kitchen-activities.md),
add `--activities` to either a workspace or ZIP export. It selects by task
ID, so the other recordings in a shared workspace stay out of this dataset.

```sh
make lerobot ARGS="--activities --output runs/kitchen-activities-v3"
```

The default export includes eligible recordings across asset versions.
Under **Same setup on other revisions**, open a matching recording near
the current replay tick. The gallery matches the task, seed, scene, design,
object, robot, control rate, control type and channels across VLA-ready
recordings. It links the newest match for each other known asset revision.
Check the recorded software versions and action timing before comparing
results. A matched setup alone cannot isolate the effect of an asset change.

A separate **Same seed** link pairs a recording made before produce
sampling with one that uses named produce. Every other recipe field and
task ingredient must match. The viewer prefers the same RoboAssets release
and otherwise links the newest eligible recording. The link opens the
other trial near the current tick. It leaves both VLA files unchanged.

To isolate one kitchen revision, use the full RoboAssets commit shown by
`./roboscenario versions` or the recorded `runtime.roboassets.commit`.
This works for both workspace and ZIP inputs.

```sh
./roboscenario lerobot --assets-revision 4bb63d70ea9e33639eec5d6d9efbd56028dcb516 --output runs/kitchens-4bb63d7
```

To train on whole kitchen routes, select the two task IDs explicitly.
Each `--task` adds one exact ID. This leaves separately recorded appliance
steps and earlier kitchens in place. Add `--task make_coffee` to include
the single-station coffee routine. The same filters work on ZIP inputs.

```sh
./roboscenario lerobot --task prepare_breakfast --task clean_after_dinner \
    --assets-revision 4bb63d70ea9e33639eec5d6d9efbd56028dcb516 \
    --output runs/household-training
```

Use `--assets-revision unknown` for recordings without revision metadata.
LeRobot preserves the source metadata in `meta/roboscenario.json`. Keep each
original recording for replay. If you collect the same task and seed with
new geometry, give it its own episode and check contacts, task success and
camera coverage again before using it for training.

The default checkout input is `runs/workspace`. Workspace and routine-report
exports stream each observation with the commands stored in the next frame.
They check the stored observation hashes, including the last frame, without
building an intermediate ZIP. For direct access in Python, use the same
iterator as the exporter.

```python
from pathlib import Path
from roboscenario import workspace_runs

meta, samples = workspace_runs.vla_pairs(Path("runs/workspace/pickups"), trial_id)
for pair, (observation, commands) in zip(meta["pairs"], samples, strict=True):
    print(pair["tick"], observation["onboard_rgb"].shape, commands.shape)
```

Each `commands` array contains all native joints at the original precision.
For recordings with an action mode, `commands[:, meta["active_indices"]]`
selects only the trained outputs. Finish iterating to check every pair.

The `--pairs` option also accepts
a single episode ZIP or a collection ZIP. Use passing Mobile Panda recordings
with onboard and wrist cameras and a consistent joint order. Duplicate trial
IDs and gaps in the control timeline stop the export. The command writes a
local [LeRobot v3 dataset](https://huggingface.co/docs/lerobot/en/lerobot-dataset-v3).
It leaves the original observations and four HD demonstration views in place.

Read the result with `lerobot[dataset]==0.7.0` in Python 3.12.

```python
from pathlib import Path
from lerobot.datasets.lerobot_dataset import LeRobotDataset

dataset = LeRobotDataset(
    "local/roboscenario-kitchens",
    root=Path("runs/lerobot-v3"),
    video_backend="pyav",
    depth_output_unit="m",
)
sample = dataset[0]
effort = sample["action"].reshape(25, 12)
print(sample["task"], sample["observation.state"].shape, effort.shape)
```

Each row pairs one 10 Hz observation with the following 100 ms of control.
The terminal observation has no following command and stays in the original.

| Feature | Meaning |
| --- | --- |
| `observation.state` | 12 joint positions followed by 12 velocities, float32 |
| `action` | 300 float32 values, ordered by control tick and then joint |
| `observation.images.{onboard,wrist}` | 224 × 160 RGB saved as H.264 video |
| `observation.depth.{onboard,wrist}` | 224 × 160 depth saved as 12-bit HEVC video |

All modes share one 300-value action feature. Apply the 25 rows of
`effort` in sequence at 250 Hz for full replay. To select active outputs
for training, read `episodes[episode_index]["source"]["active_indices"]` in
`meta/roboscenario.json` and take `effort[:, active_indices]`. This returns
25 × 9 for straight lid lifts and fixed-torso placements, 25 × 10 when the torso is active with a
parked base and 25 × 12 with wheel drive. Earlier exports
can lack the active columns. Re-export the original recording to add them.

New kitchen captures retry a camera view if it has gaps or readings outside
0.01–10 m. The renderer keeps the original rays and selects a complete frame
with fewer invalid samples. Color, instance labels and depth stay together.
The capture records its retry thresholds so older observations can still be
reproduced with their original settings.

RGB compression is lossy. Depth uses linear quantization over 0–10 m.
Nonfinite values and distances outside 0.01–10 m become zero. Mask those
pixels when using depth.

All episodes start in the train split. Use `meta/roboscenario.json` to trace
each episode back to its trial, kitchen, instruction and recorded runtime,
check per-camera invalid depth counts and recover the joint order.
When planning a holdout, keep each list of episode indices in
`split_groups` together. These groups link recordings that share a physical
start (`start_group`), task and seed, or a complete sequence of training
actions. The links are transitive. An updated kitchen can change the images
and the start hash while keeping the motor commands identical.
`actions_sha256` covers all 12 action columns in tick order, encoded as
little-endian float32. Export keeps every episode and its original order.
The groups apply to that export and do not assign a validation split.
Export old and new recordings together to group across releases.

For the three recordings per activity, use the [task or layout splits](kitchen-activities.md#evaluate-a-new-recording-or-an-unseen-kitchen).
Use the same repo ID when reading if you supplied `--repo-id` during export.

## Export checks

A recording needs a [passing task outcome](kitchen.md) and usable RGB observations.
For [multi-object kitchen activities](kitchen-activities.md), at least
one camera must show eight or more pixels of the active target at each
policy sample. The camera providing that view can change. The check covers
all workpieces at reset, except for closed boxes or bread keepers with
concealed contents. For those activities it checks all workpieces on the
first sample at or after the lid has been set aside. The saved placement
times determine which object to follow through rinses, tool strokes and
repeated grasps.

Read the observation count from the manifest. For example, a wide opening
has 60 observations for a microwave and 70 for a bottom-hinged door.
A wide-start closing has 59, and a rack trial has 36. A straight lift of
a tomato or lid has 64 observations and 63 pairs. A sideways lid hold has
45 observations and 44 observation–action pairs. Counter placements have 90 observations and 89 pairs. Trivet placements have
93 observations and 92 pairs for arm only or 107 observations and 106
pairs with base motion.
Each nonterminal observation is paired with the
next 25 joint effort commands. The terminal observation
has no following action. See [sensor timing and verification](robot-sensors.md)
for the archive contents and replay command.

When preparing training and evaluation sets, keep repetitions of the same
start together. Hold out a kitchen or object deliberately when testing
transfer. A different seed alone does not guarantee a new layout or target.

## Appliance interactions

Use the Mobile Panda collector to record one or more of these tasks. A step
is an observed goal in a single trial. The seeds below are starting points
for reproducing the demonstrated kitchen layouts.

| Appliance | Actions | Seed |
| --- | --- | --- |
| Sink | `turn_on_faucet`, `turn_off_faucet`, `fill_cup`, `rinse_plate` | 3402 |
| Microwave | `load_microwave`, `start_microwave`, `unload_microwave` | 3501, 3402, 3903 |
| Dishwasher | `load_dishwasher`, `start_dishwasher`, `unload_dishwasher` | 3401, 3402, 3700 |
| Coffee machine | `position_espresso_cup`, `brew_espresso`, `retrieve_espresso` | 3402 |
| Refrigerator | `retrieve_bottle`, `organize_refrigerator`, `stock_refrigerator` | 2900, 2700, 2800 |
| Oven | `load_oven`, `start_oven`, `remove_oven_pan` | 3601, 3402, 3601 |

```sh
./roboscenario collect --task fill_cup --seed 3402 --rounds 1
./roboscenario collect --task start_dishwasher --seed 3402 --rounds 1
```

Each control trial starts with a staged load where appropriate. The arm drives
the physical control through pad contacts. The scorer checks the contact order,
joint travel, release and clearance, then uses the RoboAssets device controller
to evaluate the observed operation. Read `controls` and `effects` in the episode
summary or exported VLA manifest. The following limitations matter for training.

- Water volume integrates measured cold-valve opening at fixed supply pressure.
  Cup filling and plate rinsing assume a stationary receiver under the outlet.
  The visible stream and liquid level illustrate the meter. There is no fluid
  particle simulation, spill measurement or estimate of soil removal.
- The coffee machine has a maintained single-shot switch. It meters a 40 mL
  shot into the staged cup. Retrieval represents the drink as an extra 40 g.
- The microwave receives +30 then GO. The dishwasher receives Quick then Start.
  The oven uses two measured dial settings and the controller's start command.
  The scoring window verifies the start of heating or spray. It ends well
  before the full wash or cook cycle finishes.
- Shelf organization begins with the refrigerator open. Separate stocking
  and retrieval tasks include opening and closing the door.

## Run a household routine

The Recordings page links each complete routine for the current RoboAssets
revision. Choose a stage to see its starting setup and replay its cameras.
For appliance controls, **Recorded result** shows the final measurements
for that recording, even when the playhead is at the start. The motion
readout follows the playhead. Reload the gallery after collecting a new set.

### Check all household recordings

Run `./roboscenario routine all` for a read-only inventory of 36 recordings.
Each must match the selected RoboAssets commit and the complete recipe for
its task and seed. The report lists missing kitchens separately from the
passing VLA episodes. `with_demo` counts the latter with an HD manifest.
The command checks source and replay hashes before listing an episode.

| Recording | Seeds |
| --- | --- |
| Continuous breakfast | 3501, 3503, 3403, 3401, 3406 |
| Continuous cleanup | 3401, 3407, 3403, 3404, 3406, 3400 |
| Continuous coffee | 3402, 3403, 3406, 3407, 3408, 3409 |
| Nine separate breakfast and cleanup stages | Each stage uses its own starting setup and seed |
| Position, brew and retrieve espresso separately | 3402 and 3406 for each stage |
| Heat breakfast | 3501 |
| Load and start dishwasher | 3401, 3404 |
| Wash dinner plate | 3401 |

Completed reports keep their saved episode IDs and order. You can still export
a previous 23-recording report without collecting the additional kitchens.

To fill gaps, run the offline collection command in a separate terminal.
It can take hours for a new release. Progress goes to standard error. Each
completed recording is saved as it finishes. Rerun the command to reuse
completed work after an interruption. It checks existing HD views and renders
missing ones from the matching trajectories. An invalid existing demo stops
the check and stays intact. Use a fresh path for each report.

```sh
./roboscenario routine all --collect-missing --output runs/routines/household.json
```

The report keeps each recording as a separate episode. Earlier versions
remain in the viewer and are excluded from the current set.

To train on exactly those recordings, pass the completed JSON report and
the same workspace to the LeRobot exporter. This also works for a named
routine. The exporter checks the original trial IDs, asset commit, capture
and replay hashes, instructions, seeds and episode lengths. It keeps the
report order even after collecting more trials or changing the sampler.
A missing or changed recording stops the export. The command never
collects replacement data.

```sh
./roboscenario lerobot --routine-report runs/routines/household.json --output runs/household-v3
```

Add one or more `--task` options to select a subset from the report. For
example, `--task clean_after_dinner` keeps the three continuous cleanup
recordings. All recordings in the report must still be available. Use
`--pairs` separately for training from archived ZIP files.

### Continuous coffee service

Choose **Make Coffee · Continuous** in the gallery, or run the following
command to reuse or collect one uninterrupted episode for seed 3402.

```sh
./roboscenario routine make_coffee --continuous --collect-missing --output runs/routines/coffee-continuous.json
```

The planner checks space for the cup on the counter and for the robot
beside the tray. If the first counter blocks that approach, it tries the
next suitable counter in the same kitchen. The separate brew task checks
parking at the switch. A counter that already works keeps its original
placement.

The parked Mobile Panda carries one demitasse to the tray, presses the
machine switch, waits for a 40 mL shot and grasps the same cup again to
serve it. The manifest has one episode and `reset_between_stages` is false.
The nine `step_ticks` have matching `step_targets`. The first three and
last four target the cup. Pressing the switch and checking pump startup
target the control. Re-exporting older trials uses their saved cup, switch
and event times without changing the source. LeRobot retains all 12 motor
columns. The active command array omits the two parked wheels.

The teacher reads the simulated cup pose after settling to plan its second
grasp. This feedback is privileged simulator state and is excluded from
policy observations.
The scorer checks both outlet positions relative to the rim, support throughout
the pour, control contact and travel, both grasps, upright transport and the
final release. The liquid level follows the observed cup pose. The cup has
constant mass in this episode. The simulation omits sloshing and spillage.

For another kitchen, use `./roboscenario collect --task make_coffee --seed 3403 --rounds 1`.
Keep the original staged recordings and the continuous trial as different
episodes in training.

### Continuous breakfast and dinner cleanup

Use `--continuous` for a single Mobile Panda rollout through a furnished
kitchen. The robot, three movable articles and all participating appliances
start together. Every wheel movement, grasp, release and control action
belongs to the same 250 Hz trajectory.

```sh
./roboscenario routine prepare_breakfast --continuous --collect-missing --output runs/routines/breakfast-route.json
./roboscenario routine clean_after_dinner --continuous --collect-missing --output runs/routines/cleanup-route.json
```

Open a continuous routine in the gallery to switch kitchens. When several
seeds are available, the selector shows one passing recording per seed on
the selected RoboAssets revision. Changing kitchens starts that recording
at tick zero. Each recording keeps its own goals and camera timeline.

During playback, **Water flowing** and **Pouring espresso** follow the stream
visible in the saved scene. Behind a closed door the readout counts down
the current heating, washing, rinsing or drying phase. It uses the measured
goal times and checks their duration against the recorded cycle. A trial
that only starts the dishwasher has no completion countdown. **Recorded
result** summarizes the entire episode even when you pause at an earlier
frame. These indicators leave the stored VLA observations unchanged.

The gallery lists routines from the latest kitchens first. Until a routine
is available on that release, **Earlier routines** links to its most recent
complete set and shows the asset revision. Choose a specific version in
**All asset versions** to limit playback to that release. A bookmarked
routine uses the saved trial’s revision. Playback checks each archived
room and its finishes against its recorded recipe, even if the same seed
now generates a different layout. If RoboScenario changes the recipe on
the same asset revision, the gallery keeps the earlier setup available.
Opening a saved link selects that exact trial even after another successful
run on the same seed. Staged sets keep asset revisions separate and never
mix stock from before and after produce sampling began. Collection always
checks the current kitchen recipe.

Use `--seed` with `--continuous` to select another kitchen for the same
task. For example, `./roboscenario routine make_coffee --continuous --seed 3403`
selects the prep island kitchen. Only a passing recording with that seed,
layout and current RoboAssets revision qualifies. Add `--collect-missing` to
try the specified kitchen when no qualifying recording exists. A kitchen
with insufficient clearance produces an error and the seed stays unchanged.

- **Prepare Breakfast** (seed 3501, 23 steps) starts with a bottle behind
  the closed refrigerator door. The robot retrieves it, leaves it upright on
  the counter and closes the door. It drives to the sink, fills the cup under
  the tap and shuts the valve. It then drives to the microwave, loads the
  ramekin, presses +30 and GO, waits for the 30-second cycle and serves the
  same ramekin on the counter.
- **Clean After Dinner** (seed 3401, 26 steps) starts with a side plate
  upright under the faucet and two mugs on the sink ledges. The robot rinses
  the plate, shuts the valve and swings the spout aside. It moves the plate
  to the drying stand, returns to clear both mugs into the basin, then drives
  to the dishwasher. It opens the door, pulls out the lower rack, loads the
  same plate, retracts the rack, closes the door and presses Quick and Start.
  The plate must stay seated with the rack in and the door closed throughout
  the accelerated 30-second wash, rinse and dry program, until power-off.

The teacher plans turns and straight drives between known parking poses.
Before each drive, it checks the wrist and arm sweep while folding at the
departure station and unfolding at the destination. It samples both motions
against fixed kitchen geometry at offsets of 32, 36, 40 and 44 cm, choosing
the first clear offset at each end. A missed obstruction can still fail the
executed route. This check cannot find a detour around a blocked aisle.

Check paths on the current kitchen release before collecting new images.

```sh
./roboscenario python scripts/audit_kitchen_routes.py --task prepare_breakfast --seeds 3501 3503
./roboscenario python scripts/audit_kitchen_routes.py --task clean_after_dinner --seeds 3406 --execute
```

The default check samples the planned arm and chassis poses at most ten
control ticks apart and includes every turn endpoint. It checks the route
against the kitchen at reset. Each JSON line gives the selected revisions,
seed, room, size, planned drives and any failure. Without `--seeds` the audit
uses one reproducible seed per supported template and size. This can take
a while. Add `--execute` to run the full simulation and score contacts,
manipulation and appliance effects. Neither mode writes gallery entries.
Use the collector separately to check camera visibility and VLA eligibility.

The wheel motors move the chassis under a differential-drive rolling
constraint. The scorer compares measured axle motion against both wheels,
checks parking and tests clearance against the room. Contacts reuse the
previous tick's impulses so objects can rest on a surface for several
minutes. Unattended objects must stay supported and upright within 3 mm
of their initial position or their position when the robot finished
handling them. Driving to another station never resets this check.
Layouts need a clear aisle and reachable worktops. Between worktops the
planner checks the folded robot through turns and straight drives. If a
cabinet blocks the turn at the next station, it tries turning earlier and
entering at a shallow angle. In narrow aisles it can also turn closer to
the worktop and back up before unfolding the arm. It checks both driving
directions and the remaining wheel travel. The scorer independently checks the measured path
against the furniture and the objects where the robot left them.
The cleanup transfer also requires the sink and stand to face the same aisle.
The robot uses the original stand position when the rails and lifted plate
fit. If a fixed appliance overhangs that spot, setup tries the other two
tested positions on the same worktop. A fully blocked worktop rejects the
setup before any robot motion.
These demonstrations use known geometry. They do not test a learned navigator.

Each continuous manifest has one episode with `reset_between_stages` false.
Its `route` lists the tick boundaries for work and travel, with measured
distances and parking errors. Use `step_ticks` and `step_targets` to align
each goal with the same episode's onboard and wrist images. Every target
needs a recent camera observation. The Room and Front inspection views
follow the base and are excluded from the training images. On breakfast
routes, Front looks over the shoulder on the microwave keypad side. Its
offset stays fixed through every drive. On cleanup routes it moves to the
rack side during the final drive, keeping the plate and control panel visible.
Each 10 Hz VLA pair retains 25 commands for all 12 actuators. The three passive chassis
coordinates have no policy actions.

The RoboAssets controllers model water flow and collected volume, microwave
cavity temperature and dishwasher spray angle. Wash and rinse exposure and
residual wetness are rack averages. These quantities cannot establish food
temperature, cleanliness or sanitization. Water surfaces are visualizations
of measured volume. The model omits fluid dynamics and sloshing.

For the shorter appliance tasks, collect `heat_breakfast` (seed 3501),
`load_and_start_dishwasher` or `wash_dinner_plate` (seed 3401) directly.
The first dishwasher task ends at powered spray. The second checks the full
program.

To compare the two loading directions, use `load_and_start_dishwasher` with
seeds 3401 and 3404. In the loft kitchen (3404), the plate starts on the
right. After closing the door the robot rolls closer and angles its wrist
toward the far Quick key. Both presses still move straight into the panel.

Each VLA export includes `step_ticks` and the corresponding
`step_targets` when the scorer recorded them. Re-exporting a saved episode
reads these labels from its original capture without changing the source.
Existing recordings retain their original task, kitchen and episode
boundary. Use new output paths for the longer routines.

### Separate stage recordings

New recordings of the twelve stages include one camera instance name in
`step_targets` for each measured goal in `step_ticks`. A fill or rinse
follows the valve, the vessel and the valve again. A coffee shot follows
the switch through pump startup, then the cup. Dishwasher loading tracks
the door, rack and plate in order as the robot handles them. At least one
policy camera must show eight pixels of each target during the preceding
150 ticks (0.6 seconds), including the event tick. The original checks
for visibility during grasp and transport still apply. Older staged
recordings can omit these target labels.

Without `--continuous`, each routine uses a separate simulation reset at
each stage. The output lists the starting setup, kitchen, replay link,
recording hashes and measured effects for each stage. Keep episode boundaries
in training. These routines include no navigation or state transfer between
kitchens, and a completed manifest does not establish continuous execution.

```sh
./roboscenario routine make_coffee --collect-missing --output runs/routines/coffee.json
./roboscenario routine prepare_breakfast --collect-missing --output runs/routines/breakfast.json
./roboscenario routine clean_after_dinner --collect-missing --output runs/routines/cleanup.json
```

With `--collect-missing`, new stages include all four HD views. A selected
policy-only stage gets a demo from its original trajectory without another
simulation. For stages with existing demos, the collector checks camera
resolution, frame timing, MP4 checksums and preview availability. It stops if
these checks fail and leaves the saved files intact. Omit the flag to read
existing recordings without changing them.

Each stage requires the current RoboAssets revision, the expected seed and kitchen design, a
successful outcome and policy-camera coverage. The collector stops at a
failed stage. Rerunning reuses successful recordings. Use `--workspace` to
select another recording library. Without `--output` the manifest goes to
standard output. Supply a new filename to save another copy.
