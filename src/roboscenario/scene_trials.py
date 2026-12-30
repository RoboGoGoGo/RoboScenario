"""One executable scene description for the workspace, sensor capture and independent replay."""

from dataclasses import replace

import numpy as np
import roboassets as ra
from roboassets.robots.door import door_operator
from roboassets.robots.inspection import inspection_head
from robophysics.mounted_sensors import probe_loads

from . import mobile, scara, workspace
from .asset_room import FurnishedRoom
from .kitchen.station import build_station
from .sensor_sources import KitchenArm, Mobile, Relay
from .shuffle import KITCHENS, LEGACY_KITCHENS
from .tasks import TASKS as SIMPLE_TASKS

FORMAT = "roboscenario.scene-trial/1"
MOUNTS = {"left": (-0.38, -0.32), "right": (0.38, -0.32), "rear": (0.0, 0.4)}


def manipulation_catalog():
    return [
        dict(id=room, tasks=len(SIMPLE_TASKS), goals=[t.action for t in SIMPLE_TASKS])
        for room in KITCHENS
    ]


def manipulation_control(scene, task):
    if task not in ("lift", "put") and scene in LEGACY_KITCHENS:
        return None
    if scene in (*KITCHENS, *LEGACY_KITCHENS) and any(t.action == task for t in SIMPLE_TASKS):
        return "teacher"
    return None


def _room(name):
    if name == workspace.BENCH:
        bench = scara.RelayBench()
        return FurnishedRoom(name, (bench.table, bench.arm.base, *bench.objects), ())
    return workspace._room(name)


def _door(p, j):
    # The operator mounts on the jamb of clockwise full-height swing doors.
    return (
        j.name == "leaf"
        and j.axis == (0, 0, -1)
        and j.pivot is not None
        and j.travel >= 1.4
        and any(
            part.collision
            and part.link == j.name
            and part.size[2] > 1.9
            and part.size[0] > 0.7
            and abs(part.center[1] - j.pivot[1] - part.size[1] / 2) < 0.001
            and abs(part.center[0] - j.pivot[0] - part.size[0] / 2) < 0.001
            for part in p.asset.parts
        )
    )


def _operator(p, j):
    pivot = (p.root @ np.r_[j.pivot, 1])[:3] + [0, 0, 1.95]
    robot = door_operator()
    return ra.Place("operator", robot.asset, pivot, p.yaw), robot


def _survey(room, mount):
    if mount not in MOUNTS:
        raise ValueError("Unknown camera mount")
    bounds = np.concatenate([p.bounds for p in room.places])
    low, high = bounds.min(axis=0), bounds.max(axis=0)
    origin = (low + high) / 2
    origin[:2] += np.array(MOUNTS[mount]) * (high - low)[:2]
    origin[2] = high[2] + 0.23
    robot = inspection_head()
    return ra.Place("inspector", robot.asset, origin), robot


def _sensors(place):
    return [s.name for s in place.asset.sensors]


def describe(name):
    scene = workspace.describe(name)
    room = _room(name)
    places = {p.name: p for p in room.places}
    for t in scene["tasks"]:
        p = places[t["subject"]]
        t["sensors"] = _sensors(p) if t["kind"] != "fixture" else []
        if t["kind"] == "fixture":
            j = next(j for j in p.asset.joints if j.name == t["goal"])
            if _door(p, j):
                base, rig = _operator(p, j)
                t["operator"] = workspace._instance(base, rig)
                t["sensors"] = _sensors(base)
            else:
                t["tracking"] = {}
                for mount in ("front", "side", "above"):
                    base, rig, _ = _tracking_mount(p, j, mount)
                    t["tracking"][mount] = workspace._instance(base, rig)
                t["sensors"] = _sensors(base)
    mounts = {}
    for name in MOUNTS:
        base, rig = _survey(room, name)
        mounts[name] = workspace._instance(base, rig)
    scene["mounts"] = mounts
    # Prefer a task object over the room shell.
    target = next((p for p in room.places if p.asset.joints), None)
    if room.name == workspace.BENCH:
        target = places["scara_pick_robot"]
    if target is None:
        target = max(
            (p for p in room.places if p.asset.movable),
            default=room.places[0],
            key=lambda p: np.prod(np.ptp(p.bounds, axis=0)),
        )
    scene["tasks"].append(
        dict(
            id="inspection",
            kind="inspection",
            goal="inspect",
            subject="inspector",
            target=target.name,
            controls=["track", "hold"],
            sensors=_sensors(base),
        )
    )
    return scene


