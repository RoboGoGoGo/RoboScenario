# RoboScenario

Our mission is to turn unfamiliar real-world environments into executable,
measurable robot tasks and progressively harder variations. The goal is to
use observed failures to decide what a robot should practice next.

Read the [mission and laundry example](MISSION.md) and the
[implementation plan](docs/roadmap.md) for the proposed workflow and how we
will measure it.

## Generate robot tasks

### Run shared RoboPhysics scenes

The base package depends only on RoboPhysics, which installs NumPy.
Use Python 3.12 and Git to install the pinned revision over HTTPS. Run
the collector independently from RoboGoGoGo.

```sh
python -m pip install -e .
python -m roboscenario physics collect runs/push --worlds 16 --camera-lane 1
python -m roboscenario physics replay runs/push
```

The [shared scene guide](docs/physics.md) covers RoboGoGoGo task JSON,
supplied actions, synchronized RGB, depth and instance masks, and CUDA
execution. The general collector and the Panda collectors use the same
RoboPhysics revision. Install `'.[app]'` for the optional browser and
RoboGoGoGo integrations.

### Collect and replay mug transfers

Use the local LIBERO `turbosquid_objects` directory. The collector reads
the collision OBJ files for porcelain, red coffee and white/yellow mugs.
The CPU renderer uses these same meshes and colors each payload red.

```sh
python -m pip install -e '.[panda]'
python -m roboscenario.panda_mug path/to/turbosquid_objects runs/mugs --train 1 --test 1 --workers 4
python -m roboscenario.panda_mug path/to/turbosquid_objects runs/mugs --train 1 --test 1 --workers 4 --verify
```

Counts are per mesh. Each draw varies position, mass and friction.
Four attempts start from identical joint, object and sensor states.
The teacher uses annotated rim or handle grasp points. A weak grip
repeats the rim approach. A separate instruction asks the arm to stay
still. Only the robot actuators can move the payload. The transfer
requires a sustained lift, contact with both fingers, a 90 mm move
along positive Y, less than 20 mm placement error, limited tilt and
a stable upright release. Archives retain failures and controls.
Use only the declared learner input channels for inference.

With seed 12000 and the counts above, the rim transfers and holds
each succeeded on six layouts. The handle and weak attempts all
failed. Repeating at 1000 Hz in a fresh directory preserved the
24 verdicts. Rim placement error changed by up to 1.28 mm. Handle
failures were sensitive to timestep, with differences up to 83.1 mm.
These are simulated outcomes for known geometry and scripted commands.

### Collect and replay drawer interactions

Use Python 3.12 and a local LIBERO white cabinet asset. The collector
imports the top drawer only. The surrounding cabinet is omitted. Each
layout varies the drawer pose and travel remaining before closure.

```sh
python -m pip install -e '.[panda]'
python -m roboscenario.panda_drawer path/to/white_cabinet.xml runs/drawers --workers 4
python -m roboscenario.panda_drawer path/to/white_cabinet.xml runs/drawers --workers 4 --verify
```

Each start produces three independent episodes. A teacher uses the
fixture origin and initial tool position to push and withdraw. The
other attempts hold still or push beyond the intended position.
The drawer moves through physical contact alone. The score checks
travel, final position, release, payload disturbance and peak 40 ms
mean contact load. The 25 N selection threshold is specific to this
simulation. It has no hardware safety interpretation.

The manifest declares the learner channels and reserved split. Keep
control episodes, failures and errors separate from positive training
examples. Replay checks initial states, archive hashes, sensor frames,
controls, joint states, loads and verdicts. Use a fresh output directory
and `--hz 1000` to check timestep sensitivity.

### Collect matched Panda transfers

Use Python 3.12. RoboPhysics provides the built-in arm, CPU dynamics and
camera. This path requires no GPU, display or external simulator.

```sh
python -m pip install -e '.[panda]'
roboscenario panda collect runs/transfers --train 8 --test 3 --seed 42
roboscenario panda audit runs/transfers --replay
```

Each layout samples the package position, width, mass, friction and two
destinations. The target colors exchange sides on alternating seeds.
The camera excludes simulator tracking markers. The robot starts above
the table with open fingers. It executes
two separate placements, a keep-still command and a weak-grip control from
the same recorded initial state. Markers indicate drop zones. Each trial gets its own
verdict from the observed lift, contacts, release and settled pose. A teacher
uses privileged start and goal geometry to issue Cartesian targets and
closing forces. Contact dynamics determine whether the transfer succeeds.

