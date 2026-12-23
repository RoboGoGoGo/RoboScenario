# Kitchen demonstrations from RoboAssets

Run these commands inside RoboScenario. In the parent checkout use
`make roboscenario/vla` and `make roboscenario/run` with the same
arguments. All relative batch and export paths start inside RoboScenario.

For the RoboCasa365 comparison and proposed multi-object activities, see
the [Home Kitchen composite task plan](kitchen-composite-tasks.md).
The sections below cover the runnable collection setups.

## Multi-trip activities

In the [workspace](http://localhost:8766/?scene=home_kitchen&task=prepare_fruit_bowl&seed=100)
select **Meal preparation** in the task list or use **Storage transfers**.
Use **Focus** for numbered markers and change the seed to preview another
start. Choose a recording in the same workspace to inspect the front and
wrist cameras and the event timeline.

| Meal | Shelf argument | Deliveries |
| --- | --- | --- |
| [Fruit bowl](http://localhost:8766/?scene=home_kitchen&task=prepare_fruit_bowl&seed=100) | `fruit_bowl` | Lime, plum and apple into the bowl |
| [Salad bowl](http://localhost:8766/?scene=home_kitchen&task=prepare_salad_bowl&seed=100) | `salad_bowl` | Lime, tomato and apple into the bowl |
| [Breakfast](http://localhost:8766/?scene=home_kitchen&task=prepare_breakfast&seed=100) | `breakfast_table` | Milk on the table, egg and plum in the bowl |

[Sort fruit into two bowls](http://localhost:8766/?scene=home_kitchen&task=sort_lime_plum_left&seed=8200)
uses the `fruit_sort` shelf. There are six ways to assign two of the four
fruits to the left bowl. The other two belong in the right bowl. Left and
right are relative to the robot facing the dining table. All six commands
share the same physical start at a given seed. Their targets differ.
Each requires four loaded trips, support from the specified bowl, both
bowls still on the table and the refrigerator closed. The front or wrist
camera must see the correct bowl during each placement. The recorded
`bowl_support_n` and `right_bowl_support_n` channels distinguish contacts
with the two bowls. This setup leaves the milk carton on the shelf with
the eggs to clear the fourth pickup. Its contact solver uses 16 iterations
per step to limit drift over 138.5 seconds. The maximum allowed displacement
of an unrequested dynamic object remains 5 mm.

Each of the three meals in the table starts with the column refrigerator closed. The Mobile Panda
opens it, drives three loads to the dining table, returns and closes the
door by contact. The same simulation retains the earlier deliveries.
The scorer checks transport, release and the final state after closure.
Seeds 100–103 show four pickup orders for the two produce bowls.
These tasks assemble whole foods. The serving bowl starts on the table.
For gripper clearance the scene scales the RoboAssets apple uniformly to
71% and the bowl horizontally to 214%, including the collision solids.
The original assets remain unchanged.

| Storage route | Where the robot works | Loaded trips |
| --- | --- | ---: |
| `clear_*` | Island to storage | 2 |
| `gather_*` | Storage to island | 2 |
| `organize_*` | Swap in storage using the island for staging | 4 |
| `rearrange_*` | Swap on the island using storage for staging | 4 |
| `empty_drawer` | Pull open the drawer and unload both items onto the island | 2 |
| `bus_fridge` | Dining table to refrigerator | 2 |
| `serve_fridge` | Refrigerator to dining table | 2 |
| `reset_fridge` | Swap on the dining table using the refrigerator for staging | 4 |

Replace `*` with `drawer`, `cabinet` or `fridge`. Compartments start open
except for `empty_drawer`. Odd seeds use two shelf heights on
`clear_fridge`, `gather_fridge` and `organize_fridge`. Each episode uses
one storage fixture. Refrigerator and pantry unloading are separate jobs.
Each of the 16 routes has two pairs (jar and tin, lime and plum) and four
instructions per pair. The first item and side matter even when different
instructions produce the same final state. This adds 128 storage commands
and three meals to the 169 commands in version 1.0. The six fruit-sorting
commands bring the development catalog to 306.

### Collect and verify

The `activities` suite keeps its original 35 batches so existing jobs
remain resumable. The default plan schedules 131 attempts at seed 6200.
A read-only `--status` query reads the split counts from the first saved
plan and reports verified recordings, exports, physical failures and
pipeline errors separately by split.
Keep the same prefix and arguments to resume. Use a new prefix to change
the plan. The collector exports each verified batch alongside its source
in a directory ending in `-pairs`.

```sh
make vla VLA_TASK=activities BATCH=runs/multi6200
make vla VLA_TASK=activities BATCH=runs/multi6200 ARGS=--status
```

To cover all 131 commands at six starts each, use the following plan.
It schedules 262 attempts per split. Seeds 8100–8101 are for training,
8102–8103 for validation and 8104–8105 for testing. Each split includes
both shelf heights on routes that vary them. Use only the status command
while the collector is active. Resume an interrupted run with its
original command.

```sh
make vla VLA_TASK=activities BATCH=runs/coverage8100 \
  ARGS="--first-seed 8100 --train 2 --validation 2 --test 2 --workers 3"
make vla VLA_TASK=activities BATCH=runs/coverage8100 ARGS=--status
```

Collect the six fruit assignments separately. This example uses one
training start. It leaves the original 131-command suite unchanged.

```sh
make vla VLA_TASK=kitchen BATCH=runs/fruit-sort-8200-v3 \
  ARGS="--fridge --shelf fruit_sort --first-seed 8200 --train 1 --workers 3"
make vla VLA_TASK=kitchen-export BATCH=runs/fruit-sort-8200-v3
make vla VLA_TASK=kitchen-qualify BATCH=runs/fruit-sort-8200-v3
```

After the batch finishes, `kitchen-qualify` rescores each successful training
trace against all instructions with the same reset. A six-command fruit
sort has 30 alternative checks per complete training start. The same command
works for four-way multi-trip storage batches. Qualification fails if a
training command is missing, its recorded result changes, or an alternative
instruction passes. This test measures whether the task scorer distinguishes
instructions. It does not evaluate a learned policy.

In the monitor, simulation, camera capture and pending replay are provisional
file states. Only finished attempts appear in the result list. A stopped job
can leave provisional files behind. Check the time of the last output if
progress stops.

For a single route or a 50-start meal batch, run the following commands.
The meal split reserves five validation and five test starts.

```sh
make vla VLA_TASK=kitchen BATCH=runs/swap101 \
  ARGS="--storage organize_fridge --ingredients jar tin --first-seed 101"
make vla VLA_TASK=kitchen BATCH=runs/fruit-bowl-7000 \
  ARGS="--fridge --shelf fruit_bowl --first-seed 7000 --train 40 --validation 5 --test 5 --workers 3"
make vla VLA_TASK=kitchen-export BATCH=runs/fruit-bowl-7000
```

Count successful exports from the manifest. An attempted start can fail
a physical check, camera coverage or replay. Inspect the source index and
individual outcomes before interpreting yield. The three meals and 16
routes measure coverage of setups. They do not establish 131 independent
activities or 131 successful demonstrations.

### Inspect activity stages

Run `make vla VLA_TASK=activity-index` to refresh
`runs/activity-index.json` after exports finish. For a different collection
directory pass `ARGS="--root path/to/runs"`. The command scans sibling
source and `-pairs` directories. It checks the exported NPZ and source
trace digests, counts each trace once and rejects starts shared across
splits. Active batches appear after export.

Use `make vla VLA_TASK=activity-index ARGS=--verify-actions` to compare the
instruction and all 25-control chunks in each export against the source.
This mode flags identical effort sequences within a split and rejects a
sequence reused across splits. It checks exact repeats. Similar trajectories
may still exist. The report includes the number of commands represented in
all three splits. Use `command_splits` in the JSON file for per-command counts.

Each episode includes the activity, full instruction, task, seed, split,
relative NPZ path and stages. Stage labels are stored separately from
policy inputs. The half-open interval `[start_tick, stop_tick)` uses 250 Hz
simulation ticks. The corresponding 10 Hz slice `[start_pair:stop_pair]`
assigns each group of 25 controls to the stage at its first observation.
For example, the following reads the first loaded transfer in an episode.

```python
import json
from pathlib import Path

import numpy as np

root = Path("runs")
index = json.loads((root / "activity-index.json").read_text())
episode = index["episodes"][0]
carry = next(s for s in episode["stages"] if s["skill"] == "carry")
samples = slice(carry["start_pair"], carry["stop_pair"])
with np.load(root / episode["file"]) as demo:
    print(carry["item"], demo["front_rgb"][samples].shape, demo["action"][samples].shape)
```

Meal labels follow observed pickup times. Storage labels use the verified
trip order. The approach to the next pickup includes any empty return
drive. The labels describe the recorded trajectory and use simulator
events that a policy would have to infer.

## Refrigerator

In **Home kitchen → Counter setup → Refrigerator**, select the appliance and **Shelf contents**,
then use **Shelf view** to inspect the contents with the doors hidden.
The selected grocery is labeled. The inspection view changes only the
display. Trials and recorded camera streams start with closed doors.

| Grocery | Left of the napkin dispenser | Right of the napkin dispenser |
| --- | --- | --- |
| Milk carton | [Left](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=100#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_right&seed=100#monitor) |
| Tomato | [Left](http://localhost:8766/?scene=home_kitchen&task=fetch_tomato_left&seed=100#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_tomato_right&seed=100#monitor) |
| Baby food jar | [Left](http://localhost:8766/?scene=home_kitchen&task=fetch_jar_left&seed=100#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_jar_right&seed=100#monitor) |
| Plum | [Bowl](http://localhost:8766/?scene=home_kitchen&task=fetch_plum_bowl&seed=100#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_plum_right&seed=100#monitor) |
| Lime | [Bowl](http://localhost:8766/?scene=home_kitchen&task=fetch_lime_bowl&seed=100#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_lime_right&seed=100#monitor) |
| Tomato paste tin | [Left](http://localhost:8766/?scene=home_kitchen&task=fetch_tin_left&seed=101#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_tin_right&seed=101#monitor) |
| Egg | [Left](http://localhost:8766/?scene=home_kitchen&task=fetch_egg_left&seed=101#monitor) | [Right](http://localhost:8766/?scene=home_kitchen&task=fetch_egg_right&seed=101#monitor) |

Left and right are from the robot's perspective as it faces the table.
With the fruit setup, the bowl sits to the left of the dispenser.
Each setup offers matched instructions from one physical start per seed.
The default setup has six instructions for milk, tomato and jar.
The fruit and breakfast setups have four each. Both keep the milk
behind two smaller groceries. All three are independent rigid bodies.
The other groceries are fixed scenery. The breakfast setup keeps one
egg in view to make the instruction unambiguous.

Use **Batch cameras** to inspect the handle grasp, opening, lift,
extraction, turn, arrival and release. Collect one setup per batch.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-stocked-example \
  ARGS="--fridge --first-seed 100 --train 2 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-stocked-example
make vla VLA_TASK=kitchen-hd BATCH=runs/home-stocked-example

make vla VLA_TASK=kitchen BATCH=runs/home-fruit-example \
  ARGS="--fridge --shelf fruit --first-seed 100 --train 1 --workers 4"
make vla VLA_TASK=kitchen BATCH=runs/home-breakfast-example \
  ARGS="--fridge --shelf breakfast --first-seed 101 --train 1 --workers 4"
```

Choose a [RoboAssets refrigerator](http://localhost:3019/?category=kitchen&family=refrigerators)
in **Counter setup**. The last digit of the seed selects the model.
Changing the model keeps the other digits and updates the room and the
matching recording. The picker shows the handle layout. The handle side
is independent of the destination. The workspace URL includes the seed,
so you can bookmark a setup or share a link to the same start.

Choose a model below to inspect the corresponding starting scene.

| Seed | Model | Handle pulled when facing the appliance |
| --- | --- | --- |
| 100 | [Column](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=100) | Right |
| 101 | [Top freezer](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=101) | Left |
| 102 | [Bottom freezer](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=102) | Left |
| 103 | [French door](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=103) | Right edge of left door |
| 104 | [Four door](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=104) | Right edge of upper left door |
| 105 | [Side by side](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=105) | Left edge of right door |
| 106 | [Retro](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=106) | Left |
| 107 | [Panel ready](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=107) | Right |
| 108 | [Undercounter](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=108) | Left |
| 109 | [Multi zone](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=109) | Right edge of left door |

The Mobile Panda starts within reach of the closed door. The teacher
solves arm poses along the handle arc while backing up. The door moves
under finger contact, hinge friction and the return spring. The robot
releases the handle, changes grip, approaches the shelf and lifts the
requested grocery. It backs out, turns 180° away from the open door and
places the item upright on the table or inside the bowl. The door remains open. The front
camera mount changes sides with the hinge to keep the pickup in view.

The layout adapts neighboring cabinets and pantry drawers to leave room
for the arm. The groceries rest on a repositioned shelf or freezer divider
with overhead shelves removed for wrist clearance. The compact model
sits on a RoboAssets end table to raise its shelf into reach. The active
hinge uses 0.92 N·m resistance to stay open after release. The carton is
a rigid 1.06 kg object. The simulation assumes ideal wheel rolling and
checks surrounding geometry at 25 Hz. It does not simulate liquid sloshing.

Source and export manifests identify the appliance and stocked objects. Replays honor the
recorded model even when the seed would select a different one. Older
traces with no appliance field use the original fixture. Earlier milk-only
batches replay their original single-carton scene.

The scorer requires two-finger handle contact, at least 0.9 radians of
door opening, a held lift over 55 mm, clearance of the refrigerator,
a loaded turn and an upright release within 20 mm of the target. The
item must stay settled for the last 100 ms. A bowl delivery requires
direct support from the bowl, clearance inside its inner radius and
contact at the bottom while the table supports the bowl. The other
groceries and the bowl must stay within 5 mm of their initial centers and receive no
finger contact above 0.1 N. Before opening, at
least one policy view must see the refrigerator. After opening, at least
one must see the selected item in every sample. The threshold is eight pixels.

The first example plans 12 trials across the column and top-freezer models.
The fruit and breakfast examples plan four trials each. Use ten consecutive
seeds for 60 default trials or 40 trials per additional setup.
The batch checks physical starts, replay, sensor visibility and matching
initial observations. Inspect the index for failures before export.
Control runs at 250 Hz with paired front and wrist observations at 10 Hz.
The source traces include the door angle, finger forces on the handle,
base pose and table support forces. The policy observations exclude
these scoring signals.

## Storage transfers

Choose **Home kitchen → Counter setup → Storage transfers**. Select a route,
a pair of groceries and one of four instructions. The Mobile Panda takes
one grocery across the aisle and leaves the other in place. Left and right
are relative to the robot when it faces the destination.

The six open-compartment routes are `stow_drawer`, `retrieve_drawer`, `stow_cabinet`,
`retrieve_cabinet`, `stow_fridge` and `retrieve_fridge`. Pair each with
`jar tin` or `lime plum`. The seventh route, `open_drawer`, starts with a closed top drawer. The
robot pinches the pull bar, drives backward until the drawer is at least
37 cm open, releases the bar and retrieves the requested item. The other
grocery must stay within 5 mm of its starting position relative to the drawer.
The separate
**Refrigerator** setup tests opening a closed door and fetching food.
These transfers use the column refrigerator with a shelf removed for
clearance, the top drawer or the base cabinet with its shelf moved forward.
Each module fits the same Home kitchen bay opposite the island.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-storage-example ARGS="--storage stow_drawer --ingredients jar tin --first-seed 100 --train 1 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-storage-example
make vla VLA_TASK=kitchen-hd BATCH=runs/home-storage-example
```

Each reset matches all four goals. Replay checks wheel motion, two-sided
grip through the turn, fixture clearance and a stable, upright release
within 20 mm of the requested spot. The camera check requires the selected
grocery to be visible in at least one policy view during the transfer.

## Island shuttle

Choose **Home kitchen → Counter setup → Island shuttle**. The first item
starts on the coffee counter in front of the robot. The second waits on
the island behind it. Choose tomato and egg, plum and lime, or baby food
jar and tomato paste tin. You can reverse the starting sides for any pair.
A fixed pair and seed give the same physical start and initial images
across the available instructions.

| Instruction | What the Mobile Panda does |
| --- | --- |
| [Bring the egg back](http://localhost:8766/?scene=home_kitchen&task=gather_tomato_egg&seed=100#monitor) | Drive empty to the island, retrieve the egg and leave the tomato in place. |
| [Exchange the plum for the lime](http://localhost:8766/?scene=home_kitchen&task=exchange_plum_lime&seed=100#monitor) | Set the plum by the island cup, then bring the lime back to the plum's original spot. |
| [Stack on the island](http://localhost:8766/?scene=home_kitchen&task=stack_island_jar_tin&seed=100#monitor) | Carry the jar across the aisle and release it on top of the tin. |
| [Stack on the counter](http://localhost:8766/?scene=home_kitchen&task=stack_counter_jar_tin&seed=100#monitor) | Drive empty to the island and bring the tin back to stack it on the jar. |

Both directions support gathering and exchanging. Only the jar and tin
support stacking. This gives six gathering commands, six exchanges and
four stacking commands. One seed in the example below produces four trials.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-shuttle-example \
  ARGS="--shuttle --ingredients jar tin --first-seed 100 --train 1 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-shuttle-example
make vla VLA_TASK=kitchen-hd BATCH=runs/home-shuttle-example
```

The scorer checks wheel odometry, stops at the two surfaces, a two-finger
grasp and at least 80 mm of lift during each loaded drive. A placement
must settle upright within 15 mm of its target. For a stack the lower
item must support the upper one while remaining on the worktop. In an
exchange the first item must stay placed throughout the return trip.

Front and wrist cameras face the work surface the robot approaches.
Visibility checks require the counter item at reset, the outgoing load
through placement and the returning item from the island stop or first
release through the end. During an empty drive the next object can be
behind the robot. Each required item must occupy at least eight pixels
in one of the two policy views at every checked sample.

## Drive to island

Choose **Home kitchen → Counter setup → Drive to island**. Select one or
two foods from tomato, egg, lime and plum. Each has two destinations on
the island countertop, beside the existing bowl or cup. For example, compare
[tomato by the bowl](http://localhost:8766/?scene=home_kitchen&task=deliver_tomato_bowl#monitor)
with [tomato by the cup](http://localhost:8766/?scene=home_kitchen&task=deliver_tomato_cup#monitor)
from the same start. Use **Focus** to see the target. In **Batch cameras**,
choose seed 100 and use **Play all** to follow the transfer across four views.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-island-tomato-egg \
  ARGS="--island --ingredients tomato egg --first-seed 100 --train 2 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-island-tomato-egg
make vla VLA_TASK=kitchen-hd BATCH=runs/home-island-tomato-egg
```

The teacher grasps the selected food, lifts it, retracts the arm, backs up
45 cm, pivots 180°, advances 45 cm and stops before setting the food down.
Each 14.5 s episode has 145 action chunks with 25 samples of 12 joint
efforts each. The first two channels command the left and right wheels.
The source trace also stores the measured base transform and island support
forces. Front and wrist observations move with the robot.

Scoring checks wheel odometry against the chassis pose, both finger forces,
80 mm of lift throughout the drive, arrival at the island and release
within 20 mm of the requested target. The food must settle upright on the
island for the final 100 ms. The other ingredient must stay within 5 mm
of its start. The arm and free objects use contact dynamics. The base
uses ideal differential rolling on a flat floor. This fixed route does
not model tire slip or plan around new obstacles.

The local collection combines tomato/egg and lime/plum at seeds 100 and
101 in `runs/home-island-01-pairs`. All 16 demonstrations passed, yielding
2,320 pairs. Each trace failed the three other instructions for its start
in 48 cross-checks. Seed 100 has synchronized 1080p review views for every
delivery. Both seeds have policy observations. All examples use the train split.

## Change counter items

Open [Home kitchen](http://localhost:8766/?scene=home_kitchen&task=egg_bowl&items=tomato,egg).
Under **Counter setup**, choose **Bowl**. Select a food and use the
second selector to change or remove the other ingredient.
Choose **No second item** for a single ingredient. The robot can
lift any selected item or put it in the bowl. Use **Focus** to inspect
the counter. **Start seed** changes the positions, and successive seeds
swap the two sides. **Run trial & record** saves the selected setup.
Select **Coffee cups** to restore the coffee tasks.

| Ingredient | RoboAssets model | Pick up | Put in the bowl |
| --- | --- | --- | --- |
| Tomato | `salad_tomato` | `lift_tomato` | `tomato_bowl` |
| Egg | `egg` | `lift_egg` | `egg_bowl` |
| Lime | `lime` | `lift_lime` | `lime_bowl` |
| Plum | `plum` | `lift_plum` | `plum_bowl` |

Use the same one or two ingredient names with the batch collector.
Choose a fresh directory to change the recipe, seed range or renderer.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-tomato-egg-01 \
  ARGS="--ingredients tomato egg --first-seed 100 --train 2 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-tomato-egg-01
make vla VLA_TASK=kitchen-hd BATCH=runs/home-tomato-egg-01
```

Here `--train` counts Home kitchen resets and names the export split.
Each start runs two commands per ingredient. The collector simulates each
instruction separately, verifies the reset, replays recorded controls
and checks both camera streams before publishing. **Batch cameras** shows
recordings by batch and seed. The HD step is optional. Export includes only
successful attempts. Food collection uses Home kitchen exclusively.

The parked robot works on the existing cabinet. The kitchen's bowl moves
from the island to the center of the pickup area during setup. All selected
foods and the hollow bowl are dynamic. Each command moves one object.
A lift needs bilateral contact and at least 80 mm of rise. A transfer
also needs a supported, released object inside the bowl for the last 100 ms.
The scorer checks the bowl's upward contact force, the food's footprint
and height, and its final speed. It rejects incidental jaw contact and
more than 5 mm of motion by another object. The food models use rigid
cylindrical collision envelopes. They approximate grasping and placement
and do not model rolling like an egg, bruising or shell breakage.

### Home ingredient collection

Seven batches covered 26 starts. Each start had two foods and four
commands, with identical initial observations across those commands.
The collector accepted 103 of 104 attempts, yielding 6,489 pairs.
The tomato placement at seed 140 exceeded the 20 mm/s settling limit
and stays in the raw traces. Rescoring each accepted trace against
the three other commands produced zero passes in 309 checks.

| Batch | Seeds | Accepted |
| --- | --- | ---: |
| `home-tomato-egg-01` | 100–101 | 8 |
| `home-lime-plum-01` | 110–113 | 16 |
| `home-tomato-lime-01` | 120–123 | 16 |
| `home-egg-plum-01` | 130–133 | 16 |
| `home-tomato-plum-01` | 140–143 | 15 |
| `home-egg-lime-01` | 150–153 | 16 |
| `home-tomato-egg-02` | 160–163 | 16 |

The collection server stores a combined NumPy export under
`runs/home-ingredients-01-pairs/`. Each row in `manifest.json`
identifies its source batch and seed. The eight demonstrations in
`home-tomato-egg-01` also have synchronized 1080p review views.
The data stays local to the server.

## Stacked pantry items

In **Home kitchen → Counter setup → Stacked pantry items**, choose **Tin on jar**
or **Jar on tin**. The parked Mobile Panda starts facing a stack in the middle
of the coffee counter. Left and right are from the robot's perspective.
Choose **Focus** for the placement marks, or **Batch cameras** for replay.

| Example | Required sequence |
| --- | --- |
| [Unstack the tin to the right](http://localhost:8766/?scene=home_kitchen&task=unstack_tin_right&seed=100#monitor) | Lift the tin off the jar. Put the tin on the right, leaving the jar in place. |
| [Reverse the stack on the left](http://localhost:8766/?scene=home_kitchen&task=invert_jar_left&seed=100#monitor) | Put the jar on the left and stack the tin on it. |
| [Separate the items with a slide](http://localhost:8766/?scene=home_kitchen&task=spread_tin_left&seed=100#monitor) | Place the tin on the left, then use one finger to slide the jar right while the counter supports it. |
| [Rebuild the stack on the right](http://localhost:8766/?scene=home_kitchen&task=rebuild_jar_right&seed=100#monitor) | Put the jar on the left, move the tin to the right, then pick up the jar again and stack it on the tin. |

The task name identifies the initial upper item. The batch command takes
the lower item first. Each order supplies eight instructions from one
matched start per seed. The seed varies the stack position and torso height.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-stack-example \
  ARGS="--stacked --ingredients jar tin --first-seed 100 --train 1 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-stack-example
make vla VLA_TASK=kitchen-hd BATCH=runs/home-stack-example
```

Both objects move independently under gravity and contact. Checks require
support from the lower object at reset, an 80 mm lift for each grasp,
release within 15 mm of each requested spot, and stable upright items
at the end. A completed stack requires direct support from the lower
object and less than 12 mm of horizontal offset between centers. The
scorer checks the intermediate release and second grasp in a rebuild.
Both objects must remain visible in at least one policy view per sample.

## Open counter

Choose **Open counter** under **Counter setup**. The available objects
are tomato, egg, lime, plum, baby food jar and tomato paste tin.
Choose one item for three commands, or two different items for eight.
The jar and tin together add two stacking directions. The catalog counts
each command once across compatible setups.

| Example recording | What the scorer checks | Seconds |
| --- | --- | ---: |
| [Slide tomato](http://localhost:8766/?scene=home_kitchen&task=slide_tomato#monitor) | Push with one finger, maintaining counter support throughout | 5.2 |
| [Carry tomato](http://localhost:8766/?scene=home_kitchen&task=carry_tomato#monitor) | Lift at least 80 mm with both fingers and release at the same center target | 6.3 |
| [Show and return egg](http://localhost:8766/?scene=home_kitchen&task=show_egg#monitor) | Pause at least 0.5 s above the center at over 150 mm of lift and return to the pickup spot | 8.5 |
| [Swap starting with lime](http://localhost:8766/?scene=home_kitchen&task=swap_lime#monitor) | Transfer lime to center, move plum to the original lime spot, then transfer lime to the original plum spot | 20.1 |
| [Stack tin on jar](http://localhost:8766/?scene=home_kitchen&task=stack_tin#monitor) | Release upright at the correct height with measured support from the jar | 6.3 |

All 26 commands use the same parked Mobile Panda. Each swap is one
continuous simulation. The scorer measures order from bilateral contact,
lift, arrival and supported release. Final positions must be within
15 mm of the target. Untouched items must stay within 5 mm of their
starts. Every moved object must be visible in at least one policy camera
at each sample, as must the lower object in stacking.

The RoboAssets jar uses its authored grasp sites. The paste tin uses
opposing contacts 40% up its cylindrical collision model. The solver
uses rigid objects. These trials measure simulated handling and do
not establish the stability of real food or containers.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-counter-jar-tin \
  ARGS="--counter --ingredients jar tin --first-seed 100 --train 2 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-counter-jar-tin
make vla VLA_TASK=kitchen-hd BATCH=runs/home-counter-jar-tin
```

Use a fresh batch directory for another pairing or seed range.
The `--train` argument sets the number of recorded starts. It does
not launch model training.

### Open counter collection

The collection server stores two exports under `runs/`. Each includes a
manifest mapping each episode to a source batch and a summary with any
rejections. For a given pair and seed, commands share their initial
observations and physical state.

| Export | Pairs of items | Seeds | Episodes | Observation–action pairs |
| --- | --- | --- | ---: | ---: |
| `home-counter-01-pairs` | Tomato and egg, lime and plum, jar and tin | 100 and 101 for each pair | 52/52 | 5,064 |
| `home-mixed-01-pairs` | Egg and jar, lime and tin, tomato and plum | 117, 124, 131 respectively | 23/24 | 2,354 |

Rescoring each accepted trace against the other instructions for
that start produced zero passes in 565 checks. This tests instruction
discrimination on the recorded traces.

The egg slide at seed 117 missed the center by 28 mm. The failed
trace stays in the source batch. Choose seed 100 with the first three
pairings for four synchronized 1080p review views of all 26 commands.
All successful episodes include front and wrist policy observations.
The nine starts cover six item pairings. Other pairings available in
the workspace have no recorded examples in these exports.

## Cutting board

Switch **Counter setup** to **Cutting board**. Use **Focus** to see
the placement order and sides. Left and right are relative to the robot.
For example, compare [tomato then egg](http://localhost:8766/?scene=home_kitchen&task=tomato_then_egg#monitor)
with [egg then tomato](http://localhost:8766/?scene=home_kitchen&task=egg_then_tomato#monitor).
Both finish with the tomato on the left and the egg on the right. Select
the same start seed to check that the first grasp changes with the instruction.

Each ingredient has a left and right placement. Each of the six pairs
adds two ordered tasks. This gives eight single placements and twelve
sequences. With two ingredients selected, the task list shows the six
compatible commands. One placement lasts 6.3 s (63 action chunks).
A sequence takes 13.2 s (132 chunks) with no reset between grasps.

```sh
make vla VLA_TASK=kitchen BATCH=runs/home-board-tomato-egg \
  ARGS="--ingredients tomato egg --board --first-seed 100 --train 2 --workers 4"
make vla VLA_TASK=kitchen-export BATCH=runs/home-board-tomato-egg
make vla VLA_TASK=kitchen-hd BATCH=runs/home-board-tomato-egg
```

The station brings the kitchen's RoboAssets cutting board to the cabinet.
The flat L0 collision envelope avoids contacts with decorative inlays.
The board and food move under simulated contact. Each transfer needs a
bilateral grasp, at least 80 mm of lift, a held arrival over the requested
side and an upright release on the board within 20 mm of the target.
The scorer checks upward support and at most 1 mm of motion per axis over
the final 100 ms. It rejects early contact with the second ingredient
and motion over 5 mm by the board, an untouched ingredient or an item
already placed. Both targets in a sequence must remain visible in at
least one policy view at each sampled frame. This is a placement task.
The simulator does not model food preparation or cutting.

## Cutting board collection

The six ingredient pairs each ran at seeds 100 and 101. All six commands
per setup started from identical physical states and initial camera
observations. All 72 episodes passed replay and visibility checks, yielding
6,192 observation–action pairs. Rescoring each episode against the other
five instructions at its start produced zero passes in 360 checks.
This measures how the scorer distinguishes instructions on these traces.
It does not measure policy generalization.

The collection server keeps the combined export in
`runs/home-board-01-pairs/`. Each row in `manifest.json` lists the
source batch and ordered placements. For the HD grid, use seed 100
and select a pair in the order tomato, egg, lime, plum. For single
placements, use tomato with egg or lime with plum. All 20 commands
have one four-camera 1080p recording in their default setup.

## Compare two cups

```sh
make run ARGS=--no-browser
make vla VLA_TASK=kitchen BATCH=runs/kitchen-choice-01 \
  ARGS="--paired --first-seed 100 --train 12 --workers 4"
make vla VLA_TASK=kitchen-qualify BATCH=runs/kitchen-choice-01
make vla VLA_TASK=kitchen-export BATCH=runs/kitchen-choice-01
```

The paired plan runs 84 trials in Home kitchen. Each seed resets both
dynamic cups and the arm to the same measured state across commands.
Alternating seeds swap the cups. The approach uses a shared raised pose,
and both the lift and transfer commands run for 6.3 seconds. Each success
has 64 synchronized policy frames and 63 action chunks. The default export
contains up to 60 demonstrations. Keep this development pilot separate
from subsequent training and held-out evaluation.

| Command | Required outcome |
| --- | --- |
| `lift_mug`, `lift_cup` | Grasp the requested object with both jaws and keep it raised at least 80 mm through the end. |
| `mug_grinder`, `cup_grinder` | Carry the requested object to the grinder side, release and settle upright within 25 mm of its target. |
| `mug_beans` | Deliver the mug to the target in front of the beans. The cup at this target is reserved for future evaluation. |
| `cups_hold` and weak `lift_mug` | Check the stationary arm and the scorer's rejection of a 0.05 N grip. Exclude both from the default export. |

The scorer rejects other-cup motion over 5 mm, finger contact with the
other object above 0.1 N and contact with the fixture above 0.1 N. The
goal regions lie 135 mm apart on the clear front strip of the counter.
The grinder and bag of beans are static landmarks. Home kitchen adds
the existing RoboAssets `porcelain_demitasse` during task setup.

**Qualification** rechecks the twelve matched starts, both left/right
orders in the front camera, visibility of both objects and landmarks at
reset, and the saved outcomes. It scores each successful manipulation
against the four alternative goals. The [criteria](kitchen-collection-plan.md#when-to-scale)
require ten successes per command, eight complete starts, correct controls
and zero false positives. This evaluates the simulated teacher and scorer.
Policy training and closed-loop language tests are separate experiments.

In [Home kitchen](http://localhost:8766/?scene=home_kitchen&task=cup_grinder#monitor),
choose the batch, then filter **Activity** by **Seed 100** or **Seed 101**.
Choose a row to replay a particular command. Use **Scene controls** and
change **Start seed** to preview a new arrangement before recording.
**Render HD** creates four views for one saved trial.

Use a fresh batch directory for different settings or a different
renderer. The original qualification run used SwiftShader for the policy
observations. Repeating the collection command replays completed trials
and records any missing attempts. Export to a fresh `OUTPUT` directory.

## Collect a single-mug start

```sh
make vla VLA_TASK=kitchen
make vla VLA_TASK=kitchen-export
```

The first command creates `runs/kitchen-catalog-01/plan.json`, records four
attempts from seed 7 in `home_kitchen` and checks them by replay. A repeated
command verifies existing attempts and collects missing ones. Keep the
same Vulkan driver for byte-exact sensor verification. The initial pilot
used SwiftShader. Choose a new `BATCH` path for a different driver or plan.

The second command exports successful lifts and placements to
`runs/kitchen-catalog-01-pairs`. Use `OUTPUT=runs/my-pairs` to choose
another fresh directory. Both commands accept the same `BATCH` path.
The seed 7 pilot produces 21 lift pairs and 56 placement pairs. Add
`ARGS="--include-holds"` to the export to include stationary comparisons.

| Attempt | What the scorer checks |
| --- | --- |
| Lift | Both jaws exert force and the mug stays at least 8 cm above the counter without support for the final 100 ms. |
| Place | After a lift, both jaws maintain a grasp through arrival. The mug ends upright, released and supported within 2.5 cm of the goal in front of the grinder for 100 ms. |
| Hold | The arm stays still, the mug moves at most 2 mm and the jaws leave it alone. Count this separately from manipulation. |
| Weak lift | The grip drops from 4 N to 0.05 N per jaw. Keep this control in the batch and exclude it from training. |

## Watch collection in a browser

Start the workspace before or during collection. On a remote server run

```sh
make run ARGS=--no-browser
```

On your computer, use your SSH destination and keep the terminal open.

```sh
make run REMOTE=user@host
```

For local use, run `make run` on your computer. Open
[Home Kitchen](http://localhost:8766/?scene=home_kitchen) and search **Tasks**.
The header shows the current room's attempts and manipulation pairs.
Select **Batch cameras** or the preview below the 3D scene to scroll to
the player. Select the scene name to return to your controls. The selected task opens its matching batch recording when available.
Returning to the controls preserves the camera choice and paused frame.

The selector discovers version 2 plans under direct subdirectories of
`runs/` and lists batches containing the selected scene. It follows the newest
matching batch until you select one. When reading an older mixed-room plan, the
monitor shows its Home Kitchen attempts and preserves the original files.

For a single-mug batch select **Place** under **Activity** to scrub through lift, arrival and
settling. Failed trials and controls have scores without camera previews.
**Trial history** holds individual workspace trials and standalone captures.

## Inspect the same instant from four cameras

Episodes with HD footage open in **All views**. The 2 × 2 grid shows four
960 × 540 previews from the same tick. Play, pause, speed and event controls
apply to all four. Select a tile to inspect that view at 1080p. Select
**All views** to return to the grid at the same point.

**Front + wrist** previews the two recorded policy channels at 224 × 160.
This pair appears first when HD footage is unavailable. Select **Render HD**
to prepare the grid for that attempt.
To render all successful teacher episodes in a completed batch, run

```sh
make vla VLA_TASK=kitchen-hd BATCH=runs/kitchen-catalog-01
```

Select an event or pause playback and change cameras. The timeline stays
at the same recorded tick. Use **Full screen** for a larger player and
**Save frame** for a 1920 × 1080 JPEG of the grid or the selected HD camera.

| Camera | What the frame shows |
| --- | --- |
| Room | A fixed wide shot of the robot, worktop and kitchen layout |
| Onboard | A virtual camera attached to the moving lift plate, looking toward the gripper |
| Front | The original external camera pose looking across the counter |
| Wrist | The original camera pose on the moving end effector |

The HD renderer reconstructs each 10 Hz frame from the saved motion with
studio lighting and four samples per pixel. Front and wrist retain the
recorded vertical field of view and include a wider horizontal field for
16:9. Room and onboard are additional inspection angles. The renderer
stores the JPEGs, calibrations and hashes under each attempt's `hd/`
directory. The training export still uses the original observations.
For large collections, render individual attempts to limit disk usage.

## Vary starts and reserve test seeds

```sh
make vla VLA_TASK=kitchen BATCH=runs/kitchen-layouts \
  ARGS="--first-seed 21 --train 2 --validation 1 --test 1 --workers 2"
make vla VLA_TASK=kitchen-export BATCH=runs/kitchen-layouts
```

Counts specify starts. This example plans 16 attempts. All splits use
Home Kitchen with distinct seeds. The plan keeps every command at one
start together and reserves the test episodes.
Single-mug variation covers the mug position (±25 mm) and starting
torso height (±15 mm). In a paired batch the pickup positions lie 177–202 mm
either side of the center. More seeds alone provide limited diversity.

## Simulation scope

The collector loads placements and the room's robot from RoboAssets.
Home Kitchen supplies a single-arm `mobile_panda` with parallel
jaws. The counter setups roll forward 42 cm at reset. Refrigerator
trials start by the handle. Island and refrigerator deliveries use
the wheels during recording. The teacher uses catalog poses, the
reset object positions and inverse dynamics to command the arm.

RoboPhysics simulates the articulated arm, jaw contacts, one or two free
cups or ingredients and the supporting cabinets. Refrigerator trials
also simulate the door and table contacts. The cameras show the furnished room. Other
objects remain static. A 25 Hz bounding-box check screens for overlap with
the scenery and can miss contact between samples. The [island route](#drive-to-island) also
checks moving chassis and payload clearance. Full-room contact dynamics
remain outside the simulation.

## Inspect a single trial

```sh
./roboscenario kitchen tasks
./roboscenario kitchen collect runs/mug --room home_kitchen --task place --seed 7
./roboscenario kitchen replay runs/mug
./roboscenario kitchen capture runs/mug runs/mug-views
./roboscenario sensors verify runs/mug runs/mug-views
```

Use `--control weak` or `--control stationary` for comparison. The
`--efforts` option accepts a NumPy array of bounded joint efforts with
one row per physics step in manifest order. Single-mug lift and hold take 525 steps and
placement takes 1,400. Paired manipulations take 1,575 steps and the
paired stationary control takes 700.

## Files and checks

Each attempt has a source manifest and a 250 Hz trace. Replay reconstructs
the scene, compares the reset, checks the actions and rescores the motion.
The batch audits RGB-D observations on successful teacher episodes and
requires target coverage in at least one camera at every recorded frame.
See `index.json` for physical failures, verification errors and pair counts.

The export checks hashes, timestamps, action alignment and split membership.
The manifest records the robot, joint ordering, effort units and episode
hashes. Each NPZ includes the instruction, time in seconds, front and wrist
RGB images (224 × 160), joint positions and velocities at 10 Hz. Each
observation except the final one has a following chunk of 25 effort
commands for 12 joints. The last observation has no action target.

These files use version 2 of the kitchen formats. For historical version 1
carton trials, use the corresponding code at revision `f7b0efa` in a separate
checkout. The new collector rejects those records.

## Matched Home kitchen collection

From the RoboScenario checkout, run the collector or inspect the same prefix.

```sh
make vla VLA_TASK=home BATCH=runs/vla4100 ARGS="--workers 8"
make vla VLA_TASK=home BATCH=runs/vla4100 ARGS=--status
```

The collector runs one setup at a time and uses seeds 4100–4107 for training,
4108 for validation and 4109 for testing. Use a fresh prefix and
`--first-seed` for a different range. The same split applies to every
instruction at a given start. A repeated command resumes existing batches.
Open Batch cameras to monitor a batch. A completed export appears next to
that batch in a directory ending in `-pairs`. Front and wrist policy images
are captured for every successful trial. HD review views can be rendered
separately. The status command reports exported episodes, not queued attempts.

For a single setup, add `--train 8 --validation 1 --test 1` to the kitchen
batch arguments. The older `--home-only` option remains accepted. A held-out
seed tests another start in the same room. It gives no evidence for transfer
to a new room.

## Count local Home demonstrations

```sh
make vla VLA_TASK=home-inventory
make vla VLA_TASK=home-inventory ARGS="--details --verify"
```

The inventory reads published kitchen export manifests one level below
`runs/`. It counts Home kitchen Mobile Panda tasks in the current catalog
once per recorded trace. Multiple exports of the same trace count once.
Queued attempts, raw recordings, holds and missing files are excluded.
Use `--details` to identify commands with little or no data. Use `--verify`
to check the exported episode files against their recorded SHA-256 digests.
The command reports missing files and rejects conflicting labels and physical
starts shared across splits. Replay and camera checks run at collection time.
