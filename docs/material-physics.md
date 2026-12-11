# Native material physics and detailed room rendering

Interactive development keeps dataset generation off. The `/materials` view,
room snapshots and the diagnostic commands below create no Workspace jobs,
robot episodes or training datasets. The view keeps its current image in memory.

## Interactive material fixtures

Open **Material physics** on the homepage. Choose cloth, the Panda, liquid, fiber/cord or the soft-toy fixture,
then **Open material view**. The slider requests a support position, jug angle
or clamp height; **Run physics**, **Step physics**, **Pause physics** and
**Reset scene** control native simulation. Slider changes approach the target
gradually through joint actuators. The measured native position is shown
separately. Paused views refresh without advancing physics.

**Cloth · jaw grip fixture** offers **Pinch and lift** and **Open jaws and
release**. The first control settles the cloth, approaches with open jaws,
pinches, withdraws clear of the rail and lifts. Run/pause controls remain
available throughout. It stops after a short native hold check. Release opens
the jaws and withdraws them, leaving the cloth to fall under native gravity.
Reset is required before another attempt.

**Soft toy · scanned elastic compression** is available after preparing and
qualifying its local source assets. Open `/materials?mode=soft-toy`, choose
**Compress toy**, then **Release compression**. The driven platen settles the
unpinned body, compresses it and pauses; release retracts the platen and waits
for elastic recovery. Run/pause, exact reset and separate Scene/material cameras
remain available. Camera changes do not step physics. No robot grasp is executed.

The original Google teddy scan retains all **97,684 visual triangles**, UVs and
the original **4096×4096 texture**. A native-skin V-coordinate conversion matches
MuJoCo's direct OBJ importer. Under identical flat lighting the final native
skin/reference mean absolute RGB difference is **0.00035/255**; fewer than
0.001% of pixels differ by more than 15 levels. Visual geometry is not decimated.
Source attribution and checksums remain alongside the individual local scan.

This is a separate MuJoCo **4.1.0** material profile. Its physical approximation
has 2,155 vertices and 8,232 tetrahedra, using a 2×2×2 native trilinear grid with
81 deformation coordinates and no world-bound nodes. A conforming tetrahedral
grid replaces the earlier sliver-prone contact mesh. Its enclosed volume differs
from the closed source component by 0.99%. Small source flakes remain in the visual
skin. The declared mass is 0.24 kg, Young's modulus 10 kPa, Poisson ratio 0.25
and damping 0.01 s. These constants are authored, not measured plush properties.

The 4.2-second paired native check measures **6.208 mm** central compression,
**99.97%** recovery and **7.951 N** peak platen contact force. The platen's
actuator is limited to ±5 N; its own 0.25 kg gravity load also reaches the body.
Every **1 ms** substep is checked: no tetrahedron inverts, no native warning
occurs and no external object/joint assistance is applied. The smallest sampled
tetrahedral volume is 85.03% of its rest value. The exact-start unloaded control
compresses only **0.00074 mm**. Native source/reference renders, exact reset and
camera immutability checks are in `runs/scanned-soft-toy-local-compression-v2`.
The real browser flow, phone layout and older-backend gating pass in
`runs/soft-toy-local-browser-managed-v47` without creating any saved run job.

The earlier 24-coordinate bulk model remains preserved in
`runs/scanned-soft-toy-compression-v1`. A small off-center probe on the finer
model produces 1.184 mm nearby motion, but part is whole-body rocking. Removing
the best-fit rigid motion leaves 0.403 mm nearby and 0.205 mm far-side vertical
deformation. This fails the declared stronger 0.5 mm localized-indentation
criterion; the failed control is retained and does not establish finger-level
plush contact.

**Soft toy · local deformation (slow)** is a separate checked option at
`/materials?mode=soft-toy-local`. It retains the same complete visual skin and
2,155-vertex contact volume, but gives all **6,465** physical coordinates native
elastic dynamics. A 50 × 50 mm probe at an off-center position replaces the broad
platen. Its actuator is limited to ±2 N and the probe weighs 0.05 kg. The full
model uses MuJoCo's CG solver and checks every **0.25 ms** substep. No source
visual triangles are removed.