class Articulated:
    """Stationary surroundings and a recorded fixture or robot joint trace."""

    world = None
    roots = {}

    def __init__(self, room, base, rig, focus, hz, action):
        self.room, self.base, self.rig, self.focus, self.hz, self.action = (
            room,
            base,
            rig,
            focus,
            hz,
            action,
        )
        self.places = room.places
        self.stationary = [p for p in self.places if p != base]
        self.component = None
        if rig:
            self.joints = [j.name for j in rig.joints]

    def visuals(self):
        return self.room.visuals(label_resolution=0)

    def pose(self, tick, view):
        q = self.q[tick]
        obs = {"q": q, "v": self.v[tick]}
        positions = None
        if self.rig:
            positions = {
                j.name: float(np.clip(x, j.lower, j.upper))
                for j, x in zip(self.rig.joints, q, strict=True)
            }
            if view:
                view.set_robot(self.base.name, self.rig, positions)
        if self.component and view:
            p, j = self.component
            view.set_joint(p.name, j.name, self.travel[tick])
        return self.base.root, positions, obs


def inspection_instruction(target):
    return f"Point the inspection camera at {target.replace('_', ' ')}."


def tracking_instruction(subject, joint):
    return (
        f"Track the {joint.replace('_', ' ')} on the {subject.replace('_', ' ')} with the camera."
    )


def roller_instruction(subject):
    return f"Push {subject.replace('_', ' ')} open with the roller."


def _inspection(room, control, mount, target):
    base, rig = _survey(room, mount)
    subject = next((p for p in room.places if p.name == target), None)
    if subject is None or control not in ("track", "hold"):
        raise ValueError("Select a scene object and inspection controller")
    origin = np.array(base.center)
    aim = np.mean(subject.bounds, axis=0)
    delta = aim - origin
    yaw = np.arctan2(delta[1], delta[0])
    base = replace(base, yaw=float(yaw))
    s = Articulated(
        replace(room, places=(*room.places, base)), base, rig, [target], 50, "joint_position"
    )
    tilt = np.arctan2(-delta[2], np.linalg.norm(delta[:2]))
    start = np.array([-0.64, max(0, tilt - 0.35)])
    t = np.linspace(0, 1, 51)[:, None]
    s.q = start + (np.array([0, tilt]) - start) * (
        t * t * (3 - 2 * t) if control == "track" else t * 0
    )
    s.v = np.diff(s.q, axis=0, prepend=s.q[:1]) * s.hz
    frame = rig.asset.sensors[0].site_frame(
        base.asset, robot=rig, positions=dict(zip(s.joints, s.q[-1], strict=True))
    )
    forward = (base.root @ frame)[:3, 0]
    error = float(np.rad2deg(np.arccos(np.clip(forward @ delta / np.linalg.norm(delta), -1, 1))))
    return (
        s,
        inspection_instruction(target),
        s.q[1:],
        dict(passed=error <= 2, angle_error_deg=error, method="prescribed_pan_tilt", target=target),
    )


def _tracking_mount(p, j, mount):
    """Position a local inspection head relative to the reset link, facing the fixture."""
    parts = [part for part in p.asset.parts if part.link == j.name and part.visible]
    centers = np.array([part.center for part in parts])
    radii = np.array([part.half for part in parts])
    low, high = (centers - radii).min(axis=0), (centers + radii).max(axis=0)
    anchor = (low + high) / 2
    offset = {"front": (0, -1, 0.55), "side": (1, -0.4, 0.55), "above": (0, -0.4, 1)}
    if mount not in offset:
        raise ValueError("Unknown tracking mount")
    distance = max(
        0.55, 1.25 * np.linalg.norm(high - low), j.travel * 2.4 if j.pivot is None else 0
    )
    origin = anchor + distance * np.array(offset[mount])
    delta = p.root[:3, :3] @ (anchor - origin)
    robot = inspection_head()
    base = ra.Place(
        "inspector",
        robot.asset,
        (p.root @ np.r_[origin, 1])[:3],
        float(np.arctan2(delta[1], delta[0])),
    )
    return base, robot, np.r_[anchor, 1]


