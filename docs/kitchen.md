# Collect six-axis countertop demonstrations

Ask the same robot to move the red carton or the green one, or to leave both
alone. Check the grasp through contact and watch where the carton settles.
The countertop uses a RoboAssets six-axis arm with parallel jaws, a table
and simple box fixtures in RoboPhysics. Run this suite from the checkout
CLI. It has its own inventory, separate from the browser scene catalog.

## Record and check one attempt

Use fresh output paths. The launcher prepares the assets environment for
physics and the camera environment for RGB-D.

~~~sh
./roboscenario kitchen tasks
./roboscenario kitchen collect runs/store --task store --item red --seed 21
./roboscenario kitchen replay runs/store
./roboscenario kitchen capture runs/store runs/store-views
./roboscenario sensors verify runs/store runs/store-views
~~~

Collection and physics replay use a CPU. Rendering needs
RoboGraphics and a Vulkan adapter on Linux. Replay in the same package and
renderer environment. Keep the source directory alongside its sensors.
Each outcome includes the observed event ticks and any failure reason.

| Task | What to look for |
| --- | --- |
| lift | Both fingers support the requested carton at least 80 mm above its start through the final 100 ms |
| place | Release onto the yellow mat |
| pack, unpack | Put a carton in the blue bin or take one out and place it on the mat |
| stow, retrieve | Start with the top drawer open and transfer in or out |
| open, close | Move the drawer by contacting its projecting pull with one finger |
| cabinet | Sweep the hinged panel open using its knob |
| press | Push the sliding appliance key to its travel limit |
| store | Open, lift, deposit, close and retain the requested carton inside |
| sort | Put the requested carton in the bin, then the other in the open drawer |
| return | Deposit in the bin, grasp again and return to the starting position |
| hold | Keep the arm, cartons and drawer still |

Store, sort and return run in one simulation each without intermediate
resets. The scorer reads the trajectory independently of the teacher's
waypoints. Transfers require sustained two-jaw support, release, upright
settling, support from the environment and a final position within 18 mm
horizontally and 2 mm vertically of the intended center. Except in sort,
the other carton must stay within 3 mm and avoid jaw contact. Fixture tasks
require fingertip contact and at least 95% travel toward the goal. Closing
alone cannot pass store. The last 25 samples cover 100 ms.

## Compare commands and controls

~~~sh
./roboscenario kitchen collect runs/red --seed 7 --task pack --item red
./roboscenario kitchen collect runs/green --seed 7 --task pack --item green
./roboscenario kitchen collect runs/still --seed 7 --task hold
./roboscenario kitchen collect runs/weak --seed 7 --task pack --control weak
./roboscenario kitchen collect runs/no-push --seed 7 --task open --control stationary
~~~

Compare the complete initial state in the manifests. A seed can yield
different starts across tasks, for instance when a carton starts inside
a bin. The teacher uses known coordinates, inverse kinematics, a smooth
joint trajectory, the mass matrix and bias terms. It closes at up to 3 N
per jaw. The weak control uses 0.05 N. The stationary control maintains
the initial joint pose. For a custom attempt use --efforts with an NPY
array shaped (steps, 8) matching the task's control budget. Each step is
4 ms. The six rotary axes use N m and the two jaw slides use N.

## Collect a split dataset

~~~sh
./roboscenario kitchen batch runs/kitchen-01 --first-seed 41000 --train 3 --validation 1 --test 1 --workers 4
./roboscenario kitchen export runs/kitchen-01 runs/kitchen-pairs
~~~

The counts specify layout seeds. The batch writes plan.json before
collection. Each seed belongs to one split. Green stow and green store
are reserved for test. Vary the carton positions, widths, masses and
fixture positions by changing seeds. Inspect color order in every split
because a few seeds can accidentally put one color always on the same side.
The five-seed example exercises the pipeline. Use additional independent
starts to estimate success rates.

Repeat the same batch command after interruption. It checks existing
attempts, runs missing ones and refuses a changed plan. A completed
physical failure remains in its source folder. A simulation or integrity
error blocks export. Inspect index.json and any incomplete .trial-
directories before retrying. Only successful teacher episodes receive
front and wrist cameras and enter the portable dataset. Report holds
separately from manipulation. The batch checks start hashes and scene
groups across splits. Keep the original plan, index and recordings for audit.

Training inputs are the instruction, front and wrist RGB, joint positions
and velocities at 10 Hz. Observations include the terminal frame in the
NumPy files. Each preceding observation predicts a 25 by 8 chunk of
subsequent 250 Hz joint efforts. Keep filenames, hashes, split labels,
object state, phase events, contacts and evaluation labels outside the
model. Depth and calibration remain in the full sensor archive. The
sensor archive also supports the [sensor dataset adapter](robot-sensors.md).

