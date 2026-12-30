"""Local task workspace. Only catalog scenes and bounded, named controls are executable."""

from collections import defaultdict

import numpy as np
from roboassets.model import frame
from roboassets.robots.bodywork import casings, rotation, skin
from roboassets.solids import body_frame
from roboassets.trim import shells

from . import HOME, mobile, scara
from .asset_inputs import approaches, environment_names
from .asset_room import from_environment

BENCH = "scara_relays"
DEFAULT_SCENE = HOME


def _matrix(transform):
    """Three rows of a homogeneous rigid transform, in metres, Z up."""
    return transform[:3].round(9).ravel().tolist()


def _parts(place, rig=None):
    # As in RoboAssets.Visuals, draw angled skins and rounded shapes while keeping the
    # original collision model for simulation. Group by moving link, including arm links.
    panels = casings(place.asset.name)
    specimen = getattr(place.asset, "specimen", None)
    if specimen:
        from roboassets.fruit_surface import surface

        surfaces = {
            part.name: surface(specimen, part, coarse=True)
            for part in place.asset.parts
            if part.visible
        }
    else:
        surfaces = shells(place.asset)
    owners = {m: j.name for j in rig.joints for m in j.members} if rig else {}
    for part in place.asset.parts:
        if not part.visible:
            continue
        link = owners.get(part.name, "base") if rig else part.link
        size, bevel = part.size, part.bevel
        local = frame(part.center)
        panel = skin(part, panels.get(part.name))
        mesh = {}
        if part.name in surfaces:
            vertices, faces, normals, uv = surfaces[part.name][:4]
            if normals is None:
                triangles = vertices[faces]
                a, b, c = triangles.transpose(1, 0, 2)
                face_normals = np.cross(b - a, c - a)
                normals = np.zeros_like(vertices)
                for indices in faces.T:
                    np.add.at(normals, indices, face_normals)
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-10)
            mesh = dict(
                vertices=vertices.round(6).tolist(),
                normals=normals.round(5).tolist(),
                faces=faces.tolist(),
            )
            if specimen:
                # The setup viewer uses vertex colors. Sample the same skin as
                # the recorded cameras, including its markings and stem scar.
                image = surfaces[part.name][4][0]
                rows, cols = image.shape[:2]
                x = np.floor(uv[:, 0] * cols).astype(int) % cols
                y = np.clip(((1 - uv[:, 1]) * rows).astype(int), 0, rows - 1)
                mesh["colors"] = image[y, x].tolist()
        elif panel:
            size = panel.primitive()[1] if panel.kind == "cylinder" else panel.size
            bevel = panel.edge
            local[:3, :3] = rotation(panel.angles)
        elif part.round_axis:
            axis = "xyz".index(part.round_axis)
            size = (part.size[(axis + 1) % 3] / 2, part.size[axis])
            local[:3, :3] = np.roll(np.eye(3), axis + 1, axis=0)
        yield (
            link,
            {
                **mesh,
                "pose": _matrix(local),
                "size": list(size),
                "bevel": bevel,
                "profile": part.profile,
                "ellipsoid": panel is not None and panel.kind == "ellipsoid",
                "rgb": part.finish.rgb,
                "pattern": part.finish.pattern,
                "metal": part.finish.metal,
            },
        )


def _instance(place, rig=None):
    links = defaultdict(list)
    for link, shape in _parts(place, rig):
        links[link].append(shape)
    return {
        "name": place.name,
        "model": place.asset.name,
        **({"specimen": place.asset.specimen} if getattr(place.asset, "specimen", None) else {}),
        "pose": _matrix(place.root),
        "bounds": place.bounds.tolist(),
        "links": dict(links),
    }


def _room(name):
    if name not in environment_names():
        raise ValueError("Unknown workspace scene")
    return from_environment(name)


def catalog():
    """Return the active workspace, independently of the installed asset library."""
    from .scene_trials import manipulation_catalog

    return manipulation_catalog()


def diagnostic_catalog():
    """Keep rooms with no executable controller available for scene inspection."""
    result = []
    for name in environment_names():
        room = _room(name)
        count = sum(1 for _ in approaches(room))
        result.append(
            {
                "id": name,
                "kind": "mobile" if count else "fixture" if room.tasks else "layout",
                "tasks": count * len(mobile.GOALS) + len(room.tasks),
                "objects": len(room.places),
            }
        )
    result.append({"id": BENCH, "kind": "arm", "tasks": len(scara.GOALS), "objects": 4})
    priority = ["robot_cafe", BENCH, "studio_apartment"]
    return sorted(
        result,
        key=lambda r: (
            priority.index(r["id"]) if r["id"] in priority else len(priority),
            ["mobile", "arm", "fixture", "layout"].index(r["kind"]),
            r["id"],
        ),
    )


def _mobile_tasks(lane):
    for goal in mobile.GOALS:
        distance = {
            "dock": lane.distance_m,
            "wait": lane.distance_m - mobile.WAIT_GAP_M,
            "hold": 0.0,
        }[goal]
        yield {
            "id": f"{lane.robot.name}.{goal}",
            "kind": "mobile",
            "goal": goal,
            "subject": lane.robot.name,
            "station": lane.dock.name,
            "payload": [p.name for p in lane.cargo],
            "target_m": (lane.robot.center + lane.robot.root[:3, 1] * distance).tolist(),
            "distance_m": distance,
            "tolerance_m": mobile.TOLERANCE_M,
            "controls": ["reference", "short" if goal == "dock" else "dock"],
        }


