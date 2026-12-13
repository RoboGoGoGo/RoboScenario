"""Generate role bindings, physical variations and independently scored episodes."""

import math
import random

import numpy as np

from .scene import digest


def generate(scene, robot, seed, level=0):
    if type(level) is not int or not 0 <= level <= 4 or type(seed) is not int or seed < 0:
        raise ValueError("Use levels 0..4 and a nonnegative integer seed")
    if (
        not robot["id"]
        or not all(
            math.isfinite(robot[k]) and robot[k] > 0 for k in ("reach_m", "payload_kg", "opening_m")
        )
        or len(robot["base_m"]) != 3
        or not np.isfinite(robot["base_m"]).all()
    ):
        raise ValueError("Invalid robot envelope")
    objects = scene["objects"]
    tasks = []
    rejected = []

    def reachable(point):
        return np.linalg.norm(point - robot["base_m"]) <= robot["reach_m"]

    def propose(skill, roles, instruction, reset, reason):
        if any(objects[k]["blocked"] for k in roles.values()):
            reason = "blocked"
        if skill not in robot["skills"]:
            reason = "missing skill"
        if reason:
            rejected.append(dict(roles=roles, reason=reason))
            return
        task = dict(
            schema="scenario-v1",
            scene=digest(scene),
            room=scene["room"],
            split=scene["split"],
            robot=robot,
            skill=skill,
            roles=roles,
            instruction=instruction,
            reset=reset,
            seed=seed,
            level=level,
            budget=600,
            observations=["rgb", "proprioception"],
            evaluator="physical-v1",
            settle_steps=5,
            qualification="candidate",
        )
        tasks.append(dict(task, id=digest(task)))

    for key, obj in sorted(objects.items()):
        role = obj["role"]
        bounds = np.array(obj["bounds"])
        pos = bounds.mean(0)
        # Keep the nominal condition exact, sample within ordered difficulty bands.
        jitter = (
            random.Random(digest([scene["room"], key, seed])).uniform(-0.03, 0.03) if level else 0
        )
        if role == "joint":
            end = max(obj["limits"], key=abs)
            target = end * (0.5 + 0.1 * level + jitter)
            propose(
                "actuate",
                dict(part=key),
                f"Move {obj['label']} to {target:.3f} {'degrees' if obj['kind'] == 'hinge' else 'metres'} relative to reset.",
                dict(
                    joint=obj["joint"],
                    start=0,
                    target=target,
                    kind=obj["kind"],
                    tolerance=abs(end) * 0.04,
                ),
                None if reachable(pos) else "out of reach",
            )
        if role != "item":
            continue
        for dest, container in sorted(objects.items()):
            if container["role"] != "container":
                continue
            low, high = np.array(container["interior"])
            size = bounds[1] - bounds[0]
            mass = obj["mass_kg"] * (1 + 0.15 * level + jitter)
            reason = None
            if not (
                reachable(pos)
                and reachable((low + high) / 2)
                and reachable(np.r_[(low + high)[:2] / 2, high[2] + size[2]])
            ):
                reason = "out of reach"
            elif mass > robot["payload_kg"] or min(size[:2]) > robot["opening_m"]:
                reason = "payload or gripper limit"
            elif np.any(size + 0.01 > high - low):
                reason = "insufficient clearance"
            elif np.all((pos >= low) & (pos <= high)):
                reason = "already inside"
            roles = dict(item=key, destination=dest)
            reset = dict(mass_kg=mass, item_bounds=obj["bounds"], interior=container["interior"])
            instruction = f"Move {obj['label']} into {container['label']} and release it."
            access = obj.get("access_candidate")
            if access:
                gate = objects[access]
                if "actuate" not in robot["skills"] or not reachable(np.mean(gate["bounds"], 0)):
                    reason = "inaccessible source"
                roles["access"] = access
                reset["access_joint"] = gate["joint"]
                reset["access_target"] = max(gate["limits"], key=abs) * 0.8
                instruction = (
                    f"First move {gate['label']} through 80% of its travel. " + instruction
                )
            propose("transfer", roles, instruction, reset, reason)
    return dict(scene=scene, tasks=tasks, rejected=rejected)


