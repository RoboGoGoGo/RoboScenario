# Shuffled kitchen pickups

Open [seed 102](http://localhost:8766/?seed=102) after starting the workspace.
The Mobile Panda starts parked at the counter. Drag to orbit, use **Top view**
to check placement and **Focus** to isolate the arm and pickup area. These
controls change only the viewer camera.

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

**Shuffle** advances the seed by one. Each choice is shuffled independently.
For example, seeds 102–107 cover all six targets. Seeds 102–104 cover all
three layouts. Reopening a seed restores the same setup with the same
software and asset versions.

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
