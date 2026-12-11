"""Fixed native model configuration for the checked cloth handling sequence.

These are initial joint coordinates, not a recorded motion or dataset. Runtime
motion comes from PandaClothTask's state feedback and native actuator forces.
"""

READY_JOINTS = (
    1.9360046210072481,
    1.608927824180924,
    -1.1922846972817491,
    -2.0365510325207636,
    -0.32665980015770335,
    1.5303828344563746,
    2.701155998029703,
)


def make_panda_cloth_scene():
    from .panda_cloth_scene import PandaClothScene

    return PandaClothScene(
        pad_profile="experimental",
        contact_mode="ipc",
        substep=0.001,
        initial_joints=READY_JOINTS,
    )
