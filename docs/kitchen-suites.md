# Room-scale kitchen suites

[What matches RoboCasa365 and what does not](kitchen-parity.md)

## Inspect a furnished kitchen

Open **Kitchen** after `make run`, or go straight to `/kitchen`. Cedar &
Sage is an authored U-shaped layout with a prep island, fridge, microwave,
coffee station, windowed sink, cooktop and an articulated drawer bank.
The refrigerator now sits on the left wall near the entry, facing the aisle.
The microwave and pantry runs move toward the rear to make room for it.
The fridge door opens to its full native 90° stop and the freezer drawer
uses its full native extension. The island and the central entry remain clear.
The browser fills the window with native camera renders and a right-hand
**Assets** panel. Select an item to jump to a camera and mark an actual visible
pixel on the object. Camera and object selection survive a reload. **Full
screen** enters browser full screen where supported.
Camera buttons filter the Assets panel to that view's stations. **Room overview**
restores all stations, and the dropdown can override the camera filter.
**Run scene check** in the **Scene check** tab runs the local simulator for
the selected seed. It measures
physical support after settling, looks through the sink and cooktop openings
and samples authored fridge and cupboard door paths for new collisions. The
open-door images temporarily pose the actual native joints for inspection.
These checks do not drive the robot.

Use **Download scene report** to get the native physics results for the
selected run. If camera rendering fails, the check still reports whether
physics passed and keeps the saved camera views available. The simulator log
contains the renderer error. Live view and scene checks first test whether
EGL can produce a frame and fall back to OSMesa software rendering if
available. The launcher uses system OSMesa or a checkout-local library under
`runs/native-renderer/lib`. Set `ROBOSCENARIO_OSMESA_LIB_DIR` before launching
the app to use a different library directory.

To check every declared seed without rendering,
run this from RoboScenario:

```sh
MUJOCO_GL=disable bash scripts/open-stocked-kitchen.sh audit --output runs/cedar-headless-audit
```

The CLI's `render` mode writes the physics receipt before attempting the first
camera view. Exit 1 means a physics check failed, and exit 2 with a receipt
marked `rendering.status: failed` means physics passed but renders could not be
produced. All reports distinguish settled objects and sampled contacts from
robot manipulation.

The entry-side fridge revision passed all 50 object-support checks at seeds
1181, 1187 and 1193. A separate access audit opened and closed all seven
interactive fixtures under bounded forces at each seed, sampled 37 positions
over the full fridge and freezer travel, and screened an entry route to the
open appliance for a 56 cm disk. The smallest measured external separation
over the fridge sweep was 175 mm. The route screen uses low collision bounds;
it does not establish robot navigation. All 50 isolated manual pickup/release
trials also passed at seed 1181, including withdrawal of the eight fridge items.
Receipts and updated camera renders are under `runs/cedar-fridge-redesign`.

```sh
bash scripts/open-stocked-kitchen.sh interact --seed 1181 \
    --access-report runs/cedar-entry-access-1181.json
```

### Live asset actions

Select a loose item in **Assets** or expand **Fixtures** and select a door or
drawer. The first action starts a live session. **Start live view** is also
available when you want to inspect the native scene without acting. Once the
view is live, clicking visible simulated geometry also selects its item.

- **Pick up** lifts a rigid object with bounded force. Click in the live image
  or use the arrow buttons to move it. **Place** lowers it until a surface
  supports it, and **Drop** removes the force and lets it fall. A stored object
  cannot be picked through a closed fridge or cupboard. Open the requested
  door from the same inspector.
- **Open** and **Close** act on all three prep-island drawers, the fridge
  door, the freezer drawer and both doors of the stocked cupboard. Drag the
  highlighted handle or use the keyboard-accessible slider for intermediate
  positions. Actual travel appears in millimetres or degrees.

Changing selection does not move an object or reset the room. The inspector
drives real simulator forces and does not send robot actions. End the live
view to release the simulator and return to the saved inspection renders.

On Cedar & Sage's seed 1181, all 50 stocked items lifted and settled after
release in isolated native trials. All 13 stored items also cleared their
open shelf. The audit restores the same scene between items and does not
qualify every clutter arrangement or a robot grasp.

```sh
bash scripts/open-stocked-kitchen.sh interact --asset-report runs/cedar-inventory-audit.json
```

The top prep drawer in the same stocked room can be tested with a scripted PandaOmron
grasp-and-pull controller. The robot trial starts from a separate, drawer-aligned
base stance. It requires physical handle contact and at least eight consecutive
control steps above 95% travel. The probe uses simulator state for its grasp
feedback and does not establish learned-policy performance.
Starting from the same left-of-drawer stance and using the same controller,
the Panda opened the drawer past threshold at seeds 1181, 1187 and 1193.
It finished at 98.2%, 95.5% and 95.3% travel respectively, with verified
opposing-fingertip contact. A separate right-side recovery-controller trial
failed. The results are stance- and controller-specific.

```sh
bash scripts/open-stocked-kitchen.sh interact --seed 1187 --record \
    --robot-report runs/cedar-drawer-probe-1187
```

Run a separate headless PandaOmron probe for the stocked fridge door:

```sh
MUJOCO_GL=disable bash scripts/open-stocked-kitchen.sh interact --seed 1181 \
    --fridge-report runs/cedar-fridge-probe-1181
```

