"""Measure effort, displacement, jaw forces and counter contact at 250 Hz."""

from collections import namedtuple

import numpy as np

from . import DT, expert

_Surface = namedtuple("_Surface", "joint key extent channel bank edge")


def _fixture_surfaces(station):
    """Resolve fixture IDs in the shared world, including other appliance banks."""
    surfaces = {}
    for action in getattr(station, "stops", (station,)):
        if action.component:
            _add_surfaces(surfaces, station, action)
    return surfaces


def _add_surfaces(surfaces, route, station):
    bank, primary = station.component
    for index, joint in enumerate(bank.asset.joints):
        name = f"{bank.name}.{joint.name}"
        if name not in station.items:
            continue
        if joint == primary:
            part = getattr(station, "grasp_surface", None)
            names = (part,) if part else ("pull", joint.name + "_pull")
            limit = getattr(station, "contact_half", np.inf)
        else:
            part, limit = station.secondary_surfaces[joint.name]
            names = (part,)
        handle = next(p for p in bank.asset.parts if p.link == joint.name and p.name in names)
        extent = np.minimum(handle.half + 0.002, limit)
        key = route.world.key(name, "q")
        # A single fixture bank is connected in native joint order. A route
        # connects several banks in the order of the shared fixture list.
        if hasattr(route, "fixtures"):
            index = route.fixtures.index(name)
        edge = getattr(station, "push_edge", None) if joint == primary else None
        surfaces[index] = _Surface(joint, key, extent, route.items.index(name), bank, edge)
    return surfaces


