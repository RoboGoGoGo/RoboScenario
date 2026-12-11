# Robot tasks in the authored household rooms

These rooms have not reached RoboCasa quality or coverage. The authored geometry
is approximate, there is one furnished layout per room, and the robot checks use one stationary Panda setup per task. Native robot
interaction, learned competence and broader transfer require separate evidence.

## Use the robot trials

Open **Living Room** or **Bedroom**, select **Room controls**, end any live
manual session, and choose **Run robot trial**. Every accessible loose asset has a scripted pickup or push trial. Select an
asset and use **Robot: pick up** or **Robot: push**, or choose the task in Room
controls. Select a door, drawer or the toy chest and use **Robot: open** or
**Robot: close** for a storage trial. Closing starts with that storage open in a
fresh scene; it does not close the current manual session. The wooden train and activity ball
also offer **Robot: put in basket**. The train uses its balanced physical carry handle after the earlier displayed-seed failure was repaired. These qualify two object/container pairs;
other robot cleanup placements remain unqualified. Opening storage and retrieving one of its five
stored objects in one robot episode is not yet qualified.

The trial runs in a separate native scene. A live camera shows the robot while
it runs; completion provides a labeled recording. **View robot** returns to the
trial after browsing the room cameras. It reports grasp, lift and placement measurements,
with links to the standard `.rwepisode`, full measurements and run log. Refresh
preserves the selected trial; leaving the page does not cancel its background
job. Preparation, native motion and recording export have separate visible
status messages. **View robot** becomes available once a real camera frame is
ready; during export the view labels it as the last frame. Trial receipts record
the time spent preparing, executing and saving. **Stop trial** saves completed
transitions when the native loop has started.
Completed failed trials remain completed experiments, with failed outcomes;
runtime errors are reported separately. Dataset generation/export is a different
workflow. Both trial successes and failures remain visible in run history.

The local launcher probes EGL and can fall back to OSMesa. For live rooms and robot
recordings on the bundled OSMesa profile it disables Numba's optional JIT to
avoid a conflicting LLVM symbol crash. Physics still uses native MuJoCo and
arm/gripper actuators; the recording receipt declares this runtime setting.

## Physical and observation contracts

`HouseholdPickPlace` is provided by RoboScenario's existing environment plugin
through the RoboGoGoGo adapter boundary. The current profile is a stationary
Panda at 20 Hz control. Lift and placement use seven normalized arm/gripper
actions and 71 privileged state fields; movement adds the desired controller
pose for 83 fields. Storage opening and closing use eight joint-position/gripper
actions and 74 state fields. Horizons are 500 lift, 600 movement, 800 storage or
2000 placement steps. Source props and furniture retain
their authored geometry, mass and initial positions; reset adds at most 12 mm
of target XY jitter. The script uses explicit geometry rules for grasp points.
Reusing this code across rooms is scripted reuse, not learned transfer.

The base stance is chosen at scene creation and recorded. Its pedestal and
entire initial robot are checked against room furniture before simulation. Elevated worktops
receive a real fixed pedestal beneath the base. Placement requires both source
and destination to be within the declared stationary reach bound. This is not
navigation or mobile manipulation. A preset-open chest in a placement trial is
explicitly recorded and earns no lid-opening credit. Storage closing starts
with the selected joint open, with drawer contents initialized in that drawer.
Only subsequent native actuator/contact motion earns closing credit.

Success uses actual opposing fingertip-pad contacts above 0.05 N, at least four
consecutive grasp ticks, and eight consecutive grasped lift ticks above 4 cm
with the entire object over 3.5 cm clear of its original support and no external
support. Tilting a basket while its far edge remains on the floor does not pass.
Placement additionally needs the whole object's physical bounds inside the
receiver, native receiver-floor support, no robot contact and speed below
0.05 m/s for 20 consecutive ticks. Containment and support use the receiver's
own frame, including a basket rotating or tipping. An object merely passing
above the basket cannot pass. External object and joint assistance forces are
rejected. Movement requires native robot contact, at least 15 cm forward motion,
under 8 cm sideways error, an upright object, external support, release and
speed below 0.05 m/s for 20 ticks. Pushing does not earn pickup credit.
Storage success requires at least four handle-contact ticks, over 65% joint
travel, at least 85% open or at most 5% open when closing, and 20 released,
settled ticks with the hand at least 8 cm from the handle. These criteria are
independent of grasp and lift outcomes.
Numerical warnings and MuJoCo automatic resets invalidate the trial and are
rejected by the learning adapter. Wheel bodies retain their original inertia and collision contacts.