def _follow(room, p, j, task, mount):
    """Track a separately driven fixture. Only the head positions are imitation targets."""
    base, rig, anchor = _tracking_mount(p, j, mount)
    probe = replace(room, places=(p,)).probe(task.component, effort=20, record=True)
    s = Articulated(
        replace(room, places=(*room.places, base)),
        base,
        rig,
        [task.component],
        50,
        "joint_position",
    )
    s.component = p, j
    # Sample the 500 Hz fixture simulation at the head's control ticks.
    stride = round(1 / (s.hz * probe["dt_s"]))
    if not np.isclose(stride * s.hz * probe["dt_s"], 1) or probe["steps"] % stride:
        raise ValueError("Incompatible fixture step")
    s.travel = probe.pop("q")[::stride]
    local = np.linalg.inv(base.root) @ p.root
    x, y, z = np.array([(local @ j.transform(q) @ anchor)[:3] for q in s.travel]).T
    desired = np.stack([np.arctan2(y, x), np.arctan2(-z, np.hypot(x, y))], axis=1)
    s.q = np.empty_like(desired)
    s.q[0] = desired[0] - [0.14, 0.09]
    for i, goal in enumerate(desired[:-1]):
        step = np.clip(goal - s.q[i], -2 / s.hz, 2 / s.hz)
        s.q[i + 1] = np.clip(s.q[i] + step, [-3.14, -0.2], [3.14, 1.58])
    s.v = np.diff(s.q, axis=0, prepend=s.q[:1]) * s.hz
    pan, tilt = s.q.T
    axis = np.stack([np.cos(tilt) * np.cos(pan), np.cos(tilt) * np.sin(pan), -np.sin(tilt)])
    direction = np.stack([x, y, z])
    error = np.rad2deg(
        np.arccos(
            np.clip((axis * direction).sum(axis=0) / np.linalg.norm(direction, axis=0), -1, 1)
        )
    )
    return (
        s,
        tracking_instruction(p.name, j.name),
        s.q[1:],
        dict(
            method="fixture_tracking",
            angle_error_deg=float(error[-1]),
            passed=bool(error[-1] <= 5),
            fixture=probe,
        ),
    )


def _push(room, p, j, task, control):
    if not _door(p, j) or control not in ("push", "off"):
        raise ValueError("Incompatible operator or command")
    base, rig = _operator(p, j)
    # Only the selected fixture and roller participate in the contact solve.
    session = replace(room, places=(p, base)).mount_arm(base.name, rig=rig, link_contacts=True)
    s = Articulated(
        replace(room, places=(*room.places, base)), base, rig, [p.name], 500, "joint_effort"
    )
    s.component = p, j
    s.contact_parts = session.contact_parts
    key = session.world.key(task.component, "q")
    states = [session.world.observe()]
    loads = [np.zeros((len(s.contact_parts), 4))]
    hits = 0
    for i in range(500):
        q, v = states[-1]["arm.q"][0], states[-1]["arm.v"][0]
        torque = (
            np.clip(80 * (min(1.4, i * 0.0038) - q) - 5 * v, -55, 55) if control == "push" else 0.0
        )
        states.append(session.step({"sweep": torque}))
        loads.append(probe_loads(session.world))
        if loads[-1].any() and any(
            e["other_name"] == task.component for e in session.contact_events()
        ):
            hits += 1
    s.loads = np.stack(loads)
    s.q = np.stack([x["arm.q"] for x in states])
    s.v = np.stack([x["arm.v"] for x in states])
    s.travel = [float(x[key]) for x in states]
    actions = np.stack([x["arm.effort"] for x in states[1:]])
    return (
        s,
        roller_instruction(p.name),
        actions,
        dict(
            method="roller_contact",
            passed=bool(hits and s.travel[-1] >= task.goal),
            contact_ticks=hits,
            driven_q=s.travel[-1],
            task=dict(unit=task.unit, goal=task.goal),
            fixture_effort=0.0,
        ),
    )


