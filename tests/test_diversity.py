import numpy as np
import pytest

from roboscenario.kitchen.diversity import validate_trio


def replay(index):
    dx = [-0.42, 0.31, 0.55][index]
    model = f"refrigerator_{index}"
    pose = np.eye(4)[:3]
    poses = [pose.ravel(), (pose + np.array([[0, 0, 0, dx], [0] * 4, [0] * 4])).ravel()]
    return dict(
        task="retrieve_bottle",
        scene=str(index),
        vla=True,
        passed=True,
        covered=True,
        instances=[{"name": model, "pose": poses[0]}],
        item=model + ".door",
        payload="bottle",
        motion={model + ".door": poses, "bottle.body": poses, "mobile_panda.joint7": poses},
    )


def test_reject_repeated_paths_even_when_appearance_and_destinations_change():
    rows = [replay(i) for i in range(3)]
    validate_trio(rows)
    rows[2]["motion"]["mobile_panda.joint7"] = rows[1]["motion"]["mobile_panda.joint7"]
    with pytest.raises(ValueError, match="Wrist"):
        validate_trio(rows)


def test_reject_same_side_repeats_and_hidden_targets():
    rows = [replay(i) for i in range(3)]
    rows[0]["motion"]["bottle.body"] = rows[1]["motion"]["bottle.body"]
    with pytest.raises(ValueError, match="left and right"):
        validate_trio(rows)
    rows[2]["covered"] = False
    with pytest.raises(ValueError, match="coverage"):
        validate_trio(rows)


def test_vertical_lift_uses_pickup_side_despite_grasp_drift():
    rows = [replay(i) for i in range(3)]
    for r, x in zip(rows, (-0.12, 0.16, 0.23), strict=True):
        r["task"] = "select_short_tin"
        r["instances"][0]["name"] = "mobile_panda"
        r["outcome"] = {"workpieces": ["bottle"]}
        r["destination"] = None
        first, last = r["motion"]["bottle.body"]
        r["motion"]["bottle.body"] = [first.copy(), last.copy()]
        r["motion"]["bottle.body"][0][3] = x
        r["motion"]["bottle.body"][1][3] = x + 1e-6
    validate_trio(rows)
    for pose in rows[0]["motion"]["bottle.body"]:
        pose[3] *= -1
    with pytest.raises(ValueError, match="left and right"):
        validate_trio(rows)
