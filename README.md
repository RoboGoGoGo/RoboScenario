# RoboScenario

**Programmable robot scenarios and synthetic data generation.** Write the robot's
behavior in code, vary a supported scene, and record actual simulated actions and
observations without collecting seed demonstrations.

RoboScenario is a component platform: versioned environments, robots, sensor rigs,
assets, tasks, skills, programs and native bindings compose into reproducible
scenarios and bounded generation jobs. Installed providers extend the catalog
without editing a central recipe list. [Models, providers and storage](docs/platform-models.md).
[Scene, asset and physics redesign proposal](docs/scene-system-redesign.md)
compares inspected RoboCasa365 and RoboTwin implementations with the current
household system and defines the next migration and quality criteria.
[Explicit scenes and portable asset packs](docs/native-scene-packs.md) documents
the first implemented migration for living room and bedroom, with shared profile
identities and source-asset inspection in the frontend.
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

Open **http://localhost:8766/** from this checkout. The launcher creates its own local environment
and opens your browser, following RoboGoGoGo's startup pattern. You do not need
to activate a virtual environment, install a simulator by hand, or clone
RoboGoGoGo/RoboPolicy separately. First app setup needs network access and may
take several minutes. Python 3.12 (or 3.11), or `uv`, must be available.

The homepage leads with Cedar & Sage, the room-scale kitchen. **Open Laundry**
opens Linen & Clay, with a searchable asset inspector, 21 movable items and
controls for appliance doors, storage, drawers and the tap lever.
Its screen uses the kitchen's camera bar, full-window viewport and Assets
sidebar, with station filters, grouped fixtures and persistent selection.
**Open Living Room** opens Oak & Ember with 17 movable objects, six pickup toys,
a working toy chest, media storage and a switchable lamp. **Open Bedroom**
opens Willow & Linen with 18 movable objects, a wardrobe, bedside drawers,
a dresser and a writing desk. Both use the kitchen interface and native
physics. [Household rooms and validation](docs/household-rooms.md).
The live living-room furniture and bedroom desk chair now retain attributed
Poly Haven meshes and 4K maps. **Detailed snapshot** in these rooms path traces
the current simulator state and displayed camera on demand; subsequent
interaction returns to fast native rendering. It creates no recording.
The opt-in [room daylight render](docs/room-lighting.md) anchors area lighting
to actual window geometry and produces denoised, traceable reset views across
the three household rooms without advancing physics.
**Material physics** on the homepage opens experimental native cloth, liquid
and elastic-cord fixtures. These have their own material solvers; robot contact
and integration into the complete household rooms remain open.
[Material physics, runtime profiles and checks](docs/material-physics.md).
In Living Room or Bedroom, **Room controls → Robot trial** runs a native Panda
pickup and displays its recording, grasp/lift measurements and downloadable
episode. The controller is scripted and uses privileged state from a preset
stationary stance. Train-to-basket placement is experimental and can fail.
[Robot task contracts, results and learning limits](docs/robot-household-tasks.md).
[Laundry room and transfer qualification](docs/laundry-room.md).
**Open Kitchen** opens Cedar & Sage
in a window-filling workspace. Select an item
in the right-hand **Assets** panel to jump to its camera view and highlight
it. **Full screen** hides the browser chrome where supported. The **Scene
check** tab resets the room and measures settled objects, appliance visibility
and authored storage-door sweeps.
The fridge faces the left aisle near the entry, with the microwave and pantry
counters moved toward the rear to clear its full door and freezer travel.
The live check uses the workstation's installed native RoboCasa profile.
Run `make kitchen-view` to freely orbit the room in a desktop MuJoCo window.
See [Kitchen asset sources and licenses](docs/kitchen-suites.md#kitchen-asset-sources-and-licenses)
for upstream credits, what we authored, and what remains unverified.

Choose **Open Workcell** under **Experimental lab** on the homepage for the
tabletop dataset workflow. **View run history** opens saved lab results.

1. Start with **Task composer · Build a sequence**. Choose a starter or
   move objects and destinations on the table plan under **Scene**.
2. Open **Skill sequence** to add or reorder `reach`, `pick`, `place` and `push`
   steps. Choose each object and destination; invalid sequences explain what
   needs fixing before execution.
3. Set **Variation** for layout, mass, friction, camera and lighting changes.
   **Save program JSON** keeps the authored task for reuse or direct commands.
4. Select **Preview environment** for a native 512×512 3D overview and task/wrist
   cameras. The table plan edits the layout; the preview shows actual physics.
5. **Generate episodes**, watch the active skill/attempt and physical outcomes,
   then **Inspect recordings** or **Export dataset ZIP** for RoboGoGoGo.

Use **Scenario components** to inspect compatible environment, robot, sensor rig
and program choices. **Save scenario JSON** and **Load scenario JSON** preserve
the full composition, generation settings and exact provider/component lock.

The existing workcell, two-Panda and ManiSkill teachers remain selectable.
[Task composer guide and limits](docs/task-composer.md).

For room-scale experiments, [kitchen suites](docs/kitchen-suites.md) combine
installed RoboCasa blueprints with fixture edits, held-out room splits, and
RoboScenario-authored tasks. They run and record through the native backend.

Recording defaults to 256×256 lossless RGB at 20 Hz, selectable up to 512×512.
Live JPEGs are throttled for viewing; the original synchronized frames remain in
recordings. A finished/stale snapshot is marked **Last frame** and survives refresh.
Browser controls are paced for watchable motion; slow hardware may lag.

Kitchen, Laundry, Bedroom, Living Room, Workcell, and Runs share RoboScenario's full-window layout, with cameras
on the left and the active inspector on the right. On phones the inspector sits
below the cameras. The fonts remain bundled with RoboGoGoGo, with no font CDN.

Each room has one current implementation. Living Room and Bedroom use
6.8 × 6.4 m rooms; Laundry uses 6.1 × 5.4 m. Furniture and robots retain their
sizes. Version selectors are removed; older bookmarked selections open the
current room. [Archive tags and native checks](docs/native-scene-packs.md).
On the prepared checkout, the living room includes scanned toys and a full-source cabinet
with two native drawers and two doors. Its manual controls and loaded-drawer
motion are checked; robot manipulation of the cabinet remains unqualified.
The bedroom includes the CAD dresser and framed CAD wardrobe, with checked
door/drawer movement and stored-item retrieval. Previous models and source snapshots
are retained under annotated Git tags `archive/rooms/2026-12-10/*` and
`runs/archives/rooms-before-current-20261210`; they are not product choices.

Use **Workcell** to choose a tabletop robot and task, edit the scene, and preview
or generate scripted demonstrations. Generation opens **Runs**, where you can
review Workcell previews and results, inspect recordings and download datasets.
Kitchen scene checks are still under **Kitchen → Scene check**.

The first preview or generation prepares the separate simulator environment. The app
shows queued/setup/generating/finished/error/stopped states, active-run count,
attempts, successes, failures and a run log. **Stop generation** preserves completed
and available partial recordings. Your runs survive app restarts; interrupted runs
are identified. Run links include `?run=…`, so refreshing keeps the selected run.

The workspace focuses on scene authoring and scripted data generation. It uses
RoboGoGoGo's native execution/inspection and RoboPolicy's dataset contract.
See [world authoring and robot bindings](docs/world-authoring.md) for exact scope.

```sh
make run PORT=8767                 # Choose another port
make run ARGS="--no-browser"       # Print the URL for remote/headless use
make stop                         # Stop the server started by make run
make foreground                   # Keep live logs in this terminal
make setup                        # Prepare the app without starting a server
./roboscenario --workspace /path/to/my-workspace
```

After setup, `make run` starts the server in the background and returns as soon
as the app is ready. Repeated launches reuse a matching server. The default
server log is `runs/workspace/server-8766.log`. From the monorepo root, use
`make roboscenario/run`, `make roboscenario/stop`, or `make roboscenario/foreground`.

To reload backend code, use `make stop` for a managed background server, or
Ctrl+C in the server terminal if it was started in the foreground. The launcher
refreshes changed local dependency copies, including
shared styles, while preserving generation data. An occupied port
belonging to another app is reported clearly. The service binds to loopback.
App dependencies stay in `.venv-launcher/`; default browser jobs, cache and the
separate simulator stay under ignored `runs/workspace/`. Existing robot runtimes
and experiments are not modified.

The initial physics path is qualified on Linux with working EGL rendering.
`MUJOCO_GL=osmesa` can select that native rendering driver when installed; other
platforms/drivers require separate qualification. The generator downloads no model
weights or robot datasets. Its simulator dependencies include their native assets.

## Supported native programs

| Recipe                        | Robot      | What it does                                                                             | Cameras                     |
| ----------------------------- | ---------- | ---------------------------------------------------------------------------------------- | --------------------------- |
| Task composer                 | Panda      | Authored multi-object sequences of reach, pick, place and push; bounded physical retries | Overview, task, wrist       |
| ManiSkill pick / stack / push | Panda      | Three upstream native motion-planning teachers in SAPIEN                                 | Base camera                 |
| Workcell pick and place       | Panda      | Grasp red block, lift, transport to blue tray, release and retreat                       | Overview, task, wrist       |
| Coordinated pot lift          | Two Pandas | Align to both handles, grasp together and hold the pot level                             | Overview, task, both wrists |
| Original red-block lift       | Panda      | Compact original lift reference                                                          | Task, wrist                 |

The world palette includes **21 asset types**: six procedural shapes/fixtures,
five robosuite objects and ten textured YCB scans. **Produce bench** and **Pantry
packing** presets assemble physical scan props. In Workcell pick-and-place,
choose the red block or a supported scanned fruit as the actual task target.
Only selected YCB objects download on first use; sources and hashes are pinned.
The scans retain [YCB's CC BY 4.0 attribution](https://ycb-benchmarks.s3.amazonaws.com/index.html). Props have
native collision geometry; dynamic props have mass/inertia. The editor keeps
props within table bounds and outside the reserved task region. The overview
shows robots, table, shelves and authored assets. The composer declares up to eight active objects, six destinations and eight
ordered skills, with six supported active kinds. Other recipes manipulate their
selected target or native pot; decorative props do not become task targets automatically. [External assets and project review](docs/asset-integrations.md)
records what is implemented and which upstream integrations remain candidates.

Workcell programs issue actual MuJoCo/robosuite controller actions; ManiSkill
recipes use native SAPIEN execution. Objects move through
contact dynamics. Independent outcomes require actual grasp/lift and settling;
placement additionally requires release inside the goal, and bimanual lifting
requires both grasps and an upright pot. These checks also apply when the saved
scene is opened through the RoboGoGoGo environment plugin.

**Composer evidence:** four task patterns cover mixed pick/place/push, different
shapes, a shared tray and multiple push goals. The final controller passed
24/24 episodes across twelve programs and
12/12 independent RoboGoGoGo action replays, including six push directions and
restoring a pick after a push.
Browser checks cover authoring, invalid-step blocking, native preview, execution,
ZIP export and phone layout. These are small teacher qualifications; see
[exact checks and retained failures](docs/task-composer.md#qualification).

**Scanned-target evidence:** 18/18 placements succeeded across strawberry,
lemon and orange (six layouts each). Both policy-data splits load and saved
scenes reopen in RoboGoGoGo. The fresh browser/download path also passed.

**Earlier workcell evidence:** six layouts for each initial program completed successfully
(12/12 attempts) with physical grocery props. This is a small scripted-teacher
qualification, not a learned-policy score or a general success guarantee. See
[qualification](docs/validation.md) for tests, seeds and limitations.

The teacher uses privileged simulator poses. Learner observations contain robot
EEF pose/gripper state and named cameras. No downstream learning improvement,
cross-robot transfer or sim-to-real result is claimed. The original RG Mobile Duo
and proposed ALOHA integration remain separate from this qualified two-Panda binding.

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
./roboscenario generate --program my-program.json --output runs/my-program --report
./roboscenario generate --config examples/composer-sort-and-push.json --output runs/composed --report
./roboscenario generate --config examples/red-block.json --output runs/experiment --dry-run
./roboscenario generate --config examples/workcell.json --output runs/workcell --report
./roboscenario generate --config examples/dual-panda.json --output runs/dual-panda --report
```

The default job attempts **two training layouts and one validation layout**.
The browser defaults to 256×256 RGB; direct commands and the example JSON default
to 128×128. The original direct default records `agentview` and `robot0_eye_in_hand` at 20 Hz,
with at most 220 transitions. Workcell examples declare their three/four cameras and 400/320-step bounds.
Composer examples allow 1600 transitions for the full sequence, with independent
per-skill deadlines and at most 2400 transitions overall. Edit the explicit seeds and limits in the JSON;
there is no infinite retry-until-success loop. Scene variations use the native
seeded object placement/yaw/size and robot initialization. Behavior parameters are recorded; the original recipe varies approach/lift height,
feedback gain and close duration, while workcell programs currently vary feedback
gain and use fixed stage heights/durations. These are variations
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

All named streams remain archived; the convenience loader currently uses only
`agentview`. New robot state/action dimensions are 8/7 for single-arm and 16/14
for dual-arm; distinct contracts are kept separate. Installing RoboScenario's
simulator extras registers the `roboscenario` environment provider for Core's
`make_environment`; it does not add a browser catalog card automatically.

This qualifies dataset consumption, not a learned robot skill. The first goal is
a traceable data supply; training and held-out policy evaluation need their own
budget and native task protocol. RoboPolicy's optional GoalBC model can consume
this index, but its existing ColorReach evaluation is not a Panda Lift evaluator.
For other model families, export through a separately qualified native adapter;
do not silently discard cameras, timestamps or action semantics.

## Files and storage

| File                                                                            | Meaning                                                                                                                                         |
| ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `examples/red-block.json`, `examples/workcell.json`, `examples/dual-panda.json` | Versioned job configuration: recipe, split seeds, camera size, step budget                                                                      |
| `scenario.json`                                                                 | Source-code hashes, recipe/version, allowed learner inputs, seed-demo count, completion flag                                                    |
| `summary.json`                                                                  | Attempted/successful/error counts and per-attempt status, parameters, validator outcomes, episode hashes and time                               |
| `train-*.zip`, `validation-*.zip`                                               | Existing `robogogogo-workbench-episode-v1` archives: T+1 observations, T actual actions, rewards, flags, named cameras and per-step diagnostics |
| `dataset.json`                                                                  | Optional existing `robopolicy-dataset-v1` index, not a new trajectory format                                                                    |
| `report.html`                                                                   | Optional RoboGoGoGo offline inspector                                                                                                           |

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

The [native ManiSkill teachers](docs/maniskill-teachers.md) add pick, stack and
push generation alongside the authored single/dual-arm workcells. **Export
dataset ZIP** transfers verified experience into RoboGoGoGo's Datasets page;
export no longer requires installing RoboPolicy. Teacher qualification and the
initial unsuccessful learned baseline are documented separately.
