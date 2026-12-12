# RoboScenario

Build simulated robot tasks, vary the scene and record scripted demonstrations.
RoboScenario works with [RoboGoGoGo](https://github.com/RoboGoGoGo/RoboGoGoGo)
for simulation and replay, and [RoboPolicy](https://github.com/RoboGoGoGo/RoboPolicy)
for datasets and training.

## Start

From the parent workspace:

```sh
make roboscenario/run
```

Or from a standalone checkout:

```sh
git clone https://github.com/RoboGoGoGo/RoboScenario.git
cd RoboScenario
make run
```

The app opens at **http://localhost:8766/**. The launcher needs Python 3.11 or
3.12, or `uv`; first setup downloads dependencies. Workcell simulations are
prepared on first use. The current household rooms need the workstation's
prepared assets and runtimes; see the [setup status](docs/household-development-checkpoint.md).

```sh
make run PORT=8767                 # Use another port
make run ARGS="--no-browser"       # Start without opening a browser
make stop                         # Stop the background server
make foreground                   # Run with logs in this terminal
make setup                        # Install app dependencies
```

After backend changes, stop and restart the app. Runs are stored in
`runs/workspace/`; the server log is `runs/workspace/server-8766.log`.
Linux with EGL is tested. Use `MUJOCO_GL=osmesa` if your system has OSMesa.

The living room, bedroom and laundry now default to [server-rendered views](docs/server-room-rendering.md).
The server runs physics and draws the native camera images; the browser displays
JPEG frames and sends controls, without downloading the 3D room bundle. Each worker tests NVIDIA EGL and falls back to CPU if the probe fails.
Both use native MuJoCo shading. The detailed Three.js PBR presentation remains
available with `ROBOSCENARIO_ROOM_RENDERER=browser make run` after stopping the app.

## Explore rooms

Select an object in **Assets** to find it in the scene. Start live view to move
objects or use doors, drawers and switches.

In the living room, bedroom and laundry, drag to orbit, scroll or pinch to zoom,
and right-drag or use two fingers to pan. **Reset view** restores the starting angle.
Use **Assets** for object actions, focus and inspection in the server view.
The browser PBR view also supports right-click, touch-and-hold and **Shift+F10** menus.

| Room | What to try | Guide |
| --- | --- | --- |
| Kitchen · Cedar & Sage | Open the fridge and cupboards; check object placement and door clearance | [Kitchen](docs/kitchen-suites.md) |
| Laundry · Linen & Clay | Open appliances, sort supplies and move items to the basket | [Laundry](docs/laundry-room.md) |
| Living room · Oak & Ember | Put toys away, explore storage and drive the rover | [Living room](docs/living-room.md) |
| Bedroom · Willow & Linen | Open furniture, handle the wardrobe linen and move the phone with its flexible lead | [Bedroom](docs/bedroom-native-materials.md) |

**Material physics** has separate cloth, cord, liquid and soft-toy experiments.
Their support and performance limits are in the [material guide](docs/material-physics.md).
For detailed reset images, use the [daylight render command](docs/room-lighting.md).

The living room, bedroom and laundry also share a [calibrated observation path](docs/room-observations.md)
for synchronized RGB, depth, normals, object labels and point clouds. Run
`make room-observations ARGS="--samples 32 --denoise"` in the prepared checkout.
The exported inspector opens offline; **Inspect room cameras** on the home page
opens the current prepared three-room bundle after the app is restarted.

The same three rooms have a [RGB-D reconstruction and localization path](docs/room-reconstruction.md):
fused metric surfaces, approximate collision geometry, image-only camera poses,
and separately checked native robot candidates. `make room-reconstructions`
captures and checks the whole family in the prepared checkout. **Inspect
reconstructed rooms** opens the prepared evidence after an app restart. These
controlled simulation checks do not establish real-room transfer or learned
policy competence.

## Record demonstrations

Open **Workcell** under **Experimental lab**.

1. Choose a robot and task, or build a sequence in **Task composer**.
2. Place objects and destinations, then add `reach`, `pick`, `place` or `push` steps.
3. Set scene variation and select **Preview environment**.
4. Select **Generate episodes**, then review the results in **Runs**.
5. Use **Inspect recordings** or **Export dataset ZIP** to open the data in RoboGoGoGo.

Available programs include Panda pick-and-place, a two-Panda pot lift, and
ManiSkill pick, stack and push tasks. The [composer guide](docs/task-composer.md)
covers supported objects, sequence limits and examples.

Controllers use simulator state to produce demonstrations. Attempts can fail;
recordings include outcomes and errors. Export requires an error-free completed
run and at least one success in each training and validation split. Recording
defaults to lossless 256 × 256 RGB at 20 Hz, with resolution up to 512 × 512.

To generate from the command line:

```sh
./roboscenario describe
./roboscenario generate --config examples/workcell.json --output runs/my-batch --report
./roboscenario inspect runs/my-batch
```

Choose a new output directory for each run. **Save scenario JSON** stores the
scene and its component versions; **Save program JSON** stores a composed task.
See [world authoring](docs/world-authoring.md) and
[components and providers](docs/platform-models.md) for custom scenarios.

## Development

The app uses bundled HTML, CSS and JavaScript. No frontend build is required.

```sh
make setup
.venv-launcher/bin/python -m pip install -e ".[dev]"
make test lint
```

Simulation and material tests use separate runtime profiles; see
[local validation](docs/validation.md). Existing experiments and failure records
stay in `runs/`. Keep datasets and generated caches out of Git.

## Details and licenses

- [Scene and asset packs](docs/native-scene-packs.md)
- [Robot tasks and results](docs/robot-household-tasks.md)
- [Asset sources](docs/asset-integrations.md) and [NOTICE](NOTICE)
- [ManiSkill teachers](docs/maniskill-teachers.md)
- [Scene-system design proposal](docs/scene-system-redesign.md)
- [Research review](docs/review.md)

Code and documentation use Apache-2.0. Third-party assets and frameworks retain
their own licenses.