Each episode records state, actions, rewards, termination and contact diagnostics.
Trial folders preserve exact task source files and compiled XML. The task
configuration pins source revision and refuses a changed implementation.
Recordings additionally retain manipulation-camera RGB, initial/final frames
and a viewing GIF. The camera samples at **4 Hz** while native control and state
run at **20 Hz**; image observations hold the most recent sample between camera
updates. Task metadata declares the camera rate and maximum sample age. Every
transition records native image sample times, frame age and sample counts. The
camera cadence is part of the exact source profile; it is not 20 Hz fresh video. Camera images are simulator observations, not generated art.

## Storage startup and camera checks

The storage planner reuses IK solutions only for identical inputs within one
planning request. It stops a candidate when its nonnegative accumulated cost
cannot improve a fully checked plan. The shared IK solver now uses MuJoCo's
native shortest-axis-angle conversion; numerical tests compare it with the
previous reference, including zero and 180-degree rotations.

`runs/household-fixture-planning-benchmark-v3` retains the benchmark program,
old and new source hashes, complete chosen plans and measured setup times.
With imports warmed separately and both versions run in the same process,
media-console left-door opening setup fell from **73.0 to 33.9 seconds**.
The largest planned joint difference was **9.7e-15 radians**. This is a scratch
planning measurement, not an additional task success. It precedes the later
camera-only update. The first pruning-only experiment did not demonstrate a
speed gain; its trajectories and timings remain in `planning-v1` and
`planning-benchmark-v1/v2` folders.

The optimized controller's `runs/household-fixtures-qualified-v5` sweep passed
**24/24** storage actions. Its chosen joints differ from the previous revision
by at most **1.9e-14 radians**, and every trial retains the same step count.
Floating-point trajectories are not byte-identical. The same control revision
passed **90/90** recommended loose-object trials on fresh seeds
203401/203411/203427 in `runs/household-assets-qualified-v10`. That campaign
still reports five combined storage-opening/retrieval tasks as blocked; its
overall qualification flag remains false. Train and ball placement each passed
all three displayed seeds and those three fresh seeds (**6/6 each**) in
`runs/household-placement-rotation-v1-train` and `-ball`.

The subsequent view-only change keeps the camera on the room side of storage,
checks five positions through the full joint range, and evaluates multiple
heights and viewing directions. Native rays check furniture obstruction and
framing; a robot can still cover its own handle during contact. Earlier camera
failures remain in `runs/household-fixtures-qualified-v6/camera-visibility.json`.
The `v7` sweep was stopped while the distinction between room obstruction and
robot occlusion was checked; it remains incomplete and is not qualification
credit.

The final camera sweep, `runs/household-fixtures-qualified-v8`, passed **24/24**
storage actions and **120/120** static-room sight-line/framing checks over five
sampled positions per swing. Ray checks use recorded endpoints plus three
interpolated joint positions; they are not additional simulation trials.
`camera-physics-parity.json` verifies **24/24 byte-identical native trajectories**
and identical non-camera model XML against the optimized controller sweep.
The camera changes affect observation images, not those action/state results.

`runs/household-storage-robot-browser-v4` and `v5` pass chest opening, media-left
closing, and both wardrobe-right actions through desktop and mobile controls,
preparation status, live frames, reload, saved recording and measurement downloads.
Final native JPEGs are retained alongside the screenshots. The checkpoint index
is `runs/household-quality-storage-v1/summary.json`. Local validation passed
203 tests (42 native cases skipped); the native profile passed 38 tests.

## Asset geometry and qualification