def _arm_tasks(bench):
    for goal, instruction in scara.GOALS.items():
        task = {
            "id": goal,
            "kind": "arm",
            "goal": goal,
            "instruction": instruction,
            "subject": bench.arm.base.name,
            "controls": ["reference"],
        }
        if goal != "hold":
            side, dest = goal.split("-")
            task.update(item=side, target_m=[*bench.targets[dest], bench.table.bounds[1, 2]])
            task["controls"].append("weak")
        yield task


def describe(name):
    if name == BENCH:
        bench = scara.RelayBench()
        instances = [
            _instance(bench.table),
            _instance(bench.arm.base, bench.arm.rig),
            *(_instance(p) for p in bench.objects),
        ]
        tasks = list(_arm_tasks(bench))
    else:
        room = _room(name)
        instances = [_instance(p) for p in room.places]
        tasks = [task for lane in mobile.lanes(room) for task in _mobile_tasks(lane)]
        parts = {p.name: p for p in room.places}
        for t in room.tasks:
            subject, joint = t.component.split(".")
            p = parts[subject]
            tasks.append(
                {
                    "id": t.component,
                    "kind": "fixture",
                    "subject": subject,
                    "goal": joint,
                    "handle_m": p.handle(joint).tolist(),
                    "target_m": p.handle(joint, t.goal).tolist(),
                    "threshold": t.goal,
                    "unit": t.unit,
                }
            )
    return {"id": name, "instances": instances, "tasks": tasks}


def _drive(lane, task, control):
    goal = task["goal"]
    actions = lane.script("dock" if control == "dock" else goal)
    if control == "short":
        actions *= 1 - 0.05 / lane.distance_m
    result = lane.execute(goal, actions)
    delta = np.subtract(result["centers_m"], lane.robot.center)
    motion = {}
    for p in (lane.robot, *lane.cargo):
        motion[p.name + ".body"] = [_matrix(frame(p.center + d, p.yaw)) for d in delta]
    return result, motion, 1, None


def _transfer(bench, task, control):
    grip = 0.05 if control == "weak" else 3.0
    result, data = bench.execute(task["goal"], grip_n=grip)
    result.update(jaw_limit_n=grip, instruction=task["instruction"])
    # Sample the physical trajectory every 20 ms. Deltas act on the original
    # member frames, while the relays need the inverse inertial frame as well.
    arm = bench.arm
    motion = defaultdict(list)
    inverse = [np.linalg.inv(body_frame(p.asset)[0]) for p in bench.objects]
    stride = 5
    for k in range(0, scara.STEPS + 1, stride):
        q = data["q"][k]
        limited = np.clip(q, *arm.physics.limits.T)
        if np.max(abs(limited - q)) > 1e-9:
            raise ValueError("Arm escaped its joint limits")
        pose = dict(zip(arm.physics.joint_names, limited, strict=True))
        for link, local in arm.rig.transforms(pose).items():
            if link != "base":
                motion[f"{arm.base.name}.{link}"].append(_matrix(arm.base.root @ local))
        for i, p in enumerate(bench.objects):
            pose = frame(data["position"][k, i])
            pose[:3, :3] = data["rotation"][k, i]
            motion[p.name + ".body"].append(_matrix(pose @ inverse[i]))
    return result, dict(motion), stride, scara.DT


def _probe(room, component, effort):
    if type(effort) not in (int, float) or not 0 < effort <= 100:
        raise ValueError("Choose a positive effort up to 100")
    result = room.probe(component, effort=effort, record=True)
    owner, name = component.split(".")
    place = next(p for p in room.places if p.name == owner)
    joint = next(j for j in place.asset.joints if j.name == name)
    motion = {component: [_matrix(place.root @ joint.transform(q)) for q in result["q"]]}
    return result, motion, 1, result["dt_s"]


def run_trial(scene, task, control):
    """Rebuild each start. The browser never supplies geometry, scores or filesystem paths."""
    if not isinstance(scene, str) or not isinstance(task, str):
        raise ValueError("Choose a scene and task")
    if scene == BENCH:
        bench = scara.RelayBench()
        choices = ((t, bench, _transfer) for t in _arm_tasks(bench))
    else:
        room = _room(scene)
        choices = ((t, lane, _drive) for lane in mobile.lanes(room) for t in _mobile_tasks(lane))
    for spec, model, run in choices:
        if spec["id"] == task and control in spec["controls"]:
            result, motion, stride, dt = run(model, spec, control)
            break
    else:
        if scene == BENCH or not any(t.component == task for t in room.tasks):
            raise ValueError("Unknown task or control for this scene")
        result, motion, stride, dt = _probe(room, task, control)
    return {
        "scene": scene,
        "task": task,
        "control": control,
        "outcome": result,
        "motion": motion,
        "stride": stride,
        "dt_s": dt,
    }
