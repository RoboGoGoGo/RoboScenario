# Collect pickup demonstrations

Run the [workspace](../README.md#open-the-task-workspace) and choose **Rounds**,
or run the same sequence from the checkout without opening a browser.

```sh
make vla ARGS="--seed 102 --rounds 6 --output runs/pairs"
```

The command starts at seed 102, resets the robot and kitchen for each pickup,
and ends at seed 107. Each completed round prints a JSON summary with the
seed, room, target, finishes, recording ID, outcome and VLA eligibility.
A failed attempt remains available in **Pickup history**. To resume a sequence,
start at the next seed and specify the remaining number of rounds.

Each recording lives in `runs/workspace/pickups/episodes/<id>`. With
`--output`, each eligible pickup also writes `<id>.zip` in the chosen folder.
Omit that option to export on demand from history. Add `--demo` to render
1080p presentation frames as part of collection.

## Export checks

A pickup needs a [passing lift](kitchen.md) and usable RGB observations.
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