The collector writes `manifest.json` before execution and updates it after
each attempt. Use the same command with `--resume` to recover interrupted
work. The audit checks file hashes, timing, matched physical and camera
starts, physical splits and verdicts. Replay also compares every recorded
state and effort with a fresh dynamics run. For native recordings it
regenerates every RGB, axial depth and instance image and requires an
exact match. Legacy RGB-only datasets retain dynamics replay. Start a
new directory to collect with the native camera.
Use `--replay --replay-workers 4` to split the verified archives across
four independent CPU processes. Each worker runs complete trajectories
and checks every channel. Set `OPENBLAS_NUM_THREADS=1` to avoid
competing linear algebra thread pools.

To parallelize collection, use `--workers 4`. Each worker owns its robot
state and camera. Workers write separate archives and the parent
updates the manifest in schedule order. The default is one worker. Worker counts can
change on resume. The audit requires identical initial RGB and physical
state hashes across all commands for each layout.

Use `--compliant-pads` during collection for a per-contact normal spring
of 40,000 N/m and damping of 20 N s/m. The manifest stores both values in
`pad_compliance`. Audits and policy rollouts read them from the manifest.
Specify the same option when resuming. Omitting it keeps rigid contact.
These values model pad deformation and require physical calibration.
Use `--finite-pads` instead to combine the same springs with 2 mm radius
friction disks at each probe. Sliding and twist share one friction bound.
The manifest records the radius and prevents mixing contact models on resume.

Use `--link-collisions` to include arm, wrist and finger housing contacts
and a finite workbench. Each frame records `link_loads` with 17 rows in
model order and four normal load channels in N for payloads, fixtures,
the plane and self contact. The bench has instance ID 1000. The score
rejects 0.05 N or more of unintended structural, non-pad or self load in
any control interval. The audit binds these settings and checks replay.

Each NPZ contains 93 RGB, depth, instance and robot observations aligned with 92
actions at 25 Hz. Each action drives 20 solver steps at 500 Hz by default.
Use `--physics-hz 1000` or `--physics-hz 2000` for 40 or 80 steps per
action. The manifest binds the timestep and substep count to the dataset.
Replay uses the recorded rate. `effort` contains the nine applied joint
commands at each substep. Only successful, non-control training
episodes qualify for imitation. The manifest records camera intrinsics
and pose. Depth is float32 in metres along the optical axis. Instance IDs
are uint16 with 1 for table, 2 and 3 for blue and orange, 10 and 11 for
red and green, and 100 plus the link index for robot surfaces. Zero is
background in both channels. Keep labels, `object`, `rotation`, `velocity`,
`angular_momentum`, contact forces and privileged scene metadata out of
learner inputs. Retain test layouts for fresh evaluation.

For object selection, add `--two-packages` to `collect` and use a fresh
directory. Each group of four seeds covers both orders of the red and
green packages and both orders of the blue and orange targets. Each start
has four transfers, keep-still and a weak red-to-blue grip. Both packages
are dynamic. An otherwise successful transfer fails if the other package
moves 1 mm, rotates 2 degrees or receives 0.05 N of pad or package contact
averaged over any control interval. The same limits apply to both packages
for keep-still. Motion is measured at 25 Hz.

The additional `body_*` arrays contain privileged traces for red at index
zero and green at index one. Force channels are left finger, right finger,
table and other package. The original single-object fields describe red.
The audit checks both objects and replays their trajectories with `--replay`.

### Build a curriculum

[Build and score a curriculum](docs/curriculum.md) from a USD Physics scene.
The offline workflow generates candidate transfers and joint motions, records
rejected bindings and proposes new variations from development failures.

For a regression check, replay the same task IDs and seeds with both policy
versions. Record simulator errors explicitly. The report rejects comparisons
with different observed case sets. Check the schedule separately for trials
missing from every version. Keep held-out rooms outside curriculum selection.

## Current implementation

The checkout targets NVIDIA Isaac Sim 6.0.1. One server process opens
a USD room and streams the Isaac viewport over WebRTC. Choose the living room,
bedroom or laundry, each with or without the mobile manipulator.

## Start on the GPU server

For Linux x86-64 servers with limited system disk space, use NVIDIA’s
[standalone release](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/download.html).
After accepting the [NVIDIA terms](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/common/NVIDIA_Omniverse_License_Agreement.html),
run from the parent repository:

```sh
ISAAC_RUNTIME=standalone ACCEPT_EULA=Y make roboscenario/foreground
```

This downloads the official ZIP into `~/.local/share/roboscenario`, verifies
NVIDIA’s published checksum, extracts it there and starts WebRTC streaming.
Rerun to resume an interrupted download. Ctrl+C stops the foreground process.
For a background service, export `ISAAC_RUNTIME=standalone` and use
`make roboscenario/run` and `make roboscenario/stop` with a user systemd session.
Use `ISAAC_HOME` for an existing installation. Keep streaming ports private.
The standalone launcher advertises the configured IP to WebRTC. Configure the
host firewall separately to restrict incoming connections.

