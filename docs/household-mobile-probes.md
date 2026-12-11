# Experimental mobile toy delivery

The isolated native probe composes a robosuite UR5e arm, Panda gripper and
Omron mobile base with the full authored living room. It picks a floor toy,
lifts it, turns and drives to the basket, lowers through small Cartesian
waypoints, opens the gripper and retreats. Robot arm, gripper, torso and base
actuators execute every simulated step. The live object and base are never
teleported or supplied external assistance forces.

Run from this checkout, with its existing prepared native environment:

```sh
bash scripts/probe-household-mobile.sh --asset toy-train --seed 4101 --output runs/mobile-train-new
bash scripts/probe-household-mobile.sh --asset toy-car --seed 4101 --output runs/mobile-car-new
```

Output directories must be new. Each receipt preserves the complete model XML,
program, room/controller sources and fabric PNG, seed, software versions,
plans, actions, native joint positions and velocities, contact measurements and
outcome. A failed probe returns a nonzero exit status and retains its trace.
Changes to the program or household source revision invalidate the result.
The launcher uses the same prepared native runtime as the room trials.

## Checks and implementation

Success requires opposing finger-pad forces above 0.05 N for four ticks;
eight sustained grasped lift ticks over 4 cm, with the full object over 3.5 cm
clear and unsupported; retained contact after base transport over 50 cm; and
20 consecutive ticks released inside the basket's full physical bounds, with
a 2 cm horizontal margin, actual basket-floor support and speed below 0.05 m/s.
At 20 Hz, those 20 release ticks represent one second. Descendant wheel geoms
count toward bounds and support. A tipped or rotated basket is scored in its
own moving frame. Excessive room/self penetration, leaving the finite floor,
numerical warnings, simulation resets and nonzero external assistance forces
invalidate the result.

The stock mobile-base velocity transform misdirected translation after a yaw
change with this Omron forward-X XML. The probe selects robosuite's existing
`JOINT_VELOCITY_LEGACY` axis-aware implementation; vendor code is unchanged.
The car route passes below the other floor toys before approaching the basket.
These are declared, scripted routes, not learned navigation.

IK runs on scratch data. For delivery planning, the held object follows the
candidate gripper pose on separate native scratch states, so its former live
location cannot falsely block the arm. The payload sweep checks 25 samples.
The actual simulation always retains its original collision geometry and
independent physical payload; contact, slip, release and final support come
from native simulation. Small Cartesian descent steps prevent the joint-space
arc that hit the basket rim in an earlier attempt.

## Environment and learning interface

`roboscenario.household_mobile_task.task_config()` creates the separate
`HouseholdMobileToyDelivery` task. The normal RoboGoGoGo environment plugin
routes it to the declared UR5e/Omron/Panda-gripper embodiment with **96 state
values and 12 native controls**. Explicit seeds reuse the compiled simulation
while restoring objects, controller state and task counters. The SDK's online
boundary accepts this exact task; HER remains unavailable for this state task.
No learned-policy success is established by that interface.

```python
from roboscenario.household_mobile_task import task_config
from robogogogo.workbench.backends import make_environment

config = task_config("toy-car")
env = make_environment(config)
try:
    observation = env.reset(4101)
    specification = env.spec
finally:
    env.close()
```

Collision or driving off the finite floor produces a terminal task failure
with reward -1. Numerical warnings, simulator resets and assistance forces are
invalid transitions; the online wrapper rejects them before they enter replay.
Task history in the state vector is refreshed after each control tick without
forcing extra camera renders. The scripted probe and the adapter share their
native model and physical measurement implementation.

`runs/household-mobile-adapter-v5/summary.json` retains **12/12** successful SDK
replays with byte-identical native joint trajectories through task completion.
The current checkpoint is `runs/household-quality-mobile-v2/summary.json`.
It includes matching RoboScenario/SDK wheel consumption through real plugin
discovery and the online wrapper outside the source checkout. Scene and
compiled-model SHA-256 fingerprints record the actual model and optional
material fallbacks. Nine native interface tests include online failure handling, deterministic
reusable resets, nonfinite inputs, assistance, numerical warnings and RGB
sampling. Thirty core online-contract tests also pass.

