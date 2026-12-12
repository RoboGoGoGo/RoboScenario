# RoboScenario mission

**Give RoboScenario an unfamiliar real-world environment, and it produces executable, measurable robot tasks with progressively challenging variations.**

Our research goal is to turn the physical world into a curriculum for robot intelligence. We want a robotics team to scan a workplace or home, find out what its robot can do there, and use each failure to design a better next exercise.

This is the direction of the project. Today we have three authored rooms, reconstruction experiments, and a set of manually specified robot trials. Automatically generating a curriculum from an unfamiliar room remains an open research problem.

## Why would someone with Isaac Sim and NuRec use RoboScenario?

A reconstructed laundry room gives a team a place to run a robot. Someone still has to decide what the robot can interact with, which jobs make sense, how to tell when a job is done, and which conditions expose a weakness. Doing that by hand for every new room limits the number and diversity of environments a team can study.

**RoboScenario should automate that work.** A useful output is a collection of tasks another team can execute, score and reproduce using the same scene and robot. Our measure of progress is how much of that collection we can generate correctly from a previously unseen environment with less human effort.

| Reuse existing tools for | Build in RoboScenario |
|---|---|
| Reconstruction from NuRec or another capture pipeline | Identify objects, their parts, spatial relationships and possible actions |
| Scene geometry, collision data and simulator joint primitives | Infer which parts move, where a robot can grasp them and what constrains their motion |
| Physics, rendering and sensors in Isaac Sim | Generate tasks with initial conditions, required capabilities, goals and failure criteria |
| Simulator controls for changing a scene | Select physically plausible variations that test specific skills |
| Runtime observations and episode logs | Define reproducible benchmarks and propose new exercises from observed failures |

Isaac Sim is our first execution target. Keep task meaning and scoring independent of simulator-specific paths so the same task can be tested on other supported simulators later. Invest in simulator integration when it enables a task, a measurement or a reproducible experiment.

## What a scan of a laundry room should become

Imagine a user supplies a scan of a laundry room we have never seen. They want to know whether their robot can transfer laundry from a washer to a basket.

1. **Understand the room.** Locate the washer, dryer, basket and clothing. Distinguish the washer door, handle, hinge, opening and drum interior. Record which details are observed, inferred or unknown.
2. **Make objects functional.** Separate the moving door from the appliance, propose its hinge axis and travel, and test whether the handle is reachable and the door clears the basket. If a closed door hides the interior, request another view or flag the missing evidence.
3. **Generate jobs.** Start with finding the handle, then opening the door, retrieving one item and placing it in the basket. Combine the steps into a transfer task when the required interactions work together.
4. **Measure the result.** Verify that the specified item started inside the washer, left it under robot control and came to rest inside the basket after release. Distinguish a missed grasp, blocked door, dropped item and timeout from a broken simulation.
5. **Vary the challenge.** Change basket position, door opening, handle visibility and garment placement. Test one factor at a time before combining them. Reject impossible layouts and retain the reason.
6. **Learn from failures.** If the robot drops items while reaching sideways, generate matched near and far basket placements. After training, test unfamiliar placements and repeat earlier tasks to measure whether the improvement transfers and prior skills remain intact.

The long-term aim is thousands of useful variations. Count how many distinct skills and failure conditions they cover, how many actually run and how many survive independent checks.

## How the projects work together

```text
Real room → NuRec or another capture tool → reconstructed scene
    ↓
RoboScenario generates tasks, variations and scoring rules
    ↓
RoboGoGoGo runs the robot in Isaac Sim and records outcomes
    ├── Development failures → RoboScenario generates the next exercises
    ├── Training experience → RoboPolicy trains or adapts the policy
    └── Reserved trials → RoboGoGoGo reports independent results
```

RoboScenario owns the questions and the criteria for answering them. RoboGoGoGo owns execution, replay and independent evaluation. RoboPolicy owns training and policy releases. Keep reserved evaluation cases separate from the feedback used to generate training exercises.

## How we will know it works

- **Authoring effort** — Measure human minutes, corrections and additional captures needed per valid task against a person authoring the same tasks from the same scan.
- **Functional accuracy** — Independently check predicted parts, actions and joint motion against physical observations. Report uncertainties, missed objects and rejected predictions.
- **Task quality** — Report the fraction of proposals that run, are feasible and receive the correct score on known success and failure cases.
- **Learning value** — Compare a failure-driven curriculum with uniform variations under the same training budget. Measure success on unseen rooms and retention on earlier tasks.

The living room, bedroom and laundry are development fixtures. The decisive test is whether the system works in a new room without room-specific programming. See the [implementation plan](docs/roadmap.md).
