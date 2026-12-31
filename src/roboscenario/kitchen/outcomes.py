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
    """Measure object motion, bilateral forces and support without teacher targets."""
    if hasattr(station, "score"):
        result = station.score(data)
        if result["passed"] and hasattr(station, "step_targets"):
            if len(station.step_targets) != len(result["step_ticks"]):
                raise ValueError("Each stage target needs a measured event")
            result["step_targets"] = list(station.step_targets)
        return result
    if getattr(station, "grasp_surface", None) == "panel":
        return _push_score(station, data)
    if getattr(station, "component", None):
        return _handle_score(station, data)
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
    placement = {}
    if lifted is None:
        error = "no_grasped_lift"
    elif getattr(station, "destination", None):
        # Score the observed object root, not the planned fingertip position.
        item = next(p for p in station.places if p.name == station.item)
        inverse = np.linalg.inv(body_frame(item.asset)[0])
        rotation = data["rotation"][:, index]
        roots = position + rotation @ inverse[:3, 3]
        delta = roots - getattr(station, "landing", station.receiver.root[:3, 3])
        distance = np.linalg.norm(delta[:, :2], axis=1)
        above = distance <= 0.025
        carried = _first(above & held, after=lifted)
        released = (jaws < 0.05).all(axis=1)
        upright = (rotation @ inverse[:3, 2])[:, 2] > 0.98
        slow = np.linalg.norm(data["velocity"][:, index], axis=1) < 0.01
        settled = above & upright & slow & (abs(delta[:, 2] - station.floor) < 0.002)
        settled &= supported & released
        events["carry"] = carried
        events["release"] = None if carried is None else _first(released, after=carried)
        events["place"] = None if carried is None else _first(settled, after=carried)
        placement = dict(destination=station.destination, placement_error_m=float(distance[-1]))
        if carried is None:
            error = "lost_before_destination"
        elif events["release"] is None or not released[-WINDOW:].all():
            error = "not_released"
        elif not settled[-WINDOW:].all():
            error = "not_settled_on_destination"
        elif getattr(station, "torso_locked", False):
            error = station.check_transfer(data, held, roots, lifted, carried)
    elif not raised[-WINDOW:].all():
        error = "lost_grasp"
    shifts = {}
    for j, name in enumerate(station.items):
        if j == index:
            continue
        pos = data["position"][:, j]
        shifts[name] = float(np.linalg.norm(pos - pos[0], axis=1).max())
        if shifts[name] > MAX_SHIFT_M or (data["jaw_n"][:, j] > 0.1).any():
            error = "disturbed_" + name
    extra = dict(other_shift_m=max(shifts.values(), default=0.0), shifts_m=shifts)
    if (data["contact_n"] > 0.1).any():
        error = "jaw_hit_fixture"
    if error is None and not _clear(station, data):
        error = "scenery_overlap"
    return dict(
        **({"expert": data["expert"]} if "expert" in data else {}),
        **extra,
        **placement,
        passed=error is None,
        failure=error,
        events=events,
        peak_rise_m=float(z.max()),
        final_delta_m=change[-1].tolist(),
    )


def _profile_height(profile, vertical):
    radius, height = np.asarray(profile).T
    span = radius * np.linalg.norm(vertical[:2])
    center = height * vertical[2]
    return (center - span).min(), (center + span).max()


def _boxes_overlap(delta, first, half, second, other):
    """Separating axes of two boxes, including tilted fixtures such as a swivel tap."""
    cross = np.cross(first.T[:, None], second.T).reshape(9, 3)
    axes = np.vstack((first.T, second.T, cross))
    lengths = np.linalg.norm(axes, axis=1)
    usable = lengths > 1e-9
    projections = axes[usable] / lengths[usable, None]
    extent = abs(projections @ first) @ half + abs(projections @ second) @ other
    return np.all(abs(projections @ delta) < extent - 0.001)


