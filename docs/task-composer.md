# Composable native workcell tasks

The `workcell-program-v1` binding executes an authored sequence of reaching,
picking, placing and pushing. A program declares its own dynamic objects, fixed
goal trays/regions, ordered skills and seeded variation. A new sequence does not
need another Python recipe. This binding currently supports one Panda with its
native world-frame delta OSC controller; existing two-arm and ManiSkill recipes
retain their own bindings.

## Data model

`roboscenario-program-v1` contains:

| Field | Meaning |
| --- | --- |
| `objects` | 1–8 named bodies: kind, color, position in metres, mass in kg and contact friction |
| `goals` | Up to 6 named fixed trays or flat visual regions |
| `steps` | 1–8 ordered `reach`, `pick`, `place` or `push` steps referencing object/goal IDs |
| `variation` | Bounded seeded ranges for position, mass, friction, lighting and camera position |
| `room` | Lab or warehouse fixtures |

Supported active bodies are blocks, cylinders, long bricks and the previously
qualified strawberry/lemon/orange scans. Scans keep their source textures and
pinned asset hashes. Program targets have collision geometry and free-body
physics; regions are visual goals and trays have physical floors/walls.

A place step must follow a pick of the same object. Reach and push require an
empty hand. Push supports procedural objects and flat goal regions; an object
inside a tray must be picked out. Distinct kind/color pairs make task items
identifiable by the generated instruction. The validator rejects unknown
references, invalid hand state, overlapping initial layouts, unfillable goals,
blocked straight push corridors and unbounded retry/deadline settings before
simulation. This conservative geometric check is not a general motion planner or
an IK feasibility proof.

Destination slots are assigned deterministically. A shared goal can hold up to
four appropriately sized objects; placements that cannot fit are rejected.
Sampler output records the actual object poses, masses, friction, camera offsets
and lighting scale. Train/validation seeds remain disjoint.

## Direct generation

From a checkout:

```sh
./roboscenario generate --config examples/composer-sort-and-push.json \
  --output runs/my-composed-task --report
./roboscenario inspect runs/my-composed-task
./roboscenario export-bundle runs/my-composed-task --output my-composed-task.zip
```

The native program uses three camera streams and an 8D robot EEF/gripper state
with 7D native controller actions. Teacher object poses and contacts stay outside
the learner observation. The existing episode and RoboPolicy dataset formats are
used; importing or inspecting data does not require a new trajectory format.
Multi-step imitation can require temporal policy memory. A recorded teacher
success does not establish that a reference learner can solve the sequence.

## Physical completion and recovery

The independent monitor checks steps through native geometry and contacts:

- **Reach:** open-hand EEF reaches the selected object's approach pose.
- **Pick:** actual grasp, at least 10 cm lift and low object speed.
- **Place:** prior grasp/lift, contained and settled object, commanded opening,
  no remaining grasp and at least 7.5 cm EEF clearance.
- **Push:** actual contact, at least 6 cm object displacement, containment,
  settling and EEF retreat.

Predicates must hold for five consecutive control steps. A later step cannot
silently invalidate earlier final object goals: the monitor rechecks the latest
fulfilled intent for each object. Reward records individual step completion;
whole-program success is a separate native outcome.

Each step has 1–3 attempts and a bounded control-step deadline. Retry reapproaches
from current physical state, including regrasping before a retried placement
when needed. It never resets/teleports objects during a rollout. Failed attempts,
recovery actions, terminal reasons and physical predicates remain in the
recording. Dropping an object off the table or exhausting attempts ends in
failure. The overall program also has a bounded step budget (at most 2400).

## Initial native qualification

The first four authored programs each completed training seed 0 and validation
seed 100000 at 64px: mixed pick/place/push, sorting different shapes, packing a
shared tray and pushing to two regions (**8/8 successes**). All four datasets
passed hash, native contract, outcome and split checks. An earlier probe also
recorded an actual timed-out push followed by a successful physical retry.
These are small same-program distribution checks, not general grasping,
embodiment transfer, collision-free planning or learned-policy evidence.
