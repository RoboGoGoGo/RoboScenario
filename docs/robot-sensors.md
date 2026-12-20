# Record a robot's cameras and LiDAR

Start with an existing mobile or SCARA recording. The recorder replays
all native actions and checks the source outcomes before sampling the
sensors. It keeps failed attempts, including the short docking and weak
grip controls. Always use a fresh output directory.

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

RoboAssets can describe mounts on additional robots. Recording requires a
source adapter for their controls and motion. A sensorless asset returns an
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
three commands. SCARA uses the built-in relay bench. Omit `--select` to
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
  separate from a task pass. These files need an adapter and an explicit
  held-out split before use with a portable policy dataset loader.

## Sensor models and variations

RoboAssets owns camera and scanner profiles plus attachment frames.
RoboPhysics resolves the metric pinhole pose, schedules integer ticks and
raycasts a horizontal scan. RoboGraphics renders matching RGB-D and
instance images. RoboScenario selects views and reconstructs each robot
and load from its native recording, with separate evaluation channels.

LiDAR uses 360 rays at one instant. Beam zero follows sensor +X (robot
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
| `--depth-sigma-m`, `--lidar-sigma-m` | Gaussian standard deviations in metres |
| `--dropout`, `--lidar-dropout` | Probabilities of losing depth and LiDAR returns respectively |

Use the saved distortion parameter with the ideal calibration. The effects
are synthetic stress tests. They leave evaluation identities intact.
Exact replay can depend on package revisions. The launcher keeps its
previous managed environment when the dependency pins change. For historical
recordings preserve the source revision and matching environment together.
