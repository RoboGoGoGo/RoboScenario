# RoboScenario

Generate, score and replay robot demonstrations in **Home Kitchen** with the
single-arm, wheeled **Mobile Panda**. [RoboAssets](https://github.com/RoboGoGoGo/RoboAssets)
provides the room, appliances, groceries and robot. RoboPhysics simulates the
motion and contacts. RoboGraphics renders the cameras.

The development catalog has **306 commands**. The [1.0 release](https://github.com/RoboGoGoGo/RoboScenario/tree/1.0)
has 169. The [multi-trip guide](docs/kitchen.md#multi-trip-activities)
covers the additional 137 commands, including meal preparation, sorting
four fruits into two bowls, and transfers between the island, dining
table and storage.

## Open the task workspace

Use Python 3.11 or 3.12 and Git in a checkout of this repository. The
launcher creates an isolated environment. Building the renderer requires
Rust and Cargo. Recording images requires a graphics driver and, on Linux,
a Vulkan loader. A sibling RoboGraphics checkout can provide a local toolchain.

```sh
make check
make run
```

Open [Home Kitchen](http://localhost:8766/?scene=home_kitchen). Search
**Tasks** by ingredient, action or destination. Try **drawer lime left**.
The task opens with the correct drawer, groceries and placement rule.
**Run trial & record** saves a new attempt. Use **Batch cameras** for
ongoing collection and **Trial history** to reopen a recording.

For a remote server, use `make run ARGS=--no-browser` there. Keep
`make run REMOTE=user@host` open on your computer. In the parent project
use `make roboscenario/run` with the same options.

![Search for a lime retrieval and inspect its drawer setup](docs/home-kitchen.png)

## Record a matched comparison

The following commands start four trials from the same closed drawer.
The requested object and destination change independently. Each successful
trial earns a camera recording and an export. A failure retains its score.

```sh
B=runs/drawer-example
make vla VLA_TASK=kitchen BATCH="$B" \
  ARGS="--storage open_drawer --ingredients lime plum --first-seed 100"
make vla VLA_TASK=kitchen-export BATCH="$B"
make vla VLA_TASK=home-inventory ARGS="--details --verify"
```

Open the [drawer task](http://localhost:8766/?scene=home_kitchen&task=open_drawer_lime_left#monitor)
to inspect the result. For optional 1080p room, onboard, front and wrist views,
run `make vla VLA_TASK=kitchen-hd BATCH="$B"`. The learner files in
`runs/drawer-example-pairs` contain instructions, front and wrist RGB,
joint positions and velocities, timestamps and 25 joint-effort samples per
100 ms interval. Split by start. All new training, validation and test
starts use Home Kitchen.

## Discover tasks and collect data

```sh
make describe
./roboscenario tasks --json
./roboscenario check-workspace --catalog-only
```

The last check needs the running workspace. It resolves all 306 commands
through the API without recording any motion. The commands include different
object and destination choices within a skill.

| Setup | Commands |
| --- | ---: |
| [Storage transfers](docs/kitchen.md#storage-transfers) | 56 |
| [Refrigerator](docs/kitchen.md#refrigerator) | 14 |
| [Meal preparation](docs/kitchen.md#multi-trip-activities) | 9 |
| [Multi-trip storage and dining](docs/kitchen.md#multi-trip-activities) | 128 |
| [Island delivery](docs/kitchen.md#drive-to-island) | 8 |
| [Island shuttle](docs/kitchen.md#island-shuttle) | 16 |
| [Stacked pantry](docs/kitchen.md#stacked-pantry-items) | 16 |
| [Open counter](docs/kitchen.md#open-counter) | 26 |
| [Cutting board](docs/kitchen.md#cutting-board) | 20 |
| [Bowl and ingredient pickups](docs/kitchen.md#change-counter-items) | 8 |
| [Coffee cups](docs/kitchen.md#compare-two-cups) | 5 |

## Collect kitchen demonstrations

Choose **Refrigerator** under **Counter setup** in Home kitchen.
Use **Shelf view** to inspect the groceries. The Mobile Panda opens the
door, retrieves [milk](http://localhost:8766/?scene=home_kitchen&task=fetch_milk_left&seed=100#monitor),
[a tomato](http://localhost:8766/?scene=home_kitchen&task=fetch_tomato_right&seed=100#monitor)
or [a baby food jar](http://localhost:8766/?scene=home_kitchen&task=fetch_jar_left&seed=101#monitor),
then drives to the dining table and places the requested item beside the
napkin dispenser. The [refrigerator guide](docs/kitchen.md#refrigerator)
covers all 14 instructions. Change **Shelf contents** to bring
[a lime to the bowl](http://localhost:8766/?scene=home_kitchen&task=fetch_lime_bowl&seed=100#monitor),
deliver a plum or choose between
[an egg](http://localhost:8766/?scene=home_kitchen&task=fetch_egg_left&seed=101#monitor)
and a tomato paste tin.

Choose **Stacked pantry items** in Home kitchen to
[reverse a stack](http://localhost:8766/?scene=home_kitchen&task=invert_jar_left&seed=100#monitor)
or [rebuild it on the right](http://localhost:8766/?scene=home_kitchen&task=rebuild_jar_right&seed=100#monitor).
The [pantry guide](docs/kitchen.md#stacked-pantry-items) covers unstacking,
single-finger sliding and placing an item temporarily to free the gripper.

Use **Storage transfers** to [restock the refrigerator](http://localhost:8766/?scene=home_kitchen&task=stow_fridge_jar_left&seed=100#monitor)
or move a grocery between the island and an open drawer or cabinet.
The [storage guide](docs/kitchen.md#storage-transfers) covers both directions.

Use **Island shuttle** to [exchange a jar for a tin](http://localhost:8766/?scene=home_kitchen&task=exchange_jar_tin&seed=100#monitor)
across the aisle. From the same start the robot can bring the tin back
alone or build a stack on either work surface. See the
[shuttle collection guide](docs/kitchen.md#island-shuttle) for the six item arrangements.

Select **Drive to island** in Home kitchen for
[mobile deliveries](http://localhost:8766/?scene=home_kitchen&task=deliver_tomato_bowl#monitor).
The Mobile Panda grasps a tomato, egg, lime or plum, backs away from the
coffee counter, turns around and sets the food on the island by the cup or bowl.
See [Drive to island](docs/kitchen.md#drive-to-island) for collection and scoring.

In [Home kitchen](http://localhost:8766/?scene=home_kitchen&task=egg_bowl&items=tomato,egg)
choose **Open counter** under **Counter setup** to
[slide a tomato](http://localhost:8766/?scene=home_kitchen&task=slide_tomato#monitor),
[swap two items](http://localhost:8766/?scene=home_kitchen&task=swap_egg#monitor)
or [stack a tin on a jar](http://localhost:8766/?scene=home_kitchen&task=stack_tin#monitor).
The [open counter guide](docs/kitchen.md#open-counter) covers all five skills.

Use **Bowl** or **Cutting board** for ingredient transfers.
Choose one or two of tomato, egg, lime and plum. The bowl offers pickups
and transfers. The [cutting board](http://localhost:8766/?scene=home_kitchen&task=tomato_then_egg#monitor)
offers left and right placements and two-object transfers in either order.
See [ingredient batches](docs/kitchen.md#change-counter-items) to collect
multiple starts and replay them in the same workspace.

Select **Coffee cups** to use the cortado mug and porcelain cup. The RoboAssets Mobile Panda can lift
either object, place either in front of the grinder, or place the mug
in front of the coffee beans. Both objects participate in the simulation.
The wheeled base stays parked.

```sh
make run
make vla VLA_TASK=kitchen BATCH=runs/kitchen-choice-01 \
  ARGS="--paired --first-seed 100 --train 12 --workers 4"
make vla VLA_TASK=kitchen-qualify BATCH=runs/kitchen-choice-01
make vla VLA_TASK=kitchen-export BATCH=runs/kitchen-choice-01
```

The [two-cup pilot](docs/kitchen.md#compare-two-cups) runs five commands
and two controls from each of twelve starts. Select **Batch cameras** and
filter **Activity** by seed. Compare a command at seeds 100 and 101 to
see the cups switch sides. Use **Render HD** for the synchronized room,
onboard, front and wrist grid. See [remote monitoring](docs/kitchen.md#watch-collection-in-a-browser)
for SSH access and the [collection plan](docs/kitchen-collection-plan.md)
for the learning experiment and reserved combination.

## Release scope

The workspace, its task catalog and new kitchen collections use Home Kitchen.
Legacy mixed-room plans are read-only. Their Home recordings remain visible
in Batch cameras. Existing files are preserved. Standalone diagnostic and
replay tools for earlier experiments are separate from the VLA catalog.

The scripted controller uses known object poses. The base assumes ideal
rolling. Counts of successful demonstrations describe this controller and
its chosen starts. They do not measure learned policy performance.

See the [collection guide](docs/kitchen.md), [sensor guide](docs/robot-sensors.md),
[proposed composite tasks](docs/kitchen-composite-tasks.md) and
[project responsibilities](MISSION.md#what-belongs-in-each-project).

## Local checks and licensing

```sh
make lint
make test
```

See [licensing and attribution](LICENSING.md) and [NOTICE](NOTICE).
Third-party assets and frameworks retain their own licenses.
