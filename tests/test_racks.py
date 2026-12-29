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
