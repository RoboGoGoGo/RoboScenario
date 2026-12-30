"""Regression tests for spatial instructions and replay-only quality checks."""

import numpy as np
import pytest

from roboscenario.kitchen.counter_review import check_depth, check_directions, shape


def scene(task):
    # Face world +X so a check in world coordinates would be incorrect.
    base = [0, -1, 0, 1, 1, 0, 0, 2, 0, 0, 1, 0]
    dish = base.copy()
    dish[3] = 1.5
    return dict(
        task=task,
        instances=[{"name": "mobile_panda", "pose": base}, {"name": "place_dish", "pose": dish}],
    )


@pytest.mark.parametrize("task", ["serve_coffee", "pack_lunch"])
def test_far_then_near(task):
    positions = [[1.6, 2, 0.9], [1.44, 2, 0.9]]
    check_directions(scene(task), positions)
    with pytest.raises(ValueError, match="far"):
        check_directions(scene(task), positions[::-1])


def test_right_of_place_setting_from_parked_robot():
    right = np.array([[1.5, 1.84, 0.91]])
    check_directions(scene("lay_spoon"), right)
    with pytest.raises(ValueError, match="Wrong side"):
        check_directions(scene("lay_napkin"), right)


def test_color_and_name_are_excluded_from_geometry():
    def piece(key, color, width):
        return dict(name=key, links={"body": [{"size": [width, 0.08], "finish": color}]})

    a = shape(piece("cup", "blue", 0.03))
    assert a == shape(piece("demitasse", "green", 0.03))
    assert a != shape(piece("cup", "blue", 0.028))


@pytest.mark.parametrize("bad", [0.005, 10.01, np.nan, np.inf])
def test_positive_but_unexportable_depth_is_rejected(tmp_path, bad):
    folder = tmp_path / "observations"
    folder.mkdir()
    frame = np.ones((160, 224), dtype=np.float32)
    replay = {"frames": [0, 25]}
    for i in range(2):
        np.savez(folder / f"{i * 25:06d}.npz", onboard_depth_m=frame, wrist_depth_m=frame)
    check_depth(tmp_path, replay)
    wrist = frame.copy()
    wrist[0, 0] = bad
    np.savez(folder / "000025.npz", onboard_depth_m=frame, wrist_depth_m=wrist)
    with pytest.raises(ValueError, match="wrist depth outside LeRobot range"):
        check_depth(tmp_path, replay)


def test_select_activity_collection(tmp_path, monkeypatch):
    from roboscenario.kitchen import counter_review

    calls = []

    def record(gallery, actions, *, media):
        calls.append((gallery, tuple(actions), media))

    monkeypatch.setattr(counter_review, "audit", record)
    counter_review.main([str(tmp_path), "--activities", "--media"])
    counter_review.main([str(tmp_path), "wash_citrus"])
    assert calls == [
        (tmp_path, tuple(counter_review.ACTIVITIES), True),
        (tmp_path, ("wash_citrus",), False),
    ]
    with pytest.raises(SystemExit):
        counter_review.main([str(tmp_path), "wash_citrus", "--activities"])


def test_media_audit_checks_the_stored_replay(tmp_path):
    import json

    from roboscenario.kitchen.counter_review import audit

    path = tmp_path / "episodes" / "example"
    path.mkdir(parents=True)
    (path / "summary.json").write_text(
        json.dumps({"task": "wash_citrus", "replay_sha256": "0" * 64})
    )
    (path / "replay.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="wash_citrus Checksum mismatch in replay.json"):
        audit(tmp_path, ["wash_citrus"], media=True)
