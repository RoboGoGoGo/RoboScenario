"""Native unpinned cloth grip/release and matched open-jaw control. No recording."""

import argparse
import json

from roboscenario.cloth_grip_scene import ClothGripScene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open-jaw-control", action="store_true")
    args = parser.parse_args()
    scene = ClothGripScene()
    try:
        scene.command({"action": "grip"})
        if args.open_jaw_control:
            scene.plan = [(name, ticks, [*target[:3], 0, 0]) for name, ticks, target in scene.plan]
        peak = 0.0
        while scene.phase != "held":
            scene.advance(10)
            metrics = scene.metrics()
            peak = max(peak, metrics["max_edge_strain"])
            assert metrics["finite"]
            assert not scene.data.xfrc_applied.any() and not scene.data.qfrc_applied.any()
            print(json.dumps(dict(time_s=float(scene.data.time), **scene.grip_state())), flush=True)
        held = scene.grip_state()
        if args.open_jaw_control:
            assert not held["held"] and held["lift_m"] < 0.06
        else:
            assert held["held"] and held["unsupported"] and held["lift_m"] > 0.15
            assert peak < 0.05
            scene.command({"action": "release"})
            while scene.phase != "released":
                scene.advance(10)
            released = scene.grip_state()
            print(json.dumps(dict(time_s=float(scene.data.time), **released)), flush=True)
            assert released["opposing_pad_contacts"] == 0 and not released["held"]
            assert held["mean_height_m"] - released["mean_height_m"] > 0.1
        print(
            json.dumps(
                dict(
                    passed=True,
                    open_jaw_control=args.open_jaw_control,
                    peak_edge_strain=peak,
                    recording=False,
                )
            ),
            flush=True,
        )
    finally:
        scene.close()


if __name__ == "__main__":
    main()
