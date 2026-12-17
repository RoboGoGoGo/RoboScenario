# Shared RoboPhysics scenes

Use Python 3.12 and Git in a RoboScenario checkout. The sole required
runtime dependency is RoboPhysics. It supplies NumPy, task configuration,
sensor and camera definitions, control bounds and the examples. Standalone
collection and replay work without the workbench, SDK or a display.
The older `physics` extra is accepted for compatibility.

```sh
python -m pip install -e .
python -m roboscenario physics collect runs/push --example push --worlds 16 --camera-lane 1
python -m roboscenario physics replay runs/push
```

Use `--example door`, `--example drawer` or `--example gripper` to switch to
a contact task. Use fresh output directories. The collector leaves any existing recording
untouched. It records failures as well as successes. `final_successes` counts
lanes inside the target tolerance at the last recorded interval. When a
scene has no evaluator this value is null.

## Use one configuration in both applications

If you have RoboGoGoGo in another environment, export the task there and
pass its JSON file to this collector. To use both commands in one environment,
install both base packages. The optional `python -m pip install -e '.[app]'`
adds the workbench, web interface and SDK for legacy integrations.

```sh
robogogogo physics example station station.json
python -m robogogogo integrations check-environment --config station.json --output runs/check --steps 8
robogogogo physics replay runs/check/episode.zip
python -m roboscenario physics collect runs/station --config station.json --worlds 64 --steps 12 --camera-lane 1
python -m roboscenario physics replay runs/station
```

Edit the exported JSON to change the scene, control rate, camera views or
sensor target. The [scene specification](https://github.com/RoboGoGoGo/RoboPhysics/blob/c10d4e3b5346e1987b6cb0596111ee5219a8a290/docs/tasks.md)
covers the powered tap and user-defined assemblies with a bounded URDF robot,
spherical contacts, named objects, friction and joint controls. RoboGoGoGo
records one episode with RGB and sensor observations in a workbench ZIP.
RoboScenario records a batch in a directory. Use the matching replay command
for each format.

## CUDA and supplied controls

```sh
python -m pip install -e '.[physics-cuda]'
python -m roboscenario physics collect runs/gpu --device cuda --worlds 512 --camera-lane 1
python -m roboscenario physics replay runs/gpu
```

Each lane uses the same physical model. Lane 0 applies zero clipped to the
action bounds. Lane 1 applies 30% of the upper bounds clipped to the allowed
range. Other lanes draw independent uniform actions held for five control
steps from the configured seed. These commands exercise the simulation.
They do not estimate a trained policy's performance.

Supply `--actions commands.npy` to replace the baselines, with a real numeric
array shaped `(steps, worlds, controls)`. Specify matching `--steps` and
`--worlds`. For example, generate two different pushes for 12 intervals.

```sh
python -c 'import numpy as np; np.save("commands.npy", np.tile([[[0.0], [2.0]]], (12, 1, 1)))'
python -m roboscenario physics collect runs/commands --example push --worlds 2 --steps 12 --actions commands.npy --camera-lane 1
python -m roboscenario physics replay runs/commands
```

For online control, use `robophysics.tasks.TaskBatch` directly with
`config["kwargs"]["scene"]` and `control_hz=config["control_hz"]`. CUDA
observations and rewards stay on device until requested by the caller.
The offline collector transfers and buffers all recorded samples on the
host. Use `--no-images` for numeric-only trials. The CPU renderer captures
one selected lane for all configured views. The default camera lane is 0.

## Inspect a recording

New recordings use `roboscenario.physics/2`. Replay also accepts version 1
recordings from RoboGoGoGo 0.27.0 and RoboPhysics 0.2.0 with the same
simulator settings and matching numerical and image data.

The completion file `manifest.json` holds the task and environment contract,
camera order, instance IDs, simulation versions, scene and model IDs, device,
seed, lane count, action source, outcomes and a SHA-256 of `trajectory.npz`.

| Array | Shape and meaning |
| --- | --- |
| timestamp | T+1 times in seconds, beginning at reset |
| state | T+1 × N × S sensor values in the declared state order |
| action | T × N × A applied controls, aligned with the transition to the next sample |
| reward | T × N negative absolute target errors, zero without a goal |
| success | T × N booleans when a goal is defined |
| camera_0_rgb | T+1 × H × W × 3 RGB bytes from the selected lane |
| camera_0_depth | T+1 × H × W optical depth in metres |
| camera_0_instance | T+1 × H × W integer labels with background 0 |

Camera indices follow the task camera list. Use `np.load(path, allow_pickle=False)`.
Replay verifies the hash, rebuilds the batch and regenerates all measurements,
frames, actions and scores. Supplied actions come from the recording. Exact
comparison requires the original software and device settings. A local hash
detects file changes and does not establish authenticity.

In local checks, a 512-world push run replayed exactly on an RTX A6000.
Across 64 stations at 12 control intervals, CPU and CUDA agreed on all
success flags and all recorded images from lane 1. Peak absolute sensor
difference was below 1e-11 in the respective channel units. These results
cover the example scenes and settings only.