### Watch collection in a browser

Once the batch has written `plan.json`, start or reuse the read-only
dashboard. From the RoboScenario checkout run the command below. Omit
`BATCH` for the default collection at `runs/kitchen-v2`.

~~~sh
make monitor BATCH=runs/kitchen-01
~~~

Open [the dashboard](http://127.0.0.1:8791/). From the parent repository
the equivalent command is `make roboscenario/monitor` with the same options.
The monitor binds to loopback and runs in the background independently
of collection. Set `MONITOR_PORT` to choose another port.

For remote work, start the monitor on the server. If your editor already
forwards port 8791, open the link above. Otherwise run the following in
a checkout **on your own computer** using your normal SSH destination.
Keep that terminal open while viewing. Ctrl+C closes only the tunnel.

~~~sh
make monitor REMOTE=user@host
~~~

For a foreground server, use
`./roboscenario python scripts/monitor_kitchen.py runs/kitchen-01`.

**Follow latest** plays the newest completed recording after each replay.
Filter the activity list by task, split or outcome. Choose a recording
to pin it, then scrub the two synchronized views or select an event to
jump to its nearest camera frame. After collection, **Play all** cycles
through the matching recordings. Camera previews use JPEG for display.
The recorded arrays are unchanged.

Batch progress includes negative controls and holds. Split totals count
successful manipulations only. Select a failed attempt to see the reason.
Only completed teacher successes have camera replays. The monitor reads
completed directories and the final index. An interrupted attempt cannot
count toward the total. If a separate script drives exports, pass
`MONITOR_STAGE=path/to/stage` to Make or `--stage PATH` to the foreground server to display its stage file, for example `collecting`,
`numpy`, `lerobot-train`, `complete` or `failed`.

### Optional LeRobot export

Run the converter from an environment with LeRobot 0.7.0 installed.
Use distinct output directories for train, validation and test.

~~~sh
python scripts/export_kitchen_lerobot.py runs/kitchen-pairs runs/kitchen-train --split train
~~~

The converter writes local LeRobot v3 image data and reloads it to compare
every image, timestamp, instruction, state and action. Each row uses the
pre-action image and state. Reshape the 200 float32 action values to
(25, 8) in time-major order. The final observation has no action and stays
in the NumPy source. A completed conversion writes kitchen.json.

## Interpretation

The carton, drawer, open shelf with hinged door and button are simplified
practice fixtures. The arm's contact model uses four spheres on each pad.
The remaining links and self-collisions are outside the contact model.
The button measures travel only. The open and close controllers push on
opposite sides of the pull. These experiments establish simulated contact
under this model and cannot certify hardware clearance, handle grasping,
whole-room transfer or a learned language policy.

## Reference run and shortcut check

The five seeds in the batch example produced 117 physical attempts on
one workcell design. The 107 successful scripted references include
102 manipulation episodes and five holds. All five weak grasps failed
the supported lift check. All five stationary controls failed to open
the drawer. No simulation errors were recorded. These counts describe
teacher feasibility on the chosen layouts.

| Split | Seeds | Successful episodes | Observation and action pairs |
| --- | --- | ---: | ---: |
| Train | 41000–41002 | 63 | 3,588 |
| Validation | 41003 | 21 | 1,196 |
| Test | 41004 | 23 | 1,360 |

All 6,144 pairs passed the NumPy and LeRobot reload checks. The run used
the pinned asset-camera environment and SwiftShader Vulkan on CPU.

In all three training bin layouts, red happened to start on the right.
To check how much a fixed pick location could explain, run this separate
experiment from the same checkout and graphics environment.

~~~sh
./roboscenario python scripts/check_kitchen_rgb.py runs/kitchen-01 runs/pack-check --first-seed 41200 --workers 4
~~~

The script fits a mean pick and release position per color and a camera
correction from the six training bin transfers. It selects three fresh
starts with red on each side before running either command. The RGB
controller thresholds known colors in the first front image, projects
centroids using calibration and nominal heights, then applies the fitted
correction. It reuses the scripted arm primitive. Swapping the color
request changes the controller input while keeping the original score.

| Bin transfer controller | Successes on six paired starts |
| --- | ---: |
| Front RGB and requested color | 12/12 |
| Fixed mean positions per color | 1/12 |
| Front RGB and opposite color | 0/12 |

All 36 attempts replayed from their recorded efforts. The two commands
share each start. This check uses known color tokens and a single task.
It establishes no general language or learned VLA capability.
