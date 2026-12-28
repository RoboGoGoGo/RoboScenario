"""Physical event checks independent of the teacher trajectory or its phase boundaries."""

import numpy as np
from roboassets.solids import body_frame

from ..tasks import HOLD_TICKS, LIFT_M, MAX_SHIFT_M

WINDOW = HOLD_TICKS


def _first(mask, after=0, window=WINDOW):
    """End tick of the first sustained event, or None."""
    if len(mask) - after < window:
        return None
    hits = np.flatnonzero(
        np.lib.stride_tricks.sliding_window_view(mask[after:], window).all(axis=1)
    )
    return int(after + hits[0] + window - 1) if hits.size else None


def score(station, data):
    """Measure object motion, bilateral forces, release and support without teacher targets."""
    if getattr(station, "storage", None):
        from .storage import score as storage_score

        return storage_score(station, data)
    if station.pantry:
        from .pantry import score as pantry_score

        return pantry_score(station, data)
    if station.shuttle:
        from .shuttle import score as shuttle_score

        return shuttle_score(station, data)
    if station.fridge:
        from .fridge import score as fetch_score

        return fetch_score(station, data)
    if station.mobile:
        from .drive import score as delivery_score

        return delivery_score(station, data)
    if station.bare:
        from .counter import evaluate

        return evaluate(station, data)
    if station.board_moves:
        return _score_board(station, data)
    index = station.items.index(station.item)
    position = data["position"][:, index]
    change = position - position[0]
    z = change[:, 2]
    jaws = data["jaw_n"][:, index]
    supported = data["support_n"][:, index] > 0.1
    held = (jaws > 0.2).all(axis=1) & ~supported
    raised = held & (z >= LIFT_M)
    lifted = _first(raised)
    events = {"lift": lifted}
    error = None
    if station.skill == "hold":
        if (
            np.max(np.linalg.norm(change, axis=1)) > 0.002
            or jaws.any()
            or np.abs(data["q"] - data["q"][0]).max() > 0.003
            or not supported[-WINDOW:].all()
        ):
            error = "moved_during_hold"
    elif lifted is None:
        error = "no_grasped_lift"
    elif station.skill == "lift":
        if not raised[-WINDOW:].all():
            error = "lost_grasp"
    else:
        distance = np.linalg.norm(change[:, :2] - station.goal[:2], axis=1)
        rotation = data["rotation"][:, index]
        upright = (rotation @ rotation[0].T)[:, 2, 2] > 0.985
        still = np.linalg.norm(data["velocity"][:, index], axis=1) < 0.02
        delivered = held & (distance < 0.04) & (z > 0.06)
        release = (jaws == 0).all(axis=1)
        if station.landmark == "bowl":
            # The solver reports upward impulse from the actual hollow bowl.
            # Check the bottom contact height and clearance in the moving bowl frame too.
            bowl = station.items.index("bowl")
            objects = {p.name: p.asset for p in station.places}
            vessel = objects["bowl"].radial
            bottom, _, inner = vessel.sections[0]
            radius = objects[station.item].radial.foot
            delta = data["position"][:, bowl] - data["position"][0, bowl]
            radial = np.linalg.norm(change[:, :2] - station.goal[:2] - delta[:, :2], axis=1)
            inside = (radial + radius < inner) & (abs(z - delta[:, 2] - bottom) < 0.002)
            settled = (
                release
                & ~supported
                & upright
                & still
                & inside
                & (data["bowl_support_n"][:, index] > 0.1)
            )
        else:
            settled = release & supported & upright & still & (distance < 0.025) & (abs(z) < 0.002)
        arrived = _first(delivered, lifted)
        events["arrival"] = arrived
        if arrived is None or not held[lifted : arrived + 1].all():
            error = "lost_during_transfer"
        elif not settled[-WINDOW:].all():
            error = "not_settled_at_destination"
        else:
            events["settled"] = _first(settled, arrived)
    extra = {}
    if station.ingredients:
        shifts = {}
        for j, name in enumerate(station.items):
            if j == index:
                continue
            pos = data["position"][:, j]
            shifts[name] = float(np.linalg.norm(pos - pos[0], axis=1).max())
            if shifts[name] > MAX_SHIFT_M or (data["jaw_n"][:, j] > 0.1).any():
                error = "disturbed_" + name
        extra = dict(other_shift_m=max(shifts.values()), shifts_m=shifts)
    elif station.paired:
        other = 1 - index
        pos = data["position"][:, other]
        shift = float(np.linalg.norm(pos - pos[0], axis=1).max())
        extra = dict(other=station.items[other], other_shift_m=shift)
        if shift > MAX_SHIFT_M or (data["jaw_n"][:, other] > 0.1).any():
            error = "disturbed_other_cup"
    if (data["contact_n"] > 0.1).any():
        error = "jaw_hit_fixture"
    if error is None and not _clear(station, data):
        error = "scenery_overlap"
    return dict(
        **extra,
        passed=error is None,
        failure=error,
        events=events,
        peak_rise_m=float(z.max()),
        final_delta_m=change[-1].tolist(),
    )


