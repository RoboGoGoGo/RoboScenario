"""Collect and exactly reproduce arm control, physical state and contacts."""

import json
from pathlib import Path

import numpy as np

from .. import HOME
from ..room_rgbd_capture import local_file, sha256
from .station import DT, Station

FORMAT = "roboscenario.kitchen/2"


def execute(station, *, efforts=None, grip_n=4.0, stationary=False, check_teacher=False):
    world = station.world
    state = world.restore(station.initial)
    if world.state_dict() != station.initial:
        raise ValueError("Kitchen reset did not restore the physical state")
    steps = station.steps
    if efforts is None:
        if isinstance(grip_n, bool) or not 0 <= grip_n <= min(station.model.effort[station.jaws]):
            raise ValueError("Invalid jaw limit")
        controls = station.teacher(grip_n, stationary)
    else:
        controls = np.asarray(efforts)
        if (
            controls.shape != (steps, len(station.model.joint_names))
            or controls.dtype.kind not in "fiu"
            or not np.isfinite(controls).all()
            or (np.abs(controls.astype(float)) > station.model.effort).any()
        ):
            raise ValueError("Expected finite bounded kitchen efforts")
    if check_teacher:
        expected = station.teacher(grip_n, stationary)
    states = [state]
    jaw = np.zeros((steps + 1, len(station.items), 2))
    support = np.zeros((steps + 1, len(station.items)))
    contact = np.zeros(steps + 1)
    probes = station.drive.probes_per_jaw if station.mobile else 4
    articulated = station.fridge or station.storage
    if articulated:
        handle = np.zeros((steps + 1, 2))
        door_key = world.key(station.support + "." + station.door.name, "q")
    if station.mobile:
        destination_support = np.zeros_like(support)
    if station.bare or station.mobile:
        item_support = np.zeros_like(support)
    surface = station.items.index(station.surface) if station.surface in station.items else None
    if surface is not None:
        surface_support = np.zeros_like(support)
    for tick, effort in enumerate(controls, 1):
        if check_teacher and not np.array_equal(effort, next(expected)):
            raise ValueError("Recorded effort differs from the declared teacher")
        states.append(
            station.drive.step(effort) if station.mobile else world.step({"arm.effort": effort})
        )
        for hit in world.contacts:
            force = abs(hit.impulse @ hit.normal) / DT
            if hit.sphere is not None:
                if articulated and hit.fixture == station.leaf:
                    leaf = station.cold.root @ station.door.transform(states[-2][door_key])
                    local = leaf[:3, :3].T @ (hit.point - leaf[:3, 3])
                    if np.all(abs(local - station.pull.center) <= station.pull.half + 0.004):
                        handle[tick, hit.sphere // probes] += force
                    else:
                        contact[tick] += force
                elif hit.fixture is not None or hit.fixed is not None:
                    contact[tick] += force
                if hit.body is not None:
                    jaw[tick, hit.body, hit.sphere // probes] += force
            elif hit.other is not None:
                if station.bare or station.mobile:
                    item_support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
                    item_support[tick, hit.other] += max(0.0, -hit.impulse[2] / DT)
                if surface is not None:
                    if hit.other == surface:
                        surface_support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
                    elif hit.body == surface:
                        surface_support[tick, hit.other] += max(0.0, -hit.impulse[2] / DT)
            elif hit.body is not None and (hit.fixed is not None or hit.fixture is not None):
                support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
                if (
                    station.mobile
                    and hit.fixed is not None
                    and np.all(hit.point >= station.destination_bounds[0] - 0.002)
                    and np.all(hit.point <= station.destination_bounds[1] + 0.002)
                ):
                    destination_support[tick, hit.body] += max(0.0, hit.impulse[2] / DT)
    data = dict(
        time_s=np.arange(steps + 1) * DT,
        effort=np.array([s["arm.effort"] for s in states[1:]]),
        q=np.array([s["arm.q"] for s in states]),
        v=np.array([s["arm.v"] for s in states]),
        contact_n=contact,
        jaw_n=jaw,
        support_n=support,
    )
    if station.mobile:
        if articulated:
            data["handle_n"] = handle
            data["door_q"] = np.array([state[door_key] for state in states])
        data[
            "table_support_n" if station.drive.destination == "dining_table" else "island_support_n"
        ] = destination_support
        data["base_pose"] = station.drive.roots(data["q"])
        data["q"] = data["q"][:, 3:]
        data["v"] = data["v"][:, 3:]
    if station.bare or station.mobile:
        data["item_support_n"] = item_support
    if surface is not None:
        data["board_support_n" if station.board_moves else "bowl_support_n"] = surface_support
    for field in ("position", "rotation", "velocity", "angular_momentum"):
        keys = [world.key(name + ".body", field) for name in station.items]
        data[field] = np.array([[s[k] for k in keys] for s in states])
    if not all(np.isfinite(x).all() for x in data.values()):
        raise ValueError("Nonfinite kitchen state")
    return data


def _manifest(station, controller, data, digest):
    from .outcomes import score

    units = {j.name: "N" if j.kind == "prismatic" else "Nm" for j in station.arm.rig.joints}
    return dict(
        format=FORMAT,
        seed=station.seed,
        task=station.task,
        item=station.item,
        room=station.room,
        **(dict(items=list(station.items), landmark=station.landmark) if station.paired else {}),
        **(dict(ingredients=list(station.ingredients)) if station.ingredients else {}),
        **(
            dict(refrigerator=station.cold.asset.name)
            if station.fridge and station.cold.asset.name != "refrigerator"
            else {}
        ),
        **(dict(stock=list(station.stock)) if station.fridge and len(station.items) > 1 else {}),
        **(dict(storage=station.storage) if station.storage else {}),
        layout_sha256=station.layout_hash,
        placements=len(station.places),
        physics=dict(
            base="differential_drive" if station.mobile else "parked",
            **(
                dict(
                    destination=station.support
                    if (station.shuttle and station.landmark != "stack_island")
                    or (
                        station.storage
                        and station.storage.startswith(("stow_", "clear_", "bus_", "organize_"))
                    )
                    else station.drive.destination,
                    rolling="ideal planar",
                )
                if station.mobile
                else {}
            ),
            contact_parts=list(station.contact_parts),
            support=station.support,
            object=station.item,
        ),
        **(
            {
                "initial_center_m" if station.mobile else "parked_center_m": list(
                    station.arm.base.center
                )
            }
        ),
        privileged_teacher=[
            "catalog grasp and transfer poses",
            "refrigerator shelf positions"
            if station.fridge and len(station.items) > 1
            else "ingredient reset positions"
            if station.ingredients
            else "cup reset positions"
            if station.paired
            else "mug reset position",
            "inverse dynamics",
        ],
        effort_units=[units[k] for k in station.model.joint_names],
        instruction=station.instruction,
        controller=controller,
        robot=station.arm.base.asset.name,
        joints=list(station.model.joint_names),
        dt_s=DT,
        steps=station.steps,
        initial=station.initial,
        sha256=digest,
        outcome=score(station, data),
    )


def _run(station, controller, efforts=None):
    if controller not in ("teacher", "stationary", "weak", "supplied"):
        raise ValueError("Unknown kitchen controller")
    if controller == "weak" and station.skill == "hold":
        raise ValueError("Weak grip needs a manipulation task")
    if controller == "supplied" and efforts is None:
        raise ValueError("Missing supplied efforts")
    return execute(
        station,
        efforts=efforts,
        grip_n=0.05 if controller == "weak" else 4.0,
        stationary=controller == "stationary",
        check_teacher=efforts is not None and controller != "supplied",
    )


def collect(
    path,
    *,
    seed,
    task,
    room="home_kitchen",
    controller="teacher",
    efforts=None,
    sensors=None,
    ingredients=None,
):
    """One attempt per directory, with a commit marker written only after simulation."""
    if room != HOME:
        raise ValueError("New recordings require Home Kitchen")
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a fresh directory: {path}")
    if efforts is not None and controller != "supplied":
        raise ValueError("External efforts require the supplied controller")
    station = Station(seed, task, room, ingredients=ingredients)
    data = _run(station, controller, efforts)
    path.mkdir(parents=True)
    with (path / "trace.npz").open("xb") as stream:
        np.savez_compressed(stream, **data)
    info = _manifest(station, controller, data, sha256(path / "trace.npz"))
    (path / "manifest.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    if sensors is not None and controller == "teacher" and info["outcome"]["passed"]:
        # Render the in-memory trial once. Batch verification still replays the
        # stored controls and reconstructs every frame independently.
        from ..sensor_sources import KitchenArm
        from .cameras import capture

        capture(
            path,
            sensors,
            episode=(KitchenArm(station, data), info, data["effort"], info["outcome"]),
        )
    return info


def replay(path):
    """Recompute every teacher command, simulate stored efforts and rescore the trace."""
    saved = json.loads(local_file(path, "manifest.json").read_bytes())
    trace = local_file(path, "trace.npz")
    digest = sha256(trace)
    if saved.get("format") != FORMAT or saved.get("sha256") != digest:
        raise ValueError("Invalid kitchen recording or trace hash")
    station = Station(
        saved["seed"],
        saved["task"],
        saved["room"],
        ingredients=saved.get("ingredients"),
        legacy_fridge="refrigerator" not in saved,
        refrigerator=saved.get("refrigerator"),
        stocked="stock" in saved,
    )
    if saved["initial"] != station.initial:
        raise ValueError("Kitchen model or initial state changed")
    with np.load(trace, allow_pickle=False) as arrays:
        data = _run(station, saved["controller"], arrays["effort"])
        if sorted(data) != sorted(arrays.files):
            raise ValueError("Unexpected kitchen trace fields")
        for name, x in data.items():
            y = arrays[name]
            if y.dtype != x.dtype or not np.array_equal(y, x):
                raise ValueError(f"Kitchen replay mismatch in {name}")
    if saved != _manifest(station, saved["controller"], data, digest):
        raise ValueError("Kitchen metadata or outcome changed")
    return station, saved, data