The mugs have open physical cavities and load-bearing handles. Lamps use hollow
conical shade collision shells and physical bulbs. Baskets have physical end
carry handles that leave the storage opening clear. The activity ball, wooden
car and block have visible physical grasp affordances; these are authored toy
variants, not claims about every toy of those classes. The teddy has flat
collision soles. The main bodies, original masses and initial positions are
preserved. Carry features are included in the physical bounds; the authored
activity-toy variants can extend beyond the original body dimensions. Textiles remain rigid approximations.

`runs/household-toys-qualified-v1` records 18/18 pickups across all six toy types
and fresh seeds 200601/200611/200627. This is scripted contact control in the
same authored layout. Later controller revisions are qualified separately.
The initial broad recommended-task audit, `runs/household-qualified-assets-v2`,
passed 23/30; every failed trajectory remains available. The asset qualifier
records blocked storage separately and never treats zero attempted cases as
success. It freezes the source revision for the entire campaign.

`runs/household-living-qualified-v4` and `runs/household-bedroom-qualified-v4`
retain the next frozen revision on fresh seeds 200801/200811/200827: **45/45 in
each room, 90/90 total**, with zero physics or runtime errors. This covers one
recommended action for each of 30 accessible loose assets: pickup for toys,
lamps, clocks, mugs, electronics and baskets; supported movement for larger
textiles, books, tray, slippers and chair. The five closed-storage objects remain
explicitly blocked. This does not establish every action on every asset.
The preceding `v3` campaign's 85/90, including its five failed trajectories,
remains available. The later 15/15 targeted recheck is development evidence;
the v4 seeds were new to that fix.

## Earlier evidence and remaining failures

The initial controller knocked the robot toy over during approach on seed
200111: `runs/household-robot-qualified-v1-living` and `v2-living` both report
2/3, not 3/3. A new clearance stage aligns the gripper above the object before
descending. `runs/household-robot-v5-clearance-living` passes all six prior seeds;
these are development rechecks after diagnosis.

Fresh seeds 200301/200311/200327 in
`runs/household-robot-qualified-v3-living` and
`runs/household-robot-qualified-v3-bedroom` pass 3/3 robot-toy and 3/3 phone
pickups. These vary initial positions in the same layouts, with the same robot
and privileged sensors. They are not six new scenes or a cross-robot result.
The matched zero-action controls are retained alongside these campaigns.

Earlier basket placement failures are retained. The earlier development run
`runs/household-robot-v4-train-basket` passed 1/3. With receiver-frame scoring,
`runs/household-robot-qualified-v2-basket` passed 0/3 despite three physical
grasps and lifts. Later revisions have their own receipts; do not combine
versions into one success rate. All failures remain available.
That clearance-controller revision on fresh seeds 200301/200311/200327, retained
in `runs/household-robot-qualified-v3-basket`, passes 2/3 complete placements.
That revision did not establish reliable basket cleanup.

The 5000-interaction SAC experiment is retained in
`../robopolicy/runs/household-learning-v2`, on source revision
`5d58b266335dd025857a82910d9a72296819542bd502db765d3881d08f3f3f2f`.
It performed 4744 optimizer updates, retained replay/optimizers/normalization,
and completed native evaluations before and after training: **0/3 → 0/3**.
Final mean shaped return was about 0.482, lower than the untrained baseline.
This establishes a working learning boundary and an unsuccessful learning
experiment, not a useful learned pickup skill. Its exact task code remains
under `task-source`; current source revisions are intentionally incompatible.

`runs/household-frozen-transfer-v2` loads the exact saved SAC actor and source
normalization with zero target updates. On new seeds 200201/200211/200227 it
scores 0/3 in both source living-room and target bedroom tasks. The production
binding accepts the source and rejects the changed target; only this explicit
experiment bypasses that task identity after checking identical state/action
semantics. No useful learned retention or transfer is established.

## Local reproduction and checks

From this checkout with the existing native runtime:

