# Counter task recordings

This collection adds 50 tasks to the [local gallery](http://localhost:8766/).
Each task has three simulated demonstrations on different kitchen layouts.
Together they span all 30 layouts and contribute 16,887 training examples.
Five tasks have two steps, 38 have three and seven have four.
These 150 recordings and the original 214 together account for the first
100 recorded tasks. The [next 100 kitchen activities](kitchen-activities.md)
add longer tasks with four to twelve steps.

## Review a recording

Open a task below to see its three cards. Choose **Demo** to compare Room,
Front, Onboard and Wrist at 1080p. **VLA** shows the onboard and wrist
observations and the next 25 control samples. The final observation has no
following command. All 150 demonstrations use a scripted controller with
the base and torso locked.

The two-step clips end in a sustained hold. Three-step clips include a lift,
alignment and stable release. Four-step clips move two objects in order, with
a lift and placement for each. Both objects share a continuous simulation.
Directions are relative to the robot facing the counter.

## Task index

Each seed identifies a recorded scene together with its task and captured
software versions. A newer RoboAssets version can produce a different scene
from the same seed. Keep the original trial and its manifest for comparison.
Of these 150 recordings, 89 use RoboAssets `37052cf` and 61 use `4bb63d7`.
Filter by asset revision when comparing behavior across versions.

### Tableware and sorting

| Task | Steps | Seeds |
| --- | ---: | --- |
| [Take the top plate off a stack](http://localhost:8766/?task=unstack_plates) | 3 | 4700, 4707, 4708 |
| [Take the ramekin out of a mixing bowl](http://localhost:8766/?task=separate_bowls) | 3 | 4800, 4805, 4813 |
| [Put a soup spoon on its rest](http://localhost:8766/?task=rest_spoon) | 3 | 4900, 4905, 4907 |
| [Sort a tomato and lime onto separate dishes](http://localhost:8766/?task=sort_produce) | 4 | 5004, 5005, 5009 |
| [Serve two espresso cups on coasters](http://localhost:8766/?task=serve_coffee) | 4 | 5101, 5108, 5115 |

### Produce and baking

| Task | Steps | Seeds |
| --- | ---: | --- |
| [Pick the citrus fruit from the mixed fruit](http://localhost:8766/?task=select_citrus) | 2 | 5200, 5201, 5205 |
| [Pick the smallest of the three fruits](http://localhost:8766/?task=select_smallest) | 2 | 5304, 5305, 5306 |
| [Pick the middle fruit between two matching fruits](http://localhost:8766/?task=select_middle) | 2 | 5403, 5410, 5411 |
| [Pick the fruit that does not have a matching partner](http://localhost:8766/?task=select_odd_one) | 2 | 5502, 5509, 5510 |
| [Take the last fruit out of the bowl and put it on the cutting board](http://localhost:8766/?task=empty_fruit_bowl) | 3 | 5601, 5602, 5615 |
| [Move the ingredient from the cutting board into the mixing bowl](http://localhost:8766/?task=add_ingredient) | 3 | 5702, 5706, 5707 |
| [Move the bruised fruit to the compost tray](http://localhost:8766/?task=remove_bruised_fruit) | 3 | 5800, 5801, 5811 |
| [Fill the gap between the fruits in the basket](http://localhost:8766/?task=fill_fruit_basket) | 3 | 5904, 5905, 5918 |
| [Center the produce on the kitchen scale](http://localhost:8766/?task=weigh_produce) | 3 | 6003, 6004, 6005 |
| [Take the weighed produce off the scale and put it on the serving plate](http://localhost:8766/?task=unload_scale) | 3 | 6103, 6114, 6122 |
| [Stand the egg upright in the egg cup](http://localhost:8766/?task=stand_egg) | 3 | 6201, 6202, 6203 |
| [Lift the egg from its cup and set it in the prep bowl](http://localhost:8766/?task=take_egg) | 3 | 6301, 6302, 6312 |
| [Move the dessert ramekin from the baking sheet to a trivet](http://localhost:8766/?task=cool_dessert) | 3 | 6400, 6401, 6411 |
| [Put the ramekin in the free spot on the baking sheet](http://localhost:8766/?task=load_ramekin) | 3 | 6500, 6504, 6505 |
| [Take a muffin from the cooling rack and put it on a plate](http://localhost:8766/?task=plate_muffin) | 3 | 6603, 6604, 6617 |

### Drinks and pantry storage

| Task | Steps | Seeds |
| --- | ---: | --- |
| [Center a cup on its empty saucer](http://localhost:8766/?task=cup_on_saucer) | 3 | 6702, 6703, 6704 |
| [Clear a used cup from its saucer into the wash tray](http://localhost:8766/?task=clear_teacup) | 3 | 6802, 6803, 6807 |
| [Put the loose tea tin in the tea chest](http://localhost:8766/?task=return_tea_tin) | 3 | 6900, 6901, 6902 |
| [Set the creamer beside the sugar bowl](http://localhost:8766/?task=serve_cream) | 3 | 7000, 7001, 7005 |
| [Add a sugar bowl to the coffee tray](http://localhost:8766/?task=sugar_for_coffee) | 3 | 7104, 7105, 7112 |
| [Put the pepper shaker beside the salt shaker](http://localhost:8766/?task=pair_shakers) | 3 | 7203, 7205, 7222 |
| [Move the spice jar out of the organizer to the prep board](http://localhost:8766/?task=fetch_spice) | 3 | 7302, 7304, 7309 |
| [Return the missing spice jar to the gap in the rack](http://localhost:8766/?task=refill_spice_rack) | 3 | 7401, 7403, 7414 |
| [Store the oil or vinegar bottle upright in the cruet caddy](http://localhost:8766/?task=stow_cruet) | 3 | 7500, 7508, 7519 |
| [Take a sauce bottle from the caddy to the serving tray](http://localhost:8766/?task=serve_sauce) | 3 | 7600, 7607, 7611 |
| [Take the spread off the breakfast tray and set it on a cork mat](http://localhost:8766/?task=remove_spread) | 3 | 7700, 7710, 7717 |
| [Put a drink can in the open cooler](http://localhost:8766/?task=chill_can) | 3 | 7803, 7804, 7823 |
| [Transfer a can from the cooler to a coaster](http://localhost:8766/?task=serve_cold_drink) | 3 | 7902, 7903, 7904 |
| [Pick the shortest of the three pantry tins](http://localhost:8766/?task=select_short_tin) | 2 | 8002, 8009, 8013 |
| [Complete the row of cans on the pantry tray](http://localhost:8766/?task=line_up_cans) | 3 | 8100, 8101, 8102 |

### Utensils and cleanup

| Task | Steps | Seeds |
| --- | ---: | --- |
| [Lay a spoon to the right of the soup bowl](http://localhost:8766/?task=lay_spoon) | 3 | 8200, 8201, 8205 |
| [Put the used spoon from beside the plate into the cutlery tray](http://localhost:8766/?task=clear_spoon) | 3 | 8300, 8304, 8311 |
| [Move tongs from the utensil bin to the serving board](http://localhost:8766/?task=fetch_tongs) | 3 | 8404, 8409, 8411 |
| [Put a peeler beside the produce on the prep board](http://localhost:8766/?task=prepare_peeler) | 3 | 8502, 8503, 8504 |
| [Move the pastry brush from the baking sheet to its drip tray](http://localhost:8766/?task=park_pastry_brush) | 3 | 8601, 8609, 8614 |
| [Put the dish brush from the wash tray on the drying rack](http://localhost:8766/?task=dry_brush) | 3 | 8702, 8707, 8712 |
| [Put a sponge into the empty side of the sink caddy](http://localhost:8766/?task=store_sponge) | 3 | 8800, 8805, 8807 |
| [Take the sponge from the caddy to the drain board](http://localhost:8766/?task=drain_sponge) | 3 | 8916, 8918, 8935 |
| [Lay a folded napkin to the left of the place setting](http://localhost:8766/?task=lay_napkin) | 3 | 9005, 9015, 9022 |
| [Center the bar of soap on the ridged soap dish](http://localhost:8766/?task=return_soap) | 3 | 9115, 9116, 9120 |

### Two-object sequences

| Task | Steps | Seeds |
| --- | ---: | --- |
| [Set a cup on a saucer and lay a spoon beside it](http://localhost:8766/?task=tea_for_one) | 4 | 9201, 9202, 9215 |
| [Put a dipping dish and seasoning jar on a serving tray](http://localhost:8766/?task=prepare_dip) | 4 | 9301, 9320, 9348 |
| [Pack fruit and a muffin in separate lunchbox compartments](http://localhost:8766/?task=pack_lunch) | 4 | 9401, 9405, 9406 |
| [Clear the board by moving fruit to the bowl and garlic to the dish](http://localhost:8766/?task=clear_prep_board) | 4 | 9522, 9541, 9554 |
| [Arrange two pantry tins from short to tall on the shelf](http://localhost:8766/?task=order_tins) | 4 | 9605, 9609, 9610 |

## Recheck the saved recordings

Run these commands from the module with RoboScenario installed. The first
checks all counter and kitchen activity tasks. Pass a task name after the
gallery path to check just that trio.

```bash
python -m roboscenario.kitchen.counter_review runs/workspace/pickups
python -m roboscenario.kitchen.counter_review runs/workspace/pickups serve_coffee
```

The checker compares three layouts, pickup or carry sides, positions and
wrist paths in the robot frame. It compares the geometry of each moving
object across the trio, ignoring names and colors. It checks saved success
and coverage flags, step order, the command and observation counts, target
visibility on approach, lift distance, placement error and final stability.
Both policy cameras must have finite depth in the LeRobot export range of
0.01 to 10 metres for every frame, including the terminal observation.
It also checks the spatial instructions for place settings, coffee,
the lunchbox and the shelf. The publishing script runs the same checks
before adding a trio.

## Simulation limits

Use these clips for rigid-object selection and transport. Spoons, tongs,
brushes, sponges and napkins are rigid props. Tongs stay closed and the
sponge keeps its shape. Several variants differ in size or profile within
one object family. Lightweight cans, bottles, tea tins and jugs model small
or partly filled containers. Fixtures stay fixed. Placing produce on a
scale tests centering only. Food and drink contents have no thermal or
fluid dynamics. The recordings demonstrate controller performance in
simulation and do not establish real-world policy success.
