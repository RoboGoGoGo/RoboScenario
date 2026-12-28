# Collect pickup demonstrations

Prepare a sequence offline from the checkout. The read-only
[workspace](../README.md#open-the-task-workspace) lists completed pickups.

```sh
make vla ARGS="--seed 102 --rounds 6 --output runs/pairs"
make vla ARGS="--task put --seed 200 --rounds 10 --output runs/pairs"
```

The first command collects six lifts. The second collects ten placements.
The first seed is exact. The collector advances through seeds, skipping
repeats until it has used every object, template and size in each respective
cycle. Each accepted seed recreates its own setup independently. Starting a
new collection resets the cycles.

Each round prints a JSON summary with the actual seed, recipe, object,
supporting cabinet, world pickup coordinates in meters, recording ID, outcome
and VLA eligibility. Put recordings also include the destination. These
setup fields travel with the VLA manifest. Use the **Failed** filter to
review unsuccessful attempts.

Each recording lives in `runs/workspace/pickups/episodes/<id>`. With
`--output`, each eligible pickup also writes `<id>.zip` in the chosen folder.
Omit that option to export from a replay. Collection renders a four-camera
1080p demonstration and a looping gallery preview by default. Pass
`--no-demo` to skip those renders. Both options export the same policy channels.

The VLA manifest lists the policy `cameras` and, for versioned captures, the
`runtime` that produced the observations. New samples contain `onboard_rgb`,
`onboard_depth_m`, `wrist_rgb`, `wrist_depth_m`, `q` and `v`. Earlier exports
can have `front_*` in place of `onboard_*`. Keep the two mounts distinct when
training or comparing policies. The gallery’s camera filter reads the saved
channels, so it also works for captures made before runtime tracking.

## Export checks

A pickup needs a [passing lift or placement](kitchen.md) and usable RGB observations.
At reset, every pickup object needs at least eight visible pixels in one
camera. The target must meet the coverage threshold in at least one camera
at every policy sample. The two cameras may cover different parts of the motion.

A complete recording has 64 observations at 10 Hz. Each of the first 63
is paired with the next 25 joint effort commands. The terminal observation
has no following action. See [sensor timing and verification](robot-sensors.md)
for the archive contents and replay command.

When preparing training and evaluation sets, keep repetitions of the same
start together. Hold out a kitchen or object deliberately when testing
transfer. A different seed alone does not guarantee a new layout or target.