`runs/household-mobile-rgb-v3/inspection.json` validates an actual recorded car
delivery: **990 controls, 991 states, 199 native camera samples**, with a maximum
measured sample age of 0.2 s. `episode.rwepisode` contains aligned state, actions,
rewards, termination flags, diagnostics and RGB. Its `delivery.gif` samples the
stored camera frames. Debug sites, including the stock 10 m grip-site cylinder,
are hidden in the camera renderer; their native control transforms remain.
This recording differs from the separately labeled post-hoc replay views.

## Evidence and limits

`runs/household-mobile-train-v2` retains six successful train-delivery probes.
`runs/household-mobile-toys-v1/summary.json` indexes **12/12 successful** native
probes: six seeds each for the car and train, with one frozen program revision.
Car delivery moves the base about 1.36 m and train delivery about 0.69 m.
All trials retained physical contact through transport and passed 122 or more
consecutive settled-release ticks. None recorded excessive room/self
penetration, floor-bound violations, numerical failures or source changes.
The shared launcher checks passed 9/9; the local suite passed 210 tests with
42 native tests skipped in that environment. The current room profile's
separate native test result remains 42/42.
Earlier reach, carry and delivery attempts remain under
`runs/household-mobile-feasibility-*`, `runs/household-mobile-carry-*` and
`runs/household-mobile-delivery-*`; they do not receive later success credit.
A post-hoc replay is labeled as native state replay. It is not a camera stream
recorded during control and is not policy feedback or a learned result.

This is one furnished layout, one declared initial robot stance per toy and
small seeded target-position variation. The Omron base is an actuated planar
slide/slide/yaw model: wheel dynamics, vertical base motion and tipping are not
simulated. The single-toy basket adapter and its baseline driver support only the car and train.
The fixed Panda profile and its offered browser tasks remain separate; the
mobile probe does not qualify the previously failing fixed-Panda car placement.
Those basket qualifications establish no combined storage-opening/retrieval
capability, learned transfer, or RoboCasa parity. Reusing the same assets
and physical outcome checks across robot bodies supplies a concrete transfer
test for the project's broader learning and adaptation work.

## Navigation and continuous cleanup studies

The experimental geometry planner checks a frozen arm, chassis and carried
payload on independent native data. It searches world X/Y/heading and checks
translation and rotation edges with 1 cm clearance. Its velocity controller
uses the native actuator ranges, gains and joint friction, including the
Omron's offset yaw pivot. Four native tests verify clearance margins, scratch
world transforms, planning without live-state changes and actual turning.

Single car/train planned deliveries pass in
`runs/household-mobile-planned-delivery-v1`. A car delivery to the larger,
preset-open toy chest passes in `runs/household-mobile-chest-delivery-v3`.
These prototypes are separate from the SDK car/train basket qualification.
No opening credit is assigned to a preset lid.

`runs/household-mobile-continuous-cleanup-v2` places both car and train in the
chest without resetting native physics between tasks, then verifies both are
contained, floor-supported and released for 20 consecutive ticks. Failed
longer runs remain preserved. The later six-toy qualification is recorded below. Measurement target changes keep
the native clock, object/joint positions and velocities unchanged.


## Checkout cleanup driver

The continuous study now has a repository driver, independent of temporary
programs or a duplicated native room factory:

```sh
bash scripts/probe-household-cleanup.sh --seed 4101 --output runs/cleanup-new
# A shorter prefix for diagnosis:
bash scripts/probe-household-cleanup.sh --limit 2 --output runs/cleanup-two-new
```

Its declared order is car, train, cube, ball, robot-shaped toy and teddy. It
presets the chest lid open before the first control, with one initial native
reset and none between toys. Target changes replace measurement baselines;
they preserve joint positions, velocities and the native clock. It reuses the
same native mobile environment, contact/lift/transport requirements and
finite-floor checks as the basket profile. The chest receiver uses its actual
wall height and full collision bounds. All selected toys must remain contained,
floor-supported, released and below 0.05 m/s for 20 consecutive final ticks.
The existing book inside the chest and all other room contents remain present.

