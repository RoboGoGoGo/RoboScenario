# Generating household tasks and demonstrations for VLA policies

Can a robot put the requested carton in a drawer, close the drawer and
leave the other carton alone? A useful vision-language-action (VLA)
dataset lets us ask that question twice from the same start, changing
only which carton we request. It also lets us test the policy in a kitchen
it has never seen.

The [countertop suite](kitchen.md) runs a simplified version of this
sequence with a six-axis arm, a fingertip operating a projecting pull and
two cartons. The broader experiment below calls for a handle grasp and
transfer to a new kitchen. The workspace catalog and countertop suite
use separate commands.

## Choose a task

From a RoboScenario checkout with Python 3.11 or 3.12, run the following
commands. The launcher prepares the required dependencies on first use.

```sh
./roboscenario tasks
./roboscenario tasks --scene restaurant_kitchen
./roboscenario tasks --payload-kg 0.5 --json > tasks.json
```

The inventory lists two kinds of entries.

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

## Record and inspect a scene

Use a fresh output directory for each export. The first command records
missing examples and checks the exported observations and commands. The
second checks the saved examples again without collecting more data.

```sh
make vla ARGS="--scene espresso_bar --output runs/espresso-vla"
./roboscenario check-workspace --scene espresso_bar
```

Open the [espresso bar](http://localhost:8766/?scene=espresso_bar&task=half_glass_door.leaf)
and select **VLA** on the trial timeline. Compare a powered push against
the motor-off control. Inspect when the roller makes contact, how far
the door travels and which actions follow each image. Each ZIP contains
a manifest, observations and commands. See the [recording guide](robot-sensors.md)
for the file layout and replay checks.

## Decide what qualifies for training

A successful replay shows that the recorded actions reproduce the
measurements. Before admitting a demonstration to a training set, check
what the learner could see and which mechanism caused the outcome.

| Check | Evidence to review |
| --- | --- |
| Action and outcome | The commanded robot causes the required motion. Label fixture tracking as camera control. Exclude direct joint probes from robot demonstrations. |
| Visual evidence | Inspect actual policy frames before contact, during the interaction and after release. Check for occlusion, clipping and a visible destination. |
| Instruction contrast | Restore the same physical state for an alternative instruction and a control. Score each attempt against its own goal. |
| Timing | Check every observation and its following command interval. Keep the terminal observation separate. |
| Variation | Count distinct starts, objects, environments and skills separately. Check for repeated paths and long idle tails. |
| Evaluation | Keep matched starts together when splitting datasets. Retain failed attempts and errors separately from positive demonstrations. |

The [relay trials](../README.md#transfer-relays-with-the-scara) provide
a small check of object choice, destination choice, holding and a weak
grip. The [café experiment](../README.md#check-whether-the-café-load-shifts)
compares two braking profiles. Neither demonstrates the proposed drawer
sequence.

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

Choose a robot with a gripper that can grasp both the handle and either
carton. Place two distinguishable cartons and a closed drawer within reach. Bind the requested carton, distractor, handle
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
   together. Reject ambiguous references. Use the archived [task composer](https://github.com/RoboGoGoGo/RoboScenario/blob/1df2c4c9cc49bb542f69e0b0442953cc75b3a0e3/docs/task-composer.md)
   and [kitchen experiments](https://github.com/RoboGoGoGo/RoboScenario/blob/1df2c4c9cc49bb542f69e0b0442953cc75b3a0e3/docs/kitchen-suites.md) as design references.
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
  state, instructions, stage boundaries and controller units. Keep joint efforts, wheel angles and camera position
  commands separate when they have different meanings or time bases.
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
