# Can the arm choose the right cup and destination?

## Two-cup qualification result

The [paired collector](kitchen.md#compare-two-cups) passed its first
qualification in Home kitchen with the parked RoboAssets `mobile_panda`.
Batch `kitchen-choice-01` used seeds 100 through 111. The cortado mug
started on the left in six front views and on the right in six. Each
start had identical initial observations across all five commands.
Both cups and both landmarks were visible at reset, with at least
119 pixels per instance in the front image.

The teacher succeeded on **60 of 60 manipulations**, twelve per command.
The unrequested cup moved at most 0.266 mm. Scoring the same traces
against the other four commands produced zero passes in 240 checks.
All twelve stationary controls passed and all twelve weak grasps failed
as intended. The export excludes those 24 controls. It contains 3,780
observation–action pairs. All exported efforts matched the simulator traces.

The batch used about 2.5 GiB including four HD views for the ten
manipulations at seeds 100 and 101. The separate export used 295 MiB.
Treat these starts as development data even though the collector writes
them under `train/`. The next experiment tests whether a learned policy
changes its choice when the instruction changes and follows the requested
object when the cups exchange positions. Keep SCARA data separate.

## What the original single-mug pilot tells us

The [existing kitchen batch](kitchen.md) at seed 7 has **one physical start**.
The lift contributes 21 observation–action pairs and placement contributes
56. Comparing the two raw effort arrays shows the entire 525-tick lift is
also the beginning of placement. All 22 shared observations match, including
the lift's terminal sample. Comparing front and wrist RGB, joint positions,
velocities and the next effort chunk gives **56 distinct observation–action
pairs if instruction text is ignored**. The lift recording ends exactly where
a lift policy would need to learn to stay raised while a placement policy
continues. Add a sustained raised phase over the same time window as the
transfer and score both at a common horizon.

All three floor plans use the same coffee station. In the single-mug collector,
the mug shifts by up to 25 mm and torso height by up to 15 mm. More seeds
exercise small perturbations of that setup. Object choice requires a second
movable body, a visible difference between the cups and a shared start
that reveals nothing about the requested target.

### Selecting the second cup

| RoboAssets item | Distance between side grasp sites | Site height above counter | Decision |
| --- | ---: | ---: | --- |
| `cortado_mug` | 64 mm | 46 mm | Keep as the baseline |
| `porcelain_demitasse` | 56 mm | 32 mm | Qualified in Home kitchen |
| `cold_brew_glass` | 74 mm | 128 mm | Defer until approach clearance is measured |
| `stoneware_diner_mug` | 86 mm | 53 mm | Exceeds this gripper's 80 mm maximum opening for this grasp |

The normal approach opens to 76 mm. A 75 mm wide glass leaves very little
clearance. The demitasse also has a lower mass and a different shape and
finish from the mug.

A preliminary Home kitchen screen used the RoboAssets L1 demitasse **alone**
in the mug slot. The grasp and release poses lowered the torso by 14 mm
and moved each finger inward by 4 mm. With the existing trajectory and
[physical scorer](../src/roboscenario/kitchen/outcomes.py), seeds 7, 17 and
29 gave six successful lifts or placements at 4 N per jaw. All three weak
lifts at 0.05 N per jaw were rejected. These in-memory physics checks cover
one object at a time. They provide no paired-scene, image or policy evidence
and contribute zero demonstrations to the dataset.

## First collection design

Use two clear pickup positions and two separate landing regions anchored to
the grinder and the coffee beans. Keep the kitchen's original assets and
record the scenario-specific transforms. Check clearance and visibility
before accepting a reset. If the worktop is too crowded, change the station
layout in RoboAssets and requalify it. Never move a prop after reading the
instruction.

| Command | Cortado mug | Porcelain demitasse | What it tests |
| --- | --- | --- | --- |
| Lift and keep raised | Train | Train | Which object to grasp |
| Set down in front of the grinder | Train | Train | Same destination, different object |
| Set down in front of the coffee beans | Train | Reserve | Same object, different destination and a novel combination |

These are six goals using two manipulation skills. Reserve the demitasse
by the beans before developing the controller. Use matched hold-still and
weak-grip attempts for evaluation. Exclude both from positive manipulation
counts. Rescore successful trajectories against alternative
development goals to catch false positives. Keep the reserved combination
out of these checks.

### Implementation and next experiment

1. **Represent the scene independently of the command.** Replace the
   single `ITEM` in [Station](../src/roboscenario/kitchen/station.py) with
   stable instance IDs, per-object grasp sites and goal regions. Start
   from a common neutral arm pose. Save both objects' poses and velocities,
   arm state and scene geometry. Require identical reset hashes and first
   policy images across commands. Counterbalance left and right positions.
2. **Simulate both cups.** Keep both dynamic for every command. Attribute
   finger and support forces by body. Reject the wrong grasp, contact with
   the fixture, drops and scenery overlap. The bounds are an 80 mm
   lift sustained for 100 ms, at most 5 mm of movement by the other cup
   and upright release within 25 mm of the target for the final 100 ms. Test the
   scorer with deliberately wrong trajectories and a failed grip.
3. **Record and replay.** Extend [batch planning](../src/roboscenario/kitchen/batch.py),
   camera replay, scoring and export together. Include both object IDs,
   requested object, destination and attempt ID in the manifest and file
   identity. Preserve earlier batches. Show the new commands in the same
   scene picker and camera grid only after they pass qualification.
4. **Next, test learning.** Use the two 224 × 160 RGB streams, joint positions,
   velocities and instruction at 10 Hz. Each label is the next 25 × 12
   joint efforts at 250 Hz for the current robot. Keep depth for review
   initially. Keep object IDs, contacts, targets and teacher poses out of
   learner inputs. Round-trip one split through the [LeRobot converter](../scripts/export_kitchen_lerobot.py)
   and compare actions, images and text to the source. Run the learned
   policy in closed loop, feeding it fresh observations after every chunk.

## When to scale

The following budgets are proposed caps. Each row is a separate stage.
Each start restores the exact same state for every command in that row.
The attempt budgets include failed manipulations. Each collection start
adds one hold and one weak-grip control, so qualification costs 84 runs
before retries. Log retries separately.

| Stage | Starts | Manipulation attempts | Decision |
| --- | ---: | ---: | --- |
| Home qualification | 12, six per object order | 12 × 5 = 60 | Require at least 10 passes per goal and eight starts passing all five. Require the scorer to reject every wrong-goal control. |
| Learning pilot | 40 Home and 12 Galley | 200 training and 60 validation | Check whether language changes the physical outcome. Keep development attempts separate. |
| Training expansion | Up to 250 new Home starts | Up to 1,250 | At 80% acceptance this yields 1,000 training episodes. Report the actual yield by goal. |
| Frozen evaluation | 20 new Home and 20 Corner | 40 × 6 = 240 per policy condition | Report familiar goals and the reserved combination separately in each room. |

Require successful replay, correct timing and target visibility for every
accepted episode. Inspect both cups before approach and the requested landing
region before release. Log rejected resets, retries, simulation errors and
near-duplicate paths. Keep all variants of a start in one split.

For the learning pilot, compare a frozen policy with correct, swapped and
blank instructions on the same validation starts. Score against the original
request. Report object choice, destination, bystander motion and the fraction
of starts where **both** contrasting requests succeed. Check that choices
change when the words change and follow the cup when positions swap.
If the result is indistinguishable from ignoring language, inspect the
trajectories and learner before collecting more. Freeze the policy and
evaluation protocol before opening the reserved cases.

The seed 7 lift and placement together used about 24 MiB for raw traces and
sensor captures, plus 143 MiB for four HD views. Render HD for review
samples and failures with
saved motion. Retain the policy observations for every accepted episode.

## What to add after the pilot

| Proposed instruction | Additional evidence needed |
| --- | --- |
| Put the named cup on a serving tray. | Verify support by the tray after release and check that the cup remains inside its rim. |
| Take the named cup off the tray and return it to the counter. | Start with both cups on the tray. Check clearance over the rim and the final support surface. |
| Serve both cups in the requested order. | Carry the physical state across moves. Verify the order and preserve the first placement during the second grasp. |
| Move a cup from a different preparation counter. | Qualify a new worktop height, approach and grasp geometry. Keep navigation outside the claim until wheel actions are recorded and scored. |

Use the same sources, scorer tests and learning checks for each addition.
Report changes in the original cup-choice tasks after learning each new task.
