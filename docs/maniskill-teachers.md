# Native ManiSkill teachers

RoboScenario invokes the **installed upstream ManiSkill 3.0.1 Panda motion-planning
solutions**, rather than copying their task implementations or substituting an
animation. Pick cube, stack cubes and push cube recipes run native SAPIEN/PhysX
scenes with the Panda robot at 20 Hz. The browser lists them under **Robot and task**.

These teachers use privileged object/goal geometry and MPlib kinematics. Their
output is the native eight-dimensional `pd_joint_pos` action vector: seven arm
joint targets and one gripper command. Recorded learner state contains only the
native agent's 18 qpos/qvel values; task extras and object poses are excluded.
The native `base_camera` RGB stream is retained. This is a controller-specific
contract, not a conversion to robosuite OSC actions or a cross-robot policy.

The managed planning profile is qualified on Linux x86_64. Other hosts receive
an actionable message before any runtime download.

The browser installs a separate `environments/maniskill-planning/` runtime only
when one of these recipes is requested. Existing MuJoCo and RoboGoGoGo runtimes
remain intact. The qualified native profile pins ManiSkill 3.0.1, MPlib 0.1.1,
Torch 2.7.1, NumPy 1.26.4 and SciPy 1.16.3. The NumPy pin is required: the native
MPlib `ArticulatedModel` crashed in the tested NumPy 2 environment. A version
check rejects unsupported planner combinations before entering compiled code.
This is a compatibility-qualified profile, not a claim to the latest release.

Each bounded attempt uses an independently recorded initial reset. Upstream
teacher actions pass through RoboGoGoGo's action validator and recorder exactly
once; terminal transitions and step limits stop the teacher. Native success is
kept separately from rewards. Failed attempts are retained, with partial
recordings when transitions exist. A completed program is not automatically
labeled successful. Layout seeds and source hashes support traceability;
bitwise deterministic native planning is not established.

The native scene owns its objects and camera. The authored MuJoCo world editor
and YCB target palette apply to the workcell recipes, rather than silently
changing the native ManiSkill task.

## From generation to a learned checkpoint

After a runtime-error-free generation job with a successful episode in each
split, choose **Export dataset ZIP**. Failed episodes remain in the bundle.
Import it in RoboGoGoGo's **Datasets → Import generated experience** and inspect
its native recordings. Exporting and inspecting need no RoboPolicy installation.

The CLI equivalents are:

```sh
roboscenario generate --config scenario.json --output runs/pick-cube --report
roboscenario export-bundle runs/pick-cube --output pick-cube.zip
```

`scenario.json` can use `recipe: "maniskill-pick-cube-v1"`,
`"maniskill-stack-cube-v1"` or `"maniskill-push-cube-v1"`, with disjoint
`train_seeds`/`validation_seeds`, `camera_size` and `max_steps` (at most 400).
For direct CLI execution, install the checkout's `[maniskill]` extra first.

RoboPolicy's `dataset inspect-local`, `train --recipe goalbc-native`,
`evaluate-native --dataset ...` and `export-workflow --dataset ...` bind the
checkpoint to the exact native dataset contract. The baseline uses one selected
RGB camera; all original streams remain archived. Training and evaluation need
the appropriate installed learning/simulator packages. A native recording or
successful teacher is not a trained robot policy.

## Evidence and remaining learning gap

The initial three-recipe qualification generated **9/9 successful teacher
attempts**: train seeds 0/1 and validation seed 100000, at 64px, for each task.
Every export passed archive hashes, native contracts, actual outcomes and split
checks. The compact [qualification record](maniskill-qualification.json) retains
identities and outcomes; bulk data stays in ignored `runs/`.

A deliberately small PickCube GoalBC pilot used two successful training
trajectories, one validation trajectory and 300 optimizer steps on CPU. Its
validation action MSE fell from about 0.321 to 0.024, but the exact checkpoint
achieved **0/2 fresh native successes** at seeds 200000/200001 with a 200-step
budget. This pilot checks the generation/learning/evaluation path. It does not
establish learned task competence, sufficient data coverage or a useful training
budget. The checkpoint and failed recordings are preserved.

## Sources and terms

- [Native planning documentation](https://maniskill.readthedocs.io/en/latest/user_guide/data_collection/motionplanning.html).
- [Installed-provider source project](https://github.com/mani-skill/ManiSkill):
  Apache-2.0 code; individual external assets have their own terms.
- [MPlib](https://github.com/haosulab/MPlib): MIT code.

Upstream solver/helper file hashes and installed versions are recorded in each
episode's teacher provenance. No upstream solver source is vendored here.
