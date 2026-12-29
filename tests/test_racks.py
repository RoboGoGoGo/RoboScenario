"""The gripper moves a real rack while the appliance door remains fully open."""

import numpy as np
import pytest

from roboscenario import tasks
from roboscenario.kitchen import outcomes, trials
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "seed,action",
    [
        (1700, "extend_oven_shelf"),
        (1710, "retract_oven_shelf"),
        (1720, "extend_dishwasher_rack"),
        (1730, "retract_dishwasher_rack"),
    ],
)
def test_appliance_slide(seed, action):
    key = tasks.shuffle(seed, action)["object"]
    st = build_station(seed, **tasks.resolve(action, key, seed))
    asset = st.component[0].asset
    panel = next(p for p in asset.parts if p.name == "panel")
    assert panel.link == "fixed" and panel.size[2] < 0.05
    if "oven" in action:
        assert [p.name for p in asset.parts if p.link == "shelf"] == ["tray_1"]
        assert not any(p.name.startswith("grip_") for p in asset.parts)
    else:
        assert st.grasp_surface == "rim_1_0"
        native = [
            p
            for p in asset.parts
            if p.name.startswith(("wheel_1_", "runner_1_", "rack_handle_1", "cup_guides"))
        ]
        assert all(p.link == "rack" for p in native)
        assert not any(j.name == "upper_rack" for j in asset.joints)
        assert not any(p.name == "end_1_0" for p in asset.parts)
        assert all(p.collision for p in asset.parts if p.name.startswith("wire_1_0_"))
    assert not any(
        p.name.startswith("grip_") or p.name.endswith("_pull")
        for p in asset.parts
        if p.link in ("shelf", "rack")
    )
    assert st.item.endswith((".rack", ".shelf"))
    data = trials.execute(st)
    result = outcomes.score(st, data)
    assert result["passed"], result
    first, last = data["travel"][[0, -1]]
    if action.startswith("extend"):
        assert first == 0 and last >= 0.17
    else:
        assert first >= 0.17 and last <= 0.005
    assert not outcomes.score(st, {**data, "jaw_n": np.zeros_like(data["jaw_n"])})["passed"]


def test_lower_basket_slides_independently_of_dishwasher_door():
    import roboassets as ra

    from roboscenario.kitchen.racks import rack_asset

    asset = rack_asset(ra.load("dishwasher"), lower=True, moving_door=True)
    joints = {j.name: j for j in asset.joints}
    parts = {p.name: p for p in asset.parts}
    assert parts["panel"].link == "door"
    assert "lower_rack" not in joints
    assert parts["basket_1"].link != "rack"
    assert parts["basket_0"].link == parts["rim_0_0"].link == "rack"
    assert "end_0_0" not in parts
    assert parts["wire_0_0_0"].collision
    assert not any(p.name.endswith("_pull") for p in asset.parts if p.link == "rack")
    assert joints["door"].pivot is not None
    np.testing.assert_allclose(joints["rack"].transform(0.3)[:3, 3], (0, -0.3, 0))
    assert joints["rack"].handle[2] == parts["rim_0_0"].center[2]


def test_simultaneous_door_and_basket_replay():
    from types import SimpleNamespace

    import roboassets as ra

    from roboscenario.kitchen.racks import rack_asset
    from roboscenario.scene_trials import replay_motion

    asset = rack_asset(ra.load("dishwasher"), lower=True, moving_door=True)
    unit = ra.Place("dishwasher", asset, (0, 0, 0), 0)
    joints = {j.name: j for j in asset.joints}
    replay = SimpleNamespace(
        component=(unit, joints["door"]),
        travel=[0, 1.57, 1.57, 1.57, 0],
        secondary_joints=[(joints["rack"], [0, 0, 0.30, 0, 0])],
        pose=lambda tick, view: (None, {}, {}),
        rig=None,
        roots={},
    )
    motion = replay_motion(replay, 4)
    assert motion["dishwasher.door"][0] != motion["dishwasher.door"][2]
    assert motion["dishwasher.door"][1] == motion["dishwasher.door"][2]
    assert motion["dishwasher.rack"][1] != motion["dishwasher.rack"][2]
    for poses in motion.values():
        assert poses[0] == poses[-1]


def test_lower_rim_contact_does_not_count_as_door_grasp():
    from types import SimpleNamespace

    import roboassets as ra

    from roboscenario.kitchen.racks import rack_asset

    asset = rack_asset(ra.load("dishwasher"), lower=True, moving_door=True)
    door = next(j for j in asset.joints if j.name == "door")
    bank = ra.Place("dishwasher", asset, (0, 0, 0), 0)
    station = SimpleNamespace(
        component=(bank, door),
        items=("dishwasher.door", "side_plate", "dishwasher.rack"),
        world=SimpleNamespace(key=lambda name, field: (name, field)),
        secondary_surfaces={"rack": ("rim_0_0", (0.017, 0.008, 0.008))},
    )
    targets = trials._fixture_surfaces(station)
    assert len(targets) == 2
    assert targets[asset.joints.index(door)][3] == 0
    rack = targets[0]
    assert rack[1] == ("dishwasher.rack", "q") and rack[3] == 2
    assert rack[2][0] == 0.017
