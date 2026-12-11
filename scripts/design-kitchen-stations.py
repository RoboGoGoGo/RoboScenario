"""Find room-scale worktop placements with clearance for an articulated drawer."""

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from robocasa.models.scenes import KitchenArena
from robosuite.models.tasks import ManipulationTask

from roboscenario.kitchen import SCHEMA, PrepStation, write_json
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK


def bounds(layout, style):
    arena = KitchenArena(layout_id=layout, style_id=style, rng=np.random.default_rng(71))
    models = [row["model"] for row in arena.get_fixture_cfgs()]
    scene = ManipulationTask(mujoco_arena=arena, mujoco_robots=[], mujoco_objects=models)
    model = mujoco.MjModel.from_xml_string(scene.get_xml())
    state = mujoco.MjData(model)
    mujoco.mj_forward(model, state)
    floors, obstacles = [], []
    for i in range(model.ngeom):
        if not (model.geom_contype[i] or model.geom_conaffinity[i]):
            continue
        name = model.geom(i).name
        if not name:
            continue
        aabb = model.geom_aabb[i]
        rotation = state.geom_xmat[i].reshape(3, 3)
        center = state.geom_xpos[i] + rotation @ aabb[:3]
        radius = np.abs(rotation) @ aabb[3:]
        low, high = center - radius, center + radius
        if name.startswith("floor_") and "backing" not in name:
            floors.append(np.array([low[:2], high[:2]]))
        elif not name.startswith("floor_") and low[2] < 1.50 and high[2] > 0.04:
            obstacles.append(np.array([low[:2], high[:2]]))
    if not floors:
        raise ValueError("The native model did not expose a collision floor")
    return np.array(floors), np.array(obstacles).reshape(-1, 2, 2)


def box(point, half):
    return np.array([point - half, point + half])


def clear(rect, floors, obstacles, pad=0.02):
    contain = ((rect[0] >= floors[:, 0] + pad) & (rect[1] <= floors[:, 1] - pad)).all(axis=1)
    collide = ((rect[0] < obstacles[:, 1] + pad) & (obstacles[:, 0] - pad < rect[1])).all(axis=1)
    return bool(contain.any() and not collide.any())


def score(rect, obstacles):
    if not len(obstacles):
        return 1.0
    gap = np.maximum(np.maximum(obstacles[:, 0] - rect[1], rect[0] - obstacles[:, 1]), 0)
    return float(np.min(np.linalg.norm(gap, axis=1)))


def place(layout, style, variant, dimensions=None):
    floors, obstacles = bounds(layout, style)
    width = 1.25 + 0.11 * (variant % 4)
    depth = 0.56 + 0.025 * (variant % 3)
    height = 0.88 + 0.018 * (variant % 4)
    bank = 0.43 + 0.035 * (variant % 3)
    top = 0.045
    if dimensions is not None:
        width, depth, height, bank, top = dimensions
        PrepStation.from_dict({"name": "prep_station", "position_m": [0, 0], "yaw_deg": 0,
                               "size_m": [width, depth, height], "worktop_m": top, "drawer_width_m": bank})
    best = None
    mins, maxs = floors[:, 0].min(0), floors[:, 1].max(0)
    for yaw in (0, 90, 180, 270):
        ang = np.deg2rad(yaw)
        rotation = np.rint([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
        station_half = np.abs(rotation) @ np.array([width / 2, depth / 2])
        reach_half = np.abs(rotation) @ np.array([0.40 + bank / 2, 0.40])
        reach_from_base = rotation @ [(width - bank) / 2, -depth / 2 - 0.43]
        for x in np.arange(mins[0] + 0.12, maxs[0] - 0.12, 0.12):
            for y in np.arange(mins[1] + 0.12, maxs[1] - 0.12, 0.12):
                point = np.array([x, y])
                station = box(point, station_half)
                reach = box(point + reach_from_base, reach_half)
                if not clear(station, floors, obstacles) or not clear(reach, floors, obstacles):
                    continue
                merit = score(reach, obstacles) + 0.7 * score(station, obstacles)
                if best is None or merit > best[0]:
                    best = (merit, yaw, point)
    if best is None:
        return None
    merit, yaw, point = best
    return {
        "name": f"station-{layout:02d}", "layout": layout, "style": style,
        "prep_stations": [{"name": "prep_station", "position_m": point.round(4).tolist(),
                           "yaw_deg": yaw if yaw <= 180 else yaw - 360,
                           "size_m": [width, depth, height], "worktop_m": top,
                           "drawer_width_m": bank}],
    }, merit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room", action="append", required=True, metavar="LAYOUT/STYLE")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[213])
    parser.add_argument("--dimensions", type=float, nargs=5, metavar=("WIDTH", "DEPTH", "HEIGHT", "BANK", "TOP"),
                        help="Preserve dimensions while searching for a different placement")
    args = parser.parse_args()
    report, rooms = [], []
    for variant, target in enumerate(args.room):
        layout, style = map(int, target.split("/"))
        result = place(layout, style, variant, args.dimensions)
        if result is None:
            row = {"layout": layout, "style": style, "usable_space": False}
        else:
            room, clearance = result
            rooms.append(room)
            row = {"layout": layout, "style": style, "usable_space": True,
                   "clearance_score_m": clearance, "candidate": room}
        report.append(row)
        print(json.dumps(row), flush=True)
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "clearance-screen.json", {"scope": "Conservative footprint and reach envelope, no rollout", "rooms": report})
    if len(rooms) < 2:
        return 1
    middle = (len(rooms) + 1) // 2
    write_json(args.output / "suite.json", {"schema": SCHEMA, "tasks": [STATION_CLOSE_TASK],
               "training_rooms": rooms[:middle], "evaluation_rooms": rooms[middle:],
               "seeds": args.seeds, "camera_size": 96})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
