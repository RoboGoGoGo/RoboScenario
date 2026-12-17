# From a room scan to a robot curriculum

This plan implements the [RoboScenario mission](../MISSION.md). The milestones below describe proposed work. Advance when the evidence in each step is available.

The [first offline implementation](curriculum.md) covers scene inventory,
panel motion proposals, candidate generation, replay scoring and experiment
planning. The exit tests below still require physical and learning evidence.

## From reusable rooms to verified tasks

Start with a room from RoboAssets or a reconstructed scene. Keep a reference
to the original room and record the changes made for each exercise. The
scenario should specify the selected robot, sensors, controller, initial
state, instruction, action budget and success checks. Preserve the recorded
attempts so another team can replay the results.

Use the existing rooms as regression cases. The [storage room](../README.md#generate-a-storage-room)
checks task generation and joint motion. The [Panda trials](../README.md#one-layout-six-attempts)
check matched starts, physical outcomes and replay in RoboPhysics. The next
step is to verify robot actions on generated tasks, including a command
to keep still from the same starting state. Validate the reconstructed
USD rooms separately in Isaac Sim.

## What to keep and what to change

| Starting point | Proposed change |
|---|---|
| [Reconstruction and localization](room-reconstruction.md) and [RGB-D capture](../src/roboscenario/room_rgbd_capture.py) | Accept externally reconstructed scenes with units, coordinate frames, source evidence and uncertainty. Make reconstruction optional. |
| [USD builder](../isaac/build.py) and [stage checks](../isaac/check.py) | Preserve object identities and map functional parts to USD prims. Add runtime contact, reachability and motion checks alongside the offline checks. |
| [Component contracts](platform-models.md) | Reuse versioned asset, robot, task, program and binding definitions. Bind a task role such as source container to an instance in the current scene. |
| [Household task list](../src/roboscenario/household_tasks.py) | Generalize rules tied to named rooms and props into reusable task templates selected by available actions and robot capabilities. |
| [Prior robot trials](robot-household-tasks.md) | Reuse physical outcome criteria where applicable. Revalidate each evaluator in Isaac Sim and preserve failures and invalid runs separately. |
| [Isaac launcher](../isaac/start.py) | Keep the viewport for inspecting predictions and replaying failures. Add a repeatable execution path that does not require clicking joint sliders. |

## Delivery order

### 1. Establish a baseline from one unfamiliar laundry room

Obtain a permitted real capture and a reconstructed scene. Keep a second physical room unseen for evaluation. Record how long an experienced person takes to identify the objects, specify feasible tasks and author their scores. Use the authored laundry room to test software while collecting the real input.

Verify Isaac Sim startup, reset, sensor observations and a robot action on the GPU host. Save the scene version, robot, controller, observation configuration and run logs. The six converted USD stages have passed offline checks. Live simulation and robot control remain unverified.

**Exit test** — Another person can reproduce a baseline trial, inspect the initial and final state, and account for every manual correction. Label any hand-authored steps.

### 2. Infer functional objects from evidence

Produce an inventory with stable IDs, object parts, containment, support, reachable grasp regions, allowed motions and confidence. Use a second view or an observed opening sequence to infer a door's motion. Generate a proposed articulation and collision geometry, then test travel and clearance. Preserve corrections as separate annotations.

**Exit test** — Compare the washer, dryer and basket predictions against independently annotated observations. Include a closed appliance with an unknown interior and a blocked door. The system must flag missing evidence and explain rejected interactions. Report results before and after correction.

### 3. Generate executable tasks and independent scores

Start with a reusable transfer template. Require a reachable source, a movable item, a destination that can contain it and a compatible robot. Generate the instruction, reset conditions, action budget, allowed observations and evaluator together. Keep privileged simulator state inside the evaluator unless the experiment explicitly allows it.

For the first end-to-end trial use a rigid practice item. The current garment and phone cord are visual snapshots. Qualify grasping, release and settling of deformable material separately before claiming laundry handling.

**Exit test** — Generate the task from object roles without hard-coding room identifiers. A scripted reference attempt must demonstrate feasibility. Replay a valid transfer, a wrong item, a drop outside the basket, an item still held above the basket and a timeout. Only the valid transfer should pass. Record a simulation error separately.

### 4. Turn tasks into a benchmark

Vary one physical factor at a time, then combine factors with known effects. Version every variation and retain its seed, starting state, evaluator, robot and resource budget. Separate training, development and final evaluation by source room as well as seed. Keep matched easy cases and failures. Report rejected layouts and duplicate rates.

**Exit test** — Use the same role-based template on a living-room toy and basket, a bedroom object and container, and the laundry practice item. Publish per-condition outcomes and a replayable failure. Test a fresh real room without adding a room-specific rule. Report the fraction of proposed tasks that were executable and the human effort per valid task.

### 5. Generate the next curriculum from failures

Use development episodes from RoboGoGoGo to group failures by skill and condition. Generate easier and harder neighboring cases, keeping some earlier tasks for retention. Give RoboPolicy the same starting checkpoint and interaction budget for a uniform-variation baseline and the proposed curriculum.

**Exit test** — Compare both policies on the same reserved rooms using multiple seeds. Report successes, total trials, uncertainty, prior-task retention and compute cost. Preserve negative results. Keep final evaluation cases out of training and curriculum selection.

## First decision point

Before scaling the generator, demonstrate one complete loop from a previously unseen scene to a functional object, a generated task, a scored attempt and a new variation motivated by failure. Compare it with the manual baseline. If the bottleneck is missing physical evidence, improve capture guidance. If the evaluator accepts incorrect outcomes, repair the evaluator before generating more tasks.