def _clear(station, data, item=None, *, moving=()):
    """Conservative 25 Hz box screen for overlaps with frozen room geometry.

    Rooms use axis-aligned quarter-turn placements. Test projections on the
    room and moving box axes with a 1 mm tolerance. This can reject a near miss
    and does not establish continuous collision freedom.
    """
    moving = moving or (item or station.item,)
    objects = []
    base = station.arm.base
    rig = station.arm.rig
    centers, half, names = [], [], []
    door = {}
    companion = {}
    for p in station.places:
        if p.name in moving:
            objects.append(
                (station.items.index(p.name), p.asset.parts, np.linalg.inv(body_frame(p.asset)[0]))
            )
            continue
        if (
            station.pantry
            or station.skill == "swap"
            or (station.shuttle and station.landmark == "exchange")
        ) and p.name in station.items:
            continue
        if p.name == base.name or any(p.name == name for name, _ in station.board_moves):
            continue
        R = p.root[:3, :3]
        for b in p.asset.parts:
            if b.visible or (b.collision and not p.asset.movable):
                if (
                    (station.fridge or getattr(station, "storage", None))
                    and p.name == station.support
                    and b.link == station.door.name
                ):
                    door[len(names)] = b
                    fridge = p
                if getattr(station, "storage", None) == "open_drawer" and p.name in station.items:
                    companion[len(names)] = b
                    second = station.items.index(p.name)
                    frame = np.linalg.inv(body_frame(p.asset)[0])
                centers.append(R @ b.center + p.root[:3, 3])
                half.append(abs(R) @ b.half)
                names.append(p.name)
    c, h = np.array(centers), np.array(half)
    links = {name: j.name for j in rig.joints for name in j.members}
    parts = [b for b in rig.asset.parts if (station.mobile or b.name in links) and b.visible]
    if len(objects) != len(moving):
        raise ValueError("Missing moving object")
    if station.surface == "bowl" and "bowl" in station.items:
        bowl = next(p for p in station.places if p.name == "bowl")
        profile = np.array(bowl.asset.radial.sections)
        inverse_bowl = np.linalg.inv(body_frame(bowl.asset)[0])
    for i in range(0, len(data["q"]), 10):
        if companion:
            body = np.eye(4)
            body[:3, :3] = data["rotation"][i, second]
            body[:3, 3] = data["position"][i, second]
            other = body @ frame
            for j, b in companion.items():
                c[j] = other[:3, :3] @ b.center + other[:3, 3]
                h[j] = abs(other[:3, :3]) @ b.half
        if door:
            leaf = fridge.root @ station.door.transform(data["door_q"][i])
            for j, b in door.items():
                c[j] = leaf[:3, :3] @ b.center + leaf[:3, 3]
                h[j] = abs(leaf[:3, :3]) @ b.half
        q = np.clip(data["q"][i], *station.model.limits.T)
        if station.mobile:
            # The bounding square of a spinning cylindrical tire would cut into the floor.
            # Screen the round wheel assembly at its fixed axle instead.
            q[:2] = 0
        poses = rig.transforms(dict(zip(station.model.joint_names, q, strict=True)))
        mount = data["base_pose"][i] if station.mobile else base.root
        transforms = {key: mount @ value for key, value in poses.items()}
        moving_parts = [(parts, None)]
        for index, body_parts, inverse in objects:
            root = np.eye(4)
            root[:3, 3] = data["position"][i, index]
            root[:3, :3] = data["rotation"][i, index]
            moving_parts.append((body_parts, root @ inverse))
        for obj, transform in moving_parts:
            for part in obj:
                if not part.visible:
                    continue
                mat = transforms[links.get(part.name, "base")] if transform is None else transform
                r = mat[:3, :3]
                center = r @ part.center + mat[:3, 3]
                near = np.flatnonzero(
                    np.all(abs(c - center) < h + abs(r) @ part.half - 0.001, axis=1)
                )
                for j in near:
                    if j in door:
                        # The solver handles finger contact with the pull bar.
                        if door[j].name == station.pull.name and part.name in (
                            "left_pad",
                            "right_pad",
                        ):
                            continue
                        local = leaf[:3, :3].T
                        # Project both oriented boxes onto face normals and all edge cross products.
                        u = local @ r
                        axes = np.vstack(
                            (np.eye(3), u.T, np.cross(np.eye(3)[:, None], u.T).reshape(-1, 3))
                        )
                        axes = axes[np.linalg.norm(axes, axis=1) > 1e-7]
                        axes /= np.linalg.norm(axes, axis=1)[:, None]
                        if np.any(
                            abs(axes @ local @ (center - c[j]))
                            >= abs(axes) @ door[j].half + abs(axes @ u) @ part.half - 0.001
                        ):
                            continue
                    if (
                        station.surface == "bowl"
                        and "bowl" in station.items
                        and names[j] in ("bowl", "right_bowl")
                    ):
                        bowl_index = station.items.index(names[j])
                        # Its bounding box fills the cavity. The dynamic bowl
                        # instead collides with the food and finger probes.
                        if transform is not None:
                            continue
                        # Test the entire link box against the inscribed cavity,
                        # using its lowest point and the narrowest wall section.
                        rotation = data["rotation"][i, bowl_index] @ inverse_bowl[:3, :3]
                        origin = (
                            data["position"][i, bowl_index]
                            + data["rotation"][i, bowl_index] @ inverse_bowl[:3, 3]
                        )
                        far = abs(rotation.T @ (center - origin)) + abs(rotation.T @ r) @ part.half
                        low = (rotation.T @ (center - origin))[2] - (
                            abs(rotation.T @ r) @ part.half
                        )[2]
                        radius = np.interp(low, profile[:, 0], profile[:, 2], left=0.0)
                        if low > profile[-1, 0] or np.linalg.norm(far[:2]) < radius * np.cos(
                            np.pi / bowl.asset.radial.sides
                        ):
                            continue
                    if transform is not None and (
                        names[j] == station.support
                        or (station.mobile and names[j] == station.drive.destination)
                        or (station.board_moves and names[j] == station.surface)
                        or (
                            (station.skill == "stack" or station.shuttle)
                            and names[j] in station.items
                        )
                    ):
                        # Mug contact with this worktop is resolved by the solver.
                        continue
                    if np.all(abs((center - c[j]) @ r) < h[j] @ abs(r) + part.half - 0.001):
                        return False
    return True


