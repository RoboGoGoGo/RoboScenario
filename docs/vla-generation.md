# Collect kitchen demonstrations

Prepare a sequence offline from the checkout. The read-only
[workspace](../README.md#open-the-task-workspace) lists completed recordings.

```sh
make vla ARGS="--seed 102 --rounds 6 --output runs/pairs"
make vla ARGS="--task put --seed 200 --rounds 10 --output runs/pairs"
make vla ARGS="--task open --seed 690 --rounds 10 --output runs/pairs"
make vla ARGS="--task close --seed 813 --rounds 10 --output runs/pairs"
make vla ARGS="--task open_cabinet --seed 1100 --rounds 10 --output runs/pairs"
make vla ARGS="--task close_cabinet --seed 1130 --rounds 10 --output runs/pairs"
make vla ARGS="--task open_microwave --seed 1300 --rounds 10 --output runs/pairs"
make vla ARGS="--task close_microwave --seed 1310 --rounds 10 --output runs/pairs"
make vla ARGS="--task open_dishwasher --seed 1410 --rounds 10 --output runs/pairs"
make vla ARGS="--task close_dishwasher --seed 1420 --rounds 10 --output runs/pairs"
make vla ARGS="--task open_oven --seed 1440 --rounds 10 --output runs/pairs"
make vla ARGS="--task close_oven --seed 1450 --rounds 10 --output runs/pairs"
```

The first command collects six lifts. The second collects ten placements.
The drawer commands each collect ten trials across different kitchens,
five at each reachable level. Use the recorded object key when recreating older
top-drawer trials because the same seed can now select the middle drawer.
Each cabinet command balances left and right hinges. The microwave commands
cover 20 kitchen layouts across five sizes. The manifest stores
`initial_angle_rad` for all hinged doors and the reset handle position in meters.
The first seed is exact. The collector advances through seeds, skipping
repeats until it has used every object, template and size in each respective
cycle. Each accepted seed recreates its own setup independently. Starting a
new collection resets the cycles.

To reproduce the 40 appliance door examples across all 30 templates,
use the same closing seeds as above. For dishwasher opening, use seeds
1410–1419 with 1434 in place of 1413 and 1430 in place of 1418.
For oven opening, use seeds 1440–1449 with 1462 in place of 1447.
Each of the four groups uses ten distinct layouts and two examples per size.
Use `--rounds 1` for individual seeds.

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
`--no-demo` to skip those renders. Both options export the same policy channels.

The VLA manifest lists the policy `cameras` and, for versioned captures, the
`runtime` that produced the observations. New samples contain `onboard_rgb`,
`onboard_depth_m`, `wrist_rgb`, `wrist_depth_m`, `q` and `v`. Earlier exports
can have `front_*` in place of `onboard_*`. Keep the two mounts distinct when
training or comparing policies. The gallery’s camera filter reads the saved
channels, so it also works for captures made before runtime tracking.

## Export a LeRobot v3 dataset

Use Python 3.12. The checkout launcher installs the optional LeRobot dependencies
on first use. For an existing environment, install `.[assets,lerobot]` and set
`PYTHON` to its interpreter. Choose one input and a new output directory.

```sh
make lerobot ARGS="--output runs/lerobot-v3"
./roboscenario lerobot --workspace runs/other-workspace --output runs/other-training
./roboscenario lerobot --pairs runs/pairs --output runs/from-pairs
```

The default checkout input is `runs/workspace`. The `--pairs` option also accepts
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

Configure the policy for a 300-value output per image interval. Apply the 25
rows of `effort` in sequence at 250 Hz. Each row controls all 12 joints.
RGB compression is lossy. Depth uses linear quantization over 0–10 m.
Nonfinite values and distances outside 0.01–10 m become zero. Mask those
pixels when using depth.

All episodes start in the train split. Use `meta/roboscenario.json` to trace
each episode back to its trial, kitchen, instruction and recorded runtime,
check per-camera invalid depth counts and recover the joint order.
When planning a holdout, group recordings with the same start together.
Use the same repo ID when reading if you supplied `--repo-id` during export.

## Export checks

A recording needs a [passing task outcome](kitchen.md) and usable RGB observations.
At reset, each target needs at least eight visible pixels in one
camera. The target must meet the coverage threshold in at least one camera
at every policy sample. The two cameras may cover different parts of the motion.

A lift or placement has 64 observations at 10 Hz. Opening or closing a drawer or hinged door takes 4.5 seconds and has 46
observations at 10 Hz (45 action pairs). Each nonterminal observation is paired with the
next 25 joint effort commands. The terminal observation
has no following action. See [sensor timing and verification](robot-sensors.md)
for the archive contents and replay command.

When preparing training and evaluation sets, keep repetitions of the same
start together. Hold out a kitchen or object deliberately when testing
transfer. A different seed alone does not guarantee a new layout or target.
