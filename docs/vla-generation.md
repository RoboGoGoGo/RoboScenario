# Generating household tasks and demonstrations for VLA policies

The [two-cup pilot](kitchen.md#compare-two-cups) tests object and
destination choice under matched resets. It uses a parked mobile arm,
a front camera and a wrist camera. Weak-grip and stationary controls
remain available for evaluation.

## Choose a task

From a RoboScenario checkout with Python 3.11 or 3.12, run the following
commands. The launcher prepares the required dependencies on first use.

```sh
./roboscenario tasks
./roboscenario tasks --scene home_kitchen
./roboscenario tasks --json > tasks.json
```

The workspace offers 177 scene and goal combinations. In Home kitchen
[choose one or two ingredients](kitchen.md#change-counter-items).
Its 169 commands include [56 storage transfers](kitchen.md#storage-transfers),
[14 refrigerator deliveries](kitchen.md#refrigerator), [eight island deliveries](kitchen.md#drive-to-island),
[16 island shuttle commands](kitchen.md#island-shuttle),
[16 stacked pantry commands](kitchen.md#stacked-pantry-items), eight pickups and bowl transfers, five two-cup
commands, [20 cutting board commands](kitchen.md#cutting-board)
and [26 open counter commands](kitchen.md#open-counter).
Galley and Corner each support lifting
the cortado mug and placing it by the grinder. The SCARA bench supports moving either relay to either
target. Count repeated layouts and object choices separately from skills.
The two robot families have different joints and camera channels.

Use `./roboscenario tasks --diagnostics` to inspect the legacy inventory
of test controllers and candidates. Camera tracking, door rollers, joint
probes and kinematic docking are excluded from workspace VLA collection.
A candidate needs a reachable grasp, clearance and outcome checks before
it can enter the manipulation catalog.

## Record and inspect a scene

Use a fresh output directory for each export. The first command records
missing examples and checks the exported observations and commands. The
second checks the saved examples again without collecting more data.

```sh
make vla ARGS="--scene home_kitchen --output runs/home-vla"
./roboscenario check-workspace --scene home_kitchen
```

Open [Home kitchen](http://localhost:8766/?scene=home_kitchen&task=mug_grinder)
and select **VLA** on the trial timeline. Check how the fingers close on
the mug, when the mug leaves the counter and which actions follow each
image. Home kitchen starts at seed 100. Change **Start seed** before recording to
vary both cup positions and torso height. Each ZIP contains a manifest,
observations and commands. See the [recording guide](robot-sensors.md)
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
compares two braking profiles.

## What RoboCasa365 illustrates

The [Home Kitchen composite task plan](kitchen-composite-tasks.md)
compares the two catalogs and their success checks. It proposes 30
activities with 50 verified demonstrations each, starting with a fruit
bowl assembled over multiple trips.

The [RoboCasa365 paper](https://robocasa.ai/assets/robocasa365_iclr26.pdf) describes 65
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

## Test instruction following

Start with the [two-cup collection plan](kitchen-collection-plan.md).
In the seed 7 pilot, all 21 lift action chunks also occur at the start
of placement. The paired collector keeps two distinguishable cups in
view and checks the unrequested object independently. Evaluate a learned
policy on the same starts with correct, swapped and blank instructions.
Reserve a sixth combination and the Corner layout for evaluation.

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

Before expanding to more rooms, repeat the mug transfer with a
different fixture in a second room. Track which parts required new code
or manual adjustment. That is the first test of whether the generator can
support the [wider research roadmap](roadmap.md).

The larger numbers are scenarios for estimating capacity. A task family
here can cover many object choices and goal combinations. Comparing counts
with another benchmark requires matching the task definitions, robot,
control interface and evaluation protocol.
