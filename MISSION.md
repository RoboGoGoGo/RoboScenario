# RoboScenario mission

**Turn a scene and a robot into tasks that can be run, scored and replayed.**

Our research goal is to turn the physical world into a curriculum for robot intelligence. We want a robotics team to scan a workplace or home, find out what its robot can do there, and use each failure to design a better next exercise.

Today we can [generate a storage room and its goals](README.md#generate-a-storage-room),
[run and replay matched Panda trials](README.md#one-layout-six-attempts)
and [propose new exercises from recorded failures](docs/curriculum.md).
These are separate workflows. Automatically turning an unfamiliar room
into a verified training curriculum remains a research goal.

## What belongs in each project

| Project | Responsibility | Drawer example |
| --- | --- | --- |
| [RoboVision](https://github.com/RoboGoGoGo/RoboVision) | Estimate objects, placements and motion from images or video when available | Estimate the path of a handle during opening |
| [RoboAssets](https://github.com/RoboGoGoGo/RoboAssets) | Describe reusable objects, mechanisms and furnished layouts | Define the cabinet, handle, slide axis and travel limit |
| RoboScenario | Select and place instances, configure a supported robot and cameras, define tasks and score trials | Start with the drawer closed and require at least 80% travel |
| [RoboPhysics](https://github.com/RoboGoGoGo/RoboPhysics) | Simulate motion, contact and sensor observations | Compute how the drawer moves under force |
| [RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy) | Learn a controller from eligible examples and run it on observations | Choose arm actions given the image and instruction |

Keep a reusable room's walls, doors, furnishings and default layout in
RoboAssets. Several tasks can share that room and benefit from the same
correction to a cabinet hinge. RoboScenario selects a particular cabinet,
places the robot and chooses a starting state. Moving the cabinet farther
away for a reach test changes the exercise without changing the room for
every other task.

The same principle applies to robots. We propose keeping reusable robot
descriptions in RoboAssets, including links, joint limits, grippers and
sensor mounts. A scenario chooses a particular robot, base pose, controller
and camera configuration. The current Panda collector uses the model in
RoboPhysics. A robot description alone cannot establish that its controller
can reach the handle or operate the drawer.

## Why would someone with Isaac Sim and NuRec use RoboScenario?

A reconstructed laundry room gives a team a place to run a robot. Someone still has to decide what the robot can interact with, which jobs make sense, how to tell when a job is done, and which conditions expose a weakness. Doing that by hand for every new room limits the number and diversity of environments a team can study.

**RoboScenario should automate that work.** A useful output is a collection of tasks another team can execute, score and reproduce using the same scene and robot. Our measure of progress is how much of that collection we can generate correctly from a previously unseen environment with less human effort.

| Reuse existing tools for | Build in RoboScenario |
|---|---|
| Reconstructed geometry, object identities and estimated motion | Match available objects and parts to task roles, flag missing evidence and check reachability |
| Scene geometry, collision data and simulator joint primitives | Check proposed grasps, path clearance and motion limits for the selected robot |
| Physics, rendering and sensors in Isaac Sim | Generate tasks with initial conditions, required capabilities, goals and failure criteria |
| Simulator controls for changing a scene | Select physically plausible variations that test specific skills |
| Runtime observations and episode logs | Define reproducible benchmarks and propose new exercises from observed failures |

Isaac Sim is the execution target for the reconstructed USD rooms. The
matched Panda experiments run in RoboPhysics. Check each controller,
sensor and scoring rule in its own runtime before comparing outcomes.

## What a scan of a laundry room should become

Imagine a user supplies a scan of a laundry room we have never seen. They want to know whether their robot can transfer laundry from a washer to a basket.

1. **Understand the room.** Locate the washer, dryer, basket and clothing. Distinguish the washer door, handle, hinge, opening and drum interior. Record which details are observed, inferred or unknown.
2. **Make objects functional.** Separate the moving door from the appliance, propose its hinge axis and travel, and test whether the handle is reachable and the door clears the basket. If a closed door hides the interior, request another view or flag the missing evidence.
3. **Generate jobs.** Start with finding the handle, then opening the door, retrieving one item and placing it in the basket. Combine the steps into a transfer task when the required interactions work together.
4. **Measure the result.** Verify that the specified item started inside the washer, left it under robot control and came to rest inside the basket after release. Distinguish a missed grasp, blocked door, dropped item and timeout from a broken simulation.
5. **Vary the challenge.** Change basket position, door opening, handle visibility and garment placement. Test one factor at a time before combining them. Reject impossible layouts and retain the reason.
6. **Learn from failures.** If the robot drops items while reaching sideways, generate matched near and far basket placements. After training, test unfamiliar placements and repeat earlier tasks to measure whether the improvement transfers and prior skills remain intact.

The long-term aim is thousands of useful variations. Count how many distinct skills and failure conditions they cover, how many actually run and how many survive independent checks.

## From a room to training data

```text
Reusable layout or reconstructed scene + robot and sensors
    ↓
RoboScenario defines tasks, starting states, variations and scoring rules
    ↓
Run the controller, record observations and actions, check physical outcomes
    ├── Development failures → propose the next exercises
    ├── Verified demonstrations → train or adapt a policy
    └── Reserved trials → measure transfer and retention
```

RoboScenario can collect and replay supported trials directly. In the
workbench, RoboGoGoGo runs policies and records outcomes for independent
evaluation. Reserve cases before training. Keep their results out of
practice selection and separate failed attempts from simulator errors.

## How we will know it works

- **Authoring effort** — Measure human minutes, corrections and additional captures needed per valid task against a person authoring the same tasks from the same scan.
- **Functional accuracy** — Independently check predicted parts, actions and joint motion against physical observations. Report uncertainties, missed objects and rejected predictions.
- **Task quality** — Report the fraction of proposals that run, are feasible and receive the correct score on known success and failure cases.
- **Learning value** — Compare a failure-driven curriculum with uniform variations under the same training budget. Measure success on unseen rooms and retention on earlier tasks.

The living room, bedroom and laundry are development fixtures. The decisive test is whether the system works in a new room without room-specific programming. See the [implementation plan](docs/roadmap.md).