def execute(station, *, efforts=None, grip_n=None, stationary=False):
    world = station.world
    state = world.restore(station.initial)
    if world.state_dict() != station.initial:
        raise ValueError("Kitchen reset did not restore the physical state")
    lengths = expert.lengths(station)
    steps = max(lengths)
    report = {}
    adaptive = (
        efforts is None and grip_n is None and not stationary and hasattr(station, "plan_grasp")
    )
    if efforts is None:
        if grip_n is None:
            grip_n = getattr(station, "grip_n", 4.0)
        if isinstance(grip_n, bool) or not 0 <= grip_n <= min(station.model.effort[station.jaws]):
            raise ValueError("Invalid jaw limit")
        if not adaptive:
            controls = station.teacher(grip_n, stationary)
    else:
        controls = np.asarray(efforts)
        if (
            controls.ndim != 2
            or len(controls) not in lengths
            or controls.shape[1] != len(station.model.joint_names)
            or controls.dtype.kind not in "fiu"
            or not np.isfinite(controls).all()
            or (np.abs(controls.astype(float)) > station.model.effort).any()
        ):
            raise ValueError("Expected finite bounded kitchen efforts")
    surfaces = _fixture_surfaces(station)
    # A fixture can share the scene with movable contents. Only named
    # manipulation targets get a jaw channel, all other contacts are incidental.
    body_channels = [
        station.items.index(name) if name in station.items else None for name in station.bodies
    ]
    states = [state]
    jaw = np.zeros((steps + 1, len(station.items), 2))
    support = np.zeros((steps + 1, len(station.bodies)))
    # Parallel jaws are sampled left pad first, with equal probe counts.
    probes_per_pad = len(station.contact_parts) // 2
    contact = np.zeros(steps + 1)
    has_edge = any(s.edge is not None for s in surfaces.values())
    if has_edge:
        edge_force = np.zeros(steps + 1)
    support_body = getattr(station, "support_body", None)
    # Directed support pairs in layered dishes. A contact only counts
    # on the body above its assigned base and for upward force.
    layers = getattr(station, "layers", {})
    drive = getattr(station, "drive", None)
    if adaptive:
        index = station.bodies.index(station.item)

        def feedback():
            n = len(states)
            return n - 1, jaw[n - 10 : n, index], states[-1]

        controls = expert.teacher(station, grip_n, feedback, report)
    for tick, effort in enumerate(controls, 1):
        if drive:
            effort = np.append(effort, np.zeros(getattr(drive, "passive", 1)))
        states.append(world.step({"arm.effort": effort}))
        for hit in world.contacts:
            force = abs(hit.impulse @ hit.normal) / DT
            if hit.sphere is not None:
                if hit.fixture in surfaces:
                    link, key, extent, channel, bank, edge = surfaces[hit.fixture]
                    frame = bank.root @ link.transform(states[-1][key])
                    local = frame[:3, :3].T @ (hit.point - frame[:3, 3]) - link.handle
                    if (abs(local) <= extent).all():
                        jaw[tick, channel, hit.sphere // probes_per_pad] += force
                        continue
                    if (
                        edge is not None
                        and (abs(local + link.handle - edge) <= (0.04, 0.024, 0.024)).all()
                    ):
                        edge_force[tick] += force
                        continue
                if hit.fixture is not None or hit.fixed is not None:
                    contact[tick] += force
                if hit.body is not None:
                    channel = body_channels[hit.body]
                    if channel is None:
                        contact[tick] += force
                    else:
                        jaw[tick, channel, hit.sphere // probes_per_pad] += force
            elif hit.body is not None and (hit.fixed is not None or hit.fixture is not None):
                support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
            elif layers and hit.body is not None and hit.other is not None:
                if layers.get(hit.other) == hit.body:
                    support[tick, hit.other] += max(0.0, -hit.impulse[2] / DT)
                elif layers.get(hit.body) == hit.other:
                    support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
            elif support_body is not None and hit.body is not None and hit.other is not None:
                if hit.body == support_body:
                    support[tick, hit.other] += max(0.0, -hit.impulse[2] / DT)
                elif hit.other == support_body:
                    support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
    steps = len(states) - 1
    if steps not in lengths:
        raise ValueError("Unexpected kitchen controller duration")
    data = dict(
        time_s=np.arange(steps + 1) * DT,
        effort=np.array([s["arm.effort"] for s in states[1:]]),
        q=np.array([s["arm.q"] for s in states]),
        v=np.array([s["arm.v"] for s in states]),
        contact_n=contact[: steps + 1],
        jaw_n=jaw[: steps + 1],
        support_n=support[: steps + 1],
    )
    if drive and getattr(drive, "passive", 1) == 3:
        data["odometry"] = data["q"][:, -3:]
        for key in ("q", "v", "effort"):
            data[key] = data[key][:, :-3]
        drive.validate(data["q"], data["odometry"])
    elif drive:
        for key in ("q", "v", "effort"):
            values = data[key]
            data[key] = values[:, :-1]
            if key != "effort" and not np.allclose(
                values[:, -1, None], data[key][:, drive.wheels] * drive.radius, atol=2e-6, rtol=0
            ):
                raise ValueError("Wheel motion and chassis translation disagree")
    for field in ("position", "rotation", "velocity", "angular_momentum"):
        keys = [world.key(name + ".body", field) for name in station.bodies]
        data[field] = np.array([[s[k] for k in keys] for s in states])
    if hasattr(station, "fixtures"):
        keys = [world.key(name, "q") for name in station.fixtures]
        data["fixture_q"] = np.array([[s[k] for k in keys] for s in states])
    elif station.component:
        bank, joint = station.component
        fixture_key = world.key(station.item, "q")
        data["travel"] = np.array([s[fixture_key] for s in states])
        others = [world.key(f"{bank.name}.{j.name}", "q") for j in bank.asset.joints if j != joint]
        data["other_drawers"] = np.array([[s[k] for k in others] for s in states])
    if not all(np.isfinite(x).all() for x in data.values()):
        raise ValueError("Nonfinite kitchen state")
    if has_edge:
        data["edge_n"] = edge_force[: steps + 1]
    if report:
        data["expert"] = report
    return data


def run_controller(station, controller):
    if controller not in ("teacher", "stationary", "weak"):
        raise ValueError("Unknown pickup controller")
    return execute(
        station,
        grip_n=0.05 if controller == "weak" else None,
        stationary=controller == "stationary",
    )
