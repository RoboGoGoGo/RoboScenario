# Changing kitchen objects and produce in a task

In [RoboAssets Studio](http://localhost:3019/kitchens/produce/?specimen=roma), compare tomatoes at the same scale. In the [recording browser](http://localhost:8766/?q=fresh+produce), search for a specimen such as `Roma` or a shape such as `ribbed`. The setup lists estimated dimensions and mass. The recording browser only reads saved episodes.

## Inspect a recorded kitchen

Open a [produce recording](http://localhost:8766/?q=fresh+produce) and expand **Produce and swaps** in the setup panel. Each row shows a placement ID, the installed specimen or model, the dimensions in millimetres and the estimated mass. **Task** covers the robot's workpieces and nearby comparison objects. **Kitchen** covers stock that remained in the room at reset, including objects inside closed drawers. A swapped plum with a pinned variety appears once.

* **Kitchen JSON** downloads the saved base recipe for `--kitchen`. It includes the selected finishes, placement, stock and produce pins. Task objects, cleared work surfaces and the robot's approach are separate.
* **Open in RoboAssets** opens that base recipe in [local Studio](http://localhost:3019/kitchens/). Start Studio on port 3019. Use **Find item** or **Find in kitchen** to check the placement, make changes, then choose **Save recipe**. The recording stays unchanged. Studio uses its installed models. To reproduce a recording, match the asset revision under **Recording versions**.

## What the cameras see

The managed camera environment uses the [authored kitchen meshes](https://github.com/RoboGoGoGo/RoboAssets/blob/1d8fff2e17c729914e500c11f3adafd8608a8e52/docs/kitchen-swaps.md#kitchen-cameras) and [filtered surface detail](https://github.com/RoboGoGoGo/RoboGraphics/tree/ba0237c5afe82da71cb5bf94c960acb0a330a03a) for new recordings. A pepper has lobes, a carrot tapers and a skillet has an open bowl. The camera observes the detailed surface while the dynamics use the original contact model. Normal maps affect the RGB shading. A different silhouette can also change depth and which object is visible.

A saved trajectory records the kitchen mesh version and a signature of the initial placement order. Rebuilding with a different mesh grouping can place one object's movement on another, even if both versions contain the same number of parts. The demo renderer checks the signature before animating. Older trajectories use their previous grouping. Keep the original package versions for pixel reproduction. Existing movies and training pairs remain unchanged.

## Reproduce one choice

This seed gives the robot a Roma tomato. A separate placement named `tomato` holds a cherry tomato. Changing this placement leaves the robot's target alone.

```sh
./roboscenario task lift tomato --seed 302 --specimen roma --produce tomato=cherry
./roboscenario collect --task lift --object tomato --seed 302 --rounds 1 \
  --specimen roma --produce tomato=cherry --workspace runs/roma --output runs/roma/pairs
```

`task` checks the motion. `collect` records the four 1080p views, the onboard and wrist observations and the motor commands. The optional output directory receives a native ZIP for each eligible episode.

To draw a different kitchen, size and compatible tomato in each of three trials, leave the selections open.

```sh
./roboscenario collect --task lift --object tomato --seed 302 --rounds 3 --workspace runs/tomatoes
```

The collector tracks the available varieties for each target as it skips duplicate rooms and sizes. Each accepted seed stands alone. A batch can start in the middle of a shuffle. The exact choices are retained for every episode.

## Select by appearance

[Watch three tomato choices](http://localhost:8766/?task=select_tomato). In seed 57017 all three tomatoes are red. The instruction asks for the ribbed one. In another kitchen the robot may need to distinguish a golden yellow tomato from two red ones.

```sh
./roboscenario task select_tomato tomato --seed 57017 --specimen fluted
```

The sampler shuffles the positions separately from the varieties. It excludes pairs that would share the same description. For example, two different round red varieties cannot appear together. All three must be visible in the first onboard image. For the HD demonstration, the fixed front camera checks five poses from reset through the final hold. It favors an angle distinct from the room camera that keeps all three in view. The robot uses its arm to lift and hold the requested tomato without moving either neighbor more than 5 mm.

The instruction names a color or a color and shape. Specimen IDs, poses and segmentation masks are available for evaluation. Keep them out of the policy input when testing visual selection.

## Use a kitchen from Studio

Open [the furnished townhouse](http://localhost:3019/kitchens/?seed=706812&template=townhouse_bar&size=standard&household=87&placement=19&stock=breakfast&density=tidy&pick.tomato=roma). Select **Fresh produce** → **Fits this space**, then **Save recipe**. Pass the saved JSON file to the task or collector.

```sh
./roboscenario task lift tomato --seed 302 --kitchen kitchen.json --specimen fluted
./roboscenario collect --task lift --object tomato --seed 302 --kitchen kitchen.json \
  --produce tomato_2=honey --workspace runs/townhouse
```

The kitchen file fixes the room, stock and materials across the three trials. The task seed still varies the work area and target. The second command changes one background placement and leaves the original file untouched. A room without a robot gets a Mobile Panda. A saved room must accommodate the task, including its appliances and a clear approach.

## Change individual items

Open the [townhouse with saved stock](http://localhost:3019/kitchens/?seed=706812&template=townhouse_bar&size=standard&stock=breakfast&density=tidy&household=87&placement=19&fronts=white_oak&uppers=white_oak&counter=quartz&floor=limestone&tile=mist&hardware=black&appliances=graphite&swap.apple=plum&pick.apple=ruby_plum&pick.tomato=roma&swap.soup_tin=lentil_soup_tin&swap.drawers__drawer_2_bottom__m124_m80=dinner_fork). In Studio, expand **Swap an object**, look up an item, then select one of the full-size models that fit that position. **Find item** opens the relevant drawer or door. Each saved swap uses a stable placement name. In this kitchen the slot called `apple` initially holds a pear. A slot name stays the same when the model changes.

```sh
./roboscenario task lift tomato --seed 45000 --kitchen kitchen.json --specimen fluted \
  --swap apple=plum --produce apple=ruby_plum --swap soup_tin=lentil_soup_tin
```

The same townhouse has a front-left pan. In Studio, search for `burner` under **Swap an object**. To use the wok here, save that choice or specify it when starting the task.

```sh
./roboscenario task lift tomato --seed 45000 --kitchen kitchen.json --specimen fluted \
  --swap pbr_frying_pan=pbr_steel_wok
```

For other kitchens use the placement on support `["oven", "zone_0"]` from `ra.kitchen_options(**recipe)`. RoboScenario keeps the bowl on the burner, even when a longer handle shifts the model origin. The saved item data includes the model, grip width, contact points, cooking depth and opening. The [cookware guide](https://github.com/RoboGoGoGo/RoboAssets/blob/1d8fff2e17c729914e500c11f3adafd8608a8e52/docs/cookware.md) explains how to filter these dimensions. A swap changes the furnished room. The lift task still targets the fluted tomato.

Use the same flags with `collect`. A saved kitchen preserves every selection except for the slots you change. A swap chooses the catalog model before any produce pin applies. It can change a pear into a plum while keeping the same tomato. A position in a moving drawer follows its drawer. An empty, occupied-by-task or incompatible slot fails setup. Use `--specimen` for a workpiece. The stock choices do not qualify an object for a robot grasp. [Inspect per-placement alternatives and dimensions](https://github.com/RoboGoGoGo/RoboAssets/blob/1d8fff2e17c729914e500c11f3adafd8608a8e52/docs/kitchen-swaps.md) with `ra.kitchen_options(**recipe)`.

Search for [kitchen stock](http://localhost:8766/?q=kitchen+stock) or a specific name such as `lentil soup tin` to find recorded swaps. This also finds stock inside closed appliances.

## Find a placement by specimen

Choose a variety first in the [produce gallery](http://localhost:3019/kitchens/produce/?specimen=gold_kiwi). **View in sample kitchen** finds one full-size placement. From an existing kitchen, open **Compare sizes in 3D** in the Fresh produce panel and use **Use in this kitchen** to return to the same placement. Save the resulting recipe for RoboScenario.

```python
import json
from pathlib import Path
import roboassets as ra

base = json.loads(Path("../roboassets/examples/townhouse-market.json").read_text())
print(ra.specimen_slots(base, "white_peach"))
kitchen = ra.swap_specimen(base, "white_peach", slot="apple")
kitchen = ra.sample_scans(kitchen, count=4)
Path("peach-kitchen.json").write_text(json.dumps(kitchen, indent=2))
```

```sh
./roboscenario task lift tomato --seed 45000 --specimen fluted --kitchen peach-kitchen.json
```

The fridge shelf named `apple` now holds a peach. The fluted tomato remains the robot's target. The 71 whole specimens cover 27 foods, with a smaller set qualified for each manipulation. The 93 mm beefsteak is too large for the existing tomato placements.

In the recording browser, **Find in Studio** opens the pinned position and keeps the rest of the kitchen.

**Add scans** in Studio and `ra.sample_scans` in Python preserve current pins. The [stock guide](https://github.com/RoboGoGoGo/RoboAssets/blob/1d8fff2e17c729914e500c11f3adafd8608a8e52/docs/kitchen-swaps.md#photo-scans-in-a-kitchen) lists the object-library packs. The launcher uses the sibling RoboAssets checkout's `docs` folder when available. For a standalone install, set `ROBOASSETS_PACKS` to the folder containing the selected ZIP files before rendering.

These scans use solid contact boxes and estimated masses. Openings, handles and lids are visual details. Use scans as background stock. Retain each scan's credit, source, license and conversion information with exported video. The native manifest and the LeRobot episode source store the model information under `placed_swaps[slot].scan`.

## See which choices fit

```python
import roboassets as ra
from roboscenario import tasks
from roboscenario.kitchen.ingredients import target_specimens

row = tasks.shuffle(302, "lift", object_key="tomato")
design = row["design"]
print(design["recipe"]["produce"])             # Kitchen placement IDs and specimen keys
print(design["ingredients"]["salad_tomato"])    # The robot's target
print([f.key for f in target_specimens("lift", "salad_tomato")])
print(ra.specimen_info("roma").metadata())
```

RoboAssets checks the available space and the actual ingredient in each placement. A slot called `apple` may already hold a plum in the selected stock. Use `--produce` once for each background placement. A pin must fit the selected kitchens and their stock. Robot setup clears loose objects from the work surface. The worktop planner tries to keep explicitly pinned stock on another counter. A pin that would disappear causes setup to fail.

RoboScenario also checks the intended operation. A cherry tomato fits this board but the fingers would hit the counter while closing on it. Conversely a large beefsteak exceeds the gripper opening. An incompatible pin raises an error before capture.

| Task | What may change |
| --- | --- |
| `lift`, `put` | Eight tomatoes. Three limes and three plums for lifts, two of each for bowl placement. |
| `wash_tomato` | The Roma, salad and vine targets use Roma, Campari and vine specimens respectively, with a grip calibrated for the rinse. |
| `put_tomato_in_bowl` | Four short tomatoes that clear the bowl during a straight descent. |
| `basket_tomatoes` | Three different cocktail tomatoes. The first tomato is the primary target. |
| `sort_produce` | One of three tomatoes and one of two limes with room for the fingers above the dishes. |
| `select_tomato` | One of eight tomatoes beside two other whole tomatoes with different visual descriptions. |
| `select_apple` | One of two red apples beside a non-red pear and a lime. |

The robot uses the specimen's own shape, mass and grasp height. Dry friction, a rigid convex contact surface and hand-estimated dimensions are approximations. The fingers do not deform the fruit, individual stems are visual, and the rinse does not model changing friction. [RoboAssets reference photos and size guidance](https://github.com/RoboGoGoGo/RoboAssets/blob/1d8fff2e17c729914e500c11f3adafd8608a8e52/docs/fresh.md) document those estimates. Other tasks keep their original workpieces.

## Replaying a recorded choice

The native ZIP stores the complete design under `manifest.json`. LeRobot v3 preserves it at `episodes[i].source.design` in `meta/roboscenario.json`. Read `recipe.produce` for kitchen selections, `ingredients` for the specimen metadata of loose task objects and `overrides` for any explicit requests. For a list of the actual produce **after** task setup, read `placed_produce` beside `design` in the native manifest or LeRobot source. It maps instance names to the specimen metadata, role (`task` or `stock`), initial placement origin in metres and yaw in radians. It includes items behind closed doors. Camera labels and visibility tell you which ones can be seen.

Read `recipe.swaps` for the chosen catalog IDs. If present, `placed_swaps` beside `design` records each replacement's model, optional fresh specimen key, model bounds in millimetres, estimated mass in grams, placement origin, yaw, supporting part, moving carrier and catalog details. Stock, geometry and mass are tied to the recorded RoboAssets revision.

Use `./roboscenario task replay PATH_TO_EPISODE.zip` on the matching revisions. Replay resolves the original requests against the seed, checks the design and executes the saved efforts. A previously saved video or training example keeps its original models and camera streams when the catalog changes.
