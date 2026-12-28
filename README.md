# RoboScenario

Shuffle a furnished kitchen, lift one object with the Mobile Panda and
record the robot's camera observations and actions. Set the number of
rounds to collect different layouts, materials and targets in sequence.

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

1. Press **Shuffle** to change the kitchen, cabinet fronts, worktop and target.
   The robot resets in reach of the objects. The URL includes the seed.
2. Choose **Preview motion** to simulate and score a lift without writing a recording.
3. Set **Rounds** and press **Record pickup**. The first round uses the
   displayed setup. Each subsequent round shuffles automatically. Keep the
   tab open. **Stop after this pickup** finishes the current recording.
4. In **Pickup history**, reopen a result and scrub the front and wrist
   observations. **Dataset ZIP** includes the replay source. **VLA ZIP** is
   available when the lift and camera checks pass.

## Run from the terminal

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
