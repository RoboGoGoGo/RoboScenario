"""Offline USD stage checks, usable with a dedicated OpenUSD interpreter."""

import json
import os
import sys
from pathlib import Path

from roboscenario.curriculum.replay import reference
from roboscenario.curriculum.scene import inventory
from roboscenario.curriculum.tasks import generate, score

ROOT = Path.cwd()
ROBOT = json.loads((ROOT / "examples/curriculum/robot.json").read_text())


def check(room, item, suffix):
    from pxr import Usd

    from roboscenario.curriculum.stage import configure, position

    path = Path(os.environ.get("USD_STAGES", ROOT / "runs/usd")) / (room + suffix) / "room.usdc"
    scene = inventory(path, room, "development")
    pkg = generate(scene, ROBOT, 17, 2)
    stage = Usd.Stage.Open(str(path))
    assert any(
        t["skill"] == "transfer" and scene["objects"][t["roles"]["item"]]["label"] == item
        for t in pkg["tasks"]
    )
    for t in pkg["tasks"]:
        stage.GetSessionLayer().Clear()
        if configure(stage, pkg, t):
            assert abs(position(stage, t["reset"])) < 0.001
        else:
            assert score(t, reference(t, "valid"))["status"] == "success"


if __name__ == "__main__":
    check(*sys.argv[1:])
