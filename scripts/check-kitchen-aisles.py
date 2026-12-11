"""Screen original kitchens for routes from the entry to service stances."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig

from roboscenario.kitchen import write_json
from roboscenario.kitchen_navigation import fixture_footprints, plan_route
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK, register_tasks


def stance(station, radius, lateral_shift, extra_stand_off=0.):
    angle = np.deg2rad(station["yaw_deg"])
    forward = np.array([np.sin(angle), -np.cos(angle)])
    lateral = np.array([np.cos(angle), np.sin(angle)])
    _, depth, _ = station["size_m"]
    return (np.asarray(station["position_m"]) + (depth / 2 + radius + .17 + extra_stand_off) * forward
            + lateral_shift * lateral)


def measure(group, recipe, seed, radii, *, service_envelope=False):
    config = replace(TaskConfig.from_dict(group["config"]), cameras=())
    adapter = make_environment(config)
    try:
        adapter.reset(seed)
        sim = adapter.env.sim
        floors, obstacles = fixture_footprints(sim.model._model, sim.data._data)
        width, depth, _ = recipe["authored_envelope"]["size_m"]
        start = np.array([width / 2, -depth + 0.75])
        rows = []
        for radius in radii:
            for station in recipe["prep_stations"] + recipe.get("cold_storage", []):
                usable = []
                edge = min(.52,max(.08,station["size_m"][0]/2-.20))
                shifts = tuple(sorted({0.,-min(.24,edge),min(.24,edge),-edge,edge})) if service_envelope else (0.,-.24,.24)
                for stand_off in ((0.,.085,.17) if service_envelope else (0.,)):
                    for shift in shifts:
                        goal = stance(station,radius,shift,stand_off)
                        if service_envelope:
                            gap = np.maximum(np.maximum(obstacles[:,0]-goal,goal-obstacles[:,1]),0)
                            clear = np.all(np.linalg.norm(gap,axis=1)>=radius)
                            on_floor = np.any(np.all(goal>=floors[:,0]+radius,axis=1)
                                              &np.all(goal<=floors[:,1]-radius,axis=1))
                            if not clear or not on_floor:
                                continue
                        route = plan_route(start, goal, floors, obstacles, radius=radius, spacing=0.085)
                        if (route and np.linalg.norm(route[0] - start) < 0.12
                                and np.linalg.norm(route[-1] - goal) < 0.12):
                            cost = sum(np.linalg.norm(b - a) for a, b in zip(route, route[1:]))
                            usable.append((float(cost),goal,route,shift,stand_off))
                    if usable and service_envelope:
                        break
                row = {"station": station["name"], "appliance": station.get("appliance", station.get("kind")),
                       "disk_radius_m": radius, "route_found": bool(usable)}
                if usable:
                    cost,goal,route,shift,stand_off = min(usable, key=lambda item: item[0])
                    row.update({"goal_m": goal.tolist(), "travel_m": cost, "path_m": [x.tolist() for x in route]})
                    if service_envelope:
                        row.update(stance_lateral_m=shift,extra_front_stand_off_m=stand_off)
                rows.append(row)
        return {"room": group["room"], "seed": seed, "entry_m": start.tolist(), "stances": rows}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--service-envelope",action="store_true",
                        help="Screen bounded lateral approaches and check exact stance clearance")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    recipes = {room["name"]: room for key in ("training_rooms", "evaluation_rooms")
               for room in plan["suite"][key] if room.get("authored_envelope")}
    groups = [group for group in plan["groups"] if group["room"] in recipes
              and group["config"]["task"] == STATION_CLOSE_TASK and group["config"]["robots"] == ["PandaOmron"]]
    if len(groups) != len(recipes) or not groups:
        raise ValueError("Screen exactly one native setup per original kitchen")
    register_tasks()
    result = []
    for group in groups:
        row = measure(group,recipes[group["room"]],plan["suite"]["seeds"][0],(0.22,0.38),
                      service_envelope=args.service_envelope)
        result.append(row)
        print(group["room"], sum(x["route_found"] for x in row["stances"]), len(row["stances"]), flush=True)
    write_json(args.output, {"scope": "Native low-geometry disk paths, not a robot reach or task guarantee",
                             "service_envelope":args.service_envelope,"rooms": result})


if __name__ == "__main__":
    main()
