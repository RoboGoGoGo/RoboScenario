# RoboScenario

**Programmable robot scenarios and synthetic data generation.** Write the robot's
behavior in code, vary a supported scene, and record actual simulated actions and
observations without collecting seed demonstrations.

RoboScenario supplies scenario programs, seeded variation and generation jobs.
[RoboGoGoGo](https://github.com/RoboGoGoGo/RoboGoGoGo) supplies native simulator
execution, camera capture and episode inspection.
[RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy) supplies dataset processing,
learning and policy releases. Each package keeps its own responsibility.

## Start with one command

From the parent workspace:

```sh
make roboscenario/run
```

From a standalone checkout:

```sh
git clone https://github.com/RoboGoGoGo/RoboScenario.git
cd RoboScenario
make run
```

Open **http://localhost:8766/**. The launcher creates its own local environment
and opens your browser, following RoboGoGoGo's startup pattern. You do not need
to activate a virtual environment, install a simulator by hand, or clone
RoboGoGoGo/RoboPolicy separately. First app setup needs network access and may
take several minutes. Python 3.12 (or 3.11), or `uv`, must be available.

1. Keep the starter scenario **Pick up the red block** and select **Preview environment**
   to see the native scene and wrist cameras. This creates no training episodes.
2. Choose the training and validation episode counts, then **Generate episodes**.
3. Watch the robot move live through approach, grasp, lift and hold. Then select
   **Inspect recordings** or download the episodes.

The robot viewport shows both cameras, the behavior stage, episode/seed, step and
simulation time during generation. A stale or finished frame is labelled **Last
frame**, and the snapshot survives refresh. Browser runs pace native controls for
watchable real-time motion; headless generation remains unpaced unless requested.
A slow simulator can run below real-time speed. Preview JPEGs are throttled for
viewing; original lossless frames remain recorded at the declared control rate.

RoboScenario uses RoboGoGoGo's packaged dark theme, exact DM Sans/IBM Plex Mono
fonts, semantic colors, navigation and control styling. These are shared resources
from the public dependency, with local font files and licenses, rather than a
separate palette or a font CDN.

The first preview or generation prepares the separate simulator environment. The app
shows queued/setup/generating/finished/error/stopped states, active-run count,
attempts, successes, failures and a run log. **Stop generation** preserves completed
and available partial recordings. Your runs survive app restarts; interrupted runs
are identified. Run links include `?run=…`, so refreshing keeps the selected run.

The browser workspace is intentionally small. It generates this supported recipe;
it does not replace RoboGoGoGo's general simulation workbench or RoboPolicy's
training interface. No custom program editor is supplied yet.

```sh
make run PORT=8767                 # Choose another port
make run ARGS="--no-browser"       # Print the URL for remote/headless use
make setup                        # Prepare the app without starting a server
./roboscenario --workspace /path/to/my-workspace
```

A matching server/workspace is reused on repeated launches. After updating
application code, stop the old terminal with Ctrl+C and launch again to load the
new backend. The launcher refreshes changed local dependency copies, including
shared styles, while preserving generation data. An occupied port
belonging to another app is reported clearly. The service binds to loopback.
App dependencies stay in `.venv-launcher/`; default browser jobs, cache and the
separate simulator stay under ignored `runs/workspace/`. Existing robot runtimes
and experiments are not modified.

The initial physics path is qualified on Linux with working EGL rendering.
`MUJOCO_GL=osmesa` can select that native rendering driver when installed; other
platforms/drivers require separate qualification. The generator downloads no model
weights or robot datasets. Its simulator dependencies include their native assets.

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

## Optional direct commands

The same launcher also handles direct generation, including automatic simulator
setup. No JSON file is required for a small default batch:

```sh
./roboscenario describe
./roboscenario generate --output runs/my-first-batch --report
./roboscenario inspect runs/my-first-batch
```

For explicit source-controlled scenario settings:

```sh
./roboscenario generate --config examples/red-block.json --output runs/experiment --dry-run
./roboscenario generate --config examples/red-block.json --output runs/experiment --report
```

The default job attempts **two training layouts and one validation layout**.
The browser defaults to 256×256 RGB; direct commands and the example JSON default
to 128×128. Both record `agentview` and `robot0_eye_in_hand` at 20 Hz, with at most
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

Select **Inspect recordings** in the browser workspace, or open the `report.html`
in a direct command's output directory. This is RoboGoGoGo's existing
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

The browser is bundled HTML/CSS/JavaScript; users do not need Node or a frontend
build. Maintainers can add test tools to the launcher environment:

```sh
make setup
.venv-launcher/bin/python -m pip install -e ".[dev]"
make test lint
.venv-launcher/bin/python -m build
```

Use a separately prepared environment with `[sim,policy,dev]` for native tests:

```sh
MUJOCO_GL=egl ROBOSCENARIO_NATIVE_TESTS=1 python -m pytest -q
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
