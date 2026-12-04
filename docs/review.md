# Programmable robot data generation: focused literature and source review

Review cutoff: **4 December 2026**. Scope: code-authored simulated robot behavior
and diverse, action-grounded training episodes without requiring seed trajectories.
This is a focused engineering/research review, not an exhaustive systematic survey
or a claim to have read every related paper in full. Upstream results are
publisher-reported; we have not reproduced their experiments.

## Recommendation

Pursue this direction as **RoboScenario**, a focused generator using RoboGoGoGo's
execution and recording boundary and RoboPolicy's learning interfaces. The user's
example—program a robot picking up a red block, vary the scene, record data—has
strong prior art. The broad idea is not a new research contribution. Its immediate
value is supplying usable, traceable data where our robot/task pairs lack it.

Start with authored behavior and existing physics/controllers. Avoid a new physics
engine, general simulator abstraction or training framework. Later evaluate
upstream planners and task libraries as providers rather than rewriting them.
LLM-written code is optional; it does not remove the need for semantic task
knowledge, grasp annotations, execution checks or an independent evaluator.

## Which approaches actually remove the seed-demonstration requirement?

| Approach | Initial human/robot trajectory needed? | Remaining knowledge or machinery |
| --- | --- | --- |
| Authored task + scripted controller or planner | No, for supported tasks | Geometry, goals, robot controls, grasp assumptions and solver |
| LLM-generated task/solver programs | Not necessarily | Task-code examples, skill APIs, assets/affordances, code checks and often human review |
| Seed-demonstration augmentation | Yes | Annotated demonstrations, object correspondence and interpolation/planning |
| Procedural images or animated videos | No | Scene/rendering code; motor actions and physical contacts are not implied |
| RL expert generation | No seed trajectory required | Reward/termination definitions, exploration and training compute |

Synthetic trajectories are supervised by the program, task definitions or learned
expert. They are not automatically unsupervised learning or recursive improvement.
No real-world training data and no human demonstration are different claims.

## Closest literature

Each row is a screening conclusion with a primary source. No numerical performance
claim is imported without matching its original evaluation protocol.

