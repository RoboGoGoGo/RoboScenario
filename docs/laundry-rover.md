# Native rover in the current laundry

The current laundry at `http://localhost:8766/laundry` offers **Enter robot
view**. It uses the same furnished CAD room, native towel and appliance door
locks as manual interaction. Entering robot view creates a separate native
session; it does not carry an existing manual session's state across modes.
The two modes exclude each other. No Workspace jobs, robot episodes, datasets
or training runs are created.

Preview, manual and robot modes now share the current full-detail PBR renderer,
with native body/towel poses and actual fixed/orbit camera frusta. Imported
visual meshes and original source-map resolution are retained. The renderer
changes appearance while the native control and contact model remain the same;
see [the current visual release and checks](laundry-room.md).

Drive the base with WASD and turn with Q/E. **Move arm** switches those controls
to the arm, with R/F for height and Z/C and T/G for wrist rotation. The gripper
button or Space closes and opens the native fingers. The rover front and wrist
cameras follow their actual robot mounts; **External scene** provides the
external room camera and orbit controls.

The source UR5e/Omron/Panda geometry and dynamics are retained without visual
decimation. The hand camera has a separately qualified authored optical mount.
Its source package keeps
all 42 full-detail files, license and checksums, records the original camera
attributes and proves camera attributes are the only changed model element.
This is not measured hardware camera calibration.

The first laundry mount intersected the hand mesh. The old renderer's 108 mm
near plane clipped the obstruction away, so its apparently clear screenshot
was insufficient evidence. That version is preserved as
`archive/rooms/2026-12-11/laundry-rover-clipped-wrist`, with a portable native
scene pack and ray audit in `runs/archives/laundry-rover-clipped-wrist-20261211`.
The current lens sits at hand-local `(0.08, 0, -0.04)` m, aims beyond the
fingertips, and uses a real 5 mm near plane. Full native visual-mesh rays check
both immediate clearance and 27 visible points in a 4×4×10 cm working volume
beyond the fingers. Robot geometry remains visible.

The local drive guard projects all corners of the actual chassis collision box,
including its offset from the base origin and its current orientation. It checks
five short-path poses, a 0.1 s coast allowance, room collisions and a 3 cm floor
margin. Scratch boundary checks reject chassis overhang while the base origin
is still inside the room. Planning never edits the executing state.

Rendering uses separate native data. Camera selection and orbit preserve the
complete integration state and executing acceleration, warmstart and constraint
force caches. This prevents camera requests from perturbing textile dynamics.

Evidence for this release:

- `runs/laundry-rover-native-v3/qualification.json`: complete original room
  field parity, retained textile topology and locks, native actuator motion,
  bounded source forces and chassis rejection at all floor edges/orientations.
- `runs/laundry-rover-views-v5/qualification.json`: actual mounted front/wrist
  and all six external views, unchanged executing state/caches and orbit.
- `runs/laundry-rover-browser-v4/evidence.json`: actual frontend base movement,
  Cartesian raise, finger closure, camera switching/orbit, phone layout, both
  mode exclusions and manual washer opening after ending rover mode.
- `runs/laundry-rover-release-v1/main-publication.json`: current public API v64,
  all 25 saved jobs preserved, all three room identities and existing robot
  capabilities retained. The initial managed startup timeout is preserved in
  `publication-failure.json`; moving full asset verification out of the health
  endpoint restored startup. Repeated public health probes take about 1–1.5 ms.

The current optical release is `assets/room_detail/laundry-optics-current.json`;
it retains `assets/room_detail/laundry-rover-current.json` as its physical parent.
Its exact composed native model is
`58ed5d702f7fd625df73113c5c81af4814b2a98e5434e43ca894b0ecaafa3c5a`.
The additional evidence is:

- `runs/laundry-rover-optics-native-v3/qualification.json`: visible working
  volume, exact physical fields and full integration state, independently
  stepped 250-step trajectory parity and native Cartesian motion.
- `runs/laundry-optics-views-v3/qualification.json`: actual 5 mm render frustum,
  mounted cameras, six Scene views and unchanged executing solver caches.
- `runs/laundry-optics-browser-v3/evidence.json`: full private control and
  manual-mode handoff check with the exact corrected optics.
- `runs/laundry-optics-release-v1/main-publication.json`: live API v65,
  unchanged room identities and 25 saved jobs preserved.
- `runs/laundry-optics-public-browser-v1/evidence.json`: the installed current
  worker repeats the native base/arm/finger cycle, camera switching and orbit,
  phone layout and manual washer opening to 80.52°. No new jobs or episodes.

Native, view and browser evidence must match its implementation and composed model.
Entering the current worker verifies the release again. The shared bedroom and
living-room UI remains intact; a laundry-only UI extension supplies its rover
controls while retaining manual laundry inventory and fixture semantics.

This qualifies request-stepped teleoperation and a short local guard. It does
not qualify an automatic task, robot textile grasp, complete navigation, wheel
dynamics or tipping. The fingers have no automatic pickup helper. Other linen
remains rigid; wet operation, garment handling and running water remain private
or unavailable. The CPU/software-rendered browser sample takes about 1.07 s for
a 0.05 s native control request, including about 0.58 s for two camera images;
this is not real-time execution. Interactive material appearance still needs
further work and is not claimed to match RoboCasa photorealism.