Grasp poses reflect the physical toy parts: car/train carrying bows, cube peg,
ball loop, robot antenna and teddy arm. Transport requires retained opposing
pad contact. Placement checks the arm and attached payload on scratch data;
it tries small yaw adjustments when a carried shape blocks the initial sweep.
A descent can release from a checked pose at most 15 cm above the receiver
floor, only with full horizontal containment. Actual released floor support
and settled containment are still required afterward. A scratch plan never
earns task credit.

Output includes the full native model, source snapshots (including the fabric
PNG), source hashes, every action/qpos/qvel and physical measurement, route
plans and outcome. A failure returns status 1 and preserves its artifacts.
Only the car's initial XY varies with the seed by +/- 1.2 cm; the other five
initial poses are fixed. This is a scripted driver, separate from
the standard single-toy SDK environment. The living-room browser offers it as a
separate mobile cleanup action.
It is not a multi-object learning observation contract.

Four native tests check deterministic initialization, target changes without
physics resets, chest bounds versus its actual walls and retained startup
failures. The local suite passes 211 tests with 58 native tests skipped there.
The separate native cleanup test result is 4/4.

For explicitly labeled post-hoc views of a completed or failed run:

```sh
# Use the prepared native renderer, for example OSMesa as documented for rooms.
python scripts/render-household-cleanup-replay.py \
  --input runs/cleanup-new --output runs/cleanup-new/replay-views
```

These views replay archived native states. They are not camera observations
recorded during control and are not policy feedback.


## Qualified six-toy cleanup and browser action

`runs/household-mobile-cleanup-matrix-v2/summary.json` retains **6/6** successful
continuous cleanups, **36 toy deliveries and 60,877 controls** with one frozen
source set. Every run finishes with all six selected toys simultaneously
contained, released, supported by the chest floor and settled for 20 ticks.
The trace audit checks native time continuity, floor bounds and collision
guards. Seed variation remains the limited car-XY variation stated above.
The failed earlier seed runs remain in `household-mobile-cleanup-matrix-v1`:
one car descent continued after actual floor arrival; another car eventually
reached the chest wall and failed the strict containment margin. The current
driver recognizes supported arrival and gives the car more wall clearance.

`runs/household-mobile-cleanup-rgb-v1/inspection.json` records a complete native
execution with **10,168 controls and 2,034 camera samples**, maximum sample age
0.2 s. Actions, qpos and qvel are byte-identical to the matched headless run.
`frames/` and `camera-samples.json` preserve actual camera samples and alignment;
`robot.gif` is a 5× preview. This is actual recording during control, separate
from the post-hoc state replay views. `household-cleanup-installed-v1` verifies
the same full trajectory from the extracted wheel using the prepared native
runtime; it does not claim a fresh dependency installation.

In the living room, choose **Room controls → Clean up all six toys**. The task
starts a fresh room with its lid preset open, publishes the current toy/stage
and completed count, supports stop/reload, and retains the full native trace,
measurements and recording. It shows the final native frame after completion;
**Replay recording** opens the 5× preview. Startup does not offer an empty
camera. This action does not export a single-object learning episode.

The native browser start/watch/reload/cancel check is retained in
`runs/household-cleanup-browser-v1`. Completed-recording playback is tested in
`runs/household-cleanup-playback-browser-v1` using an explicitly imported,
unchanged qualification recording, with no additional execution credit.
`runs/household-fixed-mobile-ui-browser-v1` verifies the existing living-room
and bedroom Panda trials still execute and replay. Six local HTTP/job tests
reject stale revisions, duplicated toy outcomes, missing floor support and
invalid physics, and check room scoping, busy exclusion and artifact access.
The complete local suite passes **217 tests, with 58 native tests skipped**.

The live app is revision v28, with shared room controls v14. The checkpoint is
`runs/household-quality-cleanup-v1/summary.json`. Opening the lid and retrieving
stored items as one robot sequence remains separate work; the five previously
blocked fixed-Panda opening/retrieval combinations remain blocked.
