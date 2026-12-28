# RoboScenario

Review saved Mobile Panda pickups in a complete 3D kitchen. The viewer
plays recorded motion and synchronized front and wrist observations.

## Open the task workspace

Run these commands from the RoboScenario checkout.

```sh
make check
make run
```

From the parent repository, use `make roboscenario/run`. The launcher prepares
the local Python environment and opens [the workspace](http://localhost:8766/).
For a remote machine, run `make run ARGS=--no-browser` there and keep
`make run REMOTE=user@host` open locally. Use `make stop` to stop the server.

1. Browse **VLA recordings**. Search by instruction or seed, or filter by
   kitchen, object, cabinets, counter and VLA status. Open a card to replay
   a pickup. **Recordings** returns to the filtered gallery. **Shuffle**
   switches between matching recordings.
2. Press **Play** or scrub the timeline. Drag to orbit, scroll to zoom
   and use **Reset view** to fit the whole kitchen again.
3. Use **Copy link** to reopen the recording at the same tick. **Dataset ZIP**
   includes the replay source. **VLA ZIP** is available for eligible pickups.

The viewer is read-only. It reads local episodes from
`runs/workspace/pickups/episodes/`. A fresh checkout with no recordings
shows an empty library. Each new pickup includes a full-kitchen
`kitchen.jpg` thumbnail rendered offline from its initial pose. Older
recordings without thumbnails still open normally.

## Prepare recordings offline

```sh
make describe
./roboscenario task lift --seed 102
./roboscenario collect --seed 102 --rounds 6 --output runs/pairs
```

Omit the seed to start randomly. For a single simulation you can override
the target, for example `./roboscenario task lift lime --seed 102`.
Recording always uses the shuffled target for that seed. Collection needs
a working RoboGraphics renderer. The terminal and browser share
`runs/workspace/pickups/episodes/` in a checkout.

Read the [pickup rules](docs/kitchen.md), [collection guide](docs/vla-generation.md)
and [sensor and replay guide](docs/robot-sensors.md). The controller uses
known object poses. Its results measure simulated task execution. Learning
and transfer to unfamiliar rooms are [research goals](MISSION.md).

## Local checks and licensing

Run `make lint` and `make test`. See [licensing and attribution](LICENSING.md)
and [NOTICE](NOTICE). Third-party assets and frameworks retain their own licenses.