### Docker option

For Ubuntu hosts using Docker with native CDI, run `bash isaac/setup-gpu.sh`
from this module if the NVIDIA Container Toolkit is missing. This uses sudo
for package installation and CDI refresh. It tests the cached image without
downloading another image or restarting Docker.

The default Docker mode requires space on the container storage volume and
NVIDIA Container Toolkit. From the module directory, review the
[NVIDIA terms](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/common/NVIDIA_Omniverse_License_Agreement.html)
and [container instructions](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/install_container.html).
Only set `ACCEPT_EULA=Y` if you accept those terms.

```sh
make setup
make check
ACCEPT_EULA=Y make run ROOM=living-room
docker logs -f roboscenario-isaac
```

Docker background launches also start the [NVIDIA web viewer](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/install_container.html).
Open http://127.0.0.1:8766 in Chrome or Edge on the server. The first launch
builds a separate viewer image from NVIDIA’s versioned Dockerfile and requires
internet access. With Isaac already running, use `make web` in this module to
attach the viewer. Use `make web-stop` to stop only the viewer or `WEB=0`
to skip it on launch. The viewer uses the same IP as the Isaac container.
For another computer, launch Isaac with `ISAAC_STREAM_IP` set to the server's
trusted LAN IPv4 address and use the printed URL. Keep HTTP and streaming
ports private. The browser shows the Isaac viewport and its room controls.

For an offline preview with the archived render folders present, run
`python3 isaac/preview.py` and open `runs/room-preview.html` locally.

Alternatively, connect the [Isaac Sim WebRTC client](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/manual_livestream_clients.html)
to 127.0.0.1 on the server. For a client on a trusted LAN, pass
`ISAAC_STREAM_IP=<server-LAN-address>` to `make run`. Isaac uses Docker host networking for WebRTC.
The advertised IP does not restrict listening interfaces. Limit TCP 49100 and
UDP 47998 to trusted clients with the host firewall. The viewer publishes HTTP
on the advertised address. Forwarding only port 8766 over SSH or VS Code
loads the page but leaves the signaling and media connections unavailable.
Use a trusted LAN or VPN and open only one viewer tab. After upgrading from
bridge networking, recreate the containers with `make stop` followed by
`ACCEPT_EULA=Y make run`. The launcher waits up to five minutes for a startup
message before launching the viewer. For a longer first load, check
`docker logs -f roboscenario-isaac` and retry `make web` once loaded.
Use `make foreground` for attached logs and `make stop` to stop the container.
Stop the archived app first if it still occupies port 8766.

Choose a room in the RoboScenario panel, select a camera, then use the joint
sliders. Targets are relative to the saved pose. Use `ROOM=bedroom-robot` or
`ROOM=laundry-robot` to start in those rooms with the rover.

## Migration status

The six local stages in `runs/isaac/` passed OpenUSD 26.8 checks for source
identity, geometry transforms, camera positions, physics descriptors, joint
alignment, mesh indices and asset references. Isaac Sim startup, rendering,
streaming, collisions, manipulation and performance still need a GPU host test.
The launcher requests GPU PhysX. No other simulator runs alongside it.

Cloth and the phone cord retain their initial visual shapes only. Rigid contacts
use USD shapes and convex hulls. Materials, lighting and drives are approximations.
Appliance interlocks, powered drums, autonomous robot controllers and the old
object action menus have not been ported. Do not use these stages as equivalent
research fixtures without testing them.

## Assets and recovery

The generated USD stages and textures stay outside Git. Copy the whole
`runs/isaac/` directory when moving the checkout. On the prepared source
workstation, `make isaac-build` regenerates the stages with the existing
MuJoCo environments and assets once. `make isaac-validate` reruns the offline
checks against the local snapshots. Neither builder is needed to stream rooms.

The prior source is tagged `archive/2026-12-12/pre-isaac-sim`. To see its
instructions, run `git show archive/2026-12-12/pre-isaac-sim:README.md`.
During migration, `make stop` checks the previous managed server on port 8766
first. A verified previous server can be stopped without Docker. If it is
already gone, the command checks this checkout’s Isaac container. Existing recordings, batch commands
and source assets remain available for reproducibility.

## Details and licenses

- [Scene and asset packs](docs/native-scene-packs.md)
- [Robot tasks and results](docs/robot-household-tasks.md)
- [Asset sources](docs/asset-integrations.md) and [NOTICE](NOTICE)
- [ManiSkill teachers](docs/maniskill-teachers.md)
- [Scene-system design proposal](docs/scene-system-redesign.md)
- [Research review](docs/review.md)

Code and documentation use Apache-2.0. Third-party assets and frameworks retain
their own licenses.