```sh
MUJOCO_GL=disable bash scripts/check-household-assets.sh audit \
  --rooms living-room bedroom --goals recommended --output runs/new-asset-qualification
MUJOCO_GL=disable bash scripts/check-household-assets.sh audit \
  --rooms living-room bedroom --goals open close --seeds 201601 \
  --output runs/new-storage-qualification
MUJOCO_GL=disable bash scripts/run-household-robot.sh audit \
  --asset robot-toy --seeds 200301 200311 200327 --output runs/new-living-trial
MUJOCO_GL=disable bash scripts/run-household-robot.sh audit \
  --room bedroom --asset bedroom-phone --seeds 200301 200311 200327 \
  --output runs/new-bedroom-trial
bash scripts/run-household-robot.sh render --asset robot-toy \
  --seeds 4101 --output runs/new-robot-recording
```

Use new output directories; trials never overwrite existing evidence. Audit
exit 0 means every trial passed; exit 1 means a valid unsuccessful campaign.
The browser submits an exact configuration using `--task-config`, so an edited
implementation is rejected rather than silently changing a queued experiment.

`tests/test_household_robot.py` checks source revision rejection, retained
failed-job downloads, native success/zero/cancelled recordings and containment
under joint receiver/object rotation. Enable native checks with
`ROBOSCENARIO_NATIVE_TESTS=1` in the prepared simulator environment.
`tests/household-robot.browser.mjs` covers real Panda trials in both rooms,
reloads, recordings, measurements, artifact downloads, room separation and
phone aspect ratio. `tests/household-rooms.browser.mjs` retains the full manual
35-object, 12-articulation and three-lamp regression. Local validation uses no
GitHub Actions workflows.
Browser receipts for live robot preview, replay, reload and downloads are in
`runs/household-robot-browser-v4`,
`runs/household-asset-robot-browser-v3`,
`runs/household-robot-controls-browser` and `runs/household-rooms-browser-v2`.
The controls check cancels a real recording after its native loop starts,
reopens the retained episode download, and verifies saved-run display.

`runs/household-storage-retreat-v1` records 6/6 living-room opening and
closing trials, including withdrawal from the toy chest and both media doors.
`runs/household-bedroom-storage-v2` records 18/18 bedroom storage trials on a
later source revision. These checks use deterministic fixture starting poses;
a reset seed does not create a new storage layout. The browser receipt in
`runs/household-storage-robot-browser-v1` covers live storage operation, reload,
74 state fields / eight actions, measured travel, recording downloads and mobile
layout. `runs/household-rooms-browser-v5` retains the complete manual regression
on the moved wardrobe and current storage handles.

The later fresh loose-object audit `runs/household-assets-qualified-v7` retained
89/90, including a failed reading-book push. The controller then changed the
flat-object approach and hand withdrawal. Its nine recorded development rechecks
are in `runs/household-book-contact-qualified-v1` (9/9). The frozen follow-up `runs/household-assets-qualified-v8` on fresh seeds
201501/201511/201527 passed **90/90 accessible-object trials** with zero physics
or runtime errors. The campaign still reports `passed: false`: its five stored
objects remain explicitly blocked from the combined robot task. This is not
35-object native robot coverage.

The same native source revision in `runs/household-fixtures-qualified-v3` passed
**24/24 storage trials** on seed 201601, covering all 12 joints in both
directions, including hand withdrawal. Its overall campaign result is passed.
`runs/household-train-placement-qualified-v1` passed **9/9 train-to-basket trials**
on fresh seeds 201801/201811/201827, 201901/201911/201927 and
202001/202011/202027. This is one fixed layout and one robot embodiment.
`runs/household-placement-robot-browser-v1` verifies the train's direct asset
button, native containment/support/release, live camera, reload, replay, downloads
and mobile layout.
A later source revision changes only the paired stance selection for spans over
one metre, choosing candidates nearer the midpoint while retaining collision
and reach checks. `runs/household-ball-placement-qualified-v1` passes **9/9**
on fresh seeds 202301/202311/202327, 202401/202411/202427 and
202501/202511/202527. The unchanged shorter-span train setup passes **3/3**
in `runs/household-train-placement-regression-v2`. Earlier 90/90 loose-object
and 24/24 storage results belong to the preceding exact source revision; this
change does not alter those task branches. Live progress now includes measured
height change, movement, contact and storage support/release.