The paired local check measures **2.350 mm** nearby elastic indentation versus
**0.293 mm** far-side deformation after removing the best-fit rigid motion.
The exact-start unloaded control measures **−0.00115 mm** nearby change. Mean
shape recovery error is **0.00089 mm**, maximum **0.02374 mm**; the body shifts
**4.731 mm** overall. Position drift is reported separately from shape change in
the viewer. All tetrahedra remain positive, with a minimum volume ratio of
**16.20%** across pressing and release. That large local compression and the
authored material constants remain limitations; this is not measured plush,
fur or stuffing behavior. The native diagnostic costs **441.7 wall seconds**
for 6.7 simulated seconds including the unloaded control. It is a slow inspection
profile, not a real-time robot environment.

Receipts and exact diagnostic sources are in
`runs/scanned-soft-local-fine-cg-contact-v1`. The live controller compiles the
same native model; camera immutability, 10 ms control ticks and exact reset pass.
The real browser compression/release flow, phone layout, old-backend gating and
unchanged saved-job history pass in
`runs/soft-toy-local-fem-browser-managed-v48`. The earlier 614-vertex full model
also passes its declared local test in `runs/scanned-soft-local-full-contact-v1`;
the differing contact volumes and solvers do not establish mesh convergence.

Both soft-toy options now offer **Detailed snapshot** while physics is paused.
The path tracer reads native weighted skinning, smooth normals, inflation,
faces and UVs; all 97,684 visual triangles and the original 4K scan texture
remain present. Native render geometry matches exactly at rest and under the
reduced model's compression. Snapshot checks also pass on the 6,465-coordinate
profile without advancing its physics. A 768×512, 32-sample denoised frame
takes approximately 3.4–4.0 seconds on the current CPU. The diagnostic is
`scripts/check-native-skin-rendering.py`; its images are inspection artifacts,
not robot episodes. Lighting and optical properties remain authored.

The per-substep volume guard now uses a signed scalar triple product instead
of an LU determinant. On 8,232 tetrahedra, the check kernel measures 0.874 ms
versus 0.288 ms on the current CPU. Independent signed-volume tests cover
inversion and flattening; an 80-substep full-coordinate native replay preserves
positions and velocities bit for bit, and the bulk compression/recovery result
is unchanged. These are guard costs, not a threefold speedup of the full solver.
Sources and evidence are in `runs/soft-volume-guard-parity-v1`.

