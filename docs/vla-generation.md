# Generating household tasks and demonstrations for VLA policies

Can a robot put the requested carton in a drawer, close the drawer and
leave the other carton alone? A useful vision-language-action (VLA)
dataset lets us ask that question twice from the same start, changing
only which carton we request. It also lets us test the policy in a kitchen
it has never seen.

RoboScenario can already record contrasting commands for a Panda arm in
prepared scenes. **The next proposed milestone is to generate and verify
a complete manipulation sequence from the objects and fixtures in a room.**
The drawer example below is a design for that experiment.

## Choose a task

From a RoboScenario checkout with Python 3.11 or 3.12, run the following
commands. The launcher prepares the required dependencies on first use.

```sh
./roboscenario tasks
./roboscenario tasks --scene restaurant_kitchen
./roboscenario tasks --payload-kg 0.5 --json > tasks.json
```

The inventory reads the program registry and scene descriptions. It
separates three kinds of entries.

- **Panda programs** have a sampled controller and a physical scorer.
  The table counts each goal once per profile. The original `transfer`
  profile is a subset of `sort`.
- **Workspace controllers** bind actions to a specific scene and robot.
  The pinned scenes provide 267 bindings across 42 scenes. They include
  5 SCARA commands, 30 roller door pushes, 18 mobile commands, 42 camera
  inspections and 172 camera tracking tasks. In a tracking task a separate
  probe moves the fixture. The recorded robot action controls the camera.
  See the [recording guide](robot-sensors.md) for the different action spaces.
- **Candidates** name an object or joint and a state threshold. At a
  0.5 kg payload limit the inventory finds 305 potential lifts and 172
  joints without a robot operator. For example, the restaurant kitchen
  has a serving cloche to lift and a service door with a roller controller.
  A lift candidate needs a reachable grasp, clearance and contact checks
  before we can count a demonstration. Repeated instances count separately.

| Panda profile | Goal IDs | Movement goals | Geometry |
| --- | --- | ---: | --- |
| `sort` | `red-lift`, `green-lift` | 2 | Built in |
| `sort` | `red-return`, `green-return` | 2 | Built in |
| `sort` | Each of `red`, `green` paired with `blue` or `orange` | 4 | Built in |
| `sort` | Two transfers joined by `-then-`, using each package and target once | 4 | Built in |
| `mug` | `rim` | 1 | Local LIBERO mug meshes |
| `drawer` | `close` | 1 | Local LIBERO cabinet |

The 14 movement goals share skills. Each profile also has one keep-still
control, called `still` on the package bench and `hold` elsewhere.

## Generate and check ordered transfers

Choose a fresh output directory. This small run needs no external assets.

```sh
out=runs/workspace/vla/sort-example
./roboscenario python examples/generate_paths.py "$out" --task sort \
  --train 2 --development 1 --test 1 --paths 1 --workers 2
./roboscenario vla contrasts "$out"
./roboscenario vla mix "$out"
```

The [example](../examples/generate_paths.py) collects 13 attempts per
layout and replays all 52. Every instruction on a layout starts with
the same physics state and camera images. The example reserves
`green-orange-then-red-blue` on every layout. If all attempts succeed,
22 movements and two holds qualify for training. With the Python API,
set `reserved_goal` explicitly. Repeat `--goal` to select a subset.

```sh
./roboscenario python examples/generate_paths.py runs/workspace/vla/order-pair \
  --task sort --goal red-blue-then-green-orange --goal green-orange-then-red-blue \
  --seed 100 --train 1 --test 1 --paths 1
```

Both orders finish with the same arrangement. To distinguish them, the
scorer checks which package the fingers contacted first and splits the
motion at the highest tool position between contacts. Each transfer must
lift the requested package more than 45 mm with both pads, release it
within 12 mm of the target and leave the other package undisturbed. The
first package must stay on target through the second transfer. A return
requires the same lift and release at the original position. A lift alone
requires the gripper to keep supporting the raised package for the last
six observations.

After replay, `vla contrasts` scores each successful trajectory against
all 12 other package goals. Inspect `ambiguous` for trajectories that
satisfy more than one goal. These checks reuse recorded states and add
zero demonstrations. A policy still has to solve the reserved instruction
on fresh resets.

