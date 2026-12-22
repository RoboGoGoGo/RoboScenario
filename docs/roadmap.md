# From a room scan to a robot curriculum

This plan implements the [RoboScenario mission](../MISSION.md). The milestones below describe proposed work. Advance when the evidence in each step is available.

The [first offline implementation](curriculum.md) covers scene inventory,
panel motion proposals, candidate generation, replay scoring and experiment
planning. The exit tests below still require physical and learning evidence.

The [VLA data generation roadmap](vla-generation.md) develops steps 3–5
below. It describes how to test reusable manipulation skills in authored
rooms before evaluating them in an unfamiliar room. The
[Home Kitchen composite task plan](kitchen-composite-tasks.md) applies
this approach to repeated deliveries, object containment and appliance
state in one continuous trial.

## From reusable rooms to verified tasks

Start with a room from RoboAssets or a reconstructed scene. Keep a reference
to the original room and record the changes made for each exercise. The
scenario should specify the selected robot, sensors, controller, initial
state, instruction, action budget and success checks. Preserve the recorded
attempts so another team can replay the results.

Use the existing rooms as regression cases. The [storage room](../README.md#generate-a-storage-room)
checks task generation and joint motion. The [relay transfers](../README.md#transfer-relays-with-the-scara)
check matched starts, physical outcomes and replay in RoboPhysics. The
[café trials](../README.md#check-whether-the-café-load-shifts) add an
imported robot, two braking profiles and a stationary control. Their
[camera export](../README.md#export-synchronized-café-cameras) pairs
the recorded motion with RGB and depth. The base path is prescribed.
Verifying a controller that drives the base through wheel contact and
reacts to its observations remains an execution milestone.

## Delivery order

### 1. Establish a baseline from one unfamiliar laundry room

Obtain a permitted real capture and a reconstructed scene. Keep a second physical room unseen for evaluation. Record how long an experienced person takes to identify the objects, specify feasible tasks and author their scores. Use the authored laundry room to test software while collecting the real input.

Verify reset, sensor observations and a robot action in RoboPhysics.
Save the scene version, robot, controller, observation configuration and
run logs. Keep candidate generation separate from verified execution.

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
