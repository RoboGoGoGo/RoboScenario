"""Run with ./roboscenario python examples/panda_control.py from a checkout."""

import numpy as np

from roboscenario import PandaScene


def main():
    scene = PandaScene(seed=5103, goal="green-blue")
    print(scene.instruction)
    start = scene.observe()
    print("Initial tool XYZ in metres", start["tcp"])
    print("Cameras", {name: rgb.shape for name, rgb in start["rgb"].items()})

    # Send one target every 40 ms. Edit the array or react to each observation.
    for path_seed in (4, 21):
        obs = scene.reset()
        path = scene.sample_path(seed=path_seed)
        for action in path:
            obs = scene.step(action)
        result = scene.score()
        trace = scene.trace()
        print(
            f"Path {path_seed}  success={result['success']}  "
            f"lift={1000 * result['peak_lift_m']:.1f} mm  "
            f"final error={1000 * result['target_error_m']:.2f} mm"
        )
        np.testing.assert_array_equal(obs["rgb"]["wrist"], trace["rgb"][-1, 1])

    # Execute your own waypoints. Only a scripted teacher gets the pick and place points.
    scene.reset()
    pick, place = scene.teacher_points()
    scene.move_to(pick, steps=10, grip=-6)
    scene.hold(steps=6, grip=-6)
    scene.hold(steps=10, grip=12)
    lift = [0, 0, 0.085]
    scene.move_to(pick + lift, steps=12, grip=12)
    scene.move_to(place + lift, steps=17, grip=12, bend=(0.012, 0, 0))
    scene.move_to(place, steps=8, grip=12)
    scene.hold(steps=5, grip=12)
    scene.hold(steps=10, grip=-7)
    scene.move_to(place + lift, steps=14, grip=-7)
    print("Custom waypoints", scene.score())


if __name__ == "__main__":
    main()
