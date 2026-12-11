"""Check authored furniture transforms against actual MuJoCo body poses."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from scipy.spatial.transform import Rotation

from roboscenario.kitchen import NativeCatalog, file_hash, write_json


def body_pose(config, seed, fixture):
    adapter = make_environment(TaskConfig.from_dict(config))
    try:
        adapter.reset(seed)
        name = adapter.env.fixtures[fixture].root_body
        data = adapter.env.sim.data
        return data.get_body_xpos(name).copy(), data.get_body_xmat(name).copy()
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fixture", metavar="ROOM/GROUP/FIXTURE", action="append", required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    native = NativeCatalog()
    seed = plan["suite"]["seeds"][0]
    rows = []
    for target in args.fixture:
        room, group, fixture = target.split("/")
        current = next(
            row["config"] for row in plan["groups"]
            if row["room"] == room and row["config"]["robots"] == ["PandaOmron"]
        )
        original = deepcopy(current)
        blueprint = original["kwargs"].pop("room_blueprint")
        path = Path(native.layout_path(blueprint["source_layout"]))
        if file_hash(path) != plan["rooms"][room]["layout_sha256"]:
            raise ValueError(f"The original layout source bytes changed for {room}")
        before_group = native.yaml.safe_load(path.read_bytes())[group]
        after_group = blueprint["layout"][group]
        a, ar = body_pose(original, seed, fixture)
        b, br = body_pose(current, seed, fixture)
        delta = float(after_group["group_z_rot"] - before_group["group_z_rot"])
        rotation = Rotation.from_rotvec([0.0, 0.0, delta]).as_matrix()
        pivot = np.r_[before_group["group_pos"], 0.0]
        expected = np.r_[after_group["group_pos"], 0.0] + rotation @ (a - pivot)
        pos_error = float(np.linalg.norm(b - expected))
        rot_error = float(Rotation.from_matrix(br @ (rotation @ ar).T).magnitude())
        rows.append({"target": target, "before_m": a.tolist(), "after_m": b.tolist(),
                     "expected_m": expected.tolist(), "position_error_m": pos_error,
                     "rotation_error_rad": rot_error, "expected_yaw_change_rad": delta,
                     "passed": pos_error < 1e-5 and rot_error < 1e-5})
    write_json(args.output, {"scope": "Physical body poses, not learned policy", "results": rows})
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
