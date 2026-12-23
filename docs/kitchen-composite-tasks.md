# Home Kitchen composite tasks and the RoboCasa365 gap

**Development status.** The [multi-trip guide](kitchen.md#multi-trip-activities)
covers three continuous meal jobs, 16 storage routes and two-bowl fruit sorting
in the RoboAssets Home Kitchen with the single-arm Mobile Panda. This adds 137 instructions
to the 1.0 baseline. The comparison below uses the original baseline.

The proposed milestone is **30 distinct activities with 50 verified
demonstrations each**, or 1,500 new episodes. Aim for 5–15 meaningful
stages per activity. These are planning targets. Existing single-item
recordings remain useful for testing individual skills. Track their
coverage separately from this collection.

## What the counts mean

A **command** specifies one instruction. An **activity** defines the job
and the conditions for completing it. A **demonstration** is one successful,
replay-verified execution. Changing the fruit, placement side, camera or
wording can add useful variation while preserving the same activity.

| Evidence | What it measures |
| --- | --- |
| RoboScenario 1.0 Home Kitchen | 169 commands in one authored kitchen. The 56 storage commands come from seven routes, four groceries and two destination sides. |
| RoboCasa365 | 65 atomic tasks and 300 composite tasks grouped into 60 activities across six categories. The release includes over 2,500 kitchen scenes. |
| RoboCasa365 composite tasks | The median is four subtasks. Of 300 tasks, 105 have at least five subtasks, 38 have at least eight and the maximum is 16. The metadata marks 219 as requiring mobile manipulation. |

The [RoboScenario catalog at revision 3ad83a6](https://github.com/RoboGoGoGo/RoboScenario/blob/3ad83a6edfcc6b04c49ee004a26e8eca95c0b046/src/roboscenario/kitchen/station.py)
has 36 commands that deliberately move two groceries. These comprise 12
ordered board placements, six swaps, six exchanges and 12 pantry
rearrangements. The other 133 move one grocery or cup. This count excludes
fixtures, supporting objects and incidental motion. A one-item retrieval
can still require handle contact, extraction, driving and careful release.

The [RoboCasa365 paper](https://robocasa.ai/assets/robocasa365_iclr26.pdf)
and [composite catalog](https://robocasa.ai/docs/build/html/tasks/composite_tasks.html)
describe the task taxonomy. To reproduce the distribution, select entries
where `activity` differs from `Atomic` in the pinned
[task metadata](https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/docs/composite_tasks/task_attributes.json).
Count `num_subtasks` and entries where `moma_required` is `Yes`.
RoboScenario event timestamps and RoboCasa subtask counts use different
definitions. Dividing 169 by 365 would give a misleading measure of progress.

## What makes a task harder

The examples below summarize the linked RoboCasa success checks. A final
state check can accept several action orders. The instruction and the
checks together determine what evidence a demonstration provides.

| RoboCasa task | Subtasks | What must be true at completion | Capability to add in Home Kitchen |
| --- | ---: | --- | --- |
| [SetupSodaBowl][soda] | 8 | Both drinks are in the ice bowl, the bowl remains on the dining counter and the gripper is clear. | Make a second trip without displacing the first delivery. |
| [BuildAppetizerPlate][plate] | 11 | Cheese, meat and a vegetable share the plate on the dining table, with the gripper clear. | Select three requested categories and fit them on one surface. |
| [StoreDumplings][dumplings] | 11 | Each container holds exactly two dumplings. Both containers are in the refrigerator and the gripper is clear. | Count contents, then transport loaded containers without spilling. |
| [MixCakeFrosting][mixer] | 5 | Butter and both sugar cubes are in the mixer bowl, the head is closed and the speed control is on. | Combine ingredient placement with appliance operation. |
| [MoveFreezerToFridge][freezer] | 2 | The meat is on a fridge rack, both compartments are closed and each unrelated item remains in its original compartment. | Restore fixture state and protect other groceries. |

The freezer example illustrates why length alone is a poor difficulty
measure. Even two labeled subtasks can impose several simultaneous
conditions on the kitchen at the end.

[soda]: https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/robocasa/environments/kitchen/composite/serving_beverages/setup_soda_bowl.py#L127
[plate]: https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/robocasa/environments/kitchen/composite/filling_serving_dishes/build_appetizer_plate.py#L110
[dumplings]: https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/robocasa/environments/kitchen/composite/storing_leftovers/store_dumplings.py#L190
[mixer]: https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/robocasa/environments/kitchen/composite/baking/mix_cake_frosting.py#L95
[freezer]: https://github.com/robocasa/robocasa/blob/e1e5355827e76b937255d252d053017e9a225bbd/robocasa/environments/kitchen/composite/loading_fridge/move_freezer_to_fridge.py#L95

## RoboScenario 1.0 building blocks

- [Refrigerator retrieval](kitchen.md#refrigerator) starts closed. The
  robot pulls a handle and delivers one selected item. The fruit setup
  supports a plum or lime in the bowl. Door closure is outside that score.
- [Storage transfers](kitchen.md#storage-transfers) include six routes
  with the compartment already open. The seventh starts with a closed
  drawer and requires a physical pull before retrieval.
- [Island exchange](kitchen.md#island-shuttle) takes one item out and
  brings another back. [Board sequences](kitchen.md#cutting-board) and
  [pantry rearrangements](kitchen.md#stacked-pantry-items) already check
  ordered changes involving two objects.

Use `make vla VLA_TASK=home-inventory` in RoboScenario for the current
[export inventory](kitchen.md#count-local-home-demonstrations). It counts
distinct traces across the kitchen catalog. The [activity index](kitchen.md#inspect-activity-stages)
groups multi-trip exports by job and labels the action intervals.

## First activity — prepare a fruit bowl

> Take the lime, plum and apple from the refrigerator, put all three in
> the bowl on the dining table, then close the refrigerator.

**Start.** Use a closed refrigerator, an empty bowl on the dining table
and one reachable instance of each requested fruit. Include an unrelated
grocery. The [meal setup](../src/roboscenario/kitchen/fruit_bowl.py)
uses a small apple, a larger serving bowl and three reachable slots.

**Execution.** Open the refrigerator once. For each fruit, grasp and
extract it, drive to the table and release it into the bowl, then return
to the refrigerator. After the third return, close the door through robot
contact. This gives 11 planning stages when each delivery includes release.
Allow any fruit order unless the instruction specifies one. Keep the
robot, door, bowl and groceries in the same simulation throughout.

**Acceptance checks**

1. Verify the closed start, handle contact and opening before extraction.
2. Track each fruit from grasp through release. Verify that the jaws
   hold it off the shelf during transport. Check wheel motion on each trip.
3. At the end, require all three fruits to be settled inside the bowl,
   the bowl supported on the table, the gripper clear, the unrelated
   grocery in place and the door closed. Check the final state again
   after the closing motion.
4. Replay saved efforts from the original reset. Require the same event
   order and outcome, with camera evidence for each interaction.
5. Test the scorer against a missing fruit, a wrong fruit, a fruit knocked
   out on a later delivery and a door left open. Each must fail for the
   expected reason. Retain simulator and recording errors separately.

Only complete, replay-verified runs of the requested activity count
toward its 50 demonstrations.

## Proposed development sequence

### 1. Build multi-object activities in Home Kitchen

These eight candidates start the proposed set of 30. Stage counts are
estimates for planning. Each row introduces a distinct condition to test.

| Activity | Estimated stages | Main check |
| --- | ---: | --- |
| Prepare a fruit bowl | 11 | All requested fruit stays in one bowl through door closure. |
| Bring milk, eggs and tomatoes to the island | 11 | The milk stands upright, the eggs are contained and the tomatoes remain separate. |
| Restock the refrigerator | 9 | Each item reaches its assigned shelf and the door closes. |
| Collect groceries from two drawers | 8 | Each grocery comes from its specified drawer and both drawers end closed. |
| Divide four fruits between two bowls | 8 | Each bowl ends with exactly two fruits. |
| Return misplaced groceries | 10 | Cold and shelf-stable items reach different storage locations. |
| Assemble a breakfast tray | 12 | Required items remain on the tray when it reaches the table. |
| Clear the island after breakfast | 12 | Dishes reach the sink, leftovers reach storage and unrelated items stay put. |

### 2. Qualify functional appliances in RoboAssets

The Home Kitchen layout in the pinned RoboAssets 0.21.0 exposes a door
joint on each of the microwave, dishwasher and oven, and a spout joint
on the sink. The coffee grinder has a control, shaft and lid. The layout
does not include a blender or coffee machine. These joints alone cannot
establish water flow, washing, heating or a completed brewing cycle.
The following jobs remain proposals.

| Appliance | Proposed job | State to measure |
| --- | --- | --- |
| Microwave | Load a dish and start a timed cycle | Dish inside, door closed, timer set and start button pressed in order |
| Sink | Move produce under the faucet and shut it off afterward | Produce position relative to the spout and faucet state over time |
| Stove | Set a pan on the requested burner and adjust its heat | Pan support, burner identity and knob position |
| Dishwasher | Load a plate and return the rack | Plate seated, rack retracted and door closed |
| Coffee machine | Put a mug under the outlet and start the machine | Mug alignment before activation and button state |
| Blender | Load fruit, fit the lid and select a speed | Contents, lid seating and control position |

A switch position can establish activation. Claims about heating, washing
or liquid transfer need separate physical evidence.

### 3. Reuse task definitions and collect demonstrations

RoboAssets owns reusable geometry, mechanisms and grasp sites. RoboScenario
binds object roles to one reset, sequences the robot actions and scores the
result from RoboPhysics measurements. Define each stage by its entry
conditions, expected state change, failure reason and time limit. Preserve
earlier placements and record retries. Test alternative instructions on
matched starts, including changes to the requested item set or destination.

Keep the existing 10 Hz front and wrist observations paired with 250 Hz
joint efforts. Add the activity ID, stage boundaries, skill, object
identity and instruction for each interval. Keep privileged state and
scoring evidence separate from policy inputs. The
[RoboCasa target composite datasets](https://robocasa.ai/docs/build/html/datasets/datasets_overview.html)
provide a reference for per-frame subtask annotations.

Reserve evaluation starts before collection and keep matched instructions
in the same split. Report distinct starts, accepted episodes, rejection
reasons and full-task success per activity. Count one trace once across
all views and exports. A new activity should introduce a different goal
or dependency. Additional objects, phrasings and placements that preserve
the same job belong in its variation set.
