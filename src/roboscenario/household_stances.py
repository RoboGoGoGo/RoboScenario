"""Select a declared stationary setup without placing its base inside furniture."""

import numpy as np


def choose_stance(
    model,
    target,
    station,
    *,
    radius=0.13,
    distances=(0.62, 0.72, 0.82, 0.90),
    push_asset=None,
    preferred_direction=None,
    accept=None,
    base_height=None,
):
    import mujoco

    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    preferred = np.array(
        [1.0, 0, 0]
        if station == "desk"
        else [-1.0, 0, 0]
        if station in ("dresser", "media", "reading")
        else [0.0, -1.0, 0]
    )
    if preferred_direction is not None:
        preferred = np.asarray(preferred_direction, dtype=float)
    height = max(0.0, float(target[2]) - 0.01) if base_height is None else base_height
    floor = model.geom("floor").id
    floor_low = data.geom_xpos[floor, :2] - model.geom_size[floor, :2] + radius
    floor_high = data.geom_xpos[floor, :2] + model.geom_size[floor, :2] - radius
    obstacles = []
    source_bounds = []
    for i in range(model.ngeom):
        if not (model.geom_contype[i] or model.geom_conaffinity[i]):
            continue
        rotation = data.geom_xmat[i].reshape(3, 3)
        box = model.geom_aabb[i]
        center = data.geom_xpos[i] + rotation @ box[:3]
        half = abs(rotation) @ box[3:]
        if push_asset and (model.geom(i).name or "").startswith(push_asset + "_"):
            source_bounds.append((center, half))
        if center[2] + half[2] <= 0.04 or center[2] - half[2] >= height + 0.16:
            continue
        obstacles.append((center[:2], half[:2]))
    angles = (0, -22.5, 22.5, -45, 45, -67.5, 67.5, -90, 90, -112.5, 112.5, -135, 135, 180)
    candidates = sorted(
        (
            (abs(distance - distances[0]) / 0.25 + abs(angle) / 90, distance, angle)
            for distance in distances
            for angle in angles
        ),
        key=lambda row: row[0],
    )
    for _, distance, angle in candidates:
        theta = np.deg2rad(angle)
        rotation = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        outward = np.r_[rotation @ preferred[:2], 0.0]
        position = np.r_[target[:2] + outward[:2] * distance, height]
        if source_bounds:
            front = max(
                (center - target) @ outward + half @ abs(outward) for center, half in source_bounds
            )
            # Descend outside the object with enough shoulder-to-hand reach.
            # A clear pedestal alone can leave the hand folded against its base.
            source_height = max(center[2] + half[2] for center, half in source_bounds) - min(
                center[2] - half[2] for center, half in source_bounds
            )
            minimum_reach = 0.44 if source_height < 0.05 else 0.34
            if distance - front - 0.10 < minimum_reach:
                continue
        if np.any(position[:2] < floor_low) or np.any(position[:2] > floor_high):
            continue
        if all(np.any(abs(position[:2] - center) >= half + radius) for center, half in obstacles):
            if accept is None or accept(position, outward):
                return position, outward
    raise ValueError(
        "No clear stationary Panda base location can reach this asset; choose mobile manipulation or another setup"
    )
