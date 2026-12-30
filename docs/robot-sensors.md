# Record synchronized robot and room sensors

## Replay a saved pickup

Run `make run` and open [the workspace](http://localhost:8766/).
Choose a card to open the synchronized 2 × 2 grid on the left. The
interactive kitchen on the right follows the same timeline and shows the
robot setup and lift result. Use **Expand** to give the recording the full
width, then **Show setup** to bring the kitchen back. On small screens
the kitchen appears below the player.

For a recording with timed steps, select a step to jump to its first sample.
In [kitchen activities](kitchen-activities.md) the height readout, kitchen
marker and camera visibility warning follow the active object. The handoff
time comes from the recorded placement. For example, a five-step rinse can
precede a two-step lid placement. A frame exactly on a completion tick
belongs to the step that just finished. The next step begins on the first
later frame.

| Replay mode | What the timeline shows |
| --- | --- |
| Demo | Room, Onboard, Front and Wrist at 1920 × 1080 and 10 Hz. This is the default when available. |
| Policy | The recorded pair shows saved 224 × 160 RGB-D observations. IDs show separate evaluation masks. |
| Compare | Each policy camera beside its presentation render at the identical simulation tick. |
| VLA | An instruction, observation and the exact command sequence up to the next sample. The final observation has no next command. |

**Room** is fixed in the kitchen. **Onboard** sits 0.75 m above the lift
plate and looks down at the worktop with a 54° vertical field of view.
In the 300 kitchen activity recordings the lens is 1.45 to 1.61 m above
the floor. The mount offset along the plate's local X axis is +0.26 m
in 210 episodes and −0.26 m in 90. The chosen mount stays fixed relative
to the torso throughout the recording. **Wrist** moves with the hand
and has a 78° vertical field of view.

For geometry, use the calibration stored with each sample in the capture
manifest. The 3 × 3 matrix `K` describes the saved image. Pixel centers
use integer coordinates. Depth is in metres along the optical axis.
The 4 × 4 matrix `camera_to_world_cv` maps points from camera coordinates
(right, down, forward) into the kitchen's world coordinates.

New pickups use the Mobile Panda’s installed **Onboard** and **Wrist** mounts
for policy RGB-D. **Front** is fixed in the room facing the worktop. Front and
Room provide context in Demo. The recorded pair also drives Compare and VLA.
Earlier episodes retain **Front** and **Wrist** as their recorded pair, with
Room and Onboard as context. Changing a review camera leaves those inputs intact.
The HD frames have their own checksums and share the policy timeline.

To choose a fixed **Front** inspection view, the renderer compares the
targets visible from each angle at the start of the recording. For example,
a closed lunch box hides the food from every angle. A clear view of the lid
still scores higher than a view blocked by a wall. For short reaches the
renderer tries Front angles at least 25 degrees from the Room view first.
A nearby angle remains available if cabinets block the other positions.

For short actions without a task-specific camera, **Room** uses the recorded
wrist poses to frame the entire reach. One fixed angle covers the motion from
start to finish, including time spent waiting at an appliance. The gallery
poster and animated preview share that angle. A longer reach keeps the wider
view so both ends remain visible.

**MP4** in each camera header downloads that view as a silent H.264 video.
The viewer uses the indexed frames for exact scrubbing. Each video is encoded
from the same frames and stored in `demo/kitchen/video/` under its episode.
These files are separate from both training archives. A recording created
with `--no-demo` has only the policy inputs.

Use the stream selector to isolate a camera, scan or telemetry panel. Scrub
to position the 3D scene at the displayed sample. Dropping back from Demo
selects the closest policy tick. Depth is in metres. The object ID view
is for evaluation. Target pixel counts help distinguish an aiming success
from an unobstructed image. A link can be too small even with zero aim error.

### What the actions mean

The Mobile Panda records 12 joint efforts at 250 Hz. Each 10 Hz image
pair precedes 25 control ticks. Inspect the [kitchen scoring rules](kitchen.md)
for the grip, height and hold requirements.

### Download or verify a recording

The default checkout workspace saves each completed run under
`runs/workspace/pickups/episodes/<id>`. **Dataset ZIP** contains the scene specification
in `source/manifest.json`, the sensors/2 manifest with calibrations, policy
observations, separate evaluation labels, motion and the replay trace.
After unpacking to a fresh directory, independently rerun the simulation
and compare the arrays using the same renderer and package versions.

```sh
./roboscenario sensors verify unpacked/source unpacked
```

**VLA ZIP** requires a passing lift and [camera coverage](vla-generation.md). It contains a
`roboscenario.vla-pairs/1` manifest, observation NPZs and command NPYs
for half-open intervals `[tick, end_tick)`. Pair inputs exclude
`previous_action`, evaluation labels and presentation renders. Keep failed
trials for analysis and separate matched starts by `start_group` when
splitting demonstrations. For [RoboPolicy training](https://github.com/RoboGoGoGo/RoboPolicy/blob/main/docs/robot-sensors.md),
unpack **Dataset ZIP** and pass `SensorRun(root / "source", root)` to
`sensor_splits`. The smaller **VLA ZIP** omits the source trials required
for this verification. Keep different control and channel shapes in
separate datasets.

## Standalone sensor recordings

Open [the recording browser](http://127.0.0.1:8766/sensors). The checkout scans
`runs/<capture>` and `runs/<group>/<capture>`. With a custom workspace,
save CLI captures under `<workspace>/sensors/`. Press **Refresh** after capture.

Choose a robot, recording and trial. Play or scrub to move all views to the
same recorded tick. Each camera can switch between its available RGB and
depth channels. Point at a pixel to read axial depth in metres. Brighter
depth pixels are closer and black denotes a missing return.

Use **Policy** to inspect the recorded sensor channels, including any
configured noise. **Demo** plays the clean RGB renders and offers a
full-screen button per camera. **Compare** pairs each rendered camera
with its recorded counterpart at the identical control tick. LiDAR and
telemetry remain available in Policy and Compare. Switching from Demo
to a lower sampling rate selects the nearest policy frame. When several
renders exist, choose one by name and resolution. The URL preserves the
recording, trial, mode and render selection.

LiDAR plots range against azimuth with sensor +X up and +Y left. Choose
an elevation or show all rings together. Point near a return to inspect
its slant range, azimuth and elevation. Missing returns are omitted. The
page also shows recorded joint, inertial, force and tactile readings.

For the CLI workflow below, start with a mobile or SCARA recording.
The recorder replays the native actions and checks source outcomes before
sampling sensors. It keeps failed attempts. Use a fresh output directory.

## Discover sensors

```sh
./roboscenario sensors list scara_pick_robot
./roboscenario sensors list tray_service_robot
./roboscenario sensors list vacuum_robot
./roboscenario sensors list floor_scrubber_robot
```

| Robot in the current collectors | Default capture |
| --- | --- |
| Relay SCARA | Wrist RGB-D |
| Tray service robot | Tray-following RGB-D and planar LiDAR |
| Vacuum and concierge | Planar LiDAR |
| Telepresence | Front RGB-D |
| Parcel delivery and floor scrubber | Left and right RGB-D and planar LiDAR |

The recorder reads typed instruments from each placed asset. Mobile trials
accept a newly named archive layout with a single robot and charging station
that pass the existing axle, charging contact, floor and clearance checks.
Multiple robots and loaded trays require authored mission assignments. A sensorless asset returns an
empty inventory. Unrecognized sensor names fail explicitly. The tray view
is an external tracking camera. The wrist and stereo mounts are virtual
designs. These profiles have no measured hardware calibration.

## Try a laser-only recording on the CPU

```sh
./roboscenario mobile collect runs/vacuum --room vacuum_apartment
./roboscenario sensors capture runs/vacuum runs/scan --control-hz 40 --select lidar
./roboscenario sensors verify runs/vacuum runs/scan
```

Ordinary mobile recordings contain untimed wheel increments. The 40 Hz
above is a declared playback rate. Loaded tray and SCARA recordings already
specify their timing. Omit `--control-hz` for those sources. Use
`--select lidar` to avoid building graphics dependencies. A Python environment
with the assets extra can run the same commands via `python -m roboscenario`.

## Capture multiple streams

Camera recording needs the asset-camera extra, Rust to build RoboGraphics,
and a graphics adapter. The launcher prepares the Python packages on demand.
Use the same software and graphics environment for verification.

```sh
./roboscenario scara collect runs/relay
./roboscenario sensors capture runs/relay runs/relay-views --room-camera
./roboscenario sensors verify runs/relay runs/relay-views

./roboscenario mobile collect runs/cafe-load --room robot_cafe --tray-hz 100
./roboscenario sensors capture runs/cafe-load runs/cafe-sensors --room-camera
./roboscenario sensors verify runs/cafe-load runs/cafe-sensors
```

For a saved mobile room supply the same `--archive path.zip` to all
three commands. For SCARA, capture and verify optionally accept a saved
single-layout copy of the relay bench via --archive. Only instrument
declarations may differ from the physical recording. Omit `--select` to
discover the active sensors separately on each robot in a mixed batch.
Use `--select left right` to limit a stereo recording to those views.
The extra room camera stays fixed and is available only when requested.

At the default 10 Hz, the six SCARA trials provide 324 synchronized samples
and the four loaded tray trials provide 176. In a local run the tray view
missed the waffle throughout. Adding the room view brought all four items
above eight pixels in at least one camera at every sample. Occlusions
depend on the setup. Check per-view visible_pixels and trial-level
frames_without_coverage. Use `--min-pixels` to change the reporting threshold.
A coverage gap measures visibility only. It does not change task scores.

## Data and timing

- `manifest.json` is written last. It records the source and archive hashes,
  mount parameters, control and observation rates, instruction, outcome,
  timestamps, camera calibration, LiDAR poses, per-frame hashes and coverage.
  Keep outcomes, poses, coverage and object identities outside learner inputs.
- `observations/` stores an NPZ per sample. RGB is uint8. Depth is axial
  metres with NaN for missing pixels. Laser ranges are metres with positive
  infinity for missing returns. SCARA also supplies joint positions and
  velocities. Each file includes previous_action from the preceding sample
  up to the current tick. For imitation, pair the current observation with
  previous_action from the next sample of that same trial. Never cross resets.
- `evaluation/` keeps aligned image instance masks and LiDAR shape indices.
  A laser miss uses −1. Use the per-trial label tables to decode IDs.
- `--rate` sets a shared sampling frequency at most the control rate.
  Samples use nearest control ticks, with both reset and terminal states.
  The last interval may be shorter. SCARA actions are six joint efforts in
  joint order (N or N m), mobile actions are left and right wheel radians.
- `verify` replays the source and regenerates every sensor channel, including
  evaluator labels. It checks arrays, metadata and hashes. Verification is
  separate from a task pass. Group matching starts by start_group before
  training, including alternate instructions, sensor suites and failures.

## Sensor models and variations

RoboAssets owns camera and scanner profiles plus attachment frames.
RoboPhysics resolves the metric pinhole pose, schedules integer ticks and
raycasts one or more horizontal rings. RoboGraphics renders matching RGB-D and
instance images. RoboScenario selects views and reconstructs each robot
and load from its native recording, with separate evaluation channels.

Default LiDAR uses 360 rays at one instant. Beam zero follows sensor +X (robot
forward), increasing counterclockwise towards sensor +Y. The model uses
oriented boxes for visible room members and recorded cargo poses, excludes
the carrier, and reports the nearest surface within 0.05–20 m. It approximates
curved objects. It does not model material reflectivity, multiple returns
or motion during a sweep.

For repeatable perturbations add these options to capture. Defaults are zero.

| Option | Meaning |
| --- | --- |
| `--seed` | Seed for mount and measurement variations, shared across matched attempts |
| `--jitter-mm` | Uniform translation bound per camera parent axis, fixed throughout each trial |
| `--inverse-k1` | Radial remapping from normalized observed coordinates to ideal coordinates by the factor 1 + k₁r², applied to RGB, depth and masks |
| `--rgb-sigma` | Gaussian standard deviation in byte units |
| `--shot-noise` | Additional RGB deviation proportional to the square root of signal |
| `--vignette` | Radial brightness falloff using the camera intrinsics |
| `--depth-sigma-per-m2` | Depth noise coefficient multiplied by squared distance in metres |
| `--depth-step-m` | Depth quantization interval in metres |
| `--edge-dropout` | Additional dropout probability beside depth jumps over 2 cm |
| `--depth-sigma-m`, `--lidar-sigma-m` | Gaussian standard deviations in metres |
| `--dropout`, `--lidar-dropout` | Probabilities of losing depth and LiDAR returns respectively |

Use the saved distortion parameter with the ideal calibration. The effects
are synthetic stress tests. They leave evaluation identities intact.
Exact replay can depend on package revisions. The launcher keeps its
previous managed environment when the dependency pins change. For historical
recordings preserve the source revision and matching environment together.

## Author an instrumented room

This example needs the assets extra and an empty destination. The stock
robot geometry is retained to keep the dock and wheel geometry compatible.

```python
from dataclasses import replace
import roboassets as ra
from roboassets.sensors import CameraMount, ImuMount, LidarMount
from roboscenario.asset_inputs import load_layout

places = []
for p in load_layout("vacuum_apartment"):
    if p.name == "vacuum_robot":
        camera = CameraMount("drive", "scanner", (0, .07, .11), (0, 1, .02),
                             (0, 0, 1), 68, width=160, height=112, on_part=True)
        laser = LidarMount("scanner", beams=90, elevations_deg=(-15, 0, 15))
        model = replace(p.asset, name="lab_rover",
                        sensors=(camera, ImuMount("scanner"), laser))
        p = replace(p, name="pilot", asset=model)
    if p.name == "vacuum_dock":
        camera = CameraMount("dock", "top", (0, 0, .5), (0, -.5, -.08),
                             (0, 0, 1), 63, width=224, height=128, on_part=True)
        p = replace(p, asset=replace(p.asset, sensors=(camera,)))
    places.append(p)
ra.save_layout("lab.zip", "lab", places)
```

Save an optional list of additional sensors in `views.json`.

```json
[
  {"instance":"@world", "kind":"rgbd", "name":"overhead", "site":"world",
   "eye_m":[1.64,-0.35,1.6], "target_m":[1.64,-0.35,0], "up":[0,1,0],
   "fovy_deg":61, "width":120, "height":96, "outputs":["rgb"]}
]
```

```sh
./roboscenario mobile collect runs/lab-raw --archive lab.zip --steps 7
./roboscenario sensors capture runs/lab-raw runs/lab-views --archive lab.zip --control-hz 40 --extra views.json
./roboscenario sensors verify runs/lab-raw runs/lab-views --archive lab.zip
```

- `sensors list` accepts a catalog name or a saved .ggg. The v7 asset
  format carries the specifications inside the assembly. An old inline asset
  without declarations has no installed sensors. Add experimental views
  with `--extra` or author a new layout. Legacy sensor captures retain their
  v1 replay conventions.
- Use `@robot` (default), a placement name, or `@world` for an external
  camera. A camera's site is a named site by default. Set `on_part` to use
  the member center or `on_link` to follow a joint pivot. IMUs and lasers
  use `part` for the member or link. Use distinct sensor names. Installed
  environment sensors are prefixed with the instance and two underscores.
  The example produces `vacuum_dock__dock`. Each view can have its own
  resolution and can select either or both of rgb and depth_m.
- Multi-ring range and label arrays have shape (elevations, beams) in
  increasing elevation order, positive toward sensor +Z. One ring retains
  the original vector shape. In v2, lidar_shapes is keyed by sensor.
- IMUs report specific force in m/s² and angular velocity in rad/s in
  sensor axes. They use backward differences at the native rate, gravity
  of 9.81 m/s², and a stationary reset. A wheel replay can have large
  acceleration spikes when velocity jumps.
- Force and tactile instruments require matching solver probes. For the
  SCARA bench, try `[{"kind":"force","part":"left_pad","name":"left"},
  {"kind":"tactile","part":"left_pad","name":"pad"},
  {"kind":"imu","part":"quill","on_link":true}]` as the extra list.
  left_force_n is the contact force vector on the pad in its local axes.
  pad_normal_n is compressive force in newtons per probe, ordered by
  negative then positive Y, with negative then positive Z within each row.
  Both sample the last physics tick. No contact is reported at reset.
  These are ideal solver signals. They do not reproduce a hardware sensor's
  bandwidth, saturation, bias drift or compliance.

## Replay another joint tree

A joint program supplies named commands and an independently checked terminal
joint target. Use it to exercise a new assembly before writing a task-specific
controller. Save the neutral instrumented model in a layout archive. Supply
its RoboAssets robot/1 description in the program when the joint tree is
custom. A catalog model can omit the tree if its geometry matches.

```python
import json
from dataclasses import replace
from pathlib import Path
import roboassets as ra
from roboassets.robots import load_robot
from roboassets.sensors import CameraMount, ImuMount

arm = load_robot("six_axis_robot")
camera = CameraMount("side", "waist", (.1, .1, .1), (0, 0, 0),
                     (0, 0, 1), 68, width=128, height=80, on_link=True)
model = replace(arm.asset, name="lab_arm",
                sensors=(ImuMount("waist", on_link=True), camera))
arm = replace(arm, asset=model,
              joints=(replace(arm.joints[0], effort=15), *arm.joints[1:]))
ra.save_layout("fixture.zip", "lab", [
    ra.Place("unit", model, (0, 0, 1)), ra.Place("table", ra.load("table"))
])
program = {
    "format": "roboscenario.joint-program/1",
    "layout": "lab", "instance": "unit", "tree": arm.description(),
    "control_hz": 250, "action": "joint_effort",
    "attempts": [
        {"joint": "waist", "target": .047, "tolerance": .01,
         "commands": [{"waist": effort}] * 20}
        for effort in (12, 0)
    ],
}
raw = Path("runs/arm-program")
raw.mkdir(parents=True)
(raw / "manifest.json").write_text(json.dumps(program))
```

```sh
./roboscenario sensors capture runs/arm-program runs/arm-views --archive fixture.zip --rate 50
./roboscenario sensors verify runs/arm-program runs/arm-views --archive fixture.zip
```

With joint_effort, RoboPhysics resets each attempt and integrates bounded
efforts in newtons or newton metres for a fixed-base, open-chain arm with
link probes. A custom assembly uses the native member primitives and link
inertia estimates unless explicit inertias are supplied. The second attempt
above checks that a missed joint target remains a failure.

With joint_position, commands prescribe joint positions in metres or
radians on a RoboAssets tree. The base and room stay fixed and velocities
use backward differences. This mode exercises articulated sensors on bodies
such as a robot dog without simulating foot contacts or locomotion.
Unspecified commands are zero in either mode. The score tests final joint
error only. Use the task collectors for docking and transfer outcomes.

For a PyTorch dataset, RoboPolicy's `robopolicy.sensor_data.sensor_splits`
replays the source, groups matched starts and returns successful pre-action
observations paired with the following control chunks. See RoboPolicy's
`docs/robot-sensors.md` for channel selection and masking.

## Diagnose a hidden payload

In the delivery warehouse, the lid hides the parcel from the external
and front views. To check the payload, add a virtual downward-facing
camera on the underside of the moving cover. This is an experimental
view. Exclude it from a deployed policy unless the robot has that input.

```sh
./roboscenario mobile collect runs/parcel --room delivery_warehouse --robot parcel_delivery_robot --steps 10
./roboscenario sensors capture runs/parcel runs/outside --control-hz 50 --room-camera
./roboscenario sensors capture runs/parcel runs/inside --control-hz 50 --room-camera --extra examples/parcel-lid.json
./roboscenario sensors verify runs/parcel runs/inside
```

Compare frames_without_coverage for large_parcel across the same attempts.
In a local GPU run, all 12 samples missed the parcel with the exterior
cameras. The additional view brought every sample above the default
threshold. Wheel commands, positions and task results were unchanged.

## Policy and presentation resolutions

New camera captures default to **Policy**. They use the training renderer
at the installed lens sizes and 10 Hz unless overridden. Use a shared
RoboPolicy input specification to override individual cameras. Each entry
is a width and height. A per-camera setting takes precedence over
`--policy-size WIDTHxHEIGHT`. Changing aspect ratio keeps the vertical
field of view and changes horizontal coverage. The frame calibration
records the actual intrinsics. Mount records retain the hardware specs.

```sh
./roboscenario scara collect runs/relay-source --goal left-right
echo '{"wrist":[160,100],"room":[320,200]}' > runs/lenses.json
./roboscenario sensors capture runs/relay-source runs/relay-training \
  --room-camera --rate 10 --policy-sizes runs/lenses.json --profile compare
./roboscenario sensors verify runs/relay-source runs/relay-training
./roboscenario sensors render runs/relay-training --name uhd --trial 0 \
  --views wrist --demo-rate 60 --demo-size 3840x2160 --samples 4
```

Both `--profile demo` and `--profile compare` add a separate clean studio
RGB track and select the initial replay mode. The default is 1920×1080
at 30 Hz with two spatial samples per pixel. Use `--samples 1` to disable
antialiasing or 4 for a denser grid. Select views and trials for large
renders. PNG files can take considerably more space than observations.

Every new camera capture saves the scene, lighting, mesh transforms and
calibrated camera poses at every native control tick in `trajectory/`.
The render command reads only that capture. It never steps the solver or
modifies the policy arrays, evaluation labels, effects, actions or outcomes.
It snaps requests to control ticks, caps rates at the control frequency
and includes all policy ticks for exact comparisons. A fresh name keeps
earlier renders available.

For a LiDAR-only or IMU-only trial, Demo and Compare use an external
overview camera. The viewer labels it as a presentation view. No images
are added to policy observations. The default Policy capture with
`--select lidar` remains CPU-only. Requesting Demo or Compare requires
the graphics installation.

### Add Demo and Compare to an existing recording

Older recordings and CPU-only trials can recover motion from the original
source. Use the same layout archive with `--archive` if the capture used one.

```sh
./roboscenario sensors prepare runs/original-trials runs/existing-capture
./roboscenario sensors render runs/existing-capture
```

Prepare replays the source once, checks the recording and layout digests,
control intervals, outcomes, observation and evaluation checksums and
camera poses, then adds a separate `motion/` directory. Existing policy
files and their manifest stay unchanged. Render uses the saved motion,
including for failed trials. Refresh Sensor replay after rendering.
For a mixed capture the viewer chooses the recorded cameras or the
external overview independently per trial. To limit rendering to a named
camera on a particular robot, combine `--views` with `--trial`.

Verification regenerates the policy arrays and any trajectory included
in the original capture manifest. It does not re-render presentation images
or rebuild recovered motion. Each presentation manifest binds the images to the capture by
SHA-256. Demo images are excluded from policy verification and training.
