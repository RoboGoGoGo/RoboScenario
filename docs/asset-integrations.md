# External assets and open-source integration review

Checked against public upstream repositories/documentation on 5 December 2026.
The aim is useful physical experience: recognizable objects, native controls,
traceable observations/actions and measurable outcomes. A mesh viewer or a large
catalog alone does not supply a manipulation skill.

## Sources reviewed

| Source | Useful contribution | Upstream terms / integration status |
| --- | --- | --- |
| [YCB Object and Model Set](https://ycb-benchmarks.s3.amazonaws.com/index.html) | Individual metric textured scans; straightforward bounded downloads | Dataset CC BY 4.0; download code MIT. **Implemented:** ten pinned Google 16k scans in native MuJoCo workcells, without copying upstream downloader code |
| [RoboCasa](https://github.com/robocasa/robocasa) | Household scenes, fixtures, objects and manipulation tasks | Repository states MIT code, CC BY 4.0 assets/datasets. Its kitchen asset downloader fetches category archives. Existing RoboGoGoGo backend; its complete kitchen/task path is not a new RoboScenario integration |
| [NVIDIA kitchen MJCF assets](https://huggingface.co/datasets/nvidia/PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF) | Self-contained object/fixture models, textures and decomposed collision meshes | Dataset card declares CC BY 4.0; category ZIPs contain multiple model variants. Strong next native-asset provider candidate; reviewed, not downloaded or integrated here |
| [RoboTwin](https://github.com/RoboTwin-Platform/RoboTwin) | Bimanual programmed tasks, object assets and data generation | Repository MIT; the linked [asset/dataset host](https://huggingface.co/datasets/TianxingChen/RoboTwin2.0) declares MIT. Its [downloader](https://github.com/RoboTwin-Platform/RoboTwin/blob/main/assets/_download.py) selects object, embodiment and background ZIPs. Requires a separately qualified SAPIEN/controller/task path; not implemented here |
| [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) | Curated native robot models, including [FR3 Duo](https://github.com/google-deepmind/mujoco_menagerie/blob/main/franka_fr3_duo/README.md) and ALOHA | Per-model licenses/readiness requirements. A robot MJCF is reusable geometry/dynamics, but it still needs native controller, cameras and task qualification; not counted as a working new robot binding |
| [ManiSkill](https://github.com/mani-skill/ManiSkill) | Existing manipulation tasks, robot bindings and asset loaders | Apache-2.0 code, separate third-party notices. Existing RoboGoGoGo backend; a RoboScenario data-generation provider would need controller/observation/outcome parity |
| [EmbodiedGen](https://github.com/HorizonRobotics/EmbodiedGen) | Image/text to simulator-ready assets and scene assembly | Apache-2.0 project code; upstream model/service terms remain separate. [Documentation](https://horizonrobotics.github.io/EmbodiedGen/docs/tutorials/image_to_3d.html) describes mesh/physical-property generation. Candidate offline provider; no model downloads, paid API calls or generator integration performed here |
| [ObjaTHOR](https://github.com/allenai/objathor) / [Objaverse-XL](https://github.com/allenai/objaverse-xl) | Asset import/annotation and broad object discovery | Apache-2.0 code; original object licenses remain separate. THOR-oriented imports or raw visual meshes require a physical adapter, metric checks and collision validation; reviewed only |
| [obj2mjcf](https://github.com/kevinzakka/obj2mjcf) | OBJ material splitting and optional CoACD collision decomposition | MIT; repository is archived. Useful conversion reference, not installed as a required runtime. Current selected YCB objects use one textured mesh and an explicitly declared convex hull |
| [MuJoCo Grasping Simulator](https://github.com/boschresearch/mj-grasp-sim) | Grasp generation, clutter and separate GSO/YCB asset preparation | AGPL-3.0 framework with [third-party asset notices](https://github.com/boschresearch/mj-grasp-sim/blob/main/3rd-party-licenses.txt). A possible independent generator/provider; no code or processed asset pack copied |
| [PartNet-Mobility](https://huggingface.co/datasets/sapien-sim/PartNetMobility) | Articulated objects for doors/drawers and other jointed interactions | Gated access and dataset-specific terms. This is not an unrestricted asset download; no files fetched or access conditions bypassed |

Framework license, individual asset license, model weights, generated output and
controller qualification are distinct. These sources need not be MIT to be
useful. The table records what was examined and what actually executes here;
reviewed projects are not relabelled as completed integrations.

## Implemented YCB path

The palette adds sugar box, tomato soup can, pudding box, gelatin box, potted
meat can, strawberry, apple, lemon, orange and Rubik's cube scans. Together with
the existing six procedural and five robosuite objects, it has **21 asset types**.
Scans can be physical props around either native single- or dual-arm workcells.
Target selection for single-arm pick-and-place is a separate supported list;
adding a prop does not automatically make its grasp/program qualified.

Each registry row pins the original source URL, archive byte count and SHA-256,
metric bounds, attribution and CC BY 4.0 terms. Archive downloads are per-object,
bounded and verified before processing. The loader reads only the expected OBJ
and texture members; it does not unpack arbitrary paths. A valid cache avoids
network access. Source/derived hashes and original credits are retained.

Processing centres the mesh without changing metric scale or scan orientation,
preserves UVs, reduces the texture to at most 1024px, and builds a native MJCF
object. Collision is MuJoCo's **convex hull**, appropriate as an approximation
for these rigid props, not a validated concave container/handle model. Assigned
mass/friction and bounding-box diagonal inertia are simulator parameters, not
measured physical calibration. Scans remain rigid bodies.

Browser jobs cache assets below their workspace's `assets/` directory. Direct
native consumers default to `~/.cache/roboscenario/assets/`; set
`ROBOSCENARIO_ASSET_CACHE` to share a deliberate external cache. Only selected
target/prop files download, on first native use. Opening the catalog, default
block/dual-arm runs, and ordinary unit checks do not download YCB scans.

Commit the small registry, code, example configurations and compact evidence.
Keep meshes, textures, generated episodes and runtime caches outside Git. World
JSON references palette identifiers; scenario/TaskConfig records the target and
world, not machine-specific cache paths. The existing RoboGoGoGo episode and
RoboPolicy dataset contracts remain the learning boundary.

## Next integration boundary

The implementation deliberately separates asset acquisition/processing from
robot programs and native execution. An additional provider should supply pinned
assets with metric bounds, physical representation and original terms, then
pass reset/step/render and contact tests. A task provider additionally needs a
qualified teacher, independent outcomes, retained failures and policy-loader
parity. Generative assets need the same checks; visual plausibility is not
physical validation. New robot models need controller and sensor bindings.

## Research interpretation: useful data generation is not solved generalization

RoboTwin 2.0 was submitted in June 2025; its official repository now lists ICML
2026 publication and January 2026 IsaacLab-Arena/RLinf support. Publication gaps
alone do not establish that a direction was abandoned or solved. RoboTwin reports
benefits from synthetic data in its tested real-world transfer settings.
[Paper](https://arxiv.org/abs/2506.18088),
[official repository](https://github.com/RoboTwin-Platform/RoboTwin).

Generating successful scripted episodes already has substantial prior work.
RoboScenario's generator and integrations are infrastructure contributions; a
stronger research question is whether selecting/generating experiences improves
held-out policy competence under a declared budget. A November 2026 preprint,
[ManipScope](https://arxiv.org/abs/2611.27305), uses RoboTwin resources and reports
instruction-following failures despite available manipulation skills. A June
2026 [benchmark audit](https://arxiv.org/abs/2606.04233) likewise argues for
separating fixed benchmark success from general capability. These are
publisher-reported findings, not independent reproductions by this project.

Our generator success, training losses and fresh native policy outcomes must
therefore remain separate. The [ManiSkill pilot](maniskill-teachers.md) records
all three, including its failed learned-policy trials.
