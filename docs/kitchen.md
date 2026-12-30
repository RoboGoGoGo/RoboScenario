# Shuffled kitchen tasks

The [kitchen activity index](kitchen-activities.md) covers 100 tasks with
four to twelve steps. It includes table service, washing and draining,
cooking, cleaning, baking and food assembly. The robot can manipulate a
tool, put it down, then handle another object in the same simulation.

The [counter task index](counter-tasks.md) lists three seeds for each of
50 recorded tasks and explains how to audit their saved replays.

Choose a card in the [VLA recordings gallery](http://localhost:8766/).
Filter by steps, task, action mode, camera pair or status. Search for kitchens,
objects, destinations, cabinet finishes and counter materials. Existing links
with these filters retain their selection until you choose **Clear filters**.
Bookmark the filtered URL to return to that selection. The visible gallery checks
for new recordings every 5 seconds and when you return to the tab. Filters
and the preview setting stay in place as new recordings arrive.
The **Room** replay and MP4 use the same fixed close-up as the gallery
card. The camera checks both sides of the aisle for obstructions. The
animated preview uses the Room frames and the still poster uses the same
camera pose. New recordings include the ceiling, enclosing walls and hall.
The interactive setup hides these for an unobstructed cutaway. Earlier
recordings with open sides can have missing background pixels.

The four camera views share a timeline with the full recorded kitchen
on the right. Drag the kitchen to orbit, use
**Top view** to check placement and **Reset view** to return to the room.
These controls change only the viewer camera.

## What changes in a round

New rounds sample RoboAssets’ 30 kitchen templates in five sizes. The saved
recipe includes the layout, finishes, household, stock, density and placement.
The robot starts facing a work area with room for its chassis. Depending on
the layout this can be on an island, a side run or the main counter. The
sampler varies the position along the counter, distance from the edge, pickup
side and initial torso height. The arm works within a calibrated reach.
Most recordings keep the base parked. In the combined lid placement the robot
drives straight toward the worktop and stays at that station.

The setup clears the work area, removes duplicate task items and leaves
the rest of the room furnished. The overhead view looks into the open kitchen
with the ceiling removed. Existing Home, Galley and Corner recordings retain
their saved geometry and original seed mapping.

| Task | Objects |
| --- | --- |
| Lift the lid off a pot | Saucepan on a counter or burner, or an enameled Dutch oven on a burner |
| Lift the lid and set it on a trivet | Saucepan or Dutch oven and a cork trivet to the left or right |
| Lift and hold | Cortado mug, porcelain cup, tomato, egg, lime, plum or pot lid |
| Put on a saucer | Cortado mug, porcelain cup |
| Put on a cutting board | Tomato, shallot, garlic bulb |
| Put on a plate | Egg, kiwi |
| Put in a bowl | Lime, plum, apricot |
| Open and release | Top or middle drawer in front of the parked robot |
| Close and withdraw | Top or middle drawer initially open by 130–215 mm |
| Open cabinet | Left- or right-hinged base cabinet with a vertical pull |
| Close cabinet | Left- or right-hinged base cabinet starting at least 30° open |
| Open microwave | Countertop microwave with a vertical pull and a left hinge |
| Close microwave | Countertop microwave starting about 37–43° open |
| Open dishwasher or oven | Pull and release the bottom-hinged door so it settles at least 80° open |
| Close dishwasher or oven | Lift the door from about 31° to within 1° of closed |
| Close wide-open dishwasher or oven | Push the exposed edge from 81° open |
| Extend or retract dishwasher rack | Pinch the front rim of the wire basket |
| Extend or retract oven shelf | Grasp the tray at its leading edge |
| Open or close refrigerator | Right door on a side-by-side unit, left door shut |
| Open or close freezer | Left door on the same model, right door shut |

For lifts the cups start together. Produce starts with another item and a bowl.
For placements the destination starts across the worktop from the object.

**Shuffle** selects another matching trial when several are available,
favoring a different kitchen and target. A link with a trial ID restores that recording. A seed-only
link opens the most recent saved trial with that seed.

During [offline collection](vla-generation.md), each cycle covers all templates,
all targets for the chosen task and all compatible sizes on separate schedules.
New batches default to three recordings per task.

## How the pickup expert works

For loose objects in `lift`, `put` and the five `put_…` transfers, the teacher
uses simulator poses and contact forces. It evaluates top-down grasps near
the object's authored grip height, checking jaw span, inverse kinematics,
joint limits and sampled overlap with the room. It can change lift height
and bend the carry path. Constrained transfers try their calibrated path
first. The final scorer still checks the actual physics trace. The sampled
box checks can miss contacts between samples or reject a close pass.

Before lifting, both pads must maintain contact for 40 ms. A miss makes the
arm open and reverse its approach. It checks the measured object pose and
can try a different grasp once without resetting the scene. A displaced or
tipped object, a blocked retry or a second miss ends the attempt. Slips
after lift still fail the task. Lids and articulated fixtures use their own
controllers. The stationary and weak control baselines bypass replanning.

The CLI outcome and new VLA manifests include `expert.attempts` with the
chosen path offsets, grasp ticks and contact results. A retry adds time to
the recording. Use the recorded action count for replay.

## Retrieve a bottle and close the refrigerator

[Review the five steps](http://localhost:8766/?steps=5&task=retrieve_bottle).
Try `./roboscenario task retrieve_bottle bottle --seed 2900`. Seeds 2900,
2901 and 2902 use the bottom-freezer, top-freezer and retro refrigerators
respectively. Each starts with the bottle behind a closed door. The robot
opens the door, lifts the bottle from a shelf, drives out and up to the
adjacent counter, sets it down and closes the door. The physics check requires
continuous bilateral contact through landing and a stable upright bottle
during closure. The policy cameras must see the door throughout and the
bottle from one second before grasp through closure.

## Store a bottle and close the refrigerator

[Watch the five-step recordings](http://localhost:8766/?steps=5&task=stock_refrigerator).
Run `./roboscenario task stock_refrigerator bottle --seed 2802` for the
physics result or `./roboscenario collect --task stock_refrigerator --seed 2800 --rounds 3`
to capture three runs. The robot uses the kitchen's existing counter. Both
wheels and the arm are controlled throughout. The freezer stays closed.

| Seed | Kitchen | Pickup facing the fridge | Refrigerator | Shelf |
| --- | --- | --- | --- | --- |
| 2800 | Railroad flat | Right, near the fridge | Retro | Third |
| 2801 | Ranch corner | Right, farther along the counter | Bottom freezer | First |
| 2802 | Townhouse bar | Left, opposite carry direction | Top freezer | Third |

Shelf numbers count upward within the fresh food compartment. The three
shelves are near counter height. The two deeper models need more clearance
to turn past the open door. The base finishes a short forward roll as the
bottle settles onto the shelf before the fingers open.

The scorer checks the measured trajectory at 250 Hz. Each milestone must
hold for 25 ticks. The five completion ticks are stored in `step_ticks`,
in the same order as `task_steps`, in the replay and VLA metadata.

1. Pull the door at least 50 degrees open and release the handle.
2. Grasp the bottle on the counter and lift it at least 80 mm clear of support.
3. Advance at least 50 mm with the bottle held and come within 80 mm of the
   shelf target in the horizontal plane.
4. Make supported contact before release. Leave the bottle upright and
   settled within 25 mm of the target, including throughout closing.
5. Regrasp the open door, guide it to within one degree of closed, release
   and leave it shut.

The robot backs away before turning its wrist between the handle and the
counter. The base can finish near its start, so `base_excursion_m` reports
the range of measured travel alongside the net displacement. The camera
check requires the door to remain visible and the bottle to be visible from
opening until placement in at least one policy view. The simulator checks
finger contacts and samples arm clearance against the room and moving door
at 25 Hz. This screen can miss collisions between samples.

## Arm-only placements

Each link opens three simulated recordings in different kitchens. To reproduce
one, use its task ID and seed, for example
`./roboscenario task put_plate_in_dishwasher --seed 2600`.

| Task | Seeds | Starting setup |
| --- | --- | --- |
| [Replace the saucepan lid](http://localhost:8766/?task=replace_lid) | 2200, 2214, 2216 | The lid rests on the left or right counter beside an uncovered saucepan. |
| [Put the tomato in the bowl](http://localhost:8766/?task=put_tomato_in_bowl) | 2300, 2301, 2302 | The tomato and bowl start on opposite sides of the work area. |
| [Put the mug in the sink](http://localhost:8766/?task=put_mug_in_sink) | 2400, 2401, 2402 | The teal cortado mug moves from the side rim, the porcelain cup crosses diagonally from the front ledge and the red stoneware mug travels across the basin with the spout turned aside. A higher Room angle shows the bottom of the basin. |
| [Put the peeler in the drawer](http://localhost:8766/?task=put_utensil_in_drawer) | 2503, 2504, 2507 | The upper drawer is open. The robot reaches from either side. |
| [Load the dishwasher](http://localhost:8766/?task=put_plate_in_dishwasher) | 2600, 2601, 2602 | A side plate rests on edge in a dish rack on the existing counter beside the dishwasher. |
| [Stock the refrigerator](http://localhost:8766/?task=put_bottle_in_fridge) | 2700, 2702, 2703 | The arm lifts a bottle from the adjacent counter, clears the appliance corner and sets it on a shelf. The door swings away from the worktop. |

Both loading tasks require a reachable cabinet countertop in the original
kitchen. The collector skips unsuitable layouts. The refrigerator bay uses
a single hinged door with the adjustable shelf above the target removed for
wrist clearance. The three reviewed layouts use bottom-freezer, top-freezer
and retro refrigerators.

The doors, rack and drawer stay fixed in their starting positions. Opening and
closing are separate tasks. The arm must lift, transport, release and withdraw
while the wheels and torso stay fixed. The lid must settle within 4 mm of the
saucepan center. The other objects must settle upright within 25 mm of the
target, supported by the destination. A release more than 6 mm above the
landing surface fails the transfer check. The simulator approximates contacts
with simple shapes, including a thin box for the standing plate and a flat
floor with rim walls for the bowl.

## Lift a lid straight up

[Straight lid lifts](http://localhost:8766/?task=lift_and_hold&object=pot_lid)
use the same `lift` action and 6.3-second timeline as the tomato. The arm
reaches down and lifts with the wheels and torso locked throughout. The fingers
grasp the knob and keep the lid raised above its original pot. The lid must
stay within 10 mm of the rim center horizontally from grasp onward. The final
hold requires at least 80 mm of lift, a steady grip and an upright pot.

| Seed | Kitchen | Target |
| --- | --- | --- |
| 2000 | Condo gallery | Saucepan on the counter |
| 2001 | Craftsman | Dutch oven on the front-left burner |
| 2002 | L-shaped | Saucepan on the front-right burner |

## Set a lid on an empty counter spot

[Watch three arm-only placements](http://localhost:8766/?task=place_lid_on_counter).
Seed 2105 uses the left counter in a courtyard kitchen. Seeds 2106 and 2111
use the right counters in a ranch kitchen and a Craftsman kitchen.

The teacher searches beside the two cold front burners using scene geometry.
It samples reachable points on a 10 mm grid and chooses the largest clearance
on the first feasible side. The whole saucepan lid needs 15 mm of extra room
at the counter edges and around nearby objects. Countertop supplies stay in
place. A blocked layout can raise `NoWorktopError`. This task uses known
object positions and does not infer free space from camera images.

The arm grips the knob, lifts at least 80 mm, carries the lid over the bare
counter, lowers it, opens the fingers and withdraws. The solver accounts for
the lip below the pot seat when the lid rests on the flat counter. Both wheels
and the torso stay locked. The VLA ZIP records nine active controls and the
selected point in `destination_position_m`. Run an example locally with
`./roboscenario task place_lid_on_counter pot_lid --seed 2105`.

## Lift the lid off a pot

[View the lid recordings](http://localhost:8766/?task=uncover_pot). The task
ends with the robot holding the lid beside the pot. The burners are off.
There is no simulated heat, steam or liquid.

| Seed | Kitchen | Target |
| --- | --- | --- |
| 1640 | Loft dining | Saucepan on the counter |
| 1641 | Peninsula | Dutch oven on the front-left burner |
| 1642 | Farmhouse table | Saucepan on the front-right burner |

RoboAssets supplies the cookware meshes, seat height and nominal masses.
The pot and lid are separate free bodies. The solver uses a simplified
support volume for the pot and a stepped radial contact shape for the lid.
The teacher uses the known knob position to plan a vertical approach and
lift, followed by a straight sideways motion. The fingers use force control.

The scorer first checks that the vessel supports the lid. Both pads must
grasp the knob and keep contact. During the last 100 ms, the lid must stay
at least 80 mm above its starting height and clear the opening by at least
5 mm in plan view. The scorer uses the outer lid radius for both edges.
It also requires less than 10° of tilt and a speed under 15 mm/s. The
vessel must remain upright, with at most 5 mm of movement at both the
center of mass and the center of the rim. Touching the pot with a finger
fails the task.

## Lift and place a lid

[Compare the lid recordings](http://localhost:8766/?q=lid). In `place_lid`,
the robot lifts by the knob, carries the lid above a round cork trivet,
lowers it, opens its fingers and withdraws. Directions are relative to the
robot facing the counter. The Room camera may show the opposite perspective.

| Seed | Kitchen | Vessel | Trivet | Robot action |
| --- | --- | --- | --- | --- |
| [1905](http://localhost:8766/?seed=1905&mode=demo) | Compact U-shaped | Saucepan | Right | Arm only |
| [1906](http://localhost:8766/?seed=1906&mode=demo) | Grand L-shaped | Dutch oven | Left | Arm only |
| [1907](http://localhost:8766/?seed=1907&mode=demo) | Wide prep island | Saucepan | Right | Arm + base |

The gripper must keep the lid raised by at least 80 mm until it reaches the
landing area. Release must start within 4 mm of the cork surface. Over the
last 100 ms the lid must rest on the trivet, within 12 mm of its center and
2 mm of its height, with no finger contact. The fingers must finish at least
100 mm above the lid origin. The same pot stability limits apply as for a
hold. The solver uses a flat contact patch inside the round cork surface.
The trivet is visible at reset and can be hidden by the seated lid.

For seed 1907, the base advances about 135 mm to reach the knob, then another
47 mm during the transfer. Both wheels drive a passive translation along
the robot's forward axis. This model assumes straight rolling without slip
or steering. The controller applies wheel torques. Measured wheel travel
moves the chassis, the arm and both mounted cameras in the replay. The
solver checks wheel and chassis motion at every control tick. See
[robot action output](vla-generation.md#robot-action-output) for the saved channels.

## How the lift is scored

The scripted controller approaches the target, closes its fingers, lifts
and holds. The simulation runs for 6.3 seconds at 250 Hz.

- The target must remain at least 80 mm above its initial height throughout
  the final 100 ms. Both jaws must exert more than 0.2 N each, with no
  counter support above 0.1 N.
- Each other movable object must stay within 5 mm of its start. Jaw contact
  above 0.1 N with another object or fixture fails the attempt.
- A 25 Hz box overlap check screens the moving robot and payload against
  the fixed kitchen. This sampled check can miss contact between samples.

## How placement is scored

The controller grasps, lifts, carries, lowers, releases and withdraws.
The target must rise at least 80 mm under a two-finger grasp and reach
within 25 mm horizontally of the destination center while held. During
the final 100 ms it must be released, supported, upright and moving slower
than 10 mm/s. Its base must be within 2 mm of the landing surface and it
must stay within the horizontal tolerance.

The contact solver includes the arm, counter, pickup objects and a fixed
destination for placements. The plate and board use a flat contact surface.
The bowl and saucer use the measured well height and four straight rim walls
to approximate the curved dish. Other kitchen equipment remains fixed.
All six tasks require [camera coverage](vla-generation.md) for VLA export.


## How drawer tasks are scored

Each pair of collected trials visits both levels. The Mobile Panda lowers its
torso for the middle drawer. The bottom pull at 244 mm is outside the working
range of the current horizontal grasp.

For opening, the Mobile Panda approaches the horizontal pull with one finger above it
and one below. Both pads must register more than 0.2 N against the pull
for 100 ms while the drawer is within 10 mm of closed. Contact must
continue until the drawer has been open by at least 170 mm for 100 ms.
Both pads must then release. Over the final 100 ms, travel must vary by
at most 2 mm and end at or beyond 170 mm. Moving another drawer in the
same bank by more than 5 mm or striking another surface fails the task.

For closing, the pads must grasp the pull within 10 mm of the starting
extension and keep their grip until the gap stays within 5 mm for 100 ms.
The drawer must stay shut after release, with at most 2 mm of variation
over the final 100 ms. The fingertips must withdraw at least 50 mm along
the slide axis. In both directions, `drawer_travel_m` is the final slide
extension measured from closed.

The robot applies joint efforts at 250 Hz. The solver models the finger
pads, drawer bank and loose articles inside the selected drawer. Fixed
decorations are omitted from that drawer. The other
furniture is fixed and screened for overlaps at 25 Hz. Drawer displacement
comes from the simulated slide. The policy cameras track the moving drawer
link for visibility. The measured slide position is available in the
evaluation replay and does not enter the policy observations.

## How hinged door tasks are scored

The microwave needs a counter with enough space for its body and a clear
door swing. The planner prefers the accessible spot that requires clearing
the fewest loose items. The opening trajectory raises the torso 250 mm
and follows an 82° arc. Closing starts about 37–43° open with the torso
raised 330 mm.

Refrigerator and freezer tasks use the 960 mm appliance bays in generous
and grand kitchens. The side-by-side unit replaces the French-door unit.
Its compartments start empty because the original stock was positioned
for different racks and a bottom drawer. Each seed sets a 77–81° opening
target or closing start. The robot grasps one vertical pull and the other
door must stay shut.

The oven and dishwasher use the installed bottom-hinged door. For opening,
the robot parks to one side, grips the horizontal pull near its end and
pulls through at least 15°. It releases the handle and moves clear as the
door lowers under gravity. The simulated hinge uses a spring of 9.4 N·m/rad,
a rest angle of −0.03 rad and damping of 4 N·m·s/rad. Closing starts around
31° with a stronger counterbalance of 14.2 N·m/rad at −0.016 rad to hold
the reset pose. These are independent trials. The racks stay in place and
the oven remains off.

For `close_oven_wide` and `close_dishwasher_wide`, a 216 mm riser places
the appliance within reach. The door starts 81° open. The robot pushes
the exposed panel edge through at least 20° before releasing it. The
counterbalanced hinge closes the remaining distance.

For handle grasps, both pads must sustain more than 0.2 N on the pull for 100 ms within
0.01 radians of the starting angle. The grip must last through 100 ms at
the target, or through the pull before a gravity-assisted release. Minimum
open angles are 30° for base cabinets, 75° for cold storage and 80° for
microwaves, ovens and dishwashers. Closing requires a final angle within 1°.

After release the door must settle at the goal, varying by at most 0.002
radians over the last 100 ms. The fingertips must withdraw at least 50 mm
along the final door normal. Gravity-assisted openings use the normal at
release because the panel continues rotating. Scoring uses the hinge state
from the contact solver. The rest of the kitchen is screened for overlaps
at 25 Hz.

The onboard camera stays at head height with a fixed downward tilt for
both hinge sides. Its calibrated view and the wrist view are saved for VLA.
The viewer reports the angle in degrees from the recorded door transform.

## How rack tasks are scored

The appliance door stays fully lowered. The gripper pinches the oven
tray itself or the upper rim between two dishwasher basket wires.
Neither rack has an added handle. Extension requires at least 170 mm of
travel. Retraction must finish within 5 mm of the rear stop.

## Publish a reviewed trio

Collect into a staging workspace first. For refrigerator, two-mug and stove-to-trivet
transfers, run `python scripts/publish_trio.py STAGING/pickups runs/workspace/pickups ID1 ID2 ID3`
after reviewing the four videos. The command verifies the capture and video
hashes, checks the three layouts and both lateral carry directions, and compares
the pickup, landing and wrist paths relative to the appliance. It rejects
repeated refrigerator models and paths that stay within 4 cm of each other
at all 101 sampled points. This screen complements visual review.

## Uncover a saucepan and transfer the lid

[Watch the three steps](http://localhost:8766/?task=uncover_to_trivet).
The robot grasps the knob, lifts the lid clear of the pan, carries it over
a trivet on the adjoining cabinet, then sets it down. The lift, alignment
and release on the support have independent measured completion times.
Both the base and torso stay fixed. The layout search rejects counters
without 15 mm of clearance around the lid.

## Clear two mugs into the sink

[Review four steps](http://localhost:8766/?task=clear_two_mugs). With the
swivel spout already turned aside, the parked arm picks up the demitasse,
sets it in the basin and repeats with the cortado mug. Both mugs start in
the same simulation and stay in it through withdrawal. The second mug has
to stay on its ledge until the first settles. The first mug has to remain
upright on the basin floor throughout the second transfer.

## Composite recording sets

| Task | Seeds | Steps | Motion |
| --- | --- | ---: | --- |
| `retrieve_bottle` | 2900, 2901, 2902 | 5 | Arm and base |
| `uncover_to_trivet` | 3001, 3005, 3021 | 3 | Arm only |
| `clear_two_mugs` | 3102, 3103, 3104 | 4 | Arm only |
| [Retrieve the peeler](http://localhost:8766/?task=retrieve_peeler&steps=4) | 3200, 3201, 3205 | 4 | Arm only |
| [Store the cup](http://localhost:8766/?task=store_cup&steps=5) | 3300, 3301, 3305 | 5 | Arm and base |
| [Load the dishwasher](http://localhost:8766/?task=load_dishwasher&steps=7) | 3401, 3402, 3403 | 7 | Arm only |
| [Load the microwave](http://localhost:8766/?task=load_microwave&steps=5) | 3501, 3508, 3528 | 5 | Arm and base |
| [Remove the loaf pan](http://localhost:8766/?task=remove_oven_pan&steps=5) | 3601, 3602, 3605 | 5 | Arm only |
| [Unload the dishwasher](http://localhost:8766/?task=unload_dishwasher&steps=7) | 3700, 3702, 3703 | 7 | Arm only |
| [Retrieve the cup](http://localhost:8766/?task=retrieve_cup&steps=5) | 3801, 3803, 3808 | 5 | Arm and base |
| [Unload the microwave](http://localhost:8766/?task=unload_microwave&steps=5) | 3903, 3915, 3940 | 5 | Arm and base |
| [Stack dipping plates](http://localhost:8766/?task=stack_plates&steps=3) | 4000, 4001, 4002 | 3 | Arm only |
| [Nest bowls](http://localhost:8766/?task=nest_bowls&steps=3) | 4100, 4102, 4105 | 3 | Arm only |
| [Select the red apple](http://localhost:8766/?task=select_apple&steps=2) | 4200, 4201, 4202 | 2 | Arm only |
| [Move three tomatoes](http://localhost:8766/?task=basket_tomatoes&steps=6) | 4300, 4301, 4302 | 6 | Arm only |
| [Set a place](http://localhost:8766/?task=set_place&steps=9) | 4400, 4413, 4417 | 9 | Arm only |
| [Stock the freezer](http://localhost:8766/?task=stock_freezer&steps=5) | 4500, 4502, 4507 | 5 | Arm and base |
| [Retrieve sorbet](http://localhost:8766/?task=retrieve_frozen_food&steps=5) | 4601, 4605, 4606 | 5 | Arm and base |

Use each listed seed independently to reproduce a specific layout.
The two-mug trials start with a demitasse on the front ledge and a cortado
mug on the side ledge. Seeds 3102 and 3104 vary the first pickup by 105 mm.
Seed 3103 swaps sides. Both placements are checked against their own targets.

### Select, stack and nest

In `select_apple` the robot must hold the apple at least 80 mm above its
starting position for the final half second. The lime, pear and apricot must
each stay within 5 mm of their starting positions throughout the trial.

The 76 mm gripper can span a 68 mm dipping plate. In `stack_plates` the arm
centers the blue plate on a stationary white one. In `nest_bowls` it seats a
small ramekin inside a larger bowl. Both tasks check the release height,
alignment, support and stability after the fingers withdraw.

### Make three successive transfers

In `basket_tomatoes` each tomato contributes a lift and a placement. In
`set_place` the arm lifts, aligns and places each of a dipping plate, a cup
and a soup spoon. Each trial runs continuously with the wheels parked.
The next item must stay in place until pickup. Placed items must stay
stable through all remaining transfers. The policy cameras must see all
three objects at the start and cover the current object throughout its turn.

### Unload appliances and retrieve a cup

In `unload_dishwasher` the robot pulls out the loaded lower rack, lifts
the plate clear of the tines and sets it in a drying stand on the counter.
It pushes the empty rack back in before shutting the door. The wheels stay
parked. In `retrieve_cup` and `unload_microwave` the robot uses its base
to make room to move a cup or ramekin onto the adjacent worktop. Both
tasks start and end with the door closed.

### Stock and empty a freezer shelf

The single-door upright freezer uses the existing appliance bay. In
`stock_freezer` a sealed container starts on the kitchen counter. In
`retrieve_frozen_food` a sorbet tub starts on the middle shelf. Each
trial checks the opening, pickup, approach, placement and door closure.
The containers are rigid bodies. The simulation models handling and
door motion and does not simulate temperature changes.

### Take a peeler out of a drawer

The four steps in `retrieve_peeler` are opening the top drawer, lifting
the peeler, carrying it above the counter and placing it there. The base
and torso stay parked beside the opening. The robot pulls with vertical
jaws, releases the handle, raises the wrist above the front and turns
to pick up the peeler. The drawer stays open.

The utensil is a free body from the first frame. It must move with the
drawer before pickup, remain in the gripper during transport and touch
the counter before release. The drawer must remain visible in at least
one policy view throughout. The peeler must be visible from the completed
opening through the last frame.

### Store a cup in an upper cabinet

In `store_cup` the arm opens a 610 mm wall cabinet, grasps a porcelain cup
on the existing counter, lifts it to the bottom shelf, sets it down and
closes the cabinet. The five steps use the same physics session. Both
wheels roll the chassis 430 mm back to clear the open door during each
change of grip. The cup stays on the worktop or shelf during these turns.
The gripper approaches horizontally so the wrist clears the shelf above.

The outcome checks both handle grasps, the approach to the shelf, upward
support before release, a stable upright cup and the closed door. The
onboard and wrist views must cover the door throughout and the cup from
opening through placement. The current controller requires a left hinge,
a matching counter below the cabinet and a clear aisle for the retreat.

### Load a plate and close the dishwasher

The seven steps in `load_dishwasher` are opening the door, pulling out the
lower rack, lifting a side plate from a drying stand on the adjacent counter,
carrying it above the slot, seating it between the tines, returning the rack
and shutting the door. The wheels stay parked. The torso changes height
between the counter and the low rack. The approach mirrors for a counter
on the right.

This task uses a raised installation and a single spring and damper for the
whole trial. The gripper opens the door by the pull and releases it at 32°.
Gravity completes the swing to about 83°. The fingers grasp the basket's
front wire rim and push the leading edge of the door to close it.
The door, moving basket and free plate each have separate contact channels.
The scorer checks the plate's position relative to the moving tines and
requires continuous support after release. The camera checks cover the
door throughout, the plate until placement and the basket from opening
through retraction. Each run lasts 61.5 seconds and yields 615 action blocks.

### Put a ramekin in the microwave

The five steps in `load_microwave` are opening the door to at least 80°,
lifting a small ceramic ramekin from the adjacent worktop, carrying it
through the opening, setting it down inside and closing the door. The
gripper holds the outside of a 66 mm ramekin. The wrist pitches 20° to
clear the 227 mm opening. The chassis backs away 360 mm before changing
arm posture and returns for both pickup and closure.

A counter on the left uses a right-hinged microwave with mirrored controls.
The base and the door need clear space in the aisle. The scorer requires
both handle grasps, continuous support after placement, and an upright
ramekin inside the closed microwave. The appliance stays off.

### Take a loaf pan out of the oven

The five steps in `remove_oven_pan` are opening the oven, lifting the pan
off the upper rack, withdrawing it through the opening, putting it on the
adjacent counter and closing the door. The oven is cool and the pan is
empty. The robot pinches the sides of an 82 × 68 × 46 mm individual loaf
tin derived from the RoboAssets bread pan. The rack stays in place. The
robot uses the same raised installation, spring and door edge push as the
dishwasher task.

The wheels stay parked. The wrist pitches 28° to clear the control panel.
The scorer checks sustained finger contact through counter support, no
further contact after release, a stationary upright pan and no dial motion.
Both policy views together must cover the door throughout and the pan from
one second before pickup through the final pose.