def execute(
    scene,
    task,
    control,
    mount=None,
    target=None,
    seed=None,
    design=None,
    object=None,
    cooking=False,
    fixed_object=False,
):
    # Old capture manifests predate the gas range and separate lids.
    if type(cooking) is not bool or (cooking and seed is None):
        raise ValueError("Invalid kitchen equipment selection")
    if type(fixed_object) is not bool or (fixed_object and not cooking):
        raise ValueError("Fixed targets require a kitchen recording")
    if manipulation_control(scene, task) == "teacher":
        from .kitchen.outcomes import score
        from .kitchen.trials import execute as simulate
        from .tasks import resolve, shuffle

        if control != "teacher" or mount is not None or target is not None:
            raise ValueError("Invalid pickup controller")
        legacy = scene in LEGACY_KITCHENS
        from .kitchen.ingredients import overrides

        choices = overrides(design)
        expected = shuffle(
            seed, task, legacy=legacy, object_key=object if fixed_object else None, **choices
        )
        # The original opening manifests predate level selection. Their
        # explicit top target remains valid even if the shuffle now picks middle.
        # Explicit targets are checked by resolve below. The seed must still
        # reproduce the complete kitchen recipe.
        if fixed_object or (task == "open" and object == "top_drawer"):
            expected["object"] = object
        if expected != dict(seed=seed, scene=scene, object=object, design=design):
            raise ValueError("Pickup settings disagree with the seed")
        station = build_station(
            seed, **resolve(task, object, seed, legacy=legacy, **choices), cooking=cooking
        )
        data = simulate(station)
        outcome = score(station, data)
        return KitchenArm(station, data), station.instruction, data["effort"], outcome
    if seed is not None:
        raise ValueError("Only kitchen trials accept a seed")
    if task == "inspection":
        return _inspection(_room(scene), control, mount, target)
    if scene == workspace.BENCH:
        if (
            task not in scara.GOALS
            or control not in ("reference", "weak")
            or (task == "hold" and control == "weak")
        ):
            raise ValueError("Invalid relay control")
        s = Relay(
            dict(
                objects=list(scara.SIDES),
                joints=list(scara.RelayBench().arm.physics.joint_names),
                dt_s=scara.DT,
            )
        )
        result, s.arrays = s.bench.execute(task, grip_n=0.05 if control == "weak" else 3.0)
        return s, scara.GOALS[task], s.arrays["effort"], result
    room = _room(scene)
    for lane in mobile.lanes(room):
        for t in workspace._mobile_tasks(lane):
            if task == t["id"] and control in t["controls"]:
                result, _, _, _ = workspace._drive(lane, t, control)
                s = Mobile(lane, 40)
                s.attempt = result
                actions = np.asarray(result["wheel_radians"])
                return (
                    s,
                    result["instruction"],
                    actions,
                    {k: v for k, v in result.items() if k not in ("centers_m", "wheel_radians")},
                )
    spec = next((t for t in room.tasks if t.component == task), None)
    if spec is None:
        raise ValueError("Unknown scene task")
    name, link = task.split(".")
    p = next(p for p in room.places if p.name == name)
    j = next(j for j in p.asset.joints if j.name == link)
    if control == "follow" and not _door(p, j):
        return _follow(room, p, j, spec, mount or "front")
    if isinstance(control, str):
        return _push(room, p, j, spec, control)
    result, _, _, dt = workspace._probe(replace(room, places=(p,)), task, control)
    s = Articulated(room, p, None, [name], round(1 / dt), "fixture_effort")
    s.component = p, j
    s.travel = result.pop("q")
    s.q = np.array(s.travel)[:, None]
    s.v = np.diff(s.q, axis=0, prepend=s.q[:1]) / dt
    return s, spec.description, np.full((len(s.q) - 1, 1), float(control)), result


def recording(spec):
    s, instruction, actions, outcome = execute(**spec)
    return s, dict(instruction=instruction, controller=spec["control"]), actions, outcome


def replay_motion(s, steps, *, stride=1):
    from collections import defaultdict
    from itertools import chain

    motion = defaultdict(list)
    for tick in chain(range(0, steps, stride), (steps,)):
        root, positions, _ = s.pose(tick, None)
        if s.rig:
            for link, t in s.rig.transforms(positions).items():
                if link != "base" or getattr(s, "drive", None):
                    motion[s.base.name + "." + link].append(workspace._matrix(root @ t))
        elif isinstance(s, Mobile):
            motion[s.base.name + ".body"].append(workspace._matrix(root))
        for name, t in s.roots.items():
            motion[name + ".body"].append(workspace._matrix(t))
        for p, joint, values in getattr(s, "route_joints", ()):
            motion[f"{p.name}.{joint.name}"].append(
                workspace._matrix(p.root @ joint.transform(values[tick]))
            )
        if getattr(s, "component", None):
            p, j = s.component
            motion[p.name + "." + j.name].append(
                workspace._matrix(p.root @ j.transform(s.travel[tick]))
            )
            for joint, values in getattr(s, "secondary_joints", ()):
                motion[f"{p.name}.{joint.name}"].append(
                    workspace._matrix(p.root @ joint.transform(values[tick]))
                )
    return dict(motion)
