"""Native clearance and manual-force acceptance for the stocked kitchen layout."""

import json
from pathlib import Path

from .kitchen import digest
from .kitchen_navigation import fixture_footprints, plan_route
from .kitchen_parts import PARTS


def audit_access(scene, raw, seed, output):
    """Check full appliance travel separately from a simplified aisle screen."""
    mj, np, model, data = scene.mj, scene.np, scene.model, scene.data
    signature = mj.mjtState.mjSTATE_INTEGRATION
    saved = np.empty(mj.mj_stateSize(model, signature))
    mj.mj_getState(model, data, saved, signature)

    def restore():
        mj.mj_setState(model, data, saved, signature)
        mj.mj_forward(model, data)

    rows = []
    for key in PARTS:
        restore()
        scene.select(key)
        initial = scene.fraction
        scene.move(1)
        opened = scene.fraction
        travel = float(data.qpos[scene.qpos])
        endpoint = float(model.jnt_range[scene.joint, 0 if scene.stroke < 0 else 1])
        native_fraction = travel / endpoint
        scene.move(0)
        closed = scene.fraction
        rows.append(
            {
                "part": key,
                "initial": initial,
                "opened": opened,
                "closed": closed,
                "travel_rad" if scene.hinge else "travel_m": travel,
                "native_range_fraction": native_fraction,
                "passed": initial < 0.03
                and opened > 0.97
                and closed < 0.03
                and (key not in ("fridge", "freezer") or native_fraction > 0.97),
            }
        )

    sweeps = []
    for key in ("fridge", "freezer"):
        restore()
        scene.select(key)
        own = [
            i
            for i in range(model.ngeom)
            if int(model.geom_bodyid[i]) in scene.moving
            and (model.geom_contype[i] or model.geom_conaffinity[i])
        ]
        external = np.asarray(
            [
                i
                for i in range(model.ngeom)
                if (model.geom_contype[i] or model.geom_conaffinity[i])
                and not model.geom(i).name.startswith(
                    (scene.part.fixture + "_", "floor_", "robot0_", "gripper0_", "mobilebase0_")
                )
            ],
            dtype=np.intp,
        )
        samples = []
        endpoint = float(model.jnt_range[scene.joint, 1])
        for fraction in np.linspace(0, 1, 37):
            # This is a geometric sweep, separate from the force-driven checks above.
            data.qpos[scene.qpos] = endpoint * fraction
            mj.mj_forward(model, data)
            nearest, obstructions = 0.25, []
            for left in own:
                delta = data.geom_xpos[external] - data.geom_xpos[left]
                radius = model.geom_rbound[left] + model.geom_rbound[external] + nearest
                candidates = external[np.einsum("ij,ij->i", delta, delta) < radius**2]
                for right in candidates:
                    distance = float(
                        mj.mj_geomDistance(model, data, left, int(right), nearest, None)
                    )
                    nearest = min(nearest, distance)
                    if distance < -0.003:
                        obstructions.append(
                            [model.geom(left).name, model.geom(right).name, distance]
                        )
            samples.append(
                {"fraction": float(fraction), "clearance_m": nearest, "obstructions": obstructions}
            )
        sweeps.append(
            {"part": key, "samples": samples, "passed": not any(x["obstructions"] for x in samples)}
        )

    restore()
    for key in ("fridge", "freezer"):
        scene.select(key)
        scene.move(1)
    floors, obstacles = fixture_footprints(model, data)
    width, depth, _ = raw["room"]["authored_envelope"]["size_m"]
    cold = raw["room"]["cold_storage"][0]
    angle = np.deg2rad(cold["yaw_deg"])
    front = np.array([np.sin(angle), -np.cos(angle)])
    # Stand beyond the fully extended drawer, leaving room for a 56 cm disk.
    goal = np.asarray(cold["position_m"]) + front * 1.25
    start = np.array([width / 2, -depth + 0.40])
    route = plan_route(start, goal, floors, obstacles, radius=0.28)
    route_passed = (
        bool(route)
        and np.linalg.norm(route[0] - start) < 0.12
        and np.linalg.norm(route[-1] - goal) < 0.12
    )
    result = {
        "manifest_sha256": digest(raw),
        "seed": seed,
        "scope": "Manual simulator forces, full geometric appliance sweeps and a 56 cm disk aisle screen; no robot control or navigation score.",
        "fixture_actions": rows,
        "appliance_sweeps": sweeps,
        "entry_to_open_fridge": {
            "radius_m": 0.28,
            "start_m": start.tolist(),
            "goal_m": goal.tolist(),
            "path_m": [x.tolist() for x in route],
            "passed": bool(route_passed),
        },
        "passed": all(x["passed"] for x in rows + sweeps) and bool(route_passed),
    }
    restore()
    Path(output).write_text(json.dumps(result, indent=2) + "\n")
    return 0 if result["passed"] else 1
