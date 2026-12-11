"""Validate the final posed appliance and cabinet geometry after native reset."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import mujoco
import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks


def fixture_bounds(fixture):
    p, px, py, pz = fixture.get_ext_sites(relative=False)
    return p, px - p, py - p, float(pz[2])


def verify(group, room, seed, *, require_wall_fit=False):
    source = TaskConfig.from_dict(group["config"])
    adapter = make_environment(replace(source, cameras=(), kwargs={
        k: v for k, v in source.kwargs.items() if k != "camera_vertical_fov_deg"
    }))
    try:
        adapter.reset(seed)
        native = adapter.env
        m, d = native.sim.model._model, native.sim.data._data
        stations = room["prep_stations"]
        own = [[] for _ in stations]
        for index in range(m.ngeom):
            geom = m.geom(index)
            if not (m.geom_contype[index] or m.geom_conaffinity[index]):
                continue
            for ids, station in zip(own, stations, strict=True):
                if f"_{station['name']}_" in geom.name:
                    ids.append(index)
                    break
        intersections, appliances, cabinets = [], [], []
        for i, (station, indexes) in enumerate(zip(stations, own, strict=True)):
            if not indexes:
                raise ValueError(f"Missing collision geometry for {station['name']}")
            appliance = station.get("appliance")
            if appliance:
                unit = native.fixtures[f"{appliance}_{station['name']}"]
                worktop = native.fixtures[f"worktop_{station['name']}"]
                if station.get("microwave_shelf_gap_m") is not None:
                    shelf = native.fixtures[f"microwave_shelf_{station['name']}"]
                    rotation = native.sim.data.get_body_xmat(shelf.root_body)
                    center = native.sim.data.get_body_xpos(shelf.root_body)
                    dims = np.asarray(shelf.size)
                    ux, uy = rotation[:, 0] * dims[0], rotation[:, 1] * dims[1]
                    a, top = center - (ux + uy) / 2, float(center[2] + dims[2] / 2)
                else:
                    a, ux, uy, top = fixture_bounds(worktop)
                q, qx, qy, _ = fixture_bounds(unit)
                lower = float(q[2])
                footprint = [q, q + qx, q + qy, q + qx + qy]
                local = [[float((v - a) @ axis / (axis @ axis)) for axis in (ux, uy)]
                         for v in footprint]
                position_ok = bool(np.min(local) >= -0.045 and np.max(local) <= 1.045)
                # Built-in sink and cooktop bodies are intentionally recessed into the counter.
                support_ok = lower <= top + 0.04 and lower >= top - (0.51 if appliance in ("sink", "stovetop") else 0.055)
                appliances.append({"station": station["name"], "kind": appliance,
                                   "footprint_in_worktop": position_ok,
                                   **({"support": "wall_shelf"} if station.get("microwave_shelf_gap_m") is not None
                                      else {}),
                                   "base_minus_surface_m": lower - top, "support_height_ok": support_ok})
            width, depth, _ = room["authored_envelope"]["size_m"]
            axes = np.array([[0., -depth], [width, 0.]])
            angle = np.deg2rad(station["yaw_deg"])
            back = np.array([-np.sin(angle), np.cos(angle)])
            wall_axis = int(np.abs(back).argmax())
            for k in range(station.get("wall_cabinets", 0)):
                name = f"upper_cabinet_{k + 1}_{station['name']}"
                cabinet = native.fixtures[name]
                p, dx, dy, _ = fixture_bounds(cabinet)
                corners = np.array([p, p + dx, p + dy, p + dx + dy])[:, :2]
                positive = back[wall_axis] > 0
                face = corners[:, wall_axis].max() if positive else corners[:, wall_axis].min()
                margin = (axes[1, wall_axis] - face) if positive else (face - axes[0, wall_axis])
                backed = abs(back[wall_axis]) > 0.99 and -0.005 <= margin <= 0.045
                if wall_axis == 1 and not positive:
                    middle = width / 2
                    entry = room["authored_envelope"]["entry_width_m"] / 2
                    backed = backed and (
                        corners[:, 0].max() <= middle - entry or corners[:, 0].min() >= middle + entry
                    )
                cabinets.append({"name": name, "back_to_wall_m": float(margin), "wall_backed": bool(backed)})
            for j, others in enumerate(own[i + 1:], i + 1):
                right = np.array(others, dtype=np.intp)
                if not len(right):
                    continue
                for left in indexes:
                    delta = d.geom_xpos[right] - d.geom_xpos[left]
                    near = m.geom_rbound[left] + m.geom_rbound[right] + 0.05
                    for idx in right[np.einsum("ij,ij->i", delta, delta) < near ** 2]:
                        dist = mujoco.mj_geomDistance(m, d, left, int(idx), 0.05, None)
                        if dist < -0.003:
                            intersections.append({
                                "stations": [station["name"], stations[j]["name"]],
                                "geoms": [m.geom(left).name, m.geom(int(idx)).name],
                                "penetration_m": -float(dist),
                            })
        return {
            "room": room["name"], "seed": seed, "stations": len(stations),
            "appliances": appliances, "upper_cabinets": cabinets, "cross_station_intersections": intersections,
            "passed": not intersections and all(
                row["footprint_in_worktop"] and row["support_height_ok"] for row in appliances
            ) and (not require_wall_fit or all(row["wall_backed"] for row in cabinets)),
        }
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-wall-fit", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    register_tasks()
    rooms = {room["name"]: room for split in ("training_rooms", "evaluation_rooms")
             for room in plan["suite"][split] if room.get("authored_envelope")}
    groups = [g for g in plan["groups"] if g["room"] in rooms
              and g["config"]["task"] == STATION_CLOSE_TASK and g["config"]["robots"] == ["PandaOmron"]]
    if not groups or len(groups) != len(rooms):
        raise ValueError("Qualify one native station configuration per original room")
    rows = []
    for g in groups:
        for seed in plan["suite"]["seeds"]:
            row = verify(g, rooms[g["room"]], seed, require_wall_fit=args.require_wall_fit)
            rows.append(row)
            print(json.dumps(row), flush=True)
    write_json(args.output, {
        "scope": "Native reset appliance footprints and cross-station contacts, not task success",
        "require_wall_fit": args.require_wall_fit,
        "plan_sha256": digest(plan), "rooms": rows,
    })
    return int(not all(row["passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
