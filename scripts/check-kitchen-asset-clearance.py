"""Check drafted furniture collision proxies in native rooms without a policy."""

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from robocasa.models.scenes import KitchenArena
from robosuite.models.tasks import ManipulationTask

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_navigation import fixture_footprints


def examine(blueprint, style, names, fractions=(0.,), *, cold_storage=False):
    if digest(blueprint["layout"]) != blueprint["sha256"]:
        raise ValueError("Resolved blueprint content changed")
    # The native scene builder mutates the passed definitions while expanding names.
    arena = KitchenArena(layout_id=json.loads(json.dumps(blueprint["layout"])), style_id=style,
                         rng=np.random.default_rng(71))
    fixtures = [definition["model"] for definition in arena.get_fixture_cfgs()]
    task = ManipulationTask(mujoco_arena=arena, mujoco_robots=[], mujoco_objects=fixtures)
    m = mujoco.MjModel.from_xml_string(task.get_xml())
    data = mujoco.MjData(m)
    joints = [
        joint for joint in range(m.njnt)
        if any(f"_{group}_" in m.joint(joint).name for group in names)
        and (
            m.jnt_type[joint] == mujoco.mjtJoint.mjJNT_HINGE and "door" in m.joint(joint).name
            if cold_storage else "slidejoint" in m.joint(joint).name
        )
    ]
    if cold_storage and not joints:
        raise ValueError("Cold storage requires real native door hinges")
    mujoco.mj_forward(m, data)
    floors, _ = fixture_footprints(m, data)
    own, external = [], []
    for idx in range(m.ngeom):
        geom = m.geom(idx)
        if not (m.geom_contype[idx] or m.geom_conaffinity[idx]) or geom.name.startswith("floor_"):
            continue
        (own if any(f"_{group}_" in geom.name for group in names) else external).append(idx)
    if not own:
        raise ValueError("No physical collision geometry matches the authored furniture names")
    intersections = []
    distance_max = 0.08
    external = np.asarray(external, dtype=np.intp)
    for fraction in fractions:
        for joint in joints:
            lower, upper = m.jnt_range[joint]
            addr = m.jnt_qposadr[joint]
            if cold_storage:
                closed = float(np.clip(m.qpos0[addr], lower, upper))
                opened = max((lower, upper), key=lambda stop: abs(stop - closed))
                data.qpos[addr] = closed + fraction * (opened - closed)
            else:
                data.qpos[addr] = lower + fraction * (upper - lower)
        mujoco.mj_forward(m, data)
        for left in own:
            delta = data.geom_xpos[external] - data.geom_xpos[left]
            ranges = m.geom_rbound[left] + m.geom_rbound[external] + distance_max
            candidates = external[np.einsum("ij,ij->i", delta, delta) < ranges ** 2]
            for right in candidates:
                d = float(mujoco.mj_geomDistance(m, data, left, int(right), distance_max, None))
                if d < -0.003:
                    intersections.append({"furniture": m.geom(left).name, "existing": m.geom(right).name,
                                          "penetration_m": -d,
                                          "door_fraction" if cold_storage else "drawer_fraction": fraction})
    return {"authored_collision_geoms": len(own), "external_collision_geoms": len(external),
            "measured_door_hinges" if cold_storage else "measured_slide_joints": len(joints),
            "native_floor_xy_m": [floors[:, 0].min(0).tolist(), floors[:, 1].max(0).tolist()]
            if len(floors) else None,
            "intersections": sorted(intersections, key=lambda row: -row["penetration_m"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    sweep = parser.add_mutually_exclusive_group()
    sweep.add_argument("--drawer-sweep", action="store_true",
                       help="Check closed, half-extended and fully extended placements")
    sweep.add_argument("--cold-storage-sweep", action="store_true",
                       help="Check refrigerator hinges throughout sampled door travel")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    report = []
    for room in plan["suite"]["training_rooms"] + plan["suite"]["evaluation_rooms"]:
        names = ([g["name"] for g in room.get("cold_storage", ())] if args.cold_storage_sweep else
                 [g["name"] for g in room.get("group_imports", ())]
                 + [g["name"] for g in room.get("prep_stations", ())])
        if not names:
            continue
        source = plan["rooms"][room["name"]]["room_blueprint"]
        fractions = ((0.0, 0.25, 0.5, 0.75, 1.0) if args.cold_storage_sweep else
                     (0.0, 0.5, 1.0) if args.drawer_sweep else (0.0,))
        try:
            result = examine(source, room["style"], names, fractions, cold_storage=args.cold_storage_sweep)
            if room.get("authored_envelope"):
                width, depth, _ = room["authored_envelope"]["size_m"]
                # Native Floor extends each edge by 2 * default_wall_th to meet wall backing.
                seam = 0.04
                expected = [[-seam, -depth - seam], [width + seam, seam]]
                actual = result["native_floor_xy_m"]
                result["expected_floor_xy_m"] = expected
                result["native_floor_seam_overlap_m"] = seam
                if actual is None or not np.allclose(actual, expected, atol=0.005, rtol=0):
                    result["error"] = "Native floor dimensions do not match the envelope and seam"
        except Exception as error:
            result = {"error": f"{type(error).__name__}: {error}"}
        row = {"room": room["name"], "layout": room["layout"], "style": room["style"],
               "groups": names, **result}
        report.append(row)
        print(json.dumps(row), flush=True)
    if not report:
        raise ValueError("The suite has no imported or dimensioned fixture groups")
    write_json(args.output, {
        "scope": "Native fixture collision proxies against existing furniture, not robot reach",
        "plan_sha256": digest(plan), "door_fractions" if args.cold_storage_sweep else "drawer_fractions":
        list(fractions), "rooms": report,
        "failed_rooms": sum(bool(row.get("error") or row.get("intersections")) for row in report),
    })
    return int(any(row.get("error") or row.get("intersections") for row in report))


if __name__ == "__main__":
    raise SystemExit(main())