def score(task, episode):
    """Consume trusted evaluator samples, never policy success flags."""

    def result(reason, status="failure"):
        return dict(task_id=task["id"], status=status, reason=reason)

    if (
        episode.get("task_id") != task["id"]
        or digest({k: v for k, v in task.items() if k != "id"}) != task["id"]
        or task["evaluator"] != "physical-v1"
    ):
        raise ValueError("Task identity mismatch")
    if episode.get("error"):
        return result("simulation_error", "invalid")
    frames = episode.get("frames")
    if not isinstance(frames, list) or not frames:
        return result("missing_trace", "invalid")
    reset = task["reset"]
    stable = 0
    grasped = False
    last = None
    try:
        for i, f in enumerate(frames):
            if i > task["budget"]:
                return result("timeout")
            if f["step"] != i:
                raise ValueError
            if task["skill"] == "actuate":
                q = float(f["position"])
                if (
                    f["joint"] != reset["joint"]
                    or not math.isfinite(q)
                    or (i == 0 and abs(q - reset["start"]) > reset["tolerance"])
                ):
                    raise ValueError
                reason = "target_missed" if abs(q - reset["target"]) > reset["tolerance"] else None
            else:
                item = task["roles"]["item"]
                dest = task["roles"]["destination"]
                bounds = np.asarray(f["bounds"][item], float)
                low, high = np.asarray(reset["interior"])
                offset = np.asarray(f["translation"][dest], float)
                if (
                    bounds.shape != (2, 3)
                    or offset.shape != (3,)
                    or not np.isfinite(bounds).all()
                    or not np.isfinite(offset).all()
                    or np.any(bounds[1] <= bounds[0])
                ):
                    raise ValueError
                if i == 0 and (
                    not np.allclose(bounds, reset["item_bounds"], atol=0.01)
                    or f["held"] is not None
                    or np.linalg.norm(offset) > 0.01
                ):
                    raise ValueError
                if f["held"] not in (None, item):
                    return result("wrong_item")
                if f["held"] == item:
                    if not grasped and "access_joint" in reset:
                        progress = (
                            float(f["positions"][reset["access_joint"]]) / reset["access_target"]
                        )
                        if not math.isfinite(progress) or progress > 1.26:
                            raise ValueError
                        if progress < 1:
                            return result("access_closed")
                    grasped = True
                    reason = "still_held"
                else:
                    if not grasped:
                        reason = "no_grasp"
                    elif np.any(bounds[0] < low + offset - 0.002) or np.any(
                        bounds[1] > high + offset + 0.002
                    ):
                        reason = "outside"
                    elif (
                        f["support"].get(item) != dest
                        or last is None
                        or np.max(abs(bounds - last)) > 0.001
                    ):
                        reason = "unsettled"
                    else:
                        reason = None
                last = bounds
            stable = stable + 1 if reason is None else 0
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        return result("invalid_trace", "invalid")
    if stable >= task["settle_steps"]:
        return result("settled", "success")
    return result("timeout" if len(frames) > task["budget"] else reason or "unsettled")


def execute(task, env, policy):
    """Trusted environment owns reset, sensor observations and physical evidence."""
    from copy import deepcopy

    episode = dict(task_id=task["id"], frames=[])
    try:
        env.reset(deepcopy(task))
        for step in range(task["budget"] + 1):
            episode["frames"].append(dict(deepcopy(env.measure()), step=step))
            if step == task["budget"]:
                break
            obs = env.observe()
            action = policy(task["instruction"], {k: obs[k] for k in task["observations"]})
            if action is None:
                break
            env.step(action)
    except Exception as exc:
        episode["error"] = str(exc) or type(exc).__name__
    return episode


def feedback(packages, episodes):
    """Re-score before selecting neighbors. Never train on reserved rooms."""
    sources = {}
    tasks = {}
    for pkg in packages:
        scene = pkg["scene"]
        for key in [scene["room"], *scene["layers"]]:
            if sources.setdefault(key, scene["split"]) != scene["split"]:
                raise ValueError("Source overlap across splits")
        for t in pkg["tasks"]:
            if t["scene"] != digest(scene) or t["split"] != scene["split"]:
                raise ValueError("Scene mismatch")
            tasks[t["id"]] = (scene, t)
    groups = {}
    selected = {}
    retries = {}
    seen = set()
    duplicates = 0
    diagnostic = None
    for ep in episodes:
        mode = ep.get("controller") in ("synthetic-regression", "direct-drive-diagnostic")
        if diagnostic is not None and diagnostic != mode:
            raise ValueError("Keep diagnostic and policy episodes separate")
        diagnostic = mode
        fingerprint = digest(ep)
        if fingerprint in seen:
            duplicates += 1
            continue
        seen.add(fingerprint)
        scene, t = tasks[ep["task_id"]]
        outcome = score(t, ep)
        key = (t["split"], t["room"], t["skill"], t["level"], outcome["reason"])
        groups[key] = groups.get(key, 0) + 1
        if t["split"] != "development" or outcome["status"] == "invalid":
            continue
        if outcome["status"] == "success":
            selected[t["id"]] = dict(task=t, purpose="retention")
            continue
        retries[t["id"]] = dict(task=t, purpose=outcome["reason"])
        for level in [t["level"] - 1, t["level"] + 1]:
            if type(level) is not int or not 0 <= level <= 4:
                continue
            for candidate in generate(scene, t["robot"], t["seed"], level)["tasks"]:
                if candidate["roles"] == t["roles"]:
                    selected[candidate["id"]] = dict(
                        task=candidate, parent=t["id"], purpose=outcome["reason"]
                    )
    # Practice the observed failure as well as its neighbors. A success on
    # another attempt must not hide it, regardless of episode input order.
    selected.update(retries)
    return dict(
        diagnostic=diagnostic,
        duplicates=duplicates,
        counts=[
            dict(split=s, room=r, skill=k, level=level, reason=f, count=n)
            for (s, r, k, level, f), n in sorted(groups.items())
        ],
        curriculum=list(selected.values()),
    )