def _clear(station, data, *, moving=None, planned_roots=None, stride=10):
    """Conservative 25 Hz box screen for overlaps with frozen room geometry.

    Test projections on the room and moving box axes with a 1 mm tolerance.
    Resolve oblique scenery using its own axes as well. Sampling can reject
    a near miss and does not establish continuous collision freedom.
    """
    component = getattr(station, "component", None)
    if moving is None:
        moving = station.bodies if component else (station.item,)
    secondary = getattr(station, "secondary_surfaces", {})
    check_links = bool(secondary) or hasattr(station, "push_edge")
    objects = []
    base = station.arm.base
    rig = station.arm.rig
    centers, half, names = [], [], []
    oblique = {}
    # Check the same open interiors as the solver for multi-dish transfers.
    wells = getattr(station, "contact_wells", {})
    for p in station.places:
        p = wells.get(p.name, p)
        if getattr(station, "destination", None) and p.name == station.receiver.name:
            p = station.pad
        if p.name in moving:
            objects.append(
                (station.bodies.index(p.name), p.asset.parts, np.linalg.inv(body_frame(p.asset)[0]))
            )
            continue
        if p.name == base.name:
            continue
        R = p.root[:3, :3]
        angled = not np.allclose(R, R.round(), atol=1e-9)
        for b in p.asset.parts:
            if (
                component
                and p.name == station.support
                and (b.link == component[1].name or b.link in secondary)
            ):
                continue
            if b.visible or (b.collision and not p.asset.movable):
                if angled:
                    oblique[len(centers)] = R, b.half
                centers.append(R @ b.center + p.root[:3, 3])
                half.append(abs(R) @ b.half)
                names.append(p.name)
    c, h = np.array(centers), np.array(half)
    drive = getattr(station, "drive", None)
    links = {name: j.name for j in rig.joints for name in j.members}
    # The deck, bumper and column are fixed to the base. They sweep the
    # room along with the arm whenever the wheel motors drive the chassis.
    mobile = bool(drive) or "base_root" in data
    parts = [b for b in rig.asset.parts if b.visible and (mobile or b.name in links)]
    if len(objects) != len(moving):
        raise ValueError("Missing moving object")
    # For a moving approach the arm can sweep through an open door even
    # while its fingertips stay clear. Check in the rotating panel frame.
    # The multi-link check below already tests every door part and allows
    # intentional contact at the closing edge of a drop-down door.
    if component and drive and not check_links:
        panels = [
            p
            for p in component[0].asset.parts
            if p.link == component[1].name and p.visible and not p.name.endswith("_pull")
        ]
        door_centers = np.array([p.center for p in panels])
        door_extents = np.array([p.half for p in panels])
    if check_links:
        bank, primary = component
        other = [joint for joint in bank.asset.joints if joint != primary]
        surfaces = []
        for joint in (primary, *other):
            if joint != primary and joint.name not in secondary:
                continue
            values = (
                data["travel"] if joint == primary else data["other_drawers"][:, other.index(joint)]
            )
            geometry = [
                part for part in bank.asset.parts if part.link == joint.name and part.visible
            ]
            surfaces.append(
                (
                    joint,
                    values,
                    np.array([p.center for p in geometry]),
                    np.array([p.half for p in geometry]),
                    [p.name for p in geometry],
                )
            )
    # Plans already contain sampled configurations. Execution traces run at 250 Hz.
    if planned_roots is not None:
        stride = 1
    for i in range(0, len(data["q"]), stride):
        q = np.clip(data["q"][i], *station.model.limits.T)
        poses = rig.transforms(dict(zip(station.model.joint_names, q, strict=True)))
        if "base_root" in data:
            # A worktop can share a free-turning chassis with the preceding
            # drive. Contact can turn it slightly while the arm is loaded.
            mount = data["base_root"][i]
        elif drive:
            mount = drive.root(data["odometry"][i] if "odometry" in data else q)
        else:
            mount = base.root
        transforms = {key: mount @ value for key, value in poses.items()}
        moving_parts = [(parts, None, base.name)]
        if component:
            bank, joint = component
            slide = bank.root @ joint.transform(data["travel"][i])
            moving_parts.append(
                ([b for b in bank.asset.parts if b.link == joint.name], slide, station.item)
            )
        for index, body_parts, inverse in objects:
            if planned_roots is not None:
                moving_parts.append((body_parts, planned_roots[i], station.item))
                continue
            root = np.eye(4)
            root[:3, 3] = data["position"][i, index]
            root[:3, :3] = data["rotation"][i, index]
            moving_parts.append((body_parts, root @ inverse, station.bodies[index]))
        if check_links:
            # Neither moving fixture belongs in the frozen scenery. Test the
            # arm in each link frame, including the pull after it is released.
            for joint, values, centers_local, extents, part_names in surfaces:
                inverse = np.linalg.inv(bank.root @ joint.transform(values[i]))
                local = {key: inverse @ value for key, value in transforms.items()}
                for part in parts:
                    frame = local[links.get(part.name, "base")]
                    axes = frame[:3, :3]
                    pos = axes @ part.center + frame[:3, 3]
                    delta = pos - centers_local
                    near = np.flatnonzero(
                        (abs(delta) < extents + abs(axes) @ part.half - 0.002).all(axis=1)
                    )
                    for k in near:
                        if not (
                            abs(delta[k] @ axes) < extents[k] @ abs(axes) + part.half - 0.002
                        ).all():
                            continue
                        if not station.finger_contact(part, part_names[k], pos):
                            return False
        for obj, transform, name in moving_parts:
            for part in obj:
                if not part.visible:
                    continue
                mat = transforms[links.get(part.name, "base")] if transform is None else transform
                r = mat[:3, :3]
                center = r @ part.center + mat[:3, 3]
                extent = abs(r) @ part.half
                if mobile and transform is None and part.round_axis == "x":
                    # A rotating tire has a circular cross section. Its rotating
                    # bounding square would appear to penetrate the floor.
                    extent = (
                        abs(r[:, 0]) * part.half[0]
                        + np.linalg.norm(r[:, 1:], axis=1) * part.half[1]
                    )
                if component and drive and not check_links and transform is None and panels:
                    local = slide[:3, :3].T @ (center - slide[:3, 3])
                    axes = slide[:3, :3].T @ r
                    delta = local - door_centers
                    candidates = np.all(
                        abs(delta) < door_extents + abs(axes) @ part.half - 0.002, axis=1
                    )
                    if candidates.any() and np.any(
                        np.all(
                            abs(delta[candidates] @ axes)
                            < door_extents[candidates] @ abs(axes) + part.half - 0.002,
                            axis=1,
                        )
                    ):
                        return False
                near = np.flatnonzero(np.all(abs(c - center) < h + extent - 0.001, axis=1))
                if len(near) and part.profile:
                    # A tilted cup's narrow foot can clear a counter even
                    # when its cylindrical envelope extends below the top.
                    # Bound every revolved ring along the room's vertical.
                    low, high = _profile_height(part.profile, r[2])
                    near = [
                        j
                        for j in near
                        if center[2] + low < c[j, 2] + h[j, 2] - 0.001
                        and center[2] + high > c[j, 2] - h[j, 2] + 0.001
                    ]
                for j in near:
                    if transform is not None and names[j] == station.support:
                        continue
                    if (
                        name == station.item
                        and getattr(station, "destination", None) == "heat_trivet"
                        and names[j] == station.receiver.name
                        and transform[2, 3] >= station.receiver.center[2] + station.floor - 0.002
                    ):
                        # The concave lid's lip fits around the cork disc.
                        continue
                    if j in oblique and not _boxes_overlap(
                        center - c[j], r, part.half, *oblique[j]
                    ):
                        continue
                    if np.all(abs((center - c[j]) @ r) < h[j] @ abs(r) + part.half - 0.001):
                        return False
    return True