def _score_board(station, data):
    """Check transfers in instruction order, independent of teacher timing."""
    from .station import BOARD, BOARD_X

    pos = data["position"]
    change = pos - pos[0]
    b = station.items.index(BOARD)
    board = next(p for p in station.places if p.name == BOARD)
    height = board.bounds[1, 2] - board.bounds[0, 2]
    targets = dict(station.board_moves)
    events, shifts = {}, {}
    first = station.items.index(station.item)

    def result(error=None):
        return dict(
            passed=error is None,
            failure=error,
            events=events,
            placements=[dict(item=k, side=v) for k, v in station.board_moves],
            shifts_m=shifts,
            other_shift_m=max(shifts.values(), default=0.0),
            peak_rise_m=float(change[:, first, 2].max()),
            final_delta_m=change[-1, first].tolist(),
        )

    if (data["contact_n"] > 0.1).any():
        return result("jaw_hit_fixture")
    for j, name in enumerate(station.items):
        if name not in targets:
            shifts[name] = float(np.linalg.norm(change[:, j], axis=1).max())
            if shifts[name] > MAX_SHIFT_M or (data["jaw_n"][:, j] > 0.1).any():
                return result("disturbed_" + name)

    previous = 0
    for name, side in station.board_moves:
        j = station.items.index(name)
        jaws = data["jaw_n"][:, j]
        if (jaws[: previous + 1] > 0.1).any() or np.linalg.norm(
            change[: previous + 1, j], axis=1
        ).max() > 0.005:
            return result("wrong_order")
        counter = data["support_n"][:, j] > 0.1
        on_board = data["board_support_n"][:, j] > 0.1
        held = (jaws > 0.2).all(axis=1) & ~counter & ~on_board
        z = change[:, j, 2]
        lift = _first(held & (z >= 0.08), previous)
        events[name + "_lift"] = lift
        if lift is None:
            return result("no_grasped_lift")
        offset = station.arm.base.root[:2, 0] * BOARD_X[side]
        distance = np.linalg.norm(pos[:, j, :2] - pos[:, b, :2] - offset, axis=1)
        arrival = _first(held & (distance < 0.04) & (z > 0.06), lift)
        events[name + "_arrival"] = arrival
        if arrival is None or not held[lift : arrival + 1].all():
            return result("lost_during_transfer")
        rotation = data["rotation"][:, j]
        upright = (rotation @ rotation[0].T)[:, 2, 2] > 0.985
        placed = (
            (jaws == 0).all(axis=1)
            & ~counter
            & on_board
            & upright
            & (distance < 0.02)
            & (abs(z - change[:, b, 2] - height) < 0.002)
        )
        settled = _first(placed, arrival)
        events[name + "_settled"] = settled
        # Measure residual motion over 100 ms to tolerate sub-tick contact jitter.
        if (
            settled is None
            or not placed[-WINDOW:].all()
            or np.ptp(pos[-WINDOW:, j], axis=0).max() > 0.001
        ):
            return result("not_settled_at_destination")
        if (jaws[settled:] > 0.1).any() or np.linalg.norm(
            pos[settled:, j] - pos[settled, j], axis=1
        ).max() > 0.005:
            return result("disturbed_" + name)
        previous = settled
    if not all(_clear(station, data, name) for name in targets):
        return result("scenery_overlap")
    return result()
