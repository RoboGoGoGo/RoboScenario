# Kitchen activities

[Browse 300 recordings](http://localhost:8766/?collection=kitchen_activities) or
[compare 100 tasks by step count](http://localhost:8766/?collection=kitchen_activities&view=tasks). Each task
has three demonstrations in different kitchens, with a different primary
object variant in each. Each demonstration
runs in one continuous simulation, so a later grasp can disturb an earlier
placement. The collection spans all 30 kitchen layouts and contains
about 2 hours and 31 minutes of simulated activity.

## Try three recordings

- [Set a dinner place](http://localhost:8766/?seed=19302&trial=cd87f6c2b8f941739bf3d8b7904b4202&mode=demo&tick=0&collection=kitchen_activities). The robot lays out a fork,
  spreader, spoon and folded napkin around a plate on the kitchen's own dining table.
- [Stir and cover soup](http://localhost:8766/?seed=19005&trial=03e3faf773404d48931156b42c27628a&mode=demo&tick=0&collection=kitchen_activities). Watch the spoon make
  two circles in the pot. It has to return to its rest before the gripper takes
  the lid by its knob.
- [Pack rinsed vegetables](http://localhost:8766/?seed=18405&trial=cd813775d68c479c9f4882ead3e800f1&mode=demo&tick=0&collection=kitchen_activities). Two vegetables
  get five steps each. The final two steps lift and fit the lid.
  Select a numbered step on the right to jump there. During playback the
  object name and height follow the recorded transfers.

Each recording card names the items in that example. Search by a later
object as well as the first one. For example, [button mushroom](http://localhost:8766/?collection=kitchen_activities&q=button+mushroom)
includes the griddle recording where the robot first handles an oil brush.
The replay uses those names for the instruction and object marker. Its VLA
panel shows the original instruction that was recorded with the actions.

**Demo** shows synchronized Room, Onboard, Front and Wrist views at
1920 × 1080. Each view has an MP4 download. **VLA** shows the onboard
and wrist RGB-D observations at 224 × 160, the visible pixel counts
and the next 25 control samples. **Clear filters** returns to the full gallery.

## What the demonstrations measure

The scripted Mobile Panda keeps its base and torso fixed. Each recording
combines grasps, motion and releases under joint effort control. The checks
use the recorded body poses, step times and camera data. A step counts a
goal such as completing a rinse sweep or seating a lid.

- For table settings and stacked food, the checks include placement order,
  final offsets and stability after release.
- Washing requires immersion in the filled basin, motion in both directions
  while grasped, then a draining hold above the water. Cleaning tasks measure
  tool contact and the path across the surface.
- Stove tasks measure the tool tip relative to the cookware, including
  stirring, whisking and mashing patterns. The liquid and food surfaces are
  visual references. The simulation does not model fluid flow, soil removal,
  deformation or heat transfer. These recordings measure manipulation only.

## Task index

The links open all three recordings for a task. Within each trio the audit
compares geometry for every handled object, checks both directions of travel
and requires at least 4 cm of separation in pickup or landing position and
in wrist motion. The recorded scenes use RoboAssets `4bb63d7`. Keep each
recording with its manifest to preserve the exact scene and code revisions.

The three examples of each task have equal duration. To compare their
paths, the audit samples wrist displacement in the parked robot's frame
at 101 evenly spaced times. The smallest peak separation was 47.09 mm.
Parts of a motion can still be similar. For example, the Caprese board
recordings with seeds 19803 and 19823 have a root mean square separation
of 14.45 mm. The local `diversity.csv` links both recordings in each of
the 300 comparisons.

### Table settings and service

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Lay the fork to the left and the spreader to the right of the dinner plate](http://localhost:8766/?collection=kitchen_activities&task=set_cutlery&steps=4) | 4 | 10000, 10001, 10005 |
| [Serve a roll on the bread plate with a spreader beside it](http://localhost:8766/?collection=kitchen_activities&task=serve_bread&steps=4) | 4 | 10100, 10104, 10105 |
| [Stand an egg in its cup and set out a breakfast spoon](http://localhost:8766/?collection=kitchen_activities&task=set_breakfast&steps=4) | 4 | 10203, 10204, 10217 |
| [Bring the creamer and covered sugar bowl to the coffee tray](http://localhost:8766/?collection=kitchen_activities&task=pouring_set&steps=4) | 4 | 10308, 10315, 10358 |
| [Put the preserves on the bread board and lay the spreader beside them](http://localhost:8766/?collection=kitchen_activities&task=share_preserves&steps=4) | 4 | 10402, 10403, 10419 |
| [Set a napkin and a dipping dish on opposite sides of a lunch plate](http://localhost:8766/?collection=kitchen_activities&task=set_lunch_place&steps=4) | 4 | 10500, 10501, 10502 |
| [Clear a fork and spreader into separate slots of a cutlery tray](http://localhost:8766/?collection=kitchen_activities&task=clear_flatware&steps=4) | 4 | 10601, 10606, 10617 |
| [Clear the cup from its saucer and the spoon into the return tray](http://localhost:8766/?collection=kitchen_activities&task=clear_coffee&steps=4) | 4 | 10705, 10706, 10746 |
| [Set a folded napkin and soup spoon around the soup bowl](http://localhost:8766/?collection=kitchen_activities&task=lay_soup_place&steps=4) | 4 | 10804, 10805, 10809 |
| [Put salt and pepper on opposite ends of the condiment stand](http://localhost:8766/?collection=kitchen_activities&task=set_salt_pepper&steps=4) | 4 | 10902, 10903, 10904 |
| [Serve fruit in the compote bowl and provide a dessert fork](http://localhost:8766/?collection=kitchen_activities&task=serve_fruit_course&steps=4) | 4 | 11001, 11002, 11009 |
| [Serve a muffin with a small dish of preserves](http://localhost:8766/?collection=kitchen_activities&task=serve_muffin&steps=4) | 4 | 11102, 11115, 11119 |
| [Set a brunch place with a roll, a napkin and a fork](http://localhost:8766/?collection=kitchen_activities&task=set_brunch&steps=6) | 6 | 11213, 11260, 11271 |
| [Arrange a demitasse, sugar bowl and creamer for espresso](http://localhost:8766/?collection=kitchen_activities&task=dress_espresso&steps=6) | 6 | 11300, 11304, 11305 |
| [Stand a cruet between salt and pepper on a shared tray](http://localhost:8766/?collection=kitchen_activities&task=assemble_condiments&steps=6) | 6 | 11403, 11404, 11411 |
| [Plate a muffin and a roll, then set down the serving tongs](http://localhost:8766/?collection=kitchen_activities&task=serve_pastry_selection&steps=6) | 6 | 11502, 11504, 11509 |

### Washing and draining

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Wash the citrus fruit and drain it onto the cutting board](http://localhost:8766/?collection=kitchen_activities&task=wash_citrus&steps=5) | 5 | 11601, 11602, 11603 |
| [Rinse the tomato and transfer it to a colander](http://localhost:8766/?collection=kitchen_activities&task=wash_tomato&steps=5) | 5 | 11700, 11701, 11702 |
| [Rinse the scrub sponge in the sink and leave it on the ribbed holder](http://localhost:8766/?collection=kitchen_activities&task=rinse_sponge&steps=5) | 5 | 11800, 11801, 11805 |
| [Wash the fork tines and return the fork to the cutlery drainer](http://localhost:8766/?collection=kitchen_activities&task=wash_fork&steps=5) | 5 | 11904, 11911, 11912 |
| [Dip and rinse the brush bristles before resting the brush across the rack](http://localhost:8766/?collection=kitchen_activities&task=rinse_brush&steps=5) | 5 | 12005, 12010, 12015 |
| [Swish the serving tongs in the wash basin and park them on a drip mat](http://localhost:8766/?collection=kitchen_activities&task=wash_tongs&steps=5) | 5 | 12102, 12104, 12109 |
| [Wash two different fruits for a snack and arrange them on separate plates](http://localhost:8766/?collection=kitchen_activities&task=wash_snack_pair&steps=10) | 10 | 12215, 12219, 12226 |
| [Rinse the tomato and citrus in turn and move both onto the salsa board](http://localhost:8766/?collection=kitchen_activities&task=rinse_salsa_produce&steps=10) | 10 | 12332, 12349, 12366 |
| [Wash the outside base of the espresso cup and its spoon, then leave them to drain](http://localhost:8766/?collection=kitchen_activities&task=wash_coffee_service&steps=10) | 10 | 12405, 12407, 12418 |
| [Rinse the dipping dish exterior and spreader and set them out to dry](http://localhost:8766/?collection=kitchen_activities&task=rinse_dipping_set&steps=10) | 10 | 12512, 12529, 12534 |
| [Rinse a sponge and brush and sort them onto separate drying rests](http://localhost:8766/?collection=kitchen_activities&task=rinse_cleanup_kit&steps=10) | 10 | 12603, 12605, 12634 |
| [Rinse a citrus fruit and a sweet fruit and drain them together in a strainer](http://localhost:8766/?collection=kitchen_activities&task=wash_fruit_salad&steps=10) | 10 | 12702, 12703, 12704 |

### Cooking with pans and utensils

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Stir the soup in two complete circles and rest the spoon](http://localhost:8766/?collection=kitchen_activities&task=stir_soup&steps=5) | 5 | 12801, 12802, 12803 |
| [Whisk the custard in a figure eight and put the whisk aside](http://localhost:8766/?collection=kitchen_activities&task=whisk_custard&steps=5) | 5 | 12900, 12901, 12902 |
| [Mash the potatoes at three points in the saucepan and set the masher down](http://localhost:8766/?collection=kitchen_activities&task=mash_potatoes&steps=5) | 5 | 13000, 13001, 13005 |
| [Use the basting brush to spread oil along three lanes of the griddle](http://localhost:8766/?collection=kitchen_activities&task=oil_griddle&steps=5) | 5 | 13100, 13104, 13105 |
| [Sweep the edges of the sauce pan with a scraper and return it to the rest](http://localhost:8766/?collection=kitchen_activities&task=scrape_sauce&steps=5) | 5 | 13203, 13210, 13211 |
| [Fold the polenta in from both sides with the paddle](http://localhost:8766/?collection=kitchen_activities&task=fold_polenta&steps=5) | 5 | 13303, 13304, 13308 |
| [Arrange a dumpling and a bun in separate halves of the steamer](http://localhost:8766/?collection=kitchen_activities&task=load_steamer&steps=4) | 4 | 13401, 13408, 13409 |
| [Lower two eggs from their holders into the egg pot one at a time](http://localhost:8766/?collection=kitchen_activities&task=start_egg_pot&steps=4) | 4 | 13501, 13524, 13532 |
| [Set two dessert ramekins in the shallow water bath on the stove](http://localhost:8766/?collection=kitchen_activities&task=start_water_bath&steps=4) | 4 | 13601, 13605, 13666 |
| [Start a vegetable sauté with pepper and mushroom in the skillet](http://localhost:8766/?collection=kitchen_activities&task=saute_peppers&steps=4) | 4 | 13704, 13705, 13754 |
| [Put a potato cake and a breakfast patty on opposite halves of the griddle](http://localhost:8766/?collection=kitchen_activities&task=load_breakfast_griddle&steps=4) | 4 | 13804, 13805, 13845 |
| [Move the steamed dumpling and bun to separate serving dishes](http://localhost:8766/?collection=kitchen_activities&task=unload_dim_sum&steps=4) | 4 | 13902, 13903, 13904 |
| [Serve the cooked patty with a griddled tomato on the same platter](http://localhost:8766/?collection=kitchen_activities&task=plate_savory_breakfast&steps=4) | 4 | 14002, 14003, 14007 |
| [Build a two-high stack of pancakes from the griddle on the breakfast plate](http://localhost:8766/?collection=kitchen_activities&task=stack_pancakes&steps=4) | 4 | 14100, 14102, 14107 |
| [Take two soft-boiled eggs from the pot and stand them upright in egg cups](http://localhost:8766/?collection=kitchen_activities&task=serve_soft_eggs&steps=4) | 4 | 14200, 14205, 14219 |
| [Serve the potato cake from the skillet and top it with the mushroom](http://localhost:8766/?collection=kitchen_activities&task=serve_mushroom_hash&steps=4) | 4 | 14305, 14306, 14310 |

### Meal assembly and packing

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Make a slider by sandwiching the patty between the bun halves](http://localhost:8766/?collection=kitchen_activities&task=build_slider&steps=6) | 6 | 14400, 14404, 14405 |
| [Assemble a filled sandwich cookie on the dessert plate](http://localhost:8766/?collection=kitchen_activities&task=sandwich_cookie&steps=6) | 6 | 14502, 14503, 14504 |
| [Make a tomato and mozzarella stack with the cheese in the middle](http://localhost:8766/?collection=kitchen_activities&task=caprese_stack&steps=6) | 6 | 14601, 14602, 14603 |
| [Top toast with avocado and serve it beside a spreader](http://localhost:8766/?collection=kitchen_activities&task=top_avocado_toast&steps=6) | 6 | 14700, 14707, 14708 |
| [Make two open-faced rolls with different toppings](http://localhost:8766/?collection=kitchen_activities&task=serve_open_rolls&steps=8) | 8 | 14805, 14806, 14807 |
| [Serve two potato cakes, one topped with a mushroom and one with a patty](http://localhost:8766/?collection=kitchen_activities&task=plate_two_hash_cakes&steps=8) | 8 | 14905, 14918, 14928 |
| [Pack a rice ball, egg and fruit into three separate bento compartments](http://localhost:8766/?collection=kitchen_activities&task=pack_bento&steps=6) | 6 | 15003, 15005, 15016 |
| [Arrange a dipping dish between citrus and pepper on a taco serving tray](http://localhost:8766/?collection=kitchen_activities&task=stock_taco_bar&steps=6) | 6 | 15104, 15120, 15145 |
| [Line up the mushroom, pepper and tomato on the grill prep board](http://localhost:8766/?collection=kitchen_activities&task=stage_grill_vegetables&steps=6) | 6 | 15201, 15220, 15239 |
| [Stand three drink cans in a row in the ice tub](http://localhost:8766/?collection=kitchen_activities&task=chill_drink_trio&steps=6) | 6 | 15300, 15301, 15350 |
| [Fill the serving bowl with three kinds of fruit](http://localhost:8766/?collection=kitchen_activities&task=fill_fruit_bowl&steps=6) | 6 | 15400, 15401, 15411 |
| [Arrange three tasting plates with a steamed bun between two dumplings](http://localhost:8766/?collection=kitchen_activities&task=serve_dim_sum_flight&steps=6) | 6 | 15500, 15504, 15505 |
| [Pack a rice ball and dumpling, then cover the lunch box](http://localhost:8766/?collection=kitchen_activities&task=close_lunch_box&steps=6) | 6 | 15603, 15604, 15605 |
| [Lift off the lunch box lid and plate the rice ball and dumpling separately](http://localhost:8766/?collection=kitchen_activities&task=unpack_lunch_box&steps=6) | 6 | 15703, 15704, 15720 |

### Cleaning work surfaces

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Scrub the cutting board across the grain and drain the sponge](http://localhost:8766/?collection=kitchen_activities&task=scrub_board&steps=5) | 5 | 15801, 15802, 15803 |
| [Wipe the place at the dining table from back to front](http://localhost:8766/?collection=kitchen_activities&task=wipe_dining_table&steps=5) | 5 | 15900, 15901, 15902 |
| [Scrub the bottom of the baking sheet along its four edges](http://localhost:8766/?collection=kitchen_activities&task=scour_baking_sheet&steps=5) | 5 | 16000, 16001, 16005 |
| [Polish the serving platter in a circle and buff the center](http://localhost:8766/?collection=kitchen_activities&task=polish_platter&steps=5) | 5 | 16105, 16106, 16122 |
| [Dry the serving tray with a crosshatch of cloth strokes](http://localhost:8766/?collection=kitchen_activities&task=dry_serving_tray&steps=5) | 5 | 16203, 16211, 16216 |
| [Scrub the two cup rings on the silicone coffee mat](http://localhost:8766/?collection=kitchen_activities&task=clean_coffee_mat&steps=5) | 5 | 16302, 16315, 16316 |
| [Wipe the counter along the clear strip in front of the backsplash](http://localhost:8766/?collection=kitchen_activities&task=wipe_counter&steps=5) | 5 | 16407, 16409, 16426 |
| [Work the polishing pad along the grain of a butcher block](http://localhost:8766/?collection=kitchen_activities&task=buff_butcher_block&steps=5) | 5 | 16502, 16512, 16519 |

### Baking and pastry

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Fit three fluted liners in the muffin pan from back to front](http://localhost:8766/?collection=kitchen_activities&task=line_muffin_pan&steps=6) | 6 | 16600, 16601, 16605 |
| [Move the muffins from their baking cups to opposite corners of the cooling rack](http://localhost:8766/?collection=kitchen_activities&task=cool_muffin_pair&steps=4) | 4 | 16700, 16704, 16705 |
| [Pack a four-piece box with matching chocolates on each diagonal](http://localhost:8766/?collection=kitchen_activities&task=box_chocolates&steps=8) | 8 | 16803, 16804, 16805 |
| [Garnish the tart with two strawberries and a kiwi slice in a triangle](http://localhost:8766/?collection=kitchen_activities&task=arrange_fruit_tart&steps=6) | 6 | 16902, 16904, 16909 |
| [Serve a cookie alongside each of two drinks on a shared tray](http://localhost:8766/?collection=kitchen_activities&task=serve_cookie_pair&steps=4) | 4 | 17001, 17003, 17008 |
| [Butter the base of the loaf pan with overlapping lengthwise strokes](http://localhost:8766/?collection=kitchen_activities&task=butter_loaf_pan&steps=5) | 5 | 17106, 17107, 17120 |
| [Brush the top of the strudel in four parallel passes](http://localhost:8766/?collection=kitchen_activities&task=brush_strudel&steps=5) | 5 | 17200, 17207, 17211 |
| [Smooth frosting from the middle of the cake to the edge in a spiral](http://localhost:8766/?collection=kitchen_activities&task=smooth_frosting&steps=5) | 5 | 17300, 17304, 17341 |

### Weighing, resting and rearranging food

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Weigh the citrus fruit on the scale and pack it in the produce basket](http://localhost:8766/?collection=kitchen_activities&task=weigh_then_pack&steps=4) | 4 | 17403, 17404, 17405 |
| [Weigh two rolls separately and fill the lunch tray in order](http://localhost:8766/?collection=kitchen_activities&task=weigh_roll_pair&steps=8) | 8 | 17503, 17504, 17508 |
| [Move a muffin onto the cooling rack, pack a cookie, then box the muffin](http://localhost:8766/?collection=kitchen_activities&task=rack_then_box&steps=6) | 6 | 17601, 17602, 17603 |
| [Rest a patty on the board while plating the tomato, then serve them together](http://localhost:8766/?collection=kitchen_activities&task=rest_and_plate&steps=6) | 6 | 17701, 17708, 17712 |
| [Swap the egg and the roll between the two plates using the spare saucer](http://localhost:8766/?collection=kitchen_activities&task=swap_breakfast_plates&steps=6) | 6 | 17800, 17805, 17807 |
| [Reorder the bento with the egg first, pepper in the middle and rice last](http://localhost:8766/?collection=kitchen_activities&task=reorder_bento&steps=8) | 8 | 17906, 17917, 17922 |

### Removing and replacing lids

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Open the cookie tin, add two cookies side by side and put the lid back](http://localhost:8766/?collection=kitchen_activities&task=refill_cookie_tin&steps=8) | 8 | 18003, 18005, 18028 |
| [Open the lunch box, replace the rice ball with a dumpling and close the box](http://localhost:8766/?collection=kitchen_activities&task=exchange_lunch_side&steps=8) | 8 | 18102, 18103, 18128 |
| [Serve a roll from the bread keeper, replace the lid and bring the breakfast spread alongside](http://localhost:8766/?collection=kitchen_activities&task=serve_roll_and_jam&steps=8) | 8 | 18202, 18203, 18207 |
| [Uncover the steamer, add the mushrooms and pepper and replace the lid](http://localhost:8766/?collection=kitchen_activities&task=cover_steamer&steps=8) | 8 | 18301, 18306, 18314 |

### Combining rinsing with dry transfers

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Wash the tomato and pepper, drain them into the vegetable tin and fit the lid](http://localhost:8766/?collection=kitchen_activities&task=pack_rinsed_vegetables&steps=12) | 12 | 18400, 18401, 18405 |
| [Lay out a dry napkin, then rinse a fork and spreader and set them behind it](http://localhost:8766/?collection=kitchen_activities&task=set_clean_cutlery&steps=12) | 12 | 18505, 18506, 18510 |
| [Rinse the bases of two cups, seat each on a saucer and bring the serving tongs](http://localhost:8766/?collection=kitchen_activities&task=rinse_matching_cups&steps=12) | 12 | 18604, 18609, 18611 |
| [Wash two fruits and lay out the small knife alongside them on the prep board](http://localhost:8766/?collection=kitchen_activities&task=prep_juicing_board&steps=12) | 12 | 18702, 18703, 18710 |
| [Rinse the sponge and brush, then stock the draining rack with dish soap](http://localhost:8766/?collection=kitchen_activities&task=stock_sink_caddy&steps=12) | 12 | 18801, 18803, 18808 |

### Changing tools at the stove

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Brush the griddle with oil, then add the potato cake and mushrooms](http://localhost:8766/?collection=kitchen_activities&task=oil_and_load_griddle&steps=9) | 9 | 18900, 18901, 18902 |
| [Stir the soup twice, park the spoon and fit the lid on the pot](http://localhost:8766/?collection=kitchen_activities&task=stir_and_cover_soup&steps=7) | 7 | 19000, 19001, 19005 |
| [Whisk the custard, switch to the spatula and scrape around the inside of the pan](http://localhost:8766/?collection=kitchen_activities&task=finish_custard&steps=10) | 10 | 19105, 19106, 19110 |
| [Mash the potatoes in three places, switch to a paddle and fold them in from both sides](http://localhost:8766/?collection=kitchen_activities&task=mash_and_fold&steps=10) | 10 | 19203, 19204, 19205 |

### Dinner and dessert for guests

| Task | Steps | Recorded seeds |
| --- | ---: | --- |
| [Set a dinner place with a fork, spreader, spoon and folded napkin](http://localhost:8766/?collection=kitchen_activities&task=set_dinner_place&steps=8) | 8 | 19302, 19303, 19304 |
| [Clear the cup, spoon, small dish and napkin to a divided return tray](http://localhost:8766/?collection=kitchen_activities&task=clear_dessert_place&steps=8) | 8 | 19401, 19402, 19433 |
| [Set out two matching cups and serve a cookie beside each one](http://localhost:8766/?collection=kitchen_activities&task=serve_two_guests&steps=8) | 8 | 19502, 19506, 19513 |
| [Arrange the red, green and white dips in order and serve a bread roll alongside](http://localhost:8766/?collection=kitchen_activities&task=present_dips&steps=8) | 8 | 19600, 19601, 19605 |
| [Plate two mini waffles, then top the left one with a berry and the right one with kiwi](http://localhost:8766/?collection=kitchen_activities&task=plate_waffle_pair&steps=8) | 8 | 19700, 19704, 19705 |
| [Center the roll and alternate tomato and mozzarella on both sides of the board](http://localhost:8766/?collection=kitchen_activities&task=assemble_caprese_board&steps=10) | 10 | 19803, 19804, 19823 |
| [Clear the bread course, serve dessert in its place and lay out a clean spoon and napkin](http://localhost:8766/?collection=kitchen_activities&task=change_to_dessert&steps=10) | 10 | 19904, 19908, 19915 |

## Audit and training data

The 300 demonstrations contain 90,417 training intervals at 10 Hz
and 2,260,425 control samples at 250 Hz. Each interval starts with
a state and two RGB-D observations and carries 25 consecutive 12-joint
effort commands. The active outputs are the seven arm joints and two
gripper fingers. Each replay has one extra terminal observation.

Across 714 placements the median position error was 1.91 mm and the largest
was 11.44 mm. The audit also checked the active target in both cameras
at all 90,717 timestamps. During the second before each grasp, at least one
view showed 465 or more target pixels at every sample. During handoffs or
release the target can be much smaller. At 407 timestamps both views showed
fewer than 64 target pixels. Retain both camera streams for training.

Replaying all 300 recordings with their saved simulator revisions reproduced
32,939,856 body poses, every step time and every outcome exactly. The
LeRobot copy retained all states and actions at float32 precision. Across
both policy cameras, the mean absolute RGB error was 2.36 on a 0–255 scale
and the largest depth difference was 1.222 mm. All depths passed the
0.01–10 m validity check.

Run the audit in a RoboScenario environment with the saved recordings.
Use a task ID to check a single trio. The full media check verifies
checksums for the source, replay, camera frames and videos, including
the terminal frame. It reads the saved episodes without regenerating them.

```sh
python -m roboscenario.kitchen.counter_review runs/workspace/pickups stir_and_cover_soup --media
python -m roboscenario.kitchen.counter_review runs/workspace/pickups --activities --media
```

Use `--activities` to build an independent [LeRobot v3 training copy](vla-generation.md#export-a-lerobot-v3-dataset)
from the matching recordings in the workspace or from an existing directory
of VLA pair archives. Choose a fresh output directory.

```sh
make lerobot ARGS="--activities --output runs/kitchen-activities-v3"
```

The videos and training files are local to the recording machine. The
source repository contains the task definitions, validation code and this
seed index. The [earlier counter tasks](counter-tasks.md) remain available
separately.

## Use the instruction for a specific recording

On the recording machine, `runs/kitchen-activities/lerobot-v3` contains the
verified LeRobot dataset. The adjacent `lerobot-v3.zip` contains the same
23 files. See `runs/kitchen-activities/README.md` for the original RGB-D
archives, four HD views, camera poses, step index and evaluation indices.
To use your own recordings, run the export above.

The standard LeRobot task string groups three examples under one task.
To train with the object names from a particular recording, read the
optional description from its saved source. The original command, step
ticks and observation data stay unchanged. The helper uses only the
RoboScenario package and the exported metadata.

```python
import json
from bisect import bisect_left
from pathlib import Path
from roboscenario.kitchen.activity_language import describe

root = Path("runs/kitchen-activities-v3")
meta = json.loads((root / "meta/roboscenario.json").read_text())
sources = [ep["source"] for ep in meta["episodes"]]
captions = [describe(src) for src in sources]


def activity_labels(sample):
    i = int(sample["episode_index"])
    source, caption = sources[i], captions[i]
    instruction = caption.get("instruction", source["instruction"])
    steps = caption.get("steps", source["task_steps"])
    tick = int(sample["frame_index"]) * meta["action_shape"][0]
    current = bisect_left(source["step_ticks"], tick)
    return instruction, steps[current] if current < len(steps) else None
```

Call `activity_labels(dataset[0])` on a [LeRobot sample](vla-generation.md#export-a-lerobot-v3-dataset)
to get its instruction and the goal at the start of the interval. Use the
sample's episode and frame numbers even when loading a subset. A sample
exactly on a completion tick still belongs to that step. For this batch,
85,000 intervals start during a goal. The remaining 5,417 start after the
final goal, when the arm withdraws or the objects settle. These return
`None` for the goal and keep the original actions.

`describe` returns an empty dictionary if the task, variant, original
instruction or step list does not match the supported activity. Display
labels describe the simulation's object variants. Some variants share a
base mesh and differ in scale or finish.

## Evaluate a new recording or an unseen kitchen

Choose one of two ways to split the exported episodes. Each uses whole
recordings, so different camera views of the same motion stay together.

- **One recording per task** gives three folds. Each uses 200 demonstrations
  for training and 100 for evaluation, one per task. All 30 kitchen layouts
  appear on both sides. For each layout, the counts across evaluation folds
  differ by at most one. Each fold has 60,278 training intervals and 30,139
  evaluation intervals.
- **One kitchen layout** gives 30 folds. Each reserves every recording of
  one layout for evaluation and retains examples of all 100 tasks in training.
  Objects and finishes also vary. This comparison cannot isolate the effect
  of layout alone.

In the three task folds, 34, 31 and 35 held-out examples respectively
start with a carry in the opposite direction to both training examples
of that task. The local `evaluation.csv` identifies these examples.
Direction and object variant are correlated. For 98 of the 100 tasks
the example with `seed % 3 == 1` is the only one in its direction.
Keep seed and trial IDs out of the policy inputs.

Run these commands in the RoboScenario environment. They read only the
exported metadata, check for distinct trials and start groups, and write
new index files. The LeRobot dataset keeps its original train split.

```sh
python -m roboscenario.kitchen.activity_splits runs/kitchen-activities-v3 --by task --output runs/task-holdouts.json
python -m roboscenario.kitchen.activity_splits runs/kitchen-activities-v3 --by layout --output runs/layout-holdouts.json
```

Pick a single entry in `splits`. Pass its `training_episode_indices` and
`evaluation_episode_indices` to the corresponding LeRobot loaders via
`episodes=`. Check `episode_order` against the trial IDs in
`meta/roboscenario.json` when changing exports. Fit normalization on the
training episodes only. The dataset-wide statistics include the held-out
episodes.