def _handle_score(station, data):
    """Require observed bilateral handle contact during travel and a stable release."""
    travel = data["travel"]
    jaw = data["jaw_n"][:, 0]
    held = (jaw > 0.2).all(axis=1)
    closing = station.closing
    bank, joint = station.component
    hinged = joint.pivot is not None
    if hinged:
        goal = abs(travel) <= np.deg2rad(1) if closing else travel >= station.goal_angle
    else:
        goal = abs(travel) <= 0.005 if closing else travel >= 0.17
    near_start = abs(travel - station.opening) < 0.01
    grasp = _first(held & near_start)
    gravity = hinged and station.gravity_open
    # Gravity can finish opening only after the robot pulls the handle
    # through a measured arc. Require free, settled motion after release.
    pulled = travel >= np.deg2rad(15) if gravity else goal
    reached = None if grasp is None else _first(held & pulled, after=grasp)
    free = (jaw < 0.1).all(axis=1)
    released = None if reached is None else _first(free & pulled, after=reached)
    settled = _first(free & goal, after=released) if gravity and released is not None else released
    others = float(np.abs(data["other_drawers"]).max(initial=0))
    if hinged:
        extra = dict(door_angle_rad=float(travel[-1]), peak_angle_rad=float(travel.max()))
    else:
        extra = dict(
            drawer_travel_m=float(travel[-1]),
            peak_travel_m=float(travel.max()),
            other_shift_m=others,
        )
    if closing or hinged:
        # For a gravity-assisted opening, the released pull continues
        # downward. Measure the robot's retreat from the actual release pose.
        index = released - WINDOW + 1 if gravity and released is not None else -1
        frame = bank.root @ joint.transform(travel[index])
        grip = station.grip_point if gravity else joint.handle
        handle = (frame @ [*grip, 1])[:3]
        outward = -frame[:3, 1]
        q = np.clip(data["q"][-1], *station.model.limits.T)
        pads = station.arm.points(dict(zip(station.model.joint_names, q, strict=True)))
        center = (pads["left_contact"] + pads["right_contact"]) / 2
        withdrawn = float((center - handle) @ outward)
        extra["withdrawal_m"] = withdrawn
    failure = None
    if closing and (travel[0] < (np.deg2rad(30) if hinged else 0.12) or not near_start[0]):
        failure = "invalid_opening"
    elif grasp is None or not near_start[: grasp + 1].all():
        failure = "no_handle_grasp"
    elif reached is None or not held[grasp : reached + 1].all():
        failure = "lost_handle"
    elif released is None or not free[released:].all():
        failure = "no_release"
    elif settled is None or not goal[settled:].all() or np.ptp(travel[-WINDOW:]) > 0.002:
        failure = "door_not_settled" if hinged else "drawer_not_settled"
    elif (closing or hinged) and withdrawn < 0.05:
        failure = "no_withdrawal"
    elif others > MAX_SHIFT_M:
        failure = "other_door_moved" if hinged else "other_drawer_moved"
    elif (data["contact_n"] > 0.1).any():
        failure = "jaw_hit_fixture"
    elif not _clear(station, data):
        failure = "scenery_overlap"
    events = {"grasp": grasp, "close" if closing else "open": reached, "release": released}
    if gravity:
        events.update(pull=reached, open=settled)
        if failure is None and not held[grasp : released - WINDOW + 1].all():
            failure = "lost_handle"
    return dict(
        passed=failure is None,
        failure=failure,
        events=events,
        **extra,
    )


