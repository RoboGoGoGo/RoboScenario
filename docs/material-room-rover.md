# Current material-room rover

The current bedroom exposes the MuJoCo 4.1 rover at
`http://localhost:8766/bedroom`. Choose **Enter robot view** for the mounted
front/wrist cameras, base drive, Cartesian arm and finger controls, or select
the external Scene camera. The living-room rover retains its own runtime.

`runs/bedroom-rover-release-v1/main-publication.json` records the v62 publication:
all 25 saved jobs were preserved, zero new jobs were created, and all three
current room scene identities remained unchanged. The published browser check
in `browser-current/evidence.json` verified the current worker, mounted feeds,
Scene orbit, native arm raising and finger closure.

`material_rover_scene.py` composes the complete pinned robosuite 1.5.2 UR5e,
Omron planar base and Panda gripper export with the exact current bedroom XML.
It keeps source visual meshes, contacts, masses, inertias, joints and limits.
It does not use a box proxy for the robot's visual surface. The base is the
source slide/slide/yaw mechanism: wheel dynamics, tipping and real-world mobile
base performance are not implemented by this model.

The front camera is attached to the base and the wrist camera to the arm.
Scene is an external inspection camera. Room collision geometry remains visible
unless it is already separated from its detailed visual surface. Only robot
collision-debug rendering groups are hidden; their physical contacts remain.

`material_rover_control.py` adds Cartesian forward/left/up and roll/pitch/yaw
commands in the current base frame. The planner uses scratch data, checks an
interpolated collision path and bounded target changes, and sends targets to
the existing native torque actuators. Fingers use their original bounded
position actuators. It applies no external forces to robot joints or objects.
Base commands rotate with current heading and check a short projected coast,
room floor bounds and native contacts. These checks do not establish complete
collision avoidance or collision recovery.

`material_collision_geometry.py` uses position-only native stages for planning.
The full forward solver still executes all physical motion. In four current
bedroom poses, the lighter query produced bit-exact geometry and contact fields
against full forward calculations. Retained timings are concurrent diagnostic
measurements, not a controlled performance benchmark. Native flex contact names
use their own object IDs rather than indexing rigid geometry with a negative ID.

Evidence retained so far:

- `runs/bedroom-native-rover-v3/qualification.json`: exact named room physical
  fields and two flexes, a short actuator-driven base move, camera mounting.
- `runs/bedroom-rover-camera-poses-v1/diagnostic.json`: seven scratch reset-pose
  inspections. One low-occlusion posture self-collided and was rejected. No new
  reset posture is accepted from this static inspection alone.
- `runs/bedroom-rover-cartesian-v1/qualification.json`: twelve native arm direction
  checks and empty finger opening/closing. This predates the flex contact naming
  fix and target bound, so it does not qualify the revised controller.
- `runs/bedroom-rover-cartesian-v2/qualification.json`: repeated native arm/finger
  checks with the revised controller; all twelve directions pass, no native
  warnings or external assistance. Whole-room navigation needs separate evidence.
- `runs/bedroom-rover-drive-v1/qualification.json`: native turning and subsequent
  heading-relative forward/side/back drive through the actual guarded controller;
  mounted front camera and fixed external camera checks pass.
- `runs/bedroom-material-rover-browser-v5/evidence.json`: final fingerprinted UI,
  native current-room model, mounted feeds, external camera/orbit, arm raising,
  finger closure and no new jobs. Empty toy-grasp controls are hidden.
- `runs/bedroom-rover-geometry-v1/qualification.json`: bit-exact scratch contact
  parity in the exact current bedroom.
- Eight local native regression checks cover flex-contact naming, self collision,
  scratch state isolation, proper rotations, geometry parity, base-relative
  heading, floor bounds and predicted cabinet contact.

`material_rover_view.py` is a request-stepped worker. No simulation
advances between requests. It exposes native front/wrist images, an external
Scene view, camera orbit, Cartesian arm inputs and physical finger controls.
It initializes the existing native clock controls, settles the room through
native stepping, and preserves all source room assets. It does not implement
robot grasp helpers, recording or dataset generation. The published CPU check
sampled a 1.17 s control response for 0.05 s of native simulation, including a
0.53 s camera render. These concurrent measurements do not establish real-time
operation. Hold controls to move; short-input handling and throughput remain
improvement targets.

`material_rover_release.py` checks exact implementation and receipt hashes,
the parent material release, source robot, current room and composed native
model. The installed `bedroom-rover-current.json` enables the entry only when
those checks pass. A changed or incomplete release does not select an older
robot or room implementation. The manual room remains separately qualified.

`scripts/serve-material-rover-candidate.py` starts a separate qualification UI
workspace. It changes neither the published room selector nor stored user runs.
Its experimental metadata is explicit and it must not be used as a production
launcher. Browser checks use `tests/bedroom-material-rover.browser.mjs`.

No robot cloth, phone, bedding or garment grasp is qualified by these checks.
The other room fabrics remain rigid. Nominal materials and an operational
controller do not establish calibrated physical fidelity or RoboCasa parity.
