# Composable native workcell tasks

The `workcell-program-v1` binding executes an authored sequence of reaching,
picking, placing and pushing. A program declares its own dynamic objects, fixed
goal trays/regions, ordered skills and seeded variation. A new sequence does not
need another Python recipe. This binding currently supports one Panda with its
native world-frame delta OSC controller; existing two-arm and ManiSkill recipes
retain their own bindings.

## Browser workflow

Run `make run` (or `make roboscenario/run` in the parent workspace), then open
http://localhost:8766/. The composer is the default for a fresh browser.

- **Scene:** choose a starter; add/select/remove objects and destinations; drag
  them on the table plan or use arrow keys in 1 cm increments. The property
  controls expose shape, color, position, mass and friction.
- **Skill sequence:** choose each step's skill, object and destination; reorder
  steps and set bounded attempts/deadlines. Validation blocks impossible hand
  state and unsupported layouts before a simulator starts.
- **Variation:** choose lab/warehouse and seed, then bounded position, mass,
  friction, lighting and camera ranges. Drafts survive page refresh.
- **Preview environment** renders the authored scene in native physics without
  creating dataset episodes. **Generate episodes** shows the active skill,
  object, attempt and step count. Success belongs to the physical monitor.
- **Save/Load program JSON** exchanges the declared program, without recordings
  or local paths. `./roboscenario generate --program my-program.json --output
  runs/my-task --report` executes this file directly. Full job JSON still uses
  `--config`, including the existing workcell, two-arm and ManiSkill jobs.
- **Export dataset ZIP** packages verified episodes for RoboGoGoGo's Datasets
  import. Generated task names remain visible there. RoboPolicy reads the
  existing native dataset contract; generation does not install the learner.

The authoring surface is a **2D table plan with native 3D camera previews**.
This is not arbitrary 3D scene editing. The composer is currently one Panda;
its reusable skills do not establish a general planner or another robot binding.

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
and lighting scale. Train/validation seeds remain disjoint. Program JSON saves
the task and variation ranges; episode seeds/counts, recording size and the
execution budget belong to the generation job and are retained in `scenario.json`.
Full `--config` job examples preserve these settings as well as the program.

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
- **Place:** prior grasp/lift, contained and settled object in actual native
  contact with its destination floor, commanded opening,
  no remaining grasp and at least 7.5 cm EEF clearance.
- **Push:** actual gripper contact, at least 6 cm object displacement, containment,
  native table contact, settling and EEF retreat.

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

The Panda pusher uses a closed-finger forward stroke and an aligned open-hand
stroke for other directions. It restores the grasp orientation when a later
step picks an object. Push servo gain stays at its calibrated value; grasp gain
can vary with the seeded behavior sample. Scene mass, friction, positions and
visual variation remain independent. These controller profiles belong to this
robot binding; they are not portable actions for another embodiment. Recovery
phase tolerances account for native tracking error, while the independent
contact/containment/release/settling success predicates stay unchanged.

## Qualification

The final controller snapshot passed **24/24 episodes across twelve programs**,
with **12/12 independent RoboGoGoGo action replays** and zero runtime errors.
It covers four task patterns, scanned lemon placement, all four cardinal push
directions, two diagonals and restoring a pick after pushing. Preset layouts use
seeds 1/100001, lemon 2/100002, directions 3/100003 and push-before-pick 5/100005.
Recordings use three 64px cameras. The compact record retains exact programs,
seeds, episode/contract/source hashes, retries and predicates.

The explicit **reach → pick → place → push** sequence also passed seeds 8/100008;
RoboPolicy loaded both actual data splits with the complete 17-token instruction.
A separate installed-wheel consumer passed seeds 6/100006 outside every checkout,
exported/imported the named dataset and replayed it through Core without importing
RoboPolicy. The lightweight wheel consumer also checked browser resources,
bare-program JSON and export/import without a simulator or learner installed.

Local tests passed **80 unit/service tests** (25 explicitly opt-in native skips)
and **11 native acceptance tests**. Both browser checks passed, covering asset
and destination editing, preset/sequence authoring, native preview, generation,
progress, complete-run status, JSON roundtrip, dataset ZIP export and phone layout.
These finite teacher checks establish the implemented binding and handoff; they
do not establish general planning or learned-policy performance.

Earlier qualification and retained failure history:


The first four authored programs each completed training seed 0 and validation
seed 100000 at 64px: mixed pick/place/push, sorting different shapes, packing a
shared tray and pushing to two regions (**8/8 successes**). All four datasets
passed hash, native contract, outcome and split checks. An earlier probe also
recorded an actual timed-out push followed by a successful physical retry.
These are small same-program distribution checks, not general grasping,
embodiment transfer, collision-free planning or learned-policy evidence.

The final surface-contact follow-up passed **10/10 native episodes**: four
programs at train seed 1 / validation 100001, plus lemon pick/place at 2 / 100002.
All five datasets passed verification and one recorded episode per program
replayed successfully through RoboGoGoGo (**5/5**). Six further brick,
strawberry and orange action replays also passed the new floor-contact check.
The browser's fresh managed runtime completed both seed 7 and 100007 sequences
with 256px recordings, including an actual push retry. It passed keyboard/pointer
editing, ordering/validation, JSON roundtrip, variation persistence, 512px native
preview, live progress, ZIP download and 390px phone layout with no JavaScript
errors. [Compact evidence](composer-qualification.json).

The earlier active-object batch scored **9/10**: a settled lemon was incorrectly
rejected because rotated bounding-box height overestimated its support height.
The monitor now checks actual native floor contact instead of inferring it from
height; the same failing seed passed. Its original failed archive remains
untouched. The qualification does not hide failed attempts or equate a completed
generation job with solved behavior. Placement into arbitrary clutter and
unseen robot morphology remain outside this binding.

Local acceptance commands:

```sh
PYTHONPATH=src pytest -q
ruff check src tests
# With an installed robosuite/MuJoCo runtime and working native renderer:
MUJOCO_GL=egl ROBOSCENARIO_COMPOSER_TESTS=1 pytest tests/test_composition_native.py -q
# With local Playwright/Chromium and an explicitly disposable app workspace:
ROBOSCENARIO_TEST_URL=http://127.0.0.1:8766 node tests/composer.browser.mjs
ROBOSCENARIO_TEST_URL=http://127.0.0.1:8766 node tests/composer-authoring.browser.mjs
```

`PLAYWRIGHT_MODULE`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE` and
`ROBOSCENARIO_TEST_OUTPUT` can select existing local browser tools and an ignored
artifact directory. No CI workflow or browser dependency is added to the app.