def _push_score(station, data):
    """Require a robot-initiated push followed by unassisted settling."""
    travel = data["travel"]
    jaw = data["jaw_n"][:, 0]
    pushing = (jaw > 0.1).any(axis=1)
    contact = _first(pushing, window=5)
    pushed = _first(pushing & (travel <= station.opening - np.deg2rad(20)), window=5)
    released = None if pushed is None else _first(~pushing, after=pushed)
    shut = abs(travel) < np.deg2rad(1)
    closed = None if released is None else _first(shut, after=released)
    failure = None
    if (
        travel[0] < np.deg2rad(80)
        or contact is None
        or np.max(abs(travel[:contact] - station.opening)) > 0.01
    ):
        failure = "no_edge_push"
    elif pushed is None or pushed <= contact or not pushing[contact:pushed].all():
        failure = "short_push"
    elif released is None or pushing[released:].any():
        failure = "no_release"
    elif closed is None or not shut[closed:].all() or np.ptp(travel[-WINDOW:]) > 0.002:
        failure = "door_not_settled"
    elif data["contact_n"].max() > 0.1:
        failure = "jaw_hit_fixture"
    elif np.abs(data["other_drawers"]).max(initial=0) > MAX_SHIFT_M:
        failure = "other_fixture_moved"
    elif not _clear(station, data):
        failure = "scenery_overlap"
    return dict(
        passed=failure is None,
        failure=failure,
        door_angle_rad=float(travel[-1]),
        peak_angle_rad=float(travel.max()),
        events=dict(push=contact, release=released, close=closed),
    )
