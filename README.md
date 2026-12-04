# RoboScenario

**Programmable robot scenarios and synthetic data generation.** Write the robot's
behavior in code, vary a supported scene, and record actual simulated actions and
observations without collecting seed demonstrations.

RoboScenario supplies scenario programs, seeded variation and generation jobs.
[RoboGoGoGo](https://github.com/RoboGoGoGo/RoboGoGoGo) supplies native simulator
execution, camera capture and episode inspection.
[RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy) supplies dataset processing,
learning and policy releases. Each package keeps its own responsibility.

## First implemented path

A scripted **Panda picks up and holds a red block** in native robosuite/MuJoCo:

```text
Approach → descend → close gripper → lift → hold
                     ↓
Native controller actions + two RGB cameras + robot state
                     ↓
Contact/height/settling validation + retained failures
                     ↓
RoboGoGoGo episode archives/report → RoboPolicy dataset index
```

The teacher uses simulator object poses. Learner observations contain robot
EEF pose/gripper state and named cameras; teacher-only object state is recorded
as diagnostic/provenance data. The block moves through native contact dynamics,
not mesh attachments or direct pose changes. Success requires native success,
gripper contact and a lift of at least 10 cm at less than 3 cm/s for five
consecutive control steps.

**Early implementation:** one robot/task/controller pairing, not arbitrary
scene authoring or an automatic universal task solver. Placement, bimanual
behaviors, new assets, browser scenario editing and upstream planner providers
are not implemented. Generated-data learning gains and sim-to-real transfer
have not been established. See [research review](docs/review.md) for prior art
and [local qualification](docs/validation.md) for measured evidence.

## Install and run

Use Python 3.12 (supported range: 3.11–3.12). On a Linux machine with working EGL rendering:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[sim]"
python -m roboscenario describe
python -m roboscenario generate --config examples/red-block.json --output runs/red-block --dry-run
MUJOCO_GL=egl python -m roboscenario generate --config examples/red-block.json --output runs/red-block --report
python -m roboscenario inspect runs/red-block
```

The public source dependencies are pinned in `pyproject.toml`; this does not
assume unpublished package versions exist on PyPI. `MUJOCO_GL=osmesa` is an option
when that native rendering driver is installed; other platforms/rendering drivers
need separate qualification. No model weights or robot datasets are downloaded
by the generator. Simulator dependencies contain their own native assets.

The default job attempts **two training layouts and one validation layout** at
128×128 RGB from `agentview` and `robot0_eye_in_hand`, at 20 Hz, with at most
220 transitions per attempt. Edit the explicit seeds and limits in the JSON;
there is no infinite retry-until-success loop. Scene variations use the native
seeded object placement/yaw/size and robot initialization. Behavior variations
sample approach/lift height, feedback gain and close duration. These are variations
within one task/object family, not unseen-robot or unseen-task evaluation.

Existing output directories are refused. Choose a fresh output for each run.
Runtime errors return a nonzero CLI exit code. Task failures are valid recorded
attempts; inspect the success/error counts rather than treating a completed job
as a solved task. Keyboard interruption preserves recorded partial attempts and
marks the job incomplete. Automatic process-kill recovery/resume is not yet supplied.

## Inspect in RoboGoGoGo and load in RoboPolicy

Open `runs/red-block/report.html` in a browser. This is RoboGoGoGo's existing
offline inspector with synchronized camera samples, state/actions and outcomes.
All camera frames remain lossless PNGs in the archives; the report samples at
most 40 frames per episode to limit its size. The current workbench does not
automatically register these external generation runs in its Runs/Train pages.

The archives also work with the native episode tools:

```sh
python -m robogogogo.workbench inspect runs/red-block/train-000000.zip
python -m robogogogo.workbench report runs/red-block --output runs/red-block/inspector.html
```

Install the optional learner to export its existing dataset contract:

```sh
python -m pip install -e ".[policy]"
python -m roboscenario export-policy runs/red-block
```

`dataset.json` references and hashes the original episode archives. It retains
failure rows; RoboPolicy's loader selects successful demonstrations. Export
requires at least one success in each split and refuses incomplete/error jobs or
incompatible contracts. It does not upload anything or copy the dataset.

```python
from robopolicy.data import load_frames
train, processor, manifest = load_frames("runs/red-block", split="train")
validation, _, _ = load_frames("runs/red-block", split="validation", processor=processor)
```

This qualifies dataset consumption, not a learned robot skill. The first goal is
a traceable data supply; training and held-out policy evaluation need their own
budget and native task protocol. RoboPolicy's optional GoalBC model can consume
this index, but its existing ColorReach evaluation is not a Panda Lift evaluator.
For other model families, export through a separately qualified native adapter;
do not silently discard cameras, timestamps or action semantics.

## Files and storage

| File | Meaning |
| --- | --- |
| `examples/red-block.json` | Versioned job configuration: recipe, split seeds, camera size, step budget |
| `scenario.json` | Source-code hashes, recipe/version, allowed learner inputs, seed-demo count, completion flag |
| `summary.json` | Attempted/successful/error counts and per-attempt status, parameters, validator outcomes, episode hashes and time |
| `train-*.zip`, `validation-*.zip` | Existing `robogogogo-workbench-episode-v1` archives: T+1 observations, T actual actions, rewards, flags, named cameras and per-step diagnostics |
| `dataset.json` | Optional existing `robopolicy-dataset-v1` index, not a new trajectory format |
| `report.html` | Optional RoboGoGoGo offline inspector |

Put generated episodes, reports, exports and caches in ignored `runs/` directories
or an explicit external data location. Commit source programs, configurations,
research notes and compact qualification evidence. Never commit bulk datasets.
The [RoboGoGoGo data standard](https://github.com/RoboGoGoGo/RoboGoGoGo/blob/main/docs/data-standard.md)
remains the shared reference. Job/provenance JSON schemas here are generator
metadata; they do not replace native episode or learning contracts.

## Development

```sh
python -m pip install -e ".[sim,policy,dev]"
make check
MUJOCO_GL=egl ROBOSCENARIO_NATIVE_TESTS=1 python -m pytest -q tests/test_native.py
python -m build
```

Default tests check split leakage, resource bounds, reproducible variation,
physical success predicates and side-effect-free dry runs. Explicit native tests
execute real grasping, build/read episodes and reports, load both policy splits,
retain timed-out failures and reject tampered archives/overwriting. No GitHub
Actions workflows are used.

## Research and license

The [focused survey](docs/review.md) compares GenSim, GenSim2, RoboGen, RoboTwin,
ManiSkill and seed-based augmentation methods, with pinned public source audits.
The broad program-to-data idea already has substantial prior work. Our immediate
contribution is usable data generation and interoperability; research claims need
controlled downstream learning evidence.

Original code and documentation: Apache-2.0. Native simulator assets, optional
frameworks and generated outputs retain their own applicable terms; this license
does not relicense third-party content. No upstream generator implementation was
copied into this package.