See [Python paths and replay](vla.md#generate-paths-in-python) for
custom controllers, resuming a collection and reading training samples.

The [sampled path study](path-study.md) covers package transfer, mug
transfer and drawer closing. Of 1,152 simulated attempts, 772 qualified
for training under the study's split, including holds. The learner predicted a complete
path from the first images, tool position and instruction. The study
leaves visual correction during motion and transfer to new rooms open.

## Reproduce a mixed collection

For a larger run, set `LIBERO_ASSETS` to the local directory containing
`turbosquid_objects` and `articulated_objects`. The [asset guide](vla.md)
describes the mesh and cabinet inputs. These commands write local data.

```sh
root=runs/workspace/vla
./roboscenario python examples/generate_paths.py "$root/sort-41000" \
  --task sort --seed 41000 --train 80 --development 8 --test 8 --paths 1 --workers 4
./roboscenario python examples/generate_paths.py "$root/mug-42000" \
  --task mug --seed 42000 --train 36 --development 6 --test 6 --paths 2 --workers 4 \
  --asset "$LIBERO_ASSETS/turbosquid_objects"
./roboscenario python examples/generate_paths.py "$root/drawer-43000" \
  --task drawer --seed 43000 --train 36 --development 6 --test 6 --paths 2 --workers 4 \
  --asset "$LIBERO_ASSETS/articulated_objects/white_cabinet.xml"
./roboscenario vla contrasts "$root/sort-41000"
./roboscenario vla mix "$root/sort-41000" "$root/mug-42000" "$root/drawer-43000"
```

| Profile | Starts | Attempts | Training movements | Training holds | Development | Test |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Package sorting | 96 | 1,248 | 880 | 80 | 96 | 192 |
| Mug transfer | 48 | 144 | 72 | 36 | 18 | 18 |
| Drawer closure | 48 | 144 | 72 | 36 | 18 | 18 |
| **Total** | **192** | **1,536** | **1,024** | **152** | **132** | **228** |

All 1,536 scripted attempts passed the physical checks and replay.
The 1,024 training movements span 152 starts. They include 320 single
package transfers, 160 lifts, 160 returns, 240 ordered sorts, 72 mug
transfers and 72 drawer closures. The package scorer rejected all 14,976
alternative instructions, including 384 reversed orders. Of the 228 test
episodes, 88 hold out an order on training or development layouts and
140 use new layouts. Report these groups separately.

The two routes per mug and drawer start vary in how much they differ.
The median peak separation of the measured tool paths was 16.9 mm for
mugs and 2.3 mm for drawers on the 36 training pairs in each profile.
Use `vla diversity` to check this before increasing the path count.

The [training reader](vla.md) yields 134,112 pre-action samples with
holds included. Each has 96 × 96 front and wrist RGB, proprioception
and an instruction. The target is world XYZ and signed finger force.
A fixed 92-step policy would truncate a 200-step ordered sort. Use
`TrainingSet.samples(chunk_size=16)` with the supplied action masks to
read both lengths without crossing resets.

These counts measure scripted data collection on prepared benches.
The ten-family target below still requires other skills, and evaluating
a learned policy in a new room remains a separate experiment.

## What RoboCasa365 illustrates

The [RoboCasa365 paper](https://arxiv.org/abs/2603.04356) describes 65
atomic tasks and 300 composite tasks across 2,500 kitchen environments.
The authors used language models to propose activities and task blueprints,
then implemented the tasks in code. Their [dataset overview](https://robocasa.ai/docs/build/html/datasets/datasets_overview.html)
reports 100 human demonstrations for each of 300 pretraining tasks and
roughly 10,000 MimicGen demonstrations per task for 60 atomic tasks.
Separate target data covers 50 tasks in 10 held-out kitchens.

These figures illustrate two different engineering problems. Adding a
task requires a feasible reset, a controller and a way to judge success.
Collecting more examples of a working task requires reliable variation,
replay and filtering. We propose measuring both separately.

## Proposed first experiment

> Put the red carton in the top drawer and close it.

Start with one stationary Panda, two distinguishable rigid cartons and a
closed drawer within reach. Bind the requested carton, distractor, handle
and drawer interior to named scene instances. Check gripper clearance,
collision-free reach, drawer travel and space for the carton throughout
closure. Record why a proposed setup was rejected.

| Stage | Teacher action | Evidence from the simulator |
| --- | --- | --- |
| Open | Approach the handle, grasp, pull and release | Contact with the handle precedes travel. The opening clears the carton. |
| Retrieve | Grasp the requested carton and lift | The correct carton leaves its support under gripper control. |
| Store | Carry, lower, release and withdraw | The carton rests fully inside the drawer and the gripper clears it. |
| Close | Push the drawer shut and withdraw | The drawer reaches its closed tolerance. The carton stays inside and the distractor remains undisturbed. |

Run all four stages in one simulation without resetting between them.
Define travel, load, settling and disturbance thresholds before collection.
The evaluator checks the recorded state over time independently of the
teacher's stage labels. A closed drawer alone would give credit for doing
nothing.

Restore the same physical start for a different carton, a request to
leave the drawer open and a request to keep still. Execute each command
separately. Test the evaluator with the wrong carton, a dropped carton,
a retained grasp, a blocked drawer and a timeout. Record simulator errors
separately from physical failures. Keep failed attempts for diagnosis.

## Proposed implementation order

1. **Build reusable teachers.** Start with reach, grasp, lift, transport,
   place, insert, pull, push, rotate and press. Give each skill entry
   conditions, a measurable outcome, a time limit and a bounded retry
   policy. Record every retry. Use [RoboAssets](https://github.com/RoboGoGoGo/RoboAssets)
   for geometry and mechanisms and [RoboPhysics](https://github.com/RoboGoGoGo/RoboPhysics)
   for contact and motion. Recheck feasibility whenever a fixture changes.
2. **Generate tasks from object roles.** Extend the [candidate generator](curriculum.md)
   to bind the same skills to different rooms. Generate the instruction,
   initial state, allowed observations, action budget and success checks
   together. Reject ambiguous references. Use the archived [task composer](task-composer.md)
   and [kitchen experiments](kitchen-suites.md) as design references.
   Their controllers need fresh qualification in the current simulator.
3. **Vary one factor at a time.** Separate changes in geometry, object
   identity and dynamics from appearance, lighting and camera placement.
   Move the front camera sideways by 20 mm in each direction on matched
   starts. Compare front and wrist views together against wrist alone.
   Report grasp, lift, placement error and hold success separately.
4. **Scale collection after replay works.** Schedule independent attempts,
   resume interrupted batches and verify saved controls against the
   original reset. Track rejected layouts, duplicate trajectories, manual
   corrections and verified demonstrations per CPU-hour or GPU-hour.
   Include failed attempts in the resource budget.

## Proposed dataset and evaluation rules

- **Preserve timing and control semantics.** Pair each observation with
  the commands up to the next observation. Keep the terminal observation
  without a target action. Store timestamps, camera calibration, robot
  state, instructions, stage boundaries and controller units. The current
  [Panda interface](../README.md#control-a-robot-from-python) uses world XYZ
  and finger force at 25 Hz. Qualify orientation control and mobile base
  commands separately before using them for new tasks.
- **Separate teacher and learner access.** Record privileged geometry,
  object identities, contacts, evaluator results and replay state outside
  the learner inputs. Keep the declared camera and proprioception channels
  explicit. Export compatible episodes to a [LeRobot dataset](https://robocasa.ai/docs/build/html/datasets/using_datasets.html)
  and reload it to check images, timestamps, instructions and actions
  against the source. Record provenance and redistribution terms for
  each asset and dataset before release.
- **Reserve evaluation cases first.** Group variants of the same room
  and matched start together. Reserve object–destination combinations,
  camera poses and complete skill sequences. Report familiar tasks in
  new rooms separately from unseen combinations. Count each physical
  attempt once, regardless of camera count or instruction paraphrases.
- **Measure learning through fresh execution.** Train a candidate in
  [RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy) and compare it
  with its frozen parent on matched starts. Compare practice selected
  from development failures with uniform sampling under the same command
  mix, collection budget and training budget. Report gains, regressions,
  errors and retained skills across multiple independent fits.

## Collection targets

These are planning estimates. Count layouts by distinct physical arrangements
and demonstrations by successful, replay-verified training episodes.
Report holds separately and exclude them from the manipulation totals.

| Proposed stage | Task families | Layouts | Manipulation demonstrations | Evidence to advance |
| --- | ---: | ---: | ---: | --- |
| Stationary arm | 10 | 20 | 1,000 | Verified contact, correct scoring and a training round trip |
| Household variation | 30 | 100 | 10,000 | Transfer to reserved rooms and object identities |
| Multi-step tasks | 100 | 500 | 100,000 | Ordered execution and success on unseen skill combinations |
| Broader collection | 365+ | 2,500+ | 1,000,000 | Measured learning benefit, retention and collection cost |

For the first ten families, start with picking up an item, placing it on
a surface, inserting it into a container, retrieving it, opening and
closing a drawer, opening and closing a cabinet, pushing an item into a
region and pressing a button. Report coverage per family so easy tasks
cannot hide missing skills.

Before expanding the collection, repeat the carton experiment with a
different fixture in a second room. Track which parts required new code
or manual adjustment. That is the first test of whether the generator can
support the [wider research roadmap](roadmap.md).

The larger numbers are scenarios for estimating capacity. A task family
here can cover many object choices and goal combinations. Comparing counts
with another benchmark requires matching the task definitions, robot,
control interface and evaluation protocol.