The reduced-coordinate profile qualifies bulk platen compression/recovery;
the full-coordinate profile separately qualifies driven local indentation and
shape recovery. Neither qualifies
local fur, textile/foam layers, stuffing, hysteresis, a soft teddy in the rover
room or robot manipulation. The first unregularized full-coordinate candidate inverted
tetrahedra within 10 ms; a finer interpolation grid later also failed. Those
failures remain in `runs/scanned-soft-body-development-v1`; they are not promoted
to the interactive profile. The installed robot and recorded task runtimes are
preserved. See MuJoCo's [deformable-body modeling](https://mujoco.readthedocs.io/en/stable/modeling.html#deformable-objects)
and [skin bindings](https://mujoco.readthedocs.io/en/stable/XMLreference.html#skin-bone).

**Cloth · Panda pinch, lift and place** uses the full native robot and the same
controller as the paired contact diagnostic. **Pinch and lift** approaches the
hem, pinches, withdraws, rotates and lifts, then pauses after a continuous
1.5-second unsupported hold check. **Lower and release** places the towel toward
the floor, unloads the closing motors and opens the jaws. Scene and physically
mounted Wrist cameras are separate. Both views follow the current native state.
Pause and reset remain available; failures stay visible and require reset.

**Cloth · Panda in the laundry room** uses the furnished room's native fixtures
and source assets around that same controller. The folding slab uses the
checked workcell surface at the room's folding-counter height. The robot has a
physical pedestal; Scene and Wrist views show its current state. The room uses
2 N closing-force limits per finger and an interior release target. Its paired
native check passes a **20.2 cm mean lift**, **150 uninterrupted unsupported
hold ticks**, two opposing inner pads, and **1.69% peak strain** across the full
grasp/lower/release. Every released towel node remains within the finite floor
and above it; the towel also contacts the movable hamper base. This is release
onto room supports, not a qualified fold or placement inside the hamper.
The open-jaw control starts from exactly the same native state and executes the
same arm references without lifting the towel. Receipts and archived sources
are in `runs/material-physics-contact-v3/panda-laundry-interior-placement-2n-1ms-v1`.
One fixed room and material configuration is qualified; this does not establish
general layout transfer, vision control or a learned policy. Other room linens
remain rigid. The complete browser workflow also passes pause/resume, native
hold and release, detailed snapshot without physics steps, Scene/Wrist views,
post-release close-up, phone layout and unchanged saved-run history. Its managed
receipt is in `runs/material-browser-managed-v44`.

**Material close-up** tracks the current native cloth or cord center with a
nearby scene camera. **Scene camera** returns to the assembly view. These are
scene inspection cameras. The household rover keeps its real Front and Wrist
mounts. With the optional renderer installed, **Detailed snapshot** renders a
paused cloth view using its actual mesh, UVs and camera. Paused refreshes retain
the snapshot; advancing physics or changing the camera returns to live rendering.

Cloth views retain original 4K terry-cloth color, normal and roughness maps from
Poly Haven, photographed by colormass and processed by Rico Cilliers (CC0).
The material uses the source's measured 367 × 363 mm texture extent. Native
rendering uses color; detailed snapshots also use the normal and roughness maps,
including the 16-bit roughness range. This appearance profile does not calibrate
mechanical textile parameters. Room linens and archived task assets are unchanged.

| Material | Native implementation | Current scope |
|---|---|---|
| Cloth | MuJoCo 4.1.0 shell, 625 nodes, bending, edge constraints, friction and passive self-contact | An unpinned 40 cm towel drapes over a driven cylindrical support; support lift is limited to 12 cm/s |
| Cloth grip fixture | The same shell with three driven translation axes and two physical jaws | Scripted actuator references qualify contact, unsupported holding and physical release; no cloth attachments |
| Panda cloth | Full robosuite Panda/PandaGripper geometry, MuJoCo 4.1.0 shell and experimental IPC | Scripted native joint forces pinch, hold, lower and release an unpinned towel; no learned policy |
| Liquid | Genesis 1.5.0 DFSPH, 2,340 particles, 8 mm spacing, 0.1% average density tolerance | A driven nonconvex jug pours toward a receiving bowl; rotation reference is limited to 0.8 rad/s |
| Cord | MuJoCo 4.1.0 discrete elastic rod, 81 nodes, 7.5 mm spacing | A 60 cm cord bends and contacts the worktop with two end nodes held by a driven clamp |

The supports, vessels and clamp are physical fixtures. They are not robot
grasps. The household room textiles remain rigid, and room taps do not yet
execute a liquid-flow solver. Neither the fixtures nor scripted motion establish
a learned manipulation policy. The paired Panda contact check below qualifies one scripted robot/material
configuration. The furnished laundry profile below now reuses that controller;
more general robot handling and other room material integrations remain work
in progress.

The liquid view reconstructs a surface from native particles with splashsurf;
it does not impose a liquid trajectory. Metrics count active native particles
inside the moving source, inside the receiver, or outside both. The initial
represented amount in the current 8 mm live profile is 1,198.08 mL. Outside includes liquid still in flight, so it
must not be interpreted as settled spill before allowing the material to settle.
No particles are spawned to improve the displayed pour. Read-only diagnostics
show pressure-aware density residuals, native solver convergence and signed
distance to solid boundaries. These sample the final 2 ms substep before
advection and rigid coupling, rather than recomputing at rendered positions.
Free-surface kernel density loss is distinct from compression error. The
configured tolerance bounds the average residual, not every particle.

The corrected fixture cleared an initial bowl/jug collision. The earlier 12 mm profile's four-second
native check ended with all **800 active particles, 1,382.4 mL represented, in
the receiver**, none in the source and none outside. They remained finite;
the same accounting held from 3.5 through 4.0 seconds. This qualifies that
specific driven fixture, discretization and CPU profile. It does not establish
robot pouring, different vessel layouts, realistic wetting or calibrated fluid
accuracy.

The same four-second profile now passes a 400-sample diagnostic, one sample per
10 ms scene step: every sampled density solve converged, the largest average
residual was 0.1000%, and no solve exceeded six passes including warm start.
The largest sampled solid penetration was **0.633 mm**, against a declared
coarse acceptance limit of half the 12 mm particle spacing. This is not a
continuous check of all 2,000 substeps. The receipt and exact sources are in
`runs/material-liquid-solver-quality-v1`. Reading diagnostics leaves native
positions, velocities and solver state unchanged; reset parity also passes.
Finer discretizations, measured density/contact accuracy, wetting and absorption
remain unqualified. The viscosity is 0.001 Pa·s; the pinned material defaults
use 1,000 kg/m³ rest density and 0.0728 N/m surface tension. These settings alone
do not establish water calibration.

The live view now uses the separately checked **8 mm** profile: **2,340 active
particles**, all 1,198.08 mL in the receiver at four seconds, no particles lost
or outside. All 400 sampled density solves converged; peak average residual
was 0.09996%, largest sampled solid penetration 0.902 mm, and the maximum solve
used ten passes including warm start. Native stepping took 381.6 seconds in
total for four simulated seconds, at most 1.64 seconds for one 10 ms scene
step. A native frame took 0.20 seconds and preserved particle positions and
velocities. The browser passes stepping, solver readouts, pause/reset, phone
layout and unchanged saved-run history. Sources and receipts are in
`runs/material-liquid-resolution-8mm-v1`.

Both discretizations start from the same cylindrical fill geometry but sample
different discrete amounts. This is not a matched-mass convergence study or a
claim that every accuracy metric improves at finer spacing. The 12 mm reference
remains the diagnostic script's default; reproduce the live profile with
`scripts/check-material-physics.py liquid --quality --particle-size .008`.

A separate controlled sensitivity check now uses the same 96 × 96 × 120 mm
initial fill block at both spacings: 640 particles at 12 mm and 2,160 at 8 mm,
each representing **1,105.92 mL and 1.10592 kg**. The vessels and commanded
motion are identical. Both place every particle in the receiver by 3.5 seconds.
At eight half-second samples, the largest received-volume difference is
**4.8 mL (0.434%)**; the largest fixture-angle difference is 0.0000671 rad.
All 400 sampled solves converge per run. Peak mean residuals are 0.099994%
and 0.099976%; largest sampled solid penetrations are **0.762 and 0.789 mm**
at 12 and 8 mm respectively. Finer spacing does not improve every metric.
Native stepping costs 394.4 and 443.8 wall seconds for four simulated seconds
on the current CPU while both diagnostics run concurrently. This comparison
uses a different initial fill shape from the live view and establishes neither
resolution convergence nor measured fluid accuracy. Reproduce it with
`scripts/check-liquid-matched-fill.py --particle-size .008 --output <new-path>`
and `.012` in a separate process. Matching sources and receipts are retained in
`runs/liquid-matched-fill-8mm-v2`, `runs/liquid-matched-fill-12mm-v2` and
`runs/liquid-matched-fill-comparison-v1`.

The liquid view now offers **Material close-up**, **Scene camera** and
**Detailed snapshot**. Its detailed renderer consumes Genesis 1.5.0's actual
native render graph, including all seven rigid meshes and the splashsurf
surface, using the native camera pose. It retains every reconstructed surface
triangle. Sharp boxes use planar face normals; other rigid meshes use native
normals. Water/glass optics and area lighting are authored appearance profiles,
not calibration. A 768×512, 32-sample denoised snapshot takes about 3.3 seconds
on CPU. Native checks preserve particle positions, velocities, density,
pressure, boundary distances and jug joint state; camera changes and reset also
pass. The browser preserves the detailed image through a paused heartbeat and
returns to live rendering on the next physics step. The shared camera sampler
also passes the existing room geometry/material/lamp regression checks.

The original Genesis PBD cloth test slipped off the support and reached 20.5%
transient edge strain. Inspection of its pinned 1.5.0 rigid coupler found that
the contact path explicitly omits friction, so changing friction coefficients
cannot qualify grasp retention there. Its first Panda contact probe also
failed; neither is counted as a successful grasp.

New cloth views use MuJoCo 4.1.0's native shell and frictional contact instead.
A 1 ms step, bending elasticity, edge constraints and passive self-contact
kept the unpinned towel draped through support lift. The maintained 2.6-second
check passed with 18.3 cm vertical extent, 11.1 cm native support lift and
0.014% final edge strain. The measured peak strain was 2.13%. No native warnings
occurred. Passive contact uses the native friction model; sustained tangential
loads can creep. This support result alone does not qualify robot handling or
arbitrary folds; the Panda uses the separately checked experimental IPC profile.

The jaw fixture's closed-jaw check achieved two native opposing pad contacts
with no room supports, 17.2 cm mean cloth lift and a half-second simulated hold.
Opening and withdrawing the jaws removed pad contact and lowered the cloth's
mean height by 25.0 cm. The measured peak edge strain was 4.12%, with no externally
applied body or generalized forces. A matched open-jaw control executed the same
translation/lift sequence and did not hold the cloth. This is a fixture result,
not a robot grasp or learned manipulation result. The complete browser workflow
also passed pause/resume, hold, release, phone layout and unchanged run history.

CPU time and simulation time are shown separately. The measured four-thread
CPU liquid profile takes roughly 0.8–1.0 wall seconds per 0.01 simulated
seconds with `ROBOSCENARIO_MATERIAL_PERFORMANCE=1`. That setting is optional;
the frontend launcher leaves it off by default. The current host has no working
NVIDIA driver. Real-time GPU liquid manipulation has not been qualified.

## Separate runtime profiles

The working household robot profile uses robosuite 1.5.2 and MuJoCo 3.3.x.
Material physics uses a separate environment with Genesis 1.5.0, Torch 2.8.0+cpu
and MuJoCo 4.1.0. Cloth and cord use MuJoCo; liquid uses Genesis. Do not upgrade the household robot environment in place to
install material physics. The `materials` package extra declares dependencies
for an isolated environment. Set `ROBOSCENARIO_MATERIAL_PYTHON` to its Python;
the workspace default is the existing `.venv-genesis` environment under
RoboGoGoGo's workbench. The launcher defaults to four native CPU threads.

The following checks print diagnostics and never record episodes:

```sh
PYTHONPATH=src QD_NUM_THREADS=4 PYOPENGL_PLATFORM=osmesa PYGLET_HEADLESS=true \
  path/to/material-python scripts/check-material-physics.py cloth

PYTHONPATH=src QD_NUM_THREADS=4 PYOPENGL_PLATFORM=osmesa PYGLET_HEADLESS=true \
  ROBOSCENARIO_MATERIAL_PERFORMANCE=1 \
  path/to/material-python scripts/check-material-physics.py liquid
```

Software OpenGL on this workstation also needs `LD_LIBRARY_PATH` pointing to
`runs/native-renderer/lib`, as configured by `open-material-physics.sh`.
`tests/materials.browser.mjs` checks native motion, gradual actuation, run/pause,
reset, phone layout and unchanged saved-run history. Select a mode with
`ROBOSCENARIO_MATERIAL_TEST_MODE`; fiber, cloth and liquid have passed in the browser.
`tests/material-grip.browser.mjs` checks the full native jaw sequence. The native
command `scripts/check-cloth-grip.py` checks hold/release without image files;
add `--open-jaw-control` for the matched control with closing disabled.

## Full-robot material development

`PandaClothScene` combines the full robosuite Panda/PandaGripper meshes with
the native MuJoCo 4.1 cloth shell. The experimental scene is available through
`/materials?mode=panda-cloth`. The towel starts over a worktop edge and
remains unpinned. Native motor torques drive the seven arm joints; native
force-limited motors drive the fingers. The scripted Cartesian servo reads
privileged cloth vertices. It is not a vision or learned policy.

Export assets in the existing household robot environment:

```sh
path/to/household-python scripts/prepare-material-robot.py
```

The export keeps source meshes without decimation, the robosuite license and
SHA256 hashes in `runs/material-robots/panda`. The separate material runtime
verifies that receipt before loading. `ROBOSCENARIO_MATERIAL_ROBOT_ASSETS`
can select another exported directory. It does not import robosuite or
upgrade the working household runtime.

```sh
PYTHONPATH=src MUJOCO_GL=osmesa path/to/material-python \
  scripts/check-panda-cloth.py --pad-profile experimental --contact-mode ipc --substep .001 --paired
```

The diagnostic checks opposing inner-pad contacts, all other cloth contact
surfaces, native actuator forces, tracking error, strain, unsupported lift
and release. It exits nonzero when these requirements fail. `--paired`
replays the exact arm references in memory with open jaws. No episodes,
datasets or trajectory files are written. An alternative `experimental`
pad profile is available for contact investigation; it is not calibrated.
Earlier full-robot attempts lost the towel or left it resting on the pedestal.
These outcomes are not counted as robot grasp success.

The selected experimental robot profile uses a lower 40 cm mounting, 1 ms native
substeps and stronger edge constraints. A 0.5 ms integration candidate is retained
for comparison. Its separate cloth drive changes finger
damping, friction loss and reflected inertia from the rigid-task source. The
current motor controller ramps closing force up to 4 N per jaw at 8 N/s;
opening uses a bounded position servo through the same motors. It is not a
hardware calibration. The source mesh geometry is retained. A hanging hem
must enter the actual open aperture before closing; closing no longer chases
it under the worktop. A previous 2 N position-servo run kept peak edge strain
to 0.12% but still lost the towel during withdrawal. It did not qualify grasp
retention.

`--contact-mode ipc` selects MuJoCo's experimental native IPC path for investigation.
Contact metrics distinguish opposing inner pad faces from other pad surfaces.
IPC state has contact multipliers outside the normal saved-state contract, so
exact saved-state replay is not claimed. The paired diagnostic constructs fresh
scenes and verifies exact initial qpos, qvel, control values, cloth positions and
clock before replaying arm references in memory. `panda_material_profile.py`
retains only the seven initial joint coordinates and solver configuration.
This profile is not used for datasets.

The matched native check passed with two opposing inner-pad contacts through a
continuous 1.5-second hold, 22.45 cm mean cloth lift and no room contact or static
proximity. Lowering until the towel reached the floor, ramping closing force to
zero and opening from the measured aperture removed both pad contacts. Peak
edge strain across the entire grasp/hold/placement/release was **2.16%**, below
the declared 5% qualification limit. The same-start, same-arm-reference open-jaw
control did not lift the towel (peak mean lift relative to baseline −1.1 mm).
All 625 nodes remained finite, with no externally applied body or generalized
forces. This qualifies that scripted contact sequence and model configuration;
it does not establish a vision policy, textile calibration or general handling.

The receipt, original source hashes, native log and model configuration are in
`runs/material-physics-contact-v2/panda-supported-unload-1ms-v2`. Earlier failed
release impacts and comparisons whose initial IK pose differed are retained and
excluded from qualification. The browser uses the shared incremental task and
identical fixed initial joint configuration. Post-check camera changes retain
the physical method AST and dependency hashes of the qualified native candidate.

The complete Panda browser workflow also passes opening the actual native
worker, pause/resume during approach, the 150-tick unsupported hold, independent
Scene/Wrist images, a paused 32-sample denoised snapshot with unchanged physics
time, lowering/release, phone layout and unchanged saved-run history. The CPU
profile runs around 0.1× real time; it is an interactive diagnostic, not real-time
robot cloth manipulation.

IPC also omits its supported static pairs from the ordinary contact list.
Qualification therefore additionally requires clear static-geometry proximity,
using exact plane/box/sphere distances and conservative enclosing bounds for
other geometry. The margin includes cloth radius and the largest triangle edge,
covering face interiors. This is a conservative clearance observation, not a
measurement of support force. Its native check verifies that a cloth resting on
an IPC floor cannot be called unsupported from an empty contact list.

`NativeJointPlanner` checks native rigid contacts on scratch simulator state
and uses pinned OMPL 2.0.1 RRTConnect when a direct joint path is blocked.
It preserves live simulator coordinates and time. Optional observed-flex
checks treat the current cloth as a frozen obstacle; they do not predict
deformation during transport. Planning alone does not qualify execution.
Run `scripts/prepare-motion-planner.sh` to install this optional profile
separately. Three native checks pass under both the MuJoCo 3.3 household
profile and the MuJoCo 4.1 material profile, including live observation
refresh after unplanned jaw motion.

## Detailed room snapshots

The live living-room sofa, armchair and coffee table retain their source mesh
geometry and 4K maps. The bedroom's movable desk chair retains its 22,013 source
triangles and 4K maps. Separate CoACD meshes handle contact. Original meshes,
authors, CC0 licenses and per-file hashes are preserved in asset manifests;
the original recorded task models are unchanged.

The live laundry profile also retains the woven shelf basket and cleaning
container source meshes and 4K atlases, with independently checked physical
contacts. Its window opening, ceiling and cameras support the same detailed
snapshot control. [Laundry profile and interaction checks](laundry-room.md#detailed-live-profile).

The bedside clock retains 8,985 source triangles, its three moving hand meshes
and one shared 4K atlas. Detailed materials now resolve each part's own maps,
including shared atlases, and read the packed linear roughness and metalness
channels separately. No maps are downsampled to remove duplicates.

The renderer also respects native local geometry color/opacity overrides.
Lamp bulb spheres use their current native pose and material-emission switch
state, including when a lamp is moved. Their radiant intensity is an authored
appearance setting, not a calibrated lamp output. Native checks cover off/on
changes, bulb motion and unchanged simulator state/time.

**Detailed snapshot** renders the current manual room state and displayed
camera through Mitsuba 3.9.1's scalar CPU path tracer and Open Image Denoise
2.5.1.0. It exports actual native mesh vertices, UVs, primitives and body poses,
retains furniture normal/roughness maps, and uses a broad window source plus
interior fill. It uses 32 samples and color denoising. Lighting and denoising are
an appearance profile, not an optical or photorealism calibration. The snapshot
does not step or reset native physics. The next room interaction returns to
the normal renderer; rover Front/Wrist feeds remain the fast native renderer.

The current 960×600 snapshot takes about 19 seconds on CPU including scene
construction. It follows free-camera orbit changes. Native checks verify that
geometry motion changes the image, physics state/time remain unchanged, and
the denoising worker can return arrays through a binary pipe. The browser check
verifies rendering and return to the live camera without creating saved runs.

Run `scripts/prepare-detail-renderer.sh` to install the pinned renderer into
`runs/detail-renderer/lib`, separate from the robot runtime. An alternate
directory can be selected with `ROBOSCENARIO_DETAIL_LIB`. Restart the frontend
after installing it so room catalogs expose the snapshot control. Native
regression checks use `ROBOSCENARIO_DETAIL_TESTS=1`; the current-room frontend
check is `tests/room-detail.browser.mjs`.
