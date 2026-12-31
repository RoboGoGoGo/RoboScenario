# RoboScenario

[Browse 300 kitchen recordings](http://localhost:8766/?collection=kitchen_activities)
or [see the 100 tasks by step count](http://localhost:8766/?view=tasks&collection=kitchen_activities).
Watch the robot [set a dinner place](http://localhost:8766/?task=set_dinner_place),
[stir and cover soup](http://localhost:8766/?task=stir_and_cover_soup)
or [wash and pack vegetables](http://localhost:8766/?task=pack_rinsed_vegetables).
Each task has three demonstrations in different kitchens. Select a numbered
step in a replay to jump to its first sample.
The [task index](docs/kitchen-activities.md) lists all recorded seeds, what
the simulation measures and how to export this collection to LeRobot v3.

Browse saved Mobile Panda recordings of
[lifting and holding an object](http://localhost:8766/?task=lift_and_hold),
[picking up and placing an object](http://localhost:8766/?task=pick_and_place),
[opening a drawer](http://localhost:8766/?task=open_drawer),
[closing a drawer](http://localhost:8766/?task=close_drawer),
[cabinet openings](http://localhost:8766/?task=open_cabinet), [cabinet closings](http://localhost:8766/?task=close_cabinet),
[microwave openings](http://localhost:8766/?task=open_microwave),
[microwave closings](http://localhost:8766/?task=close_microwave),
[dishwasher doors](http://localhost:8766/?object=dishwasher),
[oven doors](http://localhost:8766/?object=oven),
[refrigerator doors](http://localhost:8766/?object=refrigerator) and
[freezer doors](http://localhost:8766/?object=freezer).
Browse [oven trays](http://localhost:8766/?object=oven_shelf) and
[dishwasher racks](http://localhost:8766/?object=dishwasher_rack).
Compare [straight lid lifts](http://localhost:8766/?task=lift_and_hold&object=pot_lid)
with [tomato lifts](http://localhost:8766/?task=lift_and_hold&object=tomato).
The robot can also [hold the lid to the side](http://localhost:8766/?task=uncover_pot)
or [place it on a cork trivet](http://localhost:8766/?task=place_lid).
In [counter placements](http://localhost:8766/?task=place_lid_on_counter),
the arm moves the lid from a front burner to a clear spot beside the stove
with the base and torso fixed.
Compare the [arm-only placements](http://localhost:8766/?task=place_lid&action_mode=arm_only)
on the left and right with the [arm and base approach](http://localhost:8766/?task=place_lid&action_mode=arm_and_base)
at a prep island. Left and right follow the robot's view of the counter.
Older gallery links using `lift`, `put`, `open` or `close` still work. The CLI
and recorded task IDs keep those names.

[Six arm-only placements](docs/kitchen.md#arm-only-placements) cover putting
a lid back on its saucepan, a tomato in a bowl, a mug in the sink, a peeler
in a drawer, a plate in the dishwasher and a bottle in the refrigerator.
The robot keeps its wheels and torso fixed throughout each recording.

[Browse tasks](http://localhost:8766/?view=tasks) groups each task by its number of goals.
Open a task to see its recordings. In the [five-step refrigerator task](http://localhost:8766/?task=stock_refrigerator),
the robot opens the door, picks up a bottle from the existing counter, approaches
the shelf, places the bottle and closes the door. The steps share one physics
simulation. [How each step is checked](docs/kitchen.md#store-a-bottle-and-close-the-refrigerator).
The [retrieval task](http://localhost:8766/?task=retrieve_bottle) starts with the bottle inside and ends with it on the counter.

The [continuous household routines](docs/vla-generation.md#continuous-breakfast-and-dinner-cleanup)
keep one robot and all three movable objects in the same kitchen.
[Prepare Breakfast](http://localhost:8766/?task=prepare_breakfast) includes
driving from the refrigerator to the sink and microwave.
[Clean After Dinner](http://localhost:8766/?task=clean_after_dinner) tracks the
same plate from the running faucet through a full simulated dishwasher cycle
and checks that the robot clears both mugs into the sink.

The [composite recording sets](docs/kitchen.md#composite-recording-sets)
include [drawer retrieval](http://localhost:8766/?task=retrieve_peeler&steps=4),
[upper-cabinet storage](http://localhost:8766/?task=store_cup&steps=5),
[microwave loading](http://localhost:8766/?task=load_microwave&steps=5) and
[oven pan removal](http://localhost:8766/?task=remove_oven_pan&steps=5).
In [dishwasher loading](http://localhost:8766/?task=load_dishwasher&steps=7),
the robot opens the door, pulls out the lower rack, lifts a plate from the
counter, carries it over an empty slot, sets it between the tines, returns
the rack and closes the door. [Dishwasher unloading](http://localhost:8766/?task=unload_dishwasher&steps=7)
starts with the plate between the tines and ends with it upright in a drying stand.

To review successive pickups in a single recording, try [moving three tomatoes
from a basket to a bowl](http://localhost:8766/?task=basket_tomatoes&steps=6)
or [setting a place at the counter](http://localhost:8766/?task=set_place&steps=9).
Use [freezer storage](http://localhost:8766/?task=stock_freezer&steps=5) and
[sorbet retrieval](http://localhost:8766/?task=retrieve_frozen_food&steps=5)
to compare transfers in opposite directions with the mobile base.

Use `./roboscenario tasks --steps 2` for the same grouping in the terminal.

Filter by the exact number of steps. The gallery currently includes
[1 step](http://localhost:8766/?steps=1), [2 steps](http://localhost:8766/?steps=2), [3 steps](http://localhost:8766/?steps=3), [4 steps](http://localhost:8766/?steps=4),
[5 steps](http://localhost:8766/?steps=5), [6 steps](http://localhost:8766/?steps=6),
[7 steps](http://localhost:8766/?steps=7), [8 steps](http://localhost:8766/?steps=8),
[9 steps](http://localhost:8766/?steps=9), [10 steps](http://localhost:8766/?steps=10),
[12 steps](http://localhost:8766/?steps=12), [13 steps](http://localhost:8766/?steps=13),
[23 steps](http://localhost:8766/?steps=23) and [26 steps](http://localhost:8766/?steps=26).
You can also sort by
**Fewest steps first**. A step is an observable goal. Opening a
drawer takes one step. Picking up a bottle and placing it on an already
open refrigerator shelf takes two. Each replay lists the goals in order.
The catalog and VLA manifests expose `task_steps` and `step_count`.
The existing `steps` field on a recording counts simulator ticks.

Search by object, destination, kitchen or finish. The **Room** camera and
gallery card share a close-up of the robot and worktop. Open a recording to watch **Room**,
**Onboard**, **Front** and **Wrist** together beside the interactive kitchen.
Each **Demo · 1080p** tile offers an **MP4** download. The four videos
follow the same 10 Hz timeline as the saved frames.
New pickups use the Mobile Panda’s built-in **Onboard + Wrist** cameras for VLA. Older **Front + Wrist** recordings
keep their original observations. Filter by camera pair before exporting a dataset.

The interactive setup uses a cutaway. Recordings keep the walls, hall and ceiling.
The Front camera stays fixed during the task. If the usual spot is obstructed,
the renderer checks alternate positions at reset. In multi-object activities the
onboard mount can be on either side of the head at reset. Each policy
camera stays fixed to its robot link throughout the recording.

Run `./roboscenario python scripts/audit_kitchen_cameras.py` to check all
30 layouts at five sizes, or append `--seeds 306 310 543` for specific pickups. Add `--task open` or `--task close` to check drawer views.
The audit renders the reset pose in both camera aspect ratios and reports
missing geometry, invalid depth, near obstructions and target visibility.
It exits nonzero if a view has missing geometry, more than 0.1% invalid depth,
over 10% near pixels, an invisible target in Room or Front, or fewer than
eight target pixels in both policy cameras.

## Open the task workspace

Run these commands from the RoboScenario checkout.

```sh
make check
make run
```

From the parent repository, use `make roboscenario/run`. The launcher prepares
the local Python environment and opens [the workspace](http://localhost:8766/).
For a remote machine, run `make run ARGS=--no-browser` there and keep
`make run REMOTE=user@host` open locally. Use `make stop` to stop the server.

1. Browse **VLA recordings**. Search by instruction or seed, or filter by
   steps, task, action mode, camera pair and VLA status. Open a card to replay
   a task. **Recordings** returns to the filtered gallery. **Shuffle**
   switches between matching recordings.
2. Press **Play** or scrub the timeline under the four views. **Expand**
   hides the setup. On the right, drag to orbit the kitchen, scroll to
   zoom and use **Reset view** to fit the room again.
3. Use **Copy link** to reopen the recording at the same tick. **Dataset ZIP**
   includes the replay source. **VLA ZIP** is available for eligible recordings.
   The **VLA** view shows the next 25 commands. The [action output](docs/vla-generation.md#robot-action-output)
   includes seven arm joints and two fingers for straight lid lifts and counter placements. Other tasks
   can also use the torso and, for **Arm + base**, both wheels.

The viewer is read-only. It reads local episodes from
`runs/workspace/pickups/episodes/`. A fresh checkout with no recordings
shows an empty library. **Pause previews** keeps the same close-up
as a still image. Posters also appear for reduced motion or when a recording has
only policy observations.

## Check the recording environment

Run `./roboscenario versions` to see the exact commits used for new recordings.
The checkout launcher checks the adjacent `../roboassets` Git checkout on each
launch. When its HEAD descends from the RoboAssets revision in `pyproject.toml`,
new tasks use that committed revision in a separate cached environment.
An absent, older or unrelated checkout falls back to the declared pin.
This check works offline and ignores uncommitted edits. Pull or update the
sibling checkout to pick up changes from other machines.
Run `make run` again after an update. When the installed environment changes,
the launcher refreshes its managed viewer so the gallery checks the same
kitchen recipes as new tasks. Foreground viewers and ongoing recordings
continue independently.

RoboPhysics and RoboGraphics stay pinned. Collection checks all three imports
before simulation and rejects mismatched or shadowed packages. If RoboAssets
advances during a batch, restart collection to use the new revision for the
remaining trials. Keep `PYTHON` and `PYTHONPATH` unset for managed installation.

New recordings save `runtime` in the source manifest, episode summary and VLA
manifest. Open **Recording versions** under the kitchen to inspect these commits.
A checkout also records the RoboScenario commit and whether the
source has local edits. Existing recordings without this field still play and
export. Keep the original source and environment for exact resimulation.

Under **All asset versions**, the gallery gives current kitchens priority.
If a routine is still missing on the current release, **Earlier routines**
links to a complete recording set and shows its original asset revision.
Choose [Latest](http://localhost:8766/?assets=latest) to follow the RoboAssets
revision for new tasks. The gallery and [task counts](http://localhost:8766/?view=tasks&assets=latest)
refresh when that revision changes, even before its first recording. This
filter checks the asset revision only. Use **Saved kitchen** for differences
in the recipe or sampling. Select a specific version to keep its recordings
and complete routines in view across updates.
Saved routine links reopen the exact trial and its original kitchen choices,
including after changes to the stock sampled on the same asset version.
Searching by a short commit also works. Existing recordings keep the images,
commands and replay they were captured with. To compare a changed kitchen,
collect the same task and seed into a separate workspace and check its result.

```sh
./roboscenario versions
./roboscenario test
./roboscenario collect --seed 102 --workspace runs/upgrade-check --output runs/upgrade-check/pairs
```

Open **Saved kitchen** in a recording to compare its setup with the
current task generator. The comparison keeps the original target, seed
and explicit choices. **Saved recipe JSON** downloads the recorded base
kitchen even for earlier recordings without produce labels. **Preview in
RoboAssets** uses Studio’s installed models, so its appearance may differ
from the saved cameras. Neither action changes the recording.

Use `./roboscenario recordings --output runs/kitchen-comparison.json` for a
read-only comparison across the workspace. It keeps each saved task, seed,
target and explicit choices when resolving the new kitchen. The report
includes the original replay links, dependency revisions, VLA eligibility
and any changes to the design and recipe. A `current` entry has a matching
recipe, design, scene and RoboAssets revision. Robot dynamics, task code
and camera output can change independently.

Add `--verify-files` to check the stored hashes for each replay, trajectory,
capture, source manifest and every observation and evaluation frame.
This reads the full dataset and can take hours. Reported errors give a
nonzero exit status. Changed recipes and earlier assets remain available.
Use a fresh report path each time. Copy a trial ID from the report or a
workspace link and use `make replay ARGS="$TRIAL_ID"` to recheck the original
motor commands, joint observations and terminal state in place. This also
accepts the path to a saved episode directory or an exported VLA ZIP.
In a VLA replay, **Recording versions → Copy replay command** gives the
corresponding command for the parent repository.

To try that request again in the latest kitchen, use **Copy command for a
new recording** or run `make vla ARGS="--repeat-trial $TRIAL_ID"` here.
This [records one new attempt](docs/vla-generation.md#repeat-a-saved-request-in-the-current-kitchen).
The original recording retains its cameras, commands and score. Eligible pairs
link to each other at the selected tick in the viewer.

Use [`./roboscenario routine all`](docs/vla-generation.md#check-all-household-recordings)
for a read-only report of the household recordings that match the current kitchens.
Add `--collect-missing` to record missing episodes and render missing HD views.
Check grasp success, camera coverage, observation shapes and sample timing
against the previous run. Refresh saved videos only when you want new visuals.
Revalidate the motion if contacts, joints or dynamics changed.

## Add an Extended model to a kitchen

The [spoon example](examples/extended_kitchen.py) places a RoboCasa utensil
beside the mug, saves a separate layout and checks for a 10 cm lift goal.
The layout keeps the original kitchen and its robot. It uses the utensil's
mesh for cameras and a box with estimated mass for physics. The goal is
a candidate for a new task. The example does not train or record a grasp.

```sh
./roboscenario python examples/extended_kitchen.py spoon.zip --preview spoon.png
./roboscenario room home_kitchen --archive spoon.zip --payload-kg 0.2
```

Omit `--preview spoon.png` to skip rendering. The checkout launcher finds
the adjacent RoboAssets `docs` packs and any [local RoboCasa
conversion](https://github.com/RoboGoGoGo/RoboAssets/blob/main/docs/reviews/robocasa.md#install-the-local-models)
in `build/casa`. Set `ROBOASSETS_PACKS` or `ROBOASSETS_ROBOCASA` before launch
to use your own directories. Physics definitions travel in the ZIP. Textured
camera views need the matching models installed locally.

The serving spoon is by Lightwheel AI via RoboCasa365 under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Inspect
`object-sources.json` in the ZIP for source links, conversion notes and
individual license warnings before sharing a layout.

### Record an Extended lift

Eight Lightwheel AI models from RoboCasa365 support an explicit Mobile Panda
lift. Use the full [catalog ID](docs/vla-generation.md#extended-lifts) as the
object. The small spoon uses the shared pack. The jar needs the local import.

```sh
./roboscenario collect --task lift --object robocasa_lightwheel_wooden_spoon_woodenspoon003 --seed 342 --rounds 1 --output runs/pairs
./roboscenario task lift robocasa_lightwheel_cinnamon_cinnamon004 --seed 342
```

Search the recordings for `Lightwheel` or the model ID. Open **Extended** in
the replay to see the original source, CC BY 4.0 notice and contact model.
The default lift shuffle keeps its six original targets.

## Prepare recordings offline

[Choose a tomato or shuffle compatible produce](docs/produce.md) independently
for the robot and the surrounding kitchen. The recording preserves each
choice, including its estimated size, mass and grip height. Expand **Produce
and swaps** in a [recording](http://localhost:8766/?q=fresh+produce) to
inspect the objects, download the base kitchen JSON or open it in local
RoboAssets Studio.

Collection defaults to **three recordings per task**. Use `--rounds 1` to
review one example before a batch. Check the target, contact and visible
result in the camera views. Automatic checks cover task success
and sensor visibility. Review visual realism separately.

```sh
make describe
./roboscenario task lift --seed 102
./roboscenario collect --task lift --object pot_lid --seed 2000 --output runs/pairs
./roboscenario task uncover_pot pot_lid --seed 1641
./roboscenario task place_lid pot_lid --seed 1907
./roboscenario collect --seed 102 --output runs/pairs
./roboscenario collect --task put --seed 200 --output runs/pairs
./roboscenario task open middle_drawer --seed 843
./roboscenario task close top_drawer --seed 816
./roboscenario task open_cabinet right_hinged_cabinet --seed 1100
./roboscenario task close_cabinet left_hinged_cabinet --seed 1131
./roboscenario task open_microwave microwave --seed 1300
./roboscenario task close_microwave microwave --seed 1310
./roboscenario task open_dishwasher dishwasher --seed 1410
./roboscenario task close_dishwasher dishwasher --seed 1420
./roboscenario task open_oven oven --seed 1440
./roboscenario task close_oven oven --seed 1450
./roboscenario task open_refrigerator refrigerator --seed 1500
./roboscenario task close_refrigerator refrigerator --seed 1510
./roboscenario task open_freezer freezer --seed 1520
./roboscenario task close_freezer freezer --seed 1531
./roboscenario collect --task open --seed 690 --output runs/pairs
./roboscenario collect --task close --seed 813 --output runs/pairs
```

The put batch varies the object, kitchen template and pickup site. New collections draw from 30 templates.
Each recording saves its kitchen recipe and pickup or handle position.
Earlier lifts retain their original rooms.

Omit the seed to start randomly. For a single simulation you can override
the target, for example `./roboscenario task lift lime --seed 102`.
Collection shuffles the target by default. Use `--object` to keep the same
target across different kitchens. Collection needs
a working RoboGraphics renderer. It prepares four 1080p views and an animated
preview by default. This applies to `collect`, Python’s `tasks.record`, and
`routine --collect-missing`. Use `--no-demo` or `demo=False` to collect just the
policy data and poster. A replay URL with `mode=policy` opens the policy cameras.
Choose **Demo · 1080p** or set `mode=demo` to open all four HD views.
The terminal and browser share `runs/workspace/pickups/episodes/` in a checkout.

To train from saved recordings, run
`make lerobot ARGS="--output runs/lerobot-v3"` with Python 3.12.
The [LeRobot v3 export](docs/vla-generation.md#export-a-lerobot-v3-dataset)
keeps both RGB-D policy cameras and all 25 joint effort commands per frame.
It reads the original recordings without rerunning the simulator.

Read the [task rules](docs/kitchen.md), [collection guide](docs/vla-generation.md)
and [sensor and replay guide](docs/robot-sensors.md). The controller uses
known object poses. Its results measure simulated task execution. Learning
and transfer to unfamiliar rooms are [research goals](MISSION.md).

## Local checks and licensing

Run `make lint` and `make test`. See [licensing and attribution](LICENSING.md)
and [NOTICE](NOTICE). Third-party assets and frameworks retain their own licenses.