The earlier car and ball placement probes, `runs/household-car-placement-v1` and
`runs/household-ball-placement-v1`, each retained 0/3. The car remains unqualified. The later ball result is recorded separately.
`runs/household-ball-robot-browser-v2` and `v3` validate the ball's direct basket
control, live native measurements, 4 Hz sensor cadence and image sample ages,
recording persistence, downloads and mobile layout. Pickup success does not establish placement from a
different stationary stance.

The next capability gaps are reliable physical placement and release, combined
storage opening and retrieval, varied layouts and useful learned pickup/transfer. Compare separately against [RoboCasa's task and asset scope](https://robocasa.ai/docs/introduction/overview.html)
and [its evaluation protocol](https://robocasa.ai/leaderboard); local interaction
tests do not establish benchmark or asset-quality parity.


The browser software-rendering check on ball seed 4101 initially timed out at
180 seconds, but the native trial completed successfully in 188.3 seconds. The
4 Hz camera profile completed the same 1029 transitions in 106.1 seconds, with
206 native camera samples and recorded sample ages at most 0.20 seconds. Arrays
for state, actions, rewards, timestamps and success are bit-identical; see
`runs/household-ball-robot-browser-v2/cadence-parity.json`.

The shared episode writer then stopped re-encoding unchanged image buffers. It
retains one ordinary PNG archive entry per observation timestamp, using hard
links in its private staging directory or copying encoded bytes where hard
links are unavailable. Mutable source buffers are copied for comparison. The
same browser trial completed in 58.8 seconds, preserving all 1030 PNG entries
byte for byte and every trajectory array; see
`runs/household-ball-robot-browser-v3/encoding-parity.json`. These are local wall
times, not a hardware-independent performance guarantee. The archive format is
unchanged. The 26 workbench archive tests include repeated mutable image buffers
and a filesystem without hard-link support.


The next placement revision shares the 2 cm receiving footprint margin between
the native goal and the approach, with a 2000-step horizon to allow the declared
recovery attempts. Success still requires complete physical containment, native
floor support, hand release and 20 settled ticks. The earlier 1100-step results
are a different budget. `runs/household-car-placement-repairs-v3` passes the three
development cases, but `runs/household-car-placement-qualified-v1` retains only
5/9 on fresh seeds, so no car placement control is offered. The displayed-seed
rechecks in `runs/household-train-ui-defaults-v3` retain 2/3; the train is marked
experimental again. `runs/household-ball-ui-defaults-v3` passes 3/3.

`runs/household-assets-ui-defaults-v1` passes all **90 accessible-object trials**
on the three seeds displayed by each room, using the software profile's disabled
Numba JIT and native physics without rendering. Its five combined storage-content
retrievals remain blocked, so its overall campaign is not passed. The candidate
basket relocation was not applied: it blocked the ball's stationary setup.


The balanced train handle and revised approach are retained in
`runs/household-train-placement-qualified-v2` (**9/9** fresh trials),
`runs/household-train-ui-defaults-v4` (**3/3** displayed seeds), and
`runs/household-train-robot-browser-v3` (the formerly failing seed 4111, with
live preview, reload, measured placement, recording downloads and phone layout).
The car's approach-only revision is still unqualified: its separate fresh
`runs/household-car-placement-qualified-v2` campaign retains **6/9**. Car pickup
remains available; car placement is not offered. The wider car handle and basket
relocation prototypes were not applied.

`runs/household-assets-qualified-v9` passes all **90/90** recommended accessible
object trials on fresh seeds 202901/202911/202927 with zero physics or runtime
errors, on the current train geometry. Its five combined opening/retrieval tasks
remain blocked. `runs/living-room-qualified-v12` passes the complete three-seed
manual audit on the same model. The app labels saved robot results whose task
source differs from the current room, preserving older failures without presenting
them as current-version measurements.