The robot starts in a preset stance centered on the fixture. It uses the
simulator's hinge and gripper geometry to grasp the handle and pull along its
arc. The receipt records handle contact, the door angle and a sampled trace.
A pass requires starting closed, making opposing pad contact for at least
four control steps, and holding at least 70° for eight consecutive steps.
It does not test navigating to the fridge, retrieving anything, or a learned
policy. Existing robot opening results refer to the former rear-fridge layout,
preserved in `examples/kitchen-cedar-and-sage-rear-fridge.json`. To reproduce
them, set `ROBOSCENARIO_STOCK_MANIFEST` to that file. They do not qualify the
redesigned room's robot access.
[Matched layout results](kitchen-parity.md#relocated-fridge-draft).

### Fridge-to-shelf experiment

This is a headless research probe, separate from the browser's manual object
controls. It measures opening, withdrawal and placement independently. A
withdrawal needs opposing-finger contact, a lift of at least 30 mm and the
carton's **entire** bounding box at least 25 mm beyond the fridge front for
eight control steps. Placement requires the released carton to be upright,
still, inside the landing footprint and physically supported by the named
surface for 20 control steps.

```sh
python3 scripts/prepare-stocked-fridge-trial.py --shelf transfer runs/fridge-trial.json
MUJOCO_GL=disable ROBOSCENARIO_STOCK_MANIFEST=runs/fridge-trial.json \
    bash scripts/open-stocked-kitchen.sh interact --seed 1181 \
    --fridge-transfer-report runs/fridge-full-1181
```

The trial generator uses the preserved rear-fridge recipe, moves only the milk
and adds a fixed wall landing shelf. It does not change the current interactive
room. Add `--preopened` to isolate
retrieval and placement from the door-opening and approach phases. It
pre-poses the door during setup and cannot score robot opening. Add
`--retrieve-only` to end once withdrawal is verified. All other motion
comes from the robot's native motor commands, and failed trials leave JSON
receipts with the stage, live contacts and measured outcomes.
Use `--guarded-grasp` to test the alternative that slows the last part of the
approach and stops advancing when the carton is sliding out of the pinch.
On the pre-opened trial, use `--preopened --guarded-grasp` together to reproduce
the three successful resets reported in the kitchen qualification.

```sh
make kitchen-view               # Interactive desktop MuJoCo viewer
make kitchen-preview            # Render and check the room without a desktop
make kitchen-preview ARGS="--seed 1187"
```

[Scene recipe](../examples/kitchen-cedar-and-sage.json) pins each installed
movable asset, its worktop and pose. The room's composition, finishes and
physical pull are authored here. Textured movable models and large appliances
come from the installed asset pack. Object mass adjustments are approximations,
not measurements of scanned objects. This is one inspectable kitchen.

The former rear-fridge stocked revision had 50 objects in 39 categories, including eight on two
fridge shelves and five in an upper cupboard. At seeds 1181, 1187 and 1193, all
50 objects had upward native support, stayed within the last-half-second
settling bound and passed the penetration checks. All 12 sampled positions on
each of the two door paths cleared at each seed after moving the microwave
bench out of the fridge swing. The eight native renders include at least one
visible marker for every object. Receipts and images are in
`runs/kitchen-v176-cedar-sage-storage/qualified`.

RoboScenario can compose and run room-scale suites from installed RoboCasa
floor plans, styles, articulated appliances, and native tasks. It adds six
authored storage and retrieval programs, a parametric prep drawer, and
original mug, serving tray, breadbox and ordered workstation tasks.
The room provider uses actual MuJoCo assets
and the existing RoboGoGoGo policy, camera, success, and episode interfaces.
It does not copy the asset packs or count the imported catalog as authored work.

## Kitchen asset sources and licenses

[Cedar & Sage's scene recipe](../examples/kitchen-cedar-and-sage.json) references
44 distinct Objaverse models and 6 LightWheel models, plus the installed
RoboCasa fixtures. The third-party meshes and textures are loaded from the
local simulator installation. The room layout, finishes, drawer pull, and
object arrangement are authored in RoboScenario. Some imported objects have
modified scale or simulated density.

- **RoboCasa.** The project publishes its code under MIT and lists its asset
  and dataset release under CC BY 4.0. [RoboCasa license](https://github.com/robocasa/robocasa#license)
- **LightWheel.** RoboCasa credits LightWheel AI as an object source. NVIDIA
  lists its kitchen MJCF release under CC BY 4.0. We didn't match individual
  installed files to that release. [RoboCasa object sources](https://robocasa.ai/docs/build/html/assets/objects.html) · [NVIDIA kitchen pack](https://huggingface.co/datasets/nvidia/PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF)
- **Objaverse 1.0.** The collection includes assets with different Creative
  Commons terms, including noncommercial and share-alike licenses. The 44
  installed models have RoboCasa names such as `milk_4`. We haven't matched
  those names to their original listings or verified the creators and terms
  model by model. This does not establish that any particular model has a
  restrictive license. [Objaverse licensing](https://huggingface.co/datasets/allenai/objaverse#license)

[NOTICE](../NOTICE) records the package-level credits. For a distribution,
verify the source listing, creator, license version and maintained attribution
for each third-party model and texture, and record any modifications. For CC
BY 4.0 that includes appropriate credit, a license link and an indication of
changes. Replace models whose terms can't be verified for the planned use.
[CC BY 4.0 terms](https://creativecommons.org/licenses/by/4.0/)

### Adding objects

The stocked-kitchen recipe currently supports up to 64 entries, leaving 14
slots in Cedar & Sage. Add an entry with an installed model ID, unique room
name, support station or shelf, local offset and yaw. Additional slots don't
guarantee physical space. Run `make kitchen-preview` to recheck placement,
support and door clearance, and confirm that each added item can be seen from
a camera view. Choose verified third-party models or authored ones. Original
RoboScenario packages and trays already run in separate kitchen tasks, but
aren't yet available through the stocked-scene asset loader.

## Define a suite

Use [kitchen-suite.json](../examples/kitchen-suite.json) as a starting point.
Choose native tasks, distinct train/evaluation floor plans, and explicit episode
seeds. Layout and style IDs come from the installed RoboCasa registry. The
compiler makes each layout/style pair explicit and pins the actual blueprint
bytes and code behind the plan. Unsupported task/layout combinations are
listed as exclusions. A task must still have a compatible room in both splits.

An authored room with a drawer station can set `appearance_preset` to any of
50 original palettes. These replace floor, wall, cabinetry and workstation
renders while retaining the native fixture layout, contacts and controller.
The room blueprint hashes the visual recipe separately from its geometry.
Recipes combine ten color themes with five finish sets, including procedural
wood grain, tile, stone and paint. They are visual variants, not 50 new layouts.

A room can retain its upstream blueprint or override existing fixture
positions. `position_m` is the three-axis position in the fixture group's
frame, in metres. It applies to fixtures with explicitly positioned geometry.
`placement_xy` changes the position in an existing native surface-placement
rule and uses normalized coordinates from −1 to +1. `null` leaves that axis
sampled by the native placement rule. The compiler rejects missing and
ambiguous names and preserves the other placement fields. An edit can still
make a scene physically infeasible, so the native run is an essential check.

Rooms can also transform furniture groups together with their appliance and
alignment references. [`kitchen-room-blocks.json`](../examples/kitchen-room-blocks.json)
uses a translation in metres and a yaw offset in degrees. A second example,
[`kitchen-cross-layout-furniture.json`](../examples/kitchen-cross-layout-furniture.json),
imports an actual dining block from a different floor plan. Each import declares
a source group, new room-local name, world XY anchor and absolute yaw. The plan
hashes both the original and donor blueprint bytes and the final composed
description. The split holds out base floor plans. Donor objects and styles
can intentionally be shared to isolate placement and layout changes.

[`kitchen-original-rooms.json`](../examples/kitchen-original-rooms.json)
generates original walls, entry and floor geometry from measured dimensions.
Here the numeric layout ID is a compatibility key for the native runtime, not an
imported floor plan. The two example layouts passed native reset, motion and
archive checks with two tasks each. Their scripted drawer trials both succeeded
at seed 587. The mug was transferred in one of the two rooms. The clearance
audit also checked actual native floor dimensions, including the fixture
builder's 4 cm seam overlap.

[`kitchen-original-service-rooms.json`](../examples/kitchen-original-service-rooms.json)
adds microwave and coffee-machine benches using the installed native appliance
models. [The furnished recipe](../examples/kitchen-original-furnished-rooms.json)
adds sink and stovetop cutouts and hinged upper cabinets. Its two rooms each
passed native recording checks for seven tasks. A separate native reset audit
verified all eight appliance footprints and support heights, with no contacts
between separate station modules. A wall-fit follow-up verified the backs of all
16 upper cabinets near their mounting walls. The compiler records which
worktop supplies and receives the object when both are declared explicitly.

[`kitchen-prep-stations.json`](../examples/kitchen-prep-stations.json) builds
dimensioned worktops and articulated three-drawer banks from native parametric
fixture constructors. Each keeps its measured width, depth, height, thickness,
placement and rotation under the shared blueprint lock. The task names the
actual top drawer of that station, so success is not a result on any randomly
sampled neighboring fixture.

[`kitchen-cookware.json`](../examples/kitchen-cookware.json) puts different
original mugs in the two floor-plan splits. The authoring code exports a
concave render mesh, separate rigid contact geometry, and the native placement
envelope. The native success check needs real contact with the prep station,
no contact with the source, and the gripper away. A mug hovering over the
right surface does not pass.

The [`storage programs`](../examples/kitchen-storage-programs.json) inherit
native object sampling and task-specific destination checks, and add a closure
requirement. Drawer and cabinet versions cover retrieving from an open fixture,
storing into an open fixture, and opening a closed fixture before storing.
Correct placement with the door open fails, as does closing the door without
the correct placement. These are authored programs, not official benchmark tasks.

## Run and inspect locally

In an environment that has RoboScenario, RoboGoGoGo, the pinned RoboCasa backend
and its downloaded assets, run the following from the RoboScenario checkout.
Use the matching local Core checkout for authored blueprint support.
Use headless EGL for native RGB on the Linux GPU host.

```sh
export MUJOCO_GL=egl
python -m roboscenario.kitchen catalog
python -m roboscenario.kitchen plan examples/kitchen-suite.json --output runs/kitchen-plan.json
python -m roboscenario.kitchen run runs/kitchen-plan.json \
  --output runs/kitchen-smoke --steps 3
python -m roboscenario.kitchen_audit runs/kitchen-smoke
```

The short zero-action run only checks execution, observation alignment, and
archive integrity. For policy evaluation, omit `--steps` so the runner uses
the native horizons. Use `--split evaluation` to run just the evaluation rooms
and pass an existing compatible Workbench process policy with
`--policy-command` as the last argument. Audit a filtered run with the same
`--split` setting. Run directories are immutable. The imported catalog wraps
native tasks, and loading the package registers the extra authored tasks.

Each case writes a standard Workbench episode ZIP with T actions and T+1
observations. The suite report records all attempts and native outcomes. Layouts
and fixture information are recorded as provenance, not policy state. Use the
existing Core LeRobot exporter with selected compatible episode ZIPs if needed.
The smoke dataset is unsuitable for training because it contains only three
zero-action transitions per episode. The evaluation-room split holds out floor
plans, not independently held-out object identities or random seeds.

The body list can include `PandaOmron` and `GR1FloatingBody`. Each gets a
separate task configuration and the actual camera identifiers for its body.
Neither observation nor control dimensions are silently made interchangeable.
The named RoboCasa camera poses remain native to their respective model.
[`kitchen-sensor-bindings.json`](../examples/kitchen-sensor-bindings.json) selects
three RGB cameras, two external RGB views, wrist-only RGB, or proprioception alone.
These are separate model input contracts, even when the same scene is reset.
`holdout_objects` selects the native target object-instance pool for evaluation
only. `randomize_cameras` forwards the pinned runtime's native camera perturbation
option. Only supported camera names are perturbed by the native runtime.
`cotraining_cameras` selects RoboCasa's alternate native rig. An explicit
`external_camera_fov_deg` changes only enabled external views, not the wrist lens.
Both non-default optics options are recorded in the learning contract so that
equal image dimensions do not silently imply equal camera geometry.

## Generate successful demonstrations

The microwave teacher uses simulator-side button geometry and switch state to
approach, make physical gripper contact, and retreat. It issues actual native
actions and never sets the appliance switch or robot pose directly. The original
RoboCasa predicate measures success independently of the teacher. RGB and robot
proprioception are the recorded learner observations, not the teacher's privileged
state. The teacher currently supports PandaOmron and is qualified on switch-on
only. Switch-off is implemented but not yet qualified. The development drawer
teacher follows a real handle and physically pushes it through the slide range.
Its recovery keeps pushing while the drawer makes progress and repositions the
mobile base if the arm stalls. Use `--family drawer` for the basic variant or
`--family drawer-recovery` for the recovering variant.

```sh
python -m roboscenario.kitchen_teachers runs/kitchen-plan.json \
  --output runs/kitchen-microwave-teacher
python scripts/render-kitchen-preview.py runs/kitchen-plan.json \
  --group training-counter-run-OpenDrawer --output runs/kitchen-preview.png
```

The teacher command executes only compatible microwave task groups, preserves
failed attempts, and reopens each saved archive to check the measured outcome.
The optional preview is a native observer view, not a policy observation.

[`kitchen-teacher-data.json`](../examples/kitchen-teacher-data.json) schedules
the first private two-task corpus and reserves three entirely separate base
layouts for evaluation. For training-ready exports, pass completed teacher run
directories from the same frozen plan to the local data command. It checks
episode and plan hashes, preserves the native sensor and action contract, and
never selects evaluation-room or unsuccessful cases for the dataset.
For multiple completed plans, opt in with `--combine-locked-suites`. The
collector rejects any floor plan that crosses training and evaluation roles,
even when the two appearances use different styles or seeds. Each selected
archive is attributed to its source plan. Offline validation layouts can be
reserved within the eligible training pool during policy fitting.

```sh
python -m roboscenario.kitchen_data runs/microwave runs/drawer --output runs/lerobot-kitchen
```

The optional `--affordances` teacher flag writes T+1 aligned contact targets and
camera projections into separate training-only sidecars. The public archive
observations are unchanged. An in-frame projection is not evidence of visibility
through occlusions. The contact-policy experiment uses predicted geometry at
inference and does not load those sidecars on evaluation.

Teachers with explicit controller stages can also write compact per-action
labels using `--stages`. The receipt binds the labels to the task and archive
hash. Training selection validates coverage and keeps only eligible training
episodes. The labels never enter the public observation stream. This is a
separate annotation path for phase-aware imitation, not a qualified transfer
method. RoboCasa365 also publishes subtask labels for target composite tasks.
[RoboCasa365 dataset overview](https://robocasa.ai/docs/build/html/datasets/datasets_overview.html).

`scripts/collect-kitchen-recovery.py` constructs training-only correction
examples from a frozen observation-only student's native states. It records
the student's reset and action prefix in a separate checksum-verified receipt.
The training archive starts at the intervention and contains expert actions
only. This avoids cloning the student actions that caused the deviation.
The sampler can optionally balance fitted action examples across task intents.
The collector also accepts `--task RoboScenarioPlaceMugOnPrepStation`. The
mug run preserved all four correction archives and their 30-action student
prefixes. Only three recovery suffixes entered fitting so the frozen model's
offline validation on layouts 13, 25 and 47 could remain unchanged.

Specify `--room` more than once to assign rooms to a worker. Use a separate
output directory for each worker. To pause a campaign after a bounded number
of new cases, pass `--max-cases`. Continue with `--resume` and the same plan,
teacher, room assignment, and labels. The runner validates existing artifact
hashes, does not rerun completed cases, and does not write a completed
summary until every scheduled case has a receipt. Partial artifacts from an
interrupted attempt are retained separately when that case resumes.

## Human input and asset authoring

The dimensioned stations can be placed by hand or drafted automatically.
`scripts/design-kitchen-stations.py` finds worktop and drawer approach footprints
in actual native floor geometry. `scripts/check-kitchen-asset-clearance.py`
independently checks closed fixture proxies against existing furniture. These
checks do not stand in for native control, especially with an extended drawer.
Pass `--drawer-sweep` to test the closed, half-open, and fully extended
positions. In the 50-pair style diagonal all 50 plans and styles appeared
once, all 150 authored drawer joints were included, and no tested native
fixture proxies penetrated existing furniture by more than 3 mm.

`scripts/build-kitchen-style-matrix.py` changes style IDs while keeping the
declared station dimensions and placement constant. To verify all episode
receipts, native metadata, and archive hashes of one or more completed station
campaigns, use `scripts/audit-kitchen-station-campaigns.py`. The latter reports
distinct layout/style pairs separately from repeated seeds.

`scripts/check-kitchen-cookware.py` exports native object packages and tests
centered and off-center payload drops with real contacts in MuJoCo. Its
`--workshop` option expands three parameterized vessel families. Distinct
generated instances do not count as distinct semantic object categories or
successful robot demonstrations.

For a local interactive PandaOmron attempt, run
`scripts/record-kitchen-demonstration.py PLAN --group GROUP --output RUN` in the
native environment with a desktop display. The command starts a simulator
viewer and saves the same public RGB and action archive as a scripted attempt.
Press **G** to start and **F** to stop. `--replay ARCHIVE` follows the same
recording path without a window and is explicitly labeled as replay, not newly
collected human data.

## Qualification

| Evidence | Verified result | What it measures |
| --- | --- | --- |
| Installed native atlas | 60 of 60 scene models compiled. All 60 available layout IDs and all 60 style IDs appeared once. The dataset registry in this revision exposes 317 runnable task IDs. | Sampled native geometry from imported assets, not 2,500 verified room pairs or newly authored assets. |
| Group transforms | Both checked world-space fixture poses matched the planned translations and rotations. 12 of 12 archives passed across two rooms, three tasks and two bodies. | Real MuJoCo geometry and observation/control recording, not task success. |
| Native task breadth in authored rooms | 32 of 32 archives passed across 16 imported tasks and two modified floor plans. Tasks included articulation, appliance control, object transfer and multi-step routines. | Three-step native execution and recording checks. They do not prove task completion. |
| Original furnished atlas | Eight new dimensioned rooms passed native placement checks for all 32 appliances and 64 upper cabinets. Eight scripted drawer trials succeeded across those rooms. | Two original room families with distinct dimensions and fixture placements, using installed appliance materials and meshes. |
| Donor furniture grafts | 12 of 12 native archives passed across two altered floor plans, three tasks and two bodies. | Physically instantiated kitchen descriptions using the installed asset pack. |
| Authored storage programs | All 12 scorer cases passed across six programs and two rooms. Each checked reset, wrong destination with door closed, correct destination with door closed and correct destination with door open. | Controlled simulator states test the scorer. These are not autonomous demonstrations. |
| Microwave teacher, fresh seeds in diagnosed rooms | Recovery 4 of 4 vs baseline 1 of 4, with both variants 4 of 4 in the training rooms. | Identical native starts within each pair. The rooms were seen during diagnosis. |
| Microwave teacher, ten unseen base floor plans | Recovery 10 of 10 vs baseline 8 of 10 at seed 103. | Matched privileged scripted teachers. One seed per floor plan. This is neither policy transfer nor a leaderboard result. |
| Drawer teacher, development | Recovery 4 of 4 vs basic teacher 2 of 4 at seed 7. | Real drawer contact and native task success. This is the development set. |
| Drawer teacher, fresh paired seeds | Recovery 3 of 4 vs basic 2 of 4 in evaluation rooms. Both 4 of 4 in training rooms. | Both variants used the same eight reset conditions. The appliance room still has a failure. |
| Parametric station | One of two full-horizon teacher cases succeeded on its own top drawer. | Actual custom fixture geometry and physical actuation, but not yet reliable on both configurations. |
| Footprint-screened stations | 8 of 8 native successes on each of two seeds. Moving the earlier failed station without resizing it changed the outcome from failure to success on the original seed. | A room-level layout authoring method with actual articulation and a separately checked predicate. |
| Full imported training floor-plan sweep | 58 of 58 archives independently verified across all 50 imported training floor plans. One style per floor plan and a repeated seed in eight. | Authored station, one task, and a privileged teacher. This is not the full layout/style matrix. |
| Fixed-layout style changes | All 12 new layout/style pairs passed native drawer trials with the original station dimensions and placement. The 50-by-50 recipe matrix also compiled with no exclusions. | 62 physically tried pairs total, not 2,500 simulator rollouts. The matrix uses imported layouts and styles. |
| Sensor matrix | 16 of 16 recorded and audited across four sensor profiles, two bodies and two layouts. | Input and recording compatibility, not policy transfer. |
| Imported object pools | 947 pretrain and 569 target instances in the local registry, with no shared asset directories across pools. Four reset cases sampled from the requested pools. | This is the installed registry's count, not original assets or verification of all sampling combinations. |
| Private two-task corpus | 31 successful episodes out of 32 attempts across eight training kitchens. 4,152 action frames exported locally with three RGB streams. | The separate target floor plans contribute no training episodes. |
| 290k-parameter RGB and proprio policy | Two successes in six full-horizon fresh-seed target cases. Drawers 2 of 3 and microwaves 0 of 3. | Observations and instruction only at inference. No privileged geometry, benchmark submission, or claim of comparable scale. |
| Contact-label pilot | All 16 high-resolution physical attempts succeeded and yielded 2,227 T+1 aligned annotation frames. | Separate supervised contact and projection labels, not new evaluation performance. |
| Matched learned contact-head ablation | Contact supervision 1 of 8 vs action-only 2 of 8. Better held-out action regression did not translate into more wins. | Exact paired resets. Both models were 0 of 4 on microwaves. |
| Predicted contact servo | 0 of 4 microwave wins. The closest logged target prediction in each case was still 0.12 to 0.22 m from the true point. | Calibration used only public proprioception. Ground truth was compared after the run for diagnosis. |
| Independent visual detector | 896 rendered views, 629 with direct line-of-sight to the button. Native held-out median pixel error was 31.5 at 160 px on seven visible views. | A separate perception benchmark, not a solved controller. |
| Higher-resolution semantic supervision | Median error 6.8 px and depth error 2.7 cm on seven visible native held-out views. The calibrated stereo controller still completed 0 of 4 native microwave trials. | A new training set and model, not a controlled improvement over the earlier detector. |
| Original cookware and mug task | Six original meshes retained center and offset test payloads. Both selected mug variants also loaded in native kitchens and passed independent scorer checks. | Real concave geometry and contact scoring. The scorer tests did not require robot pickup. |
| Workshop cookware validation | 66 distinct meshes across three vessel families passed 132 native centered and off-center payload checks. The initial broad-bowl pass was 63 of 66 before activating rolling friction. | Cavity-contact and settling tests, not robot manipulation or semantic object-category breadth. |
| Physical mug transfer | Room 23 transfers passed on seeds 213, 389 and 449. The facing correction placed the sage mug in room 11 in 818 native steps on seed 389, where two prior variants timed out. Room 11 failed again on fresh seed 449. | The seed-389 room 11 comparison matched configuration and reset RGB/proprio bytes. Privileged scripted physical pick, transport and release, not a learned mug policy. |
| Camera optics investigation | The stock external views missed the initial drawer handle in all four examined rooms. The alternate native rig did not fix that condition. A 75° pinhole projection moved the target into the visible left view in all four. Three wide-angle native recordings passed archive checks. | The lens comparison used the same physical state. Opposite-side occlusion still prevents immediate stereo triangulation. No policy comparison is inferred. |
| Learned prep-station drawer policy | 289,848 parameters. The same checkpoint solved 6 of 6 initial cases and 9 of 19 additional cases, for 15 of 25 distinct held-out floor plans with no execution errors. | Observation-only policy and full native horizons. Both campaigns were independently audited against one checkpoint and the disjoint fitted and validation floor plans. One learned task in this experiment. |
| Wider-view drawer detector | Median 3.9 px and 6.4 cm depth error across four visible held-out native views. At the default operating threshold, two of four visible positions were accepted and one of four occluded views was falsely accepted. | Compared with a stock-camera training pass that had no visible points among eight held-out native views. The widened pipeline also refines visibility labels, so this is not a controlled lens-only training ablation. |
| Matched wide-angle policy recovery | The compact policy and the added visual alignment stage each solved one of two identical fresh resets. The stage fell back when neither view located the failed drawer. | Both arms had matching native qpos/qvel and public RGB/proprio hashes. No gain established. |
| Expert correction dataset | Four successful suffixes from six distinct training layouts, for 337 retained expert actions. One successful trace replayed its exact 85 student actions and then its recorded expert suffix to the same native success. | Private intervention data, not an observation-only solve or a retraining gain. |
| Learner retrained with expert corrections | The candidate solved 3 of 4 vs 2 of 4 on seed 509. Both scored 2 of 4 at seed 557. The physical and public starts were matched within every pair. | The first additional solve did not repeat on the second seed. |
| Held-out styles and floor plans | The original checkpoint solved 2 of 6 native tests at seed 523 across three held-out floor plans and two unseen styles. | Same model as the 25-floor-plan run. Held-out styles remain a harder target than the overall layout sweep. |
| First shared drawer and mug model | Both mug-transfer and both drawer-close evaluation cases timed out. All four native archives passed their checksum and held-out checks. | The mug class had one fitted demonstration and one separate offline validation demonstration. Offline selection kept step 1 because later checkpoints scored worse. This does not displace the original drawer checkpoint. |
| Spatial-attention backbone | 227,304 parameters. It scored 1 of 4 vs 2 of 4 for the CNN trained on the same data at seed 563. | Exact aligned native starts and the same fitted corpus. The lower offline loss did not improve native task success. |
| Reset-diverse drawer model | Adding 16 demonstrations at two fresh training seeds produced 2 of 4 vs 1 of 4 on seed 593 against the correction-trained model. | Same public and physical starts within each pair. A larger matched check is separate from this four-case test. |
| Full paired layout rerun | The reset-diverse model solved 20 of 25, up from the original model's 15 of 25. It retained every original solve and added five. All 25 matched on configuration and exact reset RGB/proprio bytes. | Same held-out floor plans and seeds for both archived arms. Historical simulator qpos/qvel is not in those archives. This is one authored task, not a leaderboard comparison. |
| Fresh-seed drawer confirmation | Both models solved 4 of 7 on seed 661. The reset-diverse model gained station 35 but lost station 60. | Seven preselected held-out floor plans, matched in config, native qpos/qvel, and public observations. The larger campaign's gain did not repeat in this sample. |
| Learned transfer to original kitchens | The reset-diverse checkpoint solved 4 of 4 test conditions at seed 659 in original kitchens. Adding a few original-room demonstrations reduced that result to 3 of 4 on the matched starts. | Both models saw none of these four floor plans in fitting or offline selection. One small fresh-seed transfer test, not a universal success rate. |
| Original room geometry and drawer scale | 50 distinct room variants passed native geometry checks and independently audited full-horizon scripted drawer closes. All 200 installed appliances and 400 wall-backed upper cabinets passed their independent instance checks. | Two dimensioned room families with modular fixtures and one successful privileged episode per room on seed 647. Includes 25 training and 25 separately reserved evaluation rooms. |
| Original room and style atlas | All 2,500 combinations of the 50 authored room recipes and 50 installed styles compiled with no exclusions. A separate 50-pair diagonal passed native geometry tests without reusing the first 50 pairs. | Original room blueprints and imported native material and fixture variants. Compiling a combination is not the same as physically validating it. |
| Full drawer control across a second style sample | All 50 new room/style pairs also passed individually audited, full-horizon scripted drawer closes. | Alongside the first 50 room/style pairs, this makes 100 native scripted tests across two disjoint style pair sets on 50 original room variants. One authored task and privileged control. |
| Original-room drawer training | The 289,848-parameter learner solved 12 of 12 unseen original rooms, compared with 6 of 12 for the reset-diverse checkpoint, at seed 677. It retained all six prior solves. | Added 25 original-room demonstration archives, of which 22 rooms fed fitting and three fed offline validation. Both arms matched on configuration, native qpos/qvel, and public RGB/proprio. This is one task in the held-out original room family. |
| Original-room confirmation | On seven additional original rooms and seed 691, the original-room learner solved 5 of 7 vs 6 of 7 for the reset-diverse checkpoint. | Both starts matched exactly for all seven pairs. The original-family gain in the initial test did not replicate in this follow-up sample. |
| New floor arrangements | Four independently arranged kitchens passed geometry checks for 16 installed appliances and 32 upper cabinets, with 4 of 4 scripted drawer closes. | U-shaped workshop, opposing galley, diagonal islands and a front return. This tests layouts beyond dimension changes. Opening drawers succeeded in 2 of 4 separate native trials. |
| Learned transfer to the new layouts | The original-room learner solved 1 of 4 vs 3 of 4 for the reset-diverse model on the diagonal islands and front return at seeds 683 and 697. | Both geometries were withheld from training and offline checkpoint selection. The result identifies a transfer regression, not an issue with native reachability of the scripted task. |
| Mug transfer in original rooms | 8 of 8 real mug transfers reached the independent task predicate on seed 641. The same teacher solved only 2 of 8 at seed 673, both in evaluation rooms. | A privileged teacher using authored vessel geometry and contact. Recorded native control, not a learned policy result. |
| Mug source recovery | Revised approach and grasps also achieved 2 of 8 on seed 673, with the same two successful rooms. | The first failed grasp contacted only one finger. The stance and new approach angles did not produce a confirmed lift in any of the four training-room runs. |
| Original serving trays | 12 authored tray meshes passed 36 centered and offset load-retention tests. Each imported into a native kitchen, and all 12 passed controlled placement scorer checks. | The scorer accepts actual support at the target and rejects both the source and a floating pose. A rim-grasp teacher solved 0 of 2 tray trials and 0 of 2 mug trials. |
| Shared drawer and mug learner | Solved all four drawer trials and none of the four mug trials at seed 701, with no execution or archive errors. | Same 289k-scale architecture, public three-camera and proprioception contract, and offline layout holdout. Three distinct mug demonstrations contributed 1,980 fit frames. |
| Added topology diversity | Adding 16 demonstrations across eight training rooms based on two different floor arrangements increased the result from 2 of 4 to 3 of 4 on the untouched diagonal and front-return rooms at seeds 727 and 733. | Both candidates ran from the same public and simulator states. This is a small improvement over the earlier original-room model, not evidence of superiority to all prior checkpoints or on other tasks. |
| Fresh topology confirmation | The topology-adapted model and the older reset-diverse model both solved 5 of 8 on four additional seeds in the two new layouts. Every native and public start matched, and they solved the same five cases. | Performance remains dependent on layout and reset condition. |
| Larger private mug corpus | 16 additional successful native transfers at two seeds across eight training-room variants and eight selected mug meshes. | Both evaluation rooms were omitted from acquisition. These are privileged scripted demonstrations, not learned solves or human teleoperation. |
| Public proprioceptive history | Both models solved 2 of 2 drawer trials and 0 of 4 mug transfers at seed 787. | Each arm fit 24,954 action frames from the same data, and shared identical native starts. The history model uses two causal proprioceptive deltas and has 302,928 parameters compared with 289,872 for the single-frame control. Evaluation mugs and layouts were withheld. |
| Native cold storage | Two modeled kitchen layouts passed five sampled hinge positions each for two distinct fridge forms, with zero detected external penetration over 3 mm. Eight three-step native recordings covered opening and closing fridge doors and drawers. | Imported appliance meshes and original placements. The fridge-close contact teacher completed both full horizons but solved neither trial. |
| Native microwave transfer reset repair | Four failed transfer resets across two original kitchens all passed after a physical shelf mount replaced the sampled worktop placement. Six native archives passed, including two independent drawer smoke cases. | Same original seed and task definitions. The microwave base is supported by a modeled shelf with brackets. This tests reset and three native control steps, not physical completion of transfers. |
| Broader native task coverage | 124 of 124 archives passed independent audits across 31 task definitions, two furnished original rooms, and seeds 773 and 877 after the microwave-shelf correction. The preceding run at seed 773 had 58 recordings and four placement errors. | All tests ran for up to three control steps. The correction repaired startup and physical placement, not end-to-end policy success. |
| Additional room topologies | A U workshop and a front-return kitchen passed 132 of 132 short native checks across 33 tasks and seeds 947 and 953. | Two separately furnished native layouts. These audits verify reset, control and recording only. |
| Four new service topologies | A triangular service island, through-service pair, corner workcells and angled peninsula passed native fixture checks and 4 of 4 scripted drawer closures on seeds 1091 and 1093. | The utility bench moved between sweeps to clear two approach points. The final geometry passed 54 of 54 screened service stances at two disk radii. Geometric route coverage is separate from native task success. |
| Furnished kitchens | The updated cabinet fronts, end panels and backsplashes ran 72 of 72 native three-step checks, covering 36 tasks in two rooms. The earlier dressing revision retained exact native qpos/qvel and controls in both paired checks and had 2 of 2 scripted drawer solves. | The new trim is visual only. Existing native colliders and functioning appliances remain in place. Three-step checks are not task completions. |
| Original visual finishes | Fifty palettes crossed with 50 original room recipes compile to 2,500 combinations. An audited diagonal covered every palette and room once and passed 49 of 50 scripted drawer trials. | The sole failure repeated on donor materials and the same physical start. Two other matched scenes retained identical qpos, qvel and control steps while all four visible material roles changed. The native fixture meshes are still reused. |
| Native render atlas | All 2,500 original room/palette pairs rendered without error, producing 5,000 RGB views. | Fixed reset state within a floor plan. Each image pair is hash-bound to its render packet. One complete room was cross-checked against an independently loaded palette. This is appearance coverage, not 2,500 geometrically independent layouts or rollouts. |
| Original visual transfer | The same frozen policy solved 4 of 6 on original palettes vs 2 of 6 on donor materials at seed 971, then 5 of 6 vs 6 of 6 at seed 983. All 12 pairs matched in physical state and public proprioception. | Changing the RGB finishes can change the outcome in both directions. This does not establish a consistent palette advantage. |
| Material-paired training data | 25 successful source trajectories were independently rerendered with 4,044 identical native action/state transitions. Same-budget from-scratch fits on 22 examples with or without mixed finishes both scored 0 of 6 on fresh native starts. | The three held-out checkpoint-selection archives stayed unchanged. Data generation is qualified, not a learned palette gain. |
| Retentive visual adaptation | Encoder-only adaptation exactly retained 4 of 6 frozen drawer wins on the original and a second fresh seed. Training with 2,200 additional unlabeled atlas views from 22 training rooms retained 5 of 6 on a third seed. | All comparisons used matched physical and public observations. A full-model mixed-finish warm start had previously scored 1 of 6 against the frozen model's 4 of 6 on the same starts. No extra wins are established. |
| Microwave data and additive head | The contact teacher produced 5 successes from 25 training starts. A 90,128-parameter action head fitted four of those demos and scored 0 of 4 on new layouts. | Kept one demonstration for offline validation. The extension left inherited weights unchanged and retained all five archived drawer wins on a separate matched six-room regression. It did not add a learned microwave skill. |
| Calibrated camera transfer | Matched view dropout solved 1 of 3 with the two external cameras versus 0 of 3 without dropout. Both arms scored 0 of 3 with all views or wrist-only, and tied at 0 of 6 on two fresh external-only seeds. | The camera and action contracts were held fixed except for the deliberate camera subset. The first extra solve did not replicate. |
| Breadbox assets and native task | Ten original hinged mechanisms passed 20 physical bench sequences that retained a payload through closing and reopening. Two designs passed four short native resets and archives. | The native assets have no actuator. Only the separate physics test bench drives the hinge. There is no trained breadbox policy. |
| Pantry packages | Eight cans and eight cartons passed 32 low side-push tests and 16 native mass, support, and scorer checks. All 16 passed short RGB/control archive checks. | Detection requires actual target worktop contact and rejects both the source and a floating object. The first privileged transfer teacher solved 1 of 4 native training starts and lifted all four. Object identities and floor plans are disjoint across the two splits. |
| Support-gated package transfer | Physical base arrival and target support checks increased the first result from 1 of 4 to 3 of 4 exact public starts, with two failures recovered and no lost success. On new package identities and floor plans at seed 1069, the teacher solved 2 of 4. | Both new solves were in the front-return room. In the diagonal room, one package was never lifted and the other was lifted but had no screened route. Native replay confirmed that two earlier failures released the object into free space. These are privileged demonstrations, not learned transfer. |
| Printed packaging | Three matched native package cases rendered the original UV print while retaining identical masses, collision fields, reset qpos/qvel and subsequent control states. | Eight can and eight carton meshes can use the new finish. This adds visual material variation, not new physical object geometries. |
| Package corpus | 17 verified successes from 20 scripted training trials across nine layouts. | Separate seeds and rollouts for broader room geometry. Test packages and floor plans were omitted from training. Native scorer wins in this corpus are not policy wins. |
| Local training dataset | The exported package and ordered-task dataset contains 19 successful episodes, with 15,297 control transitions and three RGB cameras. | Checked 57 sampled transitions against the original archives, including exact images, current/next public state, and actions after conversion to the dataset's float32 format. Not uploaded. |
| Learned pantry transfer | Both the compact action model and its phase-supervised variant solved 0 of 4 fresh full tasks on identical physical and sensor starts. | The auxiliary head classified 99% of offline validation action phases but was removed before inference. Exact replay of the two tuna-can failures showed neither arm made bilateral contact. Offline phase prediction is not a reliable proxy for closed-loop success. |
| Package-to-drawer ordered task | Four native controlled checks rejected the wrong order and verified both final conditions. The shared controller solved 4 of 4 initial full trials, including both held-out packages. | Only one of four subsequently transferred to four new floor topologies. All three failures lifted the package but found no screened route to the worktop. |
| Oriented workcell routing | Preserving actual fixture yaw recovered all three package transport failures, adding one full ordered-task win and retaining the old one on exact public starts. | Further drawer docking and position-first wrist variants each stayed at 2 of 4. Both failing docking replays made zero gripper contacts with the drawer even after placement. |
| Pantry localization | Native placement variation in 544 training views changed a 240,278-parameter detector's median error from 3.43 to 6.17 px on eight identical unmodified held-out views. | Recall at the 0.5 threshold fell from 8 of 8 to 4 of 8. These are matched static camera measurements, without robot actions. |
| Independent drawer cartridges | Twelve original fixtures combine four cabinet sizes and three pull shapes. Each passed two native bench sequences with a supported payload and measured opening/closing motion. | These model files are passive. A separate test-only actuator exercises their slide and load behavior. They have not replaced the installed donor drawers in the robot kitchens. |
| Microwave path retargeting | Appliance-relative paths from two exact-replayed successful trajectories produced 0 of 6 on the matched training suite versus 1 of 6 for the earlier controller. | The retargeted method also lost the case that supplied one of its reference trajectories. Waypoint transfer by itself is not a reliable appliance teacher. |
| Cluttered and windowed original rooms | Eight cluttered transfer starts had five physical objects each and no detected initial object contacts deeper than 3 mm. A scripted mug controller solved 3 of 4 longer cluttered trials. Two independently windowed rooms passed native furnished geometry and scripted drawer closure. | Geometry, controlled native starts, and privileged physical task completions. No claim of learned clutter robustness or a new lighting model. |
| Procedurally rearranged workstations | Eight rooms with genuinely different appliance placements passed native fixture checks and 8 of 8 scripted drawer trials. The inclined microwave teacher solved 5 of 8 vs 4 of 8 for the previous controller. | All eight microwave pairs matched on config and public observations, but archives did not store historical qpos/qvel. Both teachers are privileged. |
| Aisle coverage | The entry planner found all 96 screened station routes in the procedural rooms and all 28 in the two cold-storage rooms. | Two disk radii on native low collision geometry. This is not a robot stance-controller or full task qualification. |
| Mug acquisition sampling | Threefold sampling of 3,476 pre-carry frames still yielded 0 of 4 versus 0 of 4 on the four exact native mug cases. The scripted reference solved 3 of 4. | Same model size and training split, with only the sampling distribution changed. In one matched replay, the single-frame policy stayed 8.4 cm from the handle, the history policy stayed 27.7 cm away, and neither achieved opposing finger contact. |
| Better native mug localization | Restricted camera perturbation reduced median pixel error from 11.05 to 5.36 on 16 identical held-out native views. Stereo passed the confidence and geometry gates in 6 of 8 reset pairs rather than 4 of 8. | The median accepted 3D error was still roughly 4 cm for both fits. Held-out perception evidence does not establish a successful grasp. |
| Mug alignment in the control loop | Coarse visual alignment followed by the frozen learned actor achieved 0 of 4 full transfers, the same as the actor alone. | Exact configured, physical, and public starts. Better perception in static frames did not resolve the task. |
| Corrections from learner-visited mug states | Expert controllers completed all four training-room interventions. Retraining with three verified suffixes and an unchanged offline holdout still scored 0 of 4 vs 0 of 4 at seed 887. | Training count rose from 24,954 to 26,886 action frames. All four evaluation pairs matched in config, qpos/qvel and public sensor bytes. No task gain. |
| Mug contact representation | Exact native replay backfilled 3,158 target labels from 17 training trajectories without changing any recorded proprioception. On 206 images-and-state samples across two rooms withheld from the representation fit, the 71,414-parameter visual model reduced 90th-percentile displacement error from 18.0 to 12.4 cm, with comparable median error near 4.5 cm. | Replaying preserved exact initial RGB. Only proprioception was checked at every later step. Adding 456 visited-state labels worsened median error to 9.5 cm on the same offline test. These are predictions, not grasps or policy successes. |
| Supported visual pose randomization | Replacing 408 fitted renders reduced median mug-handle error from 5.36 to 2.58 pixels across 16 matched held-out views. Stereo coverage fell from 6 of 8 to 4 of 8, while the median accepted estimate improved from 4.0 to 2.3 cm on differing accepted sets. | The stereo-guided grasp and frozen actor both scored 0 of 4 on fresh physical starts. This variant is not qualified for mug transfer. |
| Ordered mug-to-drawer program | Both controlled scorers rejected premature drawer closure and accepted the intended order. The original contact teacher completed 1 of 2. Retracing the inbound path recovered the failed held-out case at seed 823 and then solved both original rooms at fresh seed 907. | Native replay of the prior failure traced the blockage to the Omron feet hitting the drawer bank. The seed-823 pair matched in configuration and exact public observations. All these solutions use a privileged teacher, not a learned policy. |
| Ordered drawer-to-microwave program | Closed-loop world-axis recovery solved the galley at seeds 977 and 1009. Collision-screened shortcuts then recovered both failed diagonal starts and solved both rooms at a fresh seed 1033. | The diagonal comparison matched both archived configurations and public sensor starts. The recipe uses real robot motion and an order-sensitive scorer. These are scripted results, not a learned controller. |
| Original appliance skill limits | One of two stationary microwave trials succeeded. The matched mobile variant removed that win and solved neither case. Both coffee-controller variants and the faucet pilot also solved neither of their two trials. | Native full-horizon scripted tests on authored rooms. The appliance fixture and task setup checks are distinct from physical control. |
| Microwave diagnostic in original rooms | The stationary recovery teacher solved 1 of 8 on seed 641. A failed native replay showed the hand colliding with the worktop while the tool remained 16 cm from the button. | A separate earlier successful replay approached within 2 cm and actuated the button. These are two diagnostic traces, not a population-level attribution. |
| Inclined microwave approach | The inclined wrist scored 2 of 8 and retained the baseline's one success, with one added solve in layout 34. | Archived native task configs and exact public RGB/proprio starts match in all eight pairs. Historical physical state was not recorded in those archives. |
| Recorder and resume | A successful 150-action archive replayed from the exact same public start. A two-case job was resumed with the first archive's SHA-256 unchanged. | Round-trip acquisition and reproducibility. No new human sessions are claimed. |

RoboCasa365 is the reference scale, including 50 training floor plans by 50
styles, ten target kitchens, 365 task definitions and thousands of object
instances. The 317-task local data registry differs from the reference task
count. Imported models, reproducible authoring, native checks and learned
cross-room competence are separate quantities. Current results do not establish
RoboCasa parity. In particular, the project has not independently authored a
comparable asset catalog, generated a comparable successful dataset, verified
the entire imported task matrix, or shown learned transfer to the second body.
[RoboCasa365 reference paper](https://robocasa.ai/assets/robocasa365_iclr26.pdf#page=4).
The experimental GR1 teacher did not solve either development scene, with or
without its navigation retry. In the inspected starts, the base moved roughly
one to four metres from the intended kitchen anchor before policy execution.
The short GR1 integration recordings do not demonstrate task-feasible placement.
An instance-local trace separated anchoring from settling. All four stock
poses began at the configured anchor, then the settling controller drove the
left hand into the microwave. A 23 cm stand-off combined with bounded pose
feedback reduced anchor error to 5–12 cm in both normal-noise starts. One of
two noise-disabled starts was still 75 cm off. These are diagnostics under a
modified reset profile, not a qualified stock body or task solve.
The diagnostically improved reset still produced zero of two full-horizon GR1
microwave successes. The stock reset profile was not changed.
The experimental Tiago PGS profile completed a full-horizon replay of a condition
that hit the stock solver's rank-deficient Hessian failure. It recorded all 450
steps but did not solve the microwave task. No existing controller defaults or
supported body bindings were changed by this probe.
Tiago also completed two 450-step authored-station trials under that local
profile without execution errors. Neither drawer closed. Results on the second
body remain integration evidence rather than task competence.
A static native grid found sub-micrometer placement-coordinate agreement, but
the upstream reset rejected intentional wheel and caster support on the floor.
An instance-local support-aware reset brought both starting bases within 37 cm
of the handle instead of metres away. Exact replay of the two wider-room
open-handle starts found no gripper contact and no drawer movement. The
observed final joint fractions were already present at reset. The base
received 100 nonzero commands in each episode but moved less than 1 mm.
Four independent bounded drive strengths on an identical public start
produced actuator commands and less than 0.05 mm displacement each. An
experimental wheel-floor-only rolling approximation and a measured drive
profile restored 26–29 cm of base travel with the real actuation interface.
Measured lateral and torso recovery moved one drawer slightly. None of the
Tiago arms has completed a full kitchen task.

Evidence is local under `runs/kitchen-v3-*` through `runs/kitchen-v127-*`.
The audited 50-layout sweep is in `runs/kitchen-v9-station-qualification.json`.
The independently audited original atlas is in
`runs/kitchen-v24-original-atlas-50/qualification-v2.json`.
The four new room layouts are defined in
[`kitchen-original-layout-families.json`](../examples/kitchen-original-layout-families.json).
The [original 31-task integration suite](../examples/kitchen-original-task-coverage.json)
reproduces the 62-case native campaign with `kitchen run --policy motion --steps 3`.
The repeat at seed 877 is in `runs/kitchen-v77-native-matrix-fresh-seed/audit.json`.
The [ordered mug-and-drawer suite](../examples/kitchen-original-transfer-program.json)
uses native physical predicates. Run `transfer-and-close-retrace` for the
teacher qualified across both cluttered rooms. The exact failed-to-passing
pair and fresh archive audit are in `runs/kitchen-v84-composed-retrace` and
`runs/kitchen-v86-composed-retrace-confirm`.
The compiled 2,500-entry original-room recipe matrix is in
`runs/kitchen-v67-original-style-atlas/matrix`. Two disjoint 50-pair sweeps
covered all 50 original floor plan recipes twice with 100 of 100 full
scripted drawer closures. The remaining combinations are compiled only.
The parallel original-palette matrix and its 50-case physical diagonal are in
`runs/kitchen-v106-authored-appearance-atlas`. Generate further diagonals with
`build-kitchen-style-matrix.py --authored-palettes`, which keeps the installed
fixture-style donor fixed per room. Material-paired replay and learning are in
`runs/kitchen-v112-palette-paired-training-data` and
`runs/kitchen-v115-material-augmentation-learning`.
The finished two-camera render atlas is in
`runs/kitchen-v133-native-rendered-appearance-atlas/atlas` and the matched
unlabeled pretraining comparison is in `runs/kitchen-v136-static-atlas-pretraining`.
The private microwave acquisition and routed checkpoint tests are in
`runs/kitchen-v128-native-microwave-training`,
`runs/kitchen-v135-frozen-drawer-microwave-head` and `runs/kitchen-v138-drawer-retention`.
Pantry asset exports, physics checks and native reset reports are in
`runs/kitchen-v137-original-pantry-packages`. Recreate its split with
`build-kitchen-pantry-suite.py` using the original layout family example. The
first full-horizon package trajectories are in `runs/kitchen-v139-pantry-antipodal-transfer`.
Use `--printed` for authored UV labeling. The paired physical/material report
and native preview are in `runs/kitchen-v146-printed-pantry-finishes`. The
support-gated transfer evaluation and dataset provenance are in
`runs/kitchen-v142-pantry-supported-transfer`,
`runs/kitchen-v144-pantry-transfer-new-rooms` and
`runs/kitchen-v148-pantry-phase-ablation/training-audit.json`.
The ordered task implementation and first two audits are in
`runs/kitchen-v152-pantry-then-drawer-program` and
`runs/kitchen-v155-ordered-pantry-topology-transfer`. The stock floor recipes
are in [`kitchen-original-workcells.json`](../examples/kitchen-original-workcells.json),
with the final aisle and drawer measurements in
`runs/kitchen-v151-open-aisle-workcells`. The package replay diagnostics and
matched image ablation are in `runs/kitchen-v153-pantry-failure-mechanisms` and
`runs/kitchen-v154-native-pantry-perception`.
The private dataset and alignment audit are in `runs/kitchen-v159-pantry-local-dataset`.
Independent native drawer designs and their two-load verification are in
`runs/kitchen-v164-original-drawer-cartridges/contact-certified-bench`.
Furnished-room comparisons and the 36-task integration sweep are in
`runs/kitchen-v166-dressed-native-kitchens` and
`runs/kitchen-v167-furnished-kitchen-native-matrix`. The observer video under
`runs/kitchen-v168-native-kitchen-showcase` starts from the exact public reset
of a real recorded trajectory and replays it to the same native success.
The checksum-verified learned 25-layout report is in
`runs/kitchen-v10-station-bc/final-25-layout-audit.json`.
The paired rerun and every changed case are in
`runs/kitchen-v22-final-drawer-evaluation/final-25-matched-comparison.json`.

## Initial qualification history

- Six tasks, four room layout/style combinations, and 24 recorded native cases.
  All 24 three-step probes passed execution and offline archive validation,
  including both authored tasks in all four rooms. None were solved by the
  smoke baseline, as expected.
- A native fixture test confirmed that the authored dining counter is displaced
  by 0.15 m in world coordinates. Repeating its reset produced identical public
  observations with the checked layout, seed, and task. That dining counter
  was outside the recorded camera views in this test, so the stock and authored
  public reset hashes were also identical despite the verified geometry change.
- An earlier, rejected toaster shift failed native placement after the
  simulator's configured retry limit. It is not part of the qualified suite.
- Both authored success predicates passed independent positive/negative
  simulator-state checks. An empty closed fixture failed, a filled open
  fixture failed, and a filled closed fixture passed. These were scorer tests,
  not policy-controlled successes.
- Frozen XR-1 completed four full-horizon policy runs at seed 31 with zero
  execution errors and **0/4 successes**. This includes one case for each new
  storage task. The evidence is distinct from the three-step archive probes.
- The scripted microwave teacher succeeded on 3/4 development configurations
  at seed 31. With fresh seeds 37 and 71 it succeeded on **4/4 training-room
  attempts** and **0/4 held-out-room attempts**. All eight fresh attempts were
  recorded, including failures. The four successful training-room trajectories
  were exported locally as a LeRobot dataset with 407 action frames and three
  RGB camera streams. This proves a working data path, not layout transfer.
- The GR1FixedLowerBody probe failed on both selected tasks before the first
  action. Upstream kitchen spawn code expects a mobile-base yaw joint this
  robot does not provide. It is not a supported second embodiment here.
- The first suite targeted PandaOmron only. Its GR1FixedLowerBody failure does
  not apply to `GR1FloatingBody`, which is qualified for the recorded cases above.

The run evidence is local under `runs/kitchen-v2-*` in this checkout. Use
independent environment solves on new scenes and robot bodies before making
generality claims.