| Work | Generation route and seed dependence | What to learn; boundary |
| --- | --- | --- |
| [GenSim](https://arxiv.org/html/2310.01361v2), 2023/ICLR 2024 | LLM-authored tasks use a task library and pick/place primitives to produce demonstrations; task-code examples are not seed trajectories | Direct prior art for programs as data factories. Geometry grounding, invalid programs and task/goal mismatch need checking |
| [GenSim2](https://arxiv.org/html/2410.03645v1), CoRL 2024 | Generated articulated task code and keypoint-constrained planner configurations; complementary RL solvers | Reusable object-centric solvers and explicit separation of executable code from solved tasks. Requires annotated assets, examples and some human verification |
| [RoboGen](https://arxiv.org/html/2311.01455v2), 2023 preprint | Generates tasks/scenes/supervision and selects motion planning, trajectory optimization or RL for subskills | Broader propose–generate–learn precedent. Expert acquisition can require expensive learning; task proposal alone is not a demonstration |
| [RoboTwin 2.0](https://arxiv.org/html/2506.18088v2), 2025 | Task programs over a skill API, multimodal execution feedback, embodiment-aware grasping and domain randomization | Strong direct precedent including bimanual data. Reuse candidates include task/embodiment configurations and failed-attempt accounting; supported assets and skill APIs remain prerequisites |
| [ManiSkill motion-planning collection](https://maniskill.readthedocs.io/en/latest/user_guide/data_collection/motionplanning.html) | Author-written task solvers call native motion and gripper controls; supported solutions need no seed demos | Practical baseline for red-block-style tasks. Supported task-specific solutions do not imply a universal planner |
| [MimicGen](https://arxiv.org/abs/2310.17596), CoRL 2023 | Transforms annotated source-demonstration segments relative to objects | Useful optional augmentation route, but does not meet our initial no-seed requirement |
| [SkillMimicGen](https://arxiv.org/abs/2410.18907), CoRL 2024 | Source skill demonstrations joined with planned transitions | Planning can improve connections without removing source demos. [Isaac Lab SkillGen](https://isaac-sim.github.io/IsaacLab/v3.0.0/source/features/imitation-learning/skillgen.html) documents annotated boundaries and the cuRobo dependency |
| [DexMimicGen](https://arxiv.org/abs/2410.24185), ICRA 2025 | Seed-based coordinated/dexterous demonstration expansion | Bimanual synchronization reference. Released environments/data must not be confused with a released generation implementation |
| [RoboCasa365](https://arxiv.org/abs/2603.04356), 2026 | Household platform and mixed human/automated trajectory supply | Task diversity and evaluation reference. Its dataset should not be labelled wholly seed-free; asset/data terms differ from code |
| [Real2Gen](https://arxiv.org/abs/2602.12734), ICRA 2026 | One human demonstration initializes reconstruction and a programmable simulation expert | Close programmatic-data precedent, but retains a human seed. [Official project](https://real2gen.cs.uni-freiburg.de/) links implementation and separate licensing guidance |
| [SimScale](https://arxiv.org/abs/2611.41502), 30 November 2026 preprint | Agent-reviewed asset generation and simulation data scaling from one human simulation demo per task | Recent related direction, not evidence that seed-free arbitrary-task generation is solved. Abstract/project screening only; code availability and reproducibility remain unqualified here |

The first four research works establish that generating task programs and using
simulation to create learning data is already an active field. Our first authored
recipe tests interoperability and dataset integrity. It does not reproduce those
papers' automatic task synthesis or sim-to-real findings.

## Public GitHub implementation audit

Anonymous public repository metadata, source trees and selected files were checked
on the cutoff date. The revisions below pin the inspection, not a tested dependency
set. No upstream generator was installed or executed for this review. No code was
copied from these projects into RoboScenario.

| Repository / inspected revision | Selected implementation evidence | Code terms and reuse position |
| --- | --- | --- |
| [GenSim](https://github.com/liruiw/GenSim/tree/1a203b7259ac8af840e8db8f17a69ec8a1cd255c) | `cliport/tasks/task.py` has task goals/oracle and pick/place primitives; tree includes `cliport/demos.py` and generated task programs | MIT root license; dependency/asset terms still separate |
| [GenSim2](https://github.com/GenSim2/GenSim2/tree/4c3a5da3b515a9e772e73a93f0a315732af1c937) | `gensim2/env/solver/planner.py` implements keypoint-constrained planning; tree includes collection/generation scripts and solver-creation documentation | MIT root license; historical runtime/asset requirements need isolated qualification |
| [RoboTwin](https://github.com/RoboTwin-Platform/RoboTwin/tree/11702113eb0ef07d57222e2de88770d020b925c5) | `scripts/collect_data.py` instantiates task classes, generates episode instructions and records data; tree includes `envs/lift_pot.py` | MIT root license; current code has evolved since the paper, so pin reproduction protocols separately |
| [ManiSkill](https://github.com/mani-skill/ManiSkill/tree/62ff3a5896b4d5b4cf0ac4c8d79afe600c9404a3) | `mani_skill/examples/motionplanning/panda/solutions/pick_cube.py` computes a grasp, reaches, closes the gripper and moves toward the goal | Apache-2.0 root; third-party and robot asset licenses are separately listed |
| [MimicGen](https://github.com/NVlabs/mimicgen/tree/c0fbff22ba40060f05a917a80817f3f5c20731e7) | Tree includes `mimicgen/scripts/generate_dataset.py`; README and LICENSE inspected | NVIDIA license section 3.3 limits use to noncommercial purposes; public source is not a permissive open-source dependency |
| [DexMimicGen](https://github.com/NVlabs/dexmimicgen/tree/940e8a1b3ad70eb1925ada6b364b197de6bb2af9) | README advertises environments/datasets; inspected tree has download/playback/training utilities, no equivalent generation entry point identified | Same noncommercial limitation; do not promise a reusable generator from the paper title |
| [RoboCasa](https://github.com/robocasa/robocasa/tree/8471065f52d088a0070d310c0d6ed599d099089e) | Tree includes collection and dataset utilities; README/LICENSE screened | Root LICENSE contains MIT plus third-party attribution; API reported NOASSERTION. Assets and datasets require their own terms |

A public GitHub page alone does not establish open-source licensing. These license
observations are source-screening facts, not a blanket approval for code, data,
weights or assets. RoboScenario's initial implementation uses our existing native
robosuite adapter and original scenario/controller code.

## Architecture informed by the review

```mermaid
flowchart LR
    A[Scenario and behavior program] --> B[Seeded variation sampler]
    B --> C[RoboGoGoGo native execution]
    C --> D[Aligned observations and actual actions]
    C --> E[Independent outcome predicates]
    D --> F[Native episodes and provenance]
    E --> F
    F --> G[RoboGoGoGo inspection]
    F --> H[RoboPolicy learning]
    H --> I[Held-out native evaluation]
```

RoboScenario owns programs, variation selection, bounded generation and job
provenance. RoboGoGoGo owns simulators, controls, cameras and native episode
recording. RoboPolicy owns dataset processing, training and model releases.
The shared contracts describe observations/actions. RoboData remains a resource
index. A Three.js authoring/preview UI can follow; a visual attachment animation
must never be relabelled as a contact-driven grasp demonstration.

## What would make a research contribution solid?

A falsifiable candidate question is whether reusable behavior programs and
coverage-aware variation improve held-out learning per unit authoring effort and
simulation compute. An interface or larger generated dataset alone is product
work, not proof of that claim.

Predeclare a supported robot/task family, controller, allowed learner inputs,
fixed generation budget and held-out configuration families. Compare a narrow
scripted-data baseline, a diversity-controlled variant and an applicable upstream
solver under the same downstream training/evaluation budget. Report:

- Attempted, successful, failed and errored executions, stage failures and wall time.
- Native task outcomes and separate independent predicates, with visible filtering.
- Actual object/layout/behavior coverage and duplicates, not only image counts.
- Learned-policy native success on held-out layouts and later object/task families.
- Multiple generation/training seeds, resource accounting and uncertainty.

Reserve evaluation layouts before generation/model selection; never split nearby
frames of an episode across train/validation. Task-code, asset and template-family
leakage also matters. New random seeds alone do not demonstrate a new task, robot
or real-world transfer. Teacher ground truth and validator-only data must remain
separate from policy inputs.

## First implementation and next evidence

Implement a no-seed Panda red-block lift through existing robosuite physics:
approach → descend → close → lift → hold, with sampled initial scene and behavior
parameters, native actions, RGB/proprioception and sidecar provenance. Keep failure
episodes. Validate native episode reload and the RoboPolicy dataset loader. Publish native live camera updates and make a
RoboGoGoGo inspection report available from the generated run.

This is an execution/data-contract qualification. Next measure downstream learning
under a declared budget, then add placement/composition and independently qualify
an upstream motion-planning provider. Bimanual and multisensor generation follow
when their native controls, sensors and success contracts are available. No
cross-robot generality, useful learned policy, real transfer or RSI is established
by a successful generation job.

## Reading coverage and limits

Selected methods/limitations passages were inspected for GenSim, GenSim2, RoboGen
and RoboTwin 2.0; motion-planning and collection documentation plus selected source
were inspected for ManiSkill and RoboTwin. MimicGen/DexMimicGen, SkillMimicGen,
RoboCasa365, Real2Gen and SimScale received narrower paper/project/documentation
screens with the source checks stated above. This review does not supersede
full-paper review, native installation tests or controlled reproduction. Recent
preprints and moving documentation should be rechecked before selecting a new
provider. No systematic completeness or publication-readiness claim is made.
