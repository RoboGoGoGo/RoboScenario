# Shuffled kitchen pickups

Choose a card in the [VLA recordings gallery](http://localhost:8766/).
Filter by kitchen, object, cabinet finish, counter material, camera pair or status.
Bookmark the filtered URL to return to that selection.
The four camera views share a timeline with the full recorded kitchen
on the right. Drag the kitchen to orbit, use
**Top view** to check placement and **Reset view** to return to the room.
These controls change only the viewer camera.

## What changes in a round

| Choice | Values |
| --- | --- |
| Room | Home, Galley, Corner |
| Target | Cortado mug, porcelain cup, tomato, egg, lime, plum |
| Cabinet fronts | Teal, ivory, sage, navy, oak, walnut |
| Counter | Limestone, quartz, slate, butcher block |

The seed selects one value in each row and varies the object offsets and
the initial torso height. It changes the appearance of cabinet parts while
keeping collision geometry and friction fixed. A cup starts beside the
other cup. Produce starts with a second item and a bowl. Only the requested
object should move.

**Shuffle** selects another matching trial when several are available,
favoring a different kitchen and target. A link with a trial ID restores that recording. A seed-only
link opens the most recent saved trial with that seed.

During [offline collection](vla-generation.md), consecutive seeds vary the
layout, finishes and target. Seeds 102–107 cover all six targets and three rooms.

The new layout uses RoboAssets cooking equipment in all three rooms.
The range has four independent controls and the lid on the stovetop pot
has its own rigid body. The lift task keeps those fixtures and cookware
at rest. Only the chosen pickup objects, the gripper and their support
participate in the pickup contact simulation. A saved source records the
equipment choice so an earlier layout does not silently gain extra parts.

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

The simulation includes the parked arm, its supporting worktop and the
pickup objects in the contact solver. Room scenery remains fixed. A passing
lift still needs [camera coverage](vla-generation.md) for VLA export.
