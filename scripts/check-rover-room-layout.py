"""Native room supports, usable robot turning and actuator-driven navigation.

Diagnostic metrics only. No episodes, datasets, pose assistance or learned-policy
claim. Planning copies may change poses; execution uses native robot actions.
"""

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np

from roboscenario.domestic import DomesticRoom
from roboscenario.household_cameras import install_front_camera
from roboscenario.household_mobile_env import make_native
from roboscenario.household_mobile_navigation import (
    PoseChecker,
    base_action,
    plan_base_route,
    wrap_angle,
)
from roboscenario.storage_scene import LAYOUT, process_room_xml, resolve_room


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--layout", choices=("rover", LAYOUT), default="rover")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    checks = []
    storage_clearance = []
    rooms = [
        ("living-room", (4101, 4111, 4127), dict(toys="scanned", source_pillows=True)),
        ("bedroom", (5101, 5113, 5129), {}),
    ]
    if args.layout == LAYOUT:
        rooms.insert(1, ("living-room", (), dict(toys="authored", source_pillows=True)))
    for kind, seeds, kw in rooms:
        # Resolve the actual authored seeds from the room rather than inventing
        # an independent train/validation split for an interactive check.
        from roboscenario.domestic_model import ROOMS

        seeds = ROOMS[kind]["seeds"]
        room = DomesticRoom(
            kind, seeds[0], layout=args.layout if kind == "living-room" else "rover", **kw
        )
        try:
            if kind == "living-room" and args.layout == LAYOUT:
                from roboscenario.storage_clearance import inspect_clearance

                result = inspect_clearance(
                    room.model,
                    room.data,
                    body="source-cabinet",
                    fixtures=[f for f in room.fixtures.values() if f.get("manual_drive")],
                )
                storage_clearance.append(dict(profile=room.scene_identity, **result))
            for seed in seeds:
                room.reset(seed)
                unsupported = [
                    name
                    for name, body in room.hands.bodies.items()
                    if not room.hands._supported(body)
                ]
                assert not unsupported, (kind, seed, unsupported)
                fixtures = []
                for name, f in room.fixtures.items():
                    if not f.get("joint"):
                        continue
                    room.move_fixture(name, True)
                    opened = room.fraction(name)
                    room.move_fixture(name, False)
                    closed = room.fraction(name)
                    assert opened > 0.9 and closed < 0.05, (kind, name, opened, closed)
                    fixtures.append(dict(id=name, opened=opened, closed=closed))
                assert np.isfinite(room.data.qpos).all() and not any(
                    w.number for w in room.data.warning
                )
                row = dict(
                    room=kind,
                    seed=seed,
                    fixtures=fixtures,
                    all_props_supported=True,
                    scene_identity=room.scene_identity,
                    native_model_sha256=room.identity,
                )
                checks.append(row)
                print(json.dumps(row), flush=True)
        finally:
            room.close()
    env = make_native(
        asset="toy-car",
        seed=4101,
        has_renderer=False,
        has_offscreen_renderer=False,
        use_camera_obs=False,
        control_freq=20,
        horizon=100000,
        ignore_done=True,
        load_model_on_init=False,
    )
    scene = resolve_room(toys="scanned", source_pillows=True, layout=args.layout)
    profile = scene.profile
    env.set_xml_processor(install_front_camera)
    env.set_xml_processor(lambda xml: process_room_xml(xml, profile))
    try:
        env.reset()
        data = env.sim.data._data
        robot = env.robots[0]
        site = env.household.base_site
        turning = np.array([-0.35, -2.3, 0.0])
        checker = PoseChecker(env, attached=False, clearance=0.025)
        for heading in np.linspace(-math.pi, math.pi, 73):
            assert checker.valid([*turning[:2], heading]), checker.last_blocked
        route = plan_base_route(env, turning, attached=False, clearance=0.025)
        ticks = 0
        maximum_penetration = 0.0

        def execute(goal, budget=900):
            nonlocal ticks, maximum_penetration
            for _ in range(budget):
                rotation = data.site_xmat[site].reshape(3, 3)
                heading = math.atan2(rotation[1, 0], rotation[0, 0])
                distance = np.linalg.norm(data.site_xpos[site, :2] - np.asarray(goal)[:2])
                if distance < 0.025 and abs(wrap_angle(float(goal[2]) - heading)) < 0.025:
                    return
                action = robot.composite_controller.create_action_vector(
                    dict(
                        right=np.zeros(6),
                        right_gripper=[-1.0],
                        base=base_action(env, goal),
                        torso=[0.0],
                        base_mode=0.0,
                    )
                )
                env.step(action)
                ticks += 1
                evidence = env.household.evidence()
                assert (
                    evidence["base_inside_floor"]
                    and not evidence["robot_room_penetration"]
                    and not evidence["robot_self_penetration"]
                ), evidence
                assert np.isfinite(data.qpos).all() and not any(w.number for w in data.warning)
                assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
            raise RuntimeError("Native base did not reach its checked waypoint")

        for point in route["route"][1:]:
            execute(point)
        for heading in np.linspace(0, 2 * math.pi, 33)[1:]:
            execute([*turning[:2], heading])
        result = dict(
            passed=True,
            layout=args.layout,
            implementation_sha256={
                **scene.provenance["implementation_sha256"],
                "domestic.py": hashlib.sha256(
                    Path("src/roboscenario/domestic.py").read_bytes()
                ).hexdigest(),
                "storage_clearance.py": hashlib.sha256(
                    Path("src/roboscenario/storage_clearance.py").read_bytes()
                ).hexdigest(),
            },
            storage_clearance=storage_clearance,
            recording=False,
            manual_rooms=checks,
            turning_center_m=turning[:2].tolist(),
            turning_headings_checked=73,
            clearance_m=0.025,
            native_route=route,
            native_control_ticks=ticks,
            native_seconds=float(data.time),
            wall_seconds=time.monotonic() - started,
            object_pose_assistance=False,
            base_pose_assistance=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(
            json.dumps(
                {k: v for k, v in result.items() if k not in ("manual_rooms", "native_route")}
            ),
            flush=True,
        )
    finally:
        env.close()


if __name__ == "__main__":
    main()
