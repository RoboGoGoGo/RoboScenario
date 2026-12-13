# From USD to a scored curriculum

The first implementation generates **candidate** tasks from metric USD Physics scenes.
A task can pass the geometric filters and still fail during execution. The generator
doesn't establish collision-free robot reach, contact reliability or learning progress.

## Reproduce a laundry exercise

Run from the module root. Start with the [Isaac rooms](../README.md). Use a Python
installation with NumPy and OpenUSD (tested with usd-core 26.8). The local stage
builder environment works for the examples below. A fresh checkout can use
Python 3.11 or 3.12 with NumPy and usd-core installed. The CLI accepts PYTHON.

```bash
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

The fixture creates synthetic evaluator samples. A pass requires opening the
washer to at least 80% of travel before grasp, releasing the requested item,
full containment and five consecutive supported, settled samples. The wrong
item, drop outside, retained grasp, closed door and timeout fail. A simulator
error is invalid. The example retains the successful condition and proposes
lighter and heavier items after the drop. Diagnostic selections are excluded
from policy plans and reports.

## Bring a scene

Use a stable physical room ID for every reconstruction and robot variant of
the same space. Set the split before inspecting outcomes. The input must
declare Z up and metres. NuRec or another reconstructor can supply geometry.
A visual reconstruction alone provides insufficient evidence for manipulation.
The inventory reads rigid bodies, collision shapes, masses, joint frames and
finite limits. Prim paths bind roles. A bounding-box center is a proposed
grasp point. Four walls and a floor establish an approximate rectangular
interior with a 1 cm rim allowance. This assumes axis-aligned box colliders.
Nearby door panels suggest access requirements. Check these hypotheses.

Supply optional `--notes corrections.json` keyed by prim path, for example

```json
{
  "/World/Panel": {"blocked": true},
  "/World/Item": {"access": "/World/Panel"},
  "/World/Decoration": {"exclude": "visual prop"}
}
```

Use null for a spurious access association. The package preserves annotations
and hashes the loaded USD layers. External textures and the source scene must
travel separately. Keep paths consistent when rebuilding packages.

For a segmented panel with known bounds and at least five ordered world
points on a tracked feature, create a separate USD Physics proposal.

```bash
./roboscenario curriculum draft examples/curriculum/panel.json -o runs/curriculum/panel.usda
```

The fitter estimates slide or hinge travel, generates a box collider, joint
and drive, and checks 101 sampled bounding boxes against the supplied obstacles.
The example uses synthetic measurements. A draft uses observed travel and
default dynamics. Validate it against another view and physical measurements
before incorporating it into a scene. Adding `track_m` to a prim annotation
also records a motion proposal without modifying the source.

For a calibrated [RGB-D capture](room-reconstruction.md) in the same world
frame, run the following using Python 3.11+ with NumPy.

```bash
PYTHON=python3 ./roboscenario curriculum views runs/curriculum/laundry.json \
  runs/room-reconstruction-scan-laundry-v2 -o runs/curriculum/views.json
```

The coverage check back-projects every fourth pixel on each axis from mapping
frames only. Five points inside a box within 5 mm count as one supporting
view. Background geometry may contribute. These counts cannot measure
recognition accuracy.

## Execute and evaluate

The [example robot](../examples/curriculum/robot.json) uses a generous 5 m
spherical workspace for regression. Replace it with calibrated capabilities.
Levels 0–4 vary mass for transfers and requested travel for actuations.
Level zero uses authored mass or half travel. Higher levels use seeded
increments. Each generated task includes the observation allowlist, reset,
600-action budget and evaluator version.

With an Isaac Sim installation, check drive response without clicking sliders.

```bash
"$ISAAC_HOME/python.sh" isaac/trial.py runs/curriculum/laundry.json washer_door runs/curriculum/drive.json
./roboscenario curriculum score runs/curriculum/laundry.json runs/curriculum/drive.json
```

The headless diagnostic measures relative body transforms in USD on each
Kit update and requires physics transform writeback. A direct drive is a
simulator check. Robot transfer requires a controller and an instrumented
environment. Use `curriculum.tasks.execute(task, env, policy)` with a fresh
stage for each reset. The trusted adapter implements the following methods.

* `reset(task)` restores the source, calls `curriculum.stage.configure(stage, package, task)`
  for session-only mass/inertia or drive setup and resets controller state.
* `observe()` supplies RGB and proprioception. The policy receives these
  and the instruction. `step(action)` advances one control interval.
* `measure()` supplies evaluator state. Use the JSON fixture for field names.
  Read world bounds, container translation since reset, gripper contacts,
  joint positions and supporting body from the simulator. Reject rotated
  containers in this adapter version. A joint trial supplies joint path
  and position in degrees or metres. Never accept policy success flags.

The optional `curriculum.native.native_trial` passes a compatible RoboPolicy
NativePolicy its checked environment metadata, PNG camera dictionary and
state vector. The checkpoint must match the environment. A RoboGoGoGo
runner must supply the physical measurements above alongside its episode.
Existing recordings without contact evidence cannot qualify a transfer.

## Compare training schedules

Use `next` on development episodes. The output keeps the exact failed tasks
for practice, neighboring levels and successful tasks for retention. A failure
remains selected even when another attempt on that condition succeeded. The
output also records failure counts and duplicate episodes. A failed boundary
level has only one neighbor. Invalid runs do not generate practice tasks, and
reserved cases stay outside the training pool. Use `plan` with all packages,
a selection, checkpoint identifier, action budget and multiple trainer seeds. Keep
reserved scenario seeds distinct from training and development seeds.

```bash
./roboscenario curriculum plan train.json development.json heldout.json \
  --selection next.json --checkpoint "$CHECKPOINT_HASH" --steps 100000 \
  --seeds 1 2 3 -o schedule.json
./roboscenario curriculum report heldout.json --episodes trials/*.json -o report.json
```

The plan specifies shuffled uniform and feedback pools for an external
trainer with matched starting weights, action budgets and evaluation IDs.
Save arm and trainer seed on each episode. Report successes, failures,
invalid runs, action counts and Wilson intervals by room, skill and level.
Use a separate fixed prior-task package to measure retention. The plan
doesn't train a checkpoint or verify compute consumption.

## Offline regression results

Local checks used level 2, seed 17 and the example robot. The robot variants
gave the same candidate counts. Each reset was applied to a USD session layer.
All initial joint positions were within 0.001 of zero in their native units.

| Authored room | Transfers | Joint motions | Rejected bindings | Bodies with mapping evidence |
|---|---:|---:|---:|---:|
| Living room | 9 | 6 | 7 | 21 / 24 |
| Bedroom | 7 | 12 | 8 | 20 / 32 |
| Laundry | 11 | 8 | 5 | 18 / 30 |

Run `python -m pytest -q tests/test_curriculum.py tests/test_isaac_launch.py`
with the project on PYTHONPATH. Set USD_PYTHON if the OpenUSD interpreter
is elsewhere. Stage tests skip if assets or OpenUSD are absent.

These results cover authored scenes, synthetic captures and scorer regression.
The [roadmap](roadmap.md) still requires permitted real captures, independent
annotations, manual timing, live robot trials and matched training results.
