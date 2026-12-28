"""Bind a scene inventory to synchronized poses from one replay source."""

import json
from dataclasses import replace
from hashlib import sha256

import numpy as np
from roboassets.sensors import CameraMount, ForceMount, TactileMount, mount_record, parse_mount
from robophysics.mounted_sensors import MountedFrames
from robophysics.scene import Fixed, StaticScene


def start_group(places):
    """Group matched starts across sensor, instance name and controller changes."""
    records = []
    for p in places:
        # Some collision profiles are validated by catalog ID. Normalize the
        # serialized record only after validating the original model.
        model = json.loads(replace(p.asset, sensors=()).dumps())
        model["asset"]["name"] = "assembly"
        records.append((json.dumps(model, sort_keys=True), p.root.astype("<f8").tobytes()))
    digest = sha256()
    for model, pose in sorted(records):
        digest.update(sha256(model.encode()).digest() + pose)
    return digest.hexdigest()


def _overview(source):
    owners = {name.split(".")[0] for name in source.focus}
    places = [p for p in source.places if p.name in {source.base.name, *owners}]
    bounds = np.concatenate([p.bounds for p in places])
    low, high = bounds.min(axis=0), bounds.max(axis=0)
    target = (low + high) / 2
    eye = target + source.base.root[:3, :3] @ np.array([1, -1.4, 1.15]) * max(
        0.5, np.linalg.norm(high - low)
    )
    return CameraMount("room", "world", eye, target, (0, 0, 1), 43)


class SceneRig:
    def __init__(self, source, config, legacy=False):
        self.source = source
        self.places = {p.name: p for p in source.places}
        base = source.base.name
        available = {}
        self.bindings = {}
        self.cells = {}
        self.static = {}
        self.group = start_group(source.places)

        def add(instance, m):
            if m.name in available:
                raise ValueError(f"Duplicate sensor {m.name}")
            if instance is None:
                if not isinstance(m, CameraMount) or m.site != "world" or m.on_link or m.on_part:
                    raise ValueError("World cameras require site=world")
            elif instance not in self.places:
                raise ValueError(f"Unknown sensor placement {instance!r}")
            available[m.name] = (instance, m)

        for name, p in self.places.items():
            # sensors/1 only discovered instruments on the controlled robot.
            if legacy and name != base:
                continue
            mounts = p.asset.sensors
            if legacy and name == base and not mounts:
                # Pre-v7 layout archives did not serialize stock instruments.
                import roboassets as ra

                mounts = ra.load(p.asset.name).sensors
            for m in mounts:
                add(name, m if name == base else replace(m, name=f"{name}__{m.name}"))
        for row in config.get("extra", []):
            spec = dict(row)
            instance = spec.pop("instance", "@robot")
            add({"@robot": base, "@world": None}.get(instance, instance), parse_mount(spec))
        selected = list(available) if config["select"] is None else list(config["select"])
        if len(set(selected)) != len(selected) or set(selected) - available.keys():
            raise ValueError(f"Choose unique installed sensors from {list(available)}")
        if config["room_camera"] and not legacy:
            add(None, _overview(source))
            selected.append("room")
        self.mounts = {k: available[k][1] for k in selected}
        self.parents = {k: available[k][0] for k in selected}
        for name, m in self.mounts.items():
            instance = self.parents[name]
            if isinstance(m, (ForceMount, TactileMount)):
                cells = [
                    i for i, p in enumerate(getattr(source, "contact_parts", ())) if p == m.part
                ]
                if instance != base or not cells:
                    raise ValueError(f"No solver contact probes for {instance}.{m.part}")
                self.cells[name] = cells
        for name, p in self.places.items():
            mounts = [m for k, m in self.mounts.items() if self.parents[k] == name]
            if mounts:
                self.bindings[name] = MountedFrames(
                    p.asset, mounts, robot=source.rig if name == base else None
                )

    def records(self):
        return {k: {"instance": self.parents[k], **mount_record(m)} for k, m in self.mounts.items()}

    def pose(self, tick, view):
        s = self.source
        root, q, obs = s.pose(tick, view)
        self.roots = {**s.roots, s.base.name: root}
        self.positions = {s.base.name: q}
        for name, p in self.places.items():
            if p.asset.joints:
                self.positions[name] = {
                    j.name: s.state[s.world.key(f"{name}.{j.name}", "q")]
                    if s.world is not None
                    else 0.0
                    for j in p.asset.joints
                }
        transforms = {k: np.eye(4) for k, v in self.parents.items() if v is None}
        for name, binding in self.bindings.items():
            transforms.update(
                binding.poses(
                    self.roots.get(name, self.places[name].root), self.positions.get(name)
                )
            )
        return transforms, obs

    def _boxes(self, places):
        s = self.source
        for p in places:
            root = self.roots.get(p.name, p.root)
            moves = {}
            if p.name == s.base.name and s.rig is not None:
                links = s.rig.transforms(self.positions[p.name])
                moves = {part: root @ links[j.name] for j in s.rig.joints for part in j.members}
            elif p.asset.joints:
                links = {
                    j.name: root @ j.transform(self.positions[p.name][j.name])
                    for j in p.asset.joints
                }
                moves = {
                    part.name: links[part.link] for part in p.asset.parts if part.link in links
                }
            for part in p.asset.parts:
                if part.visible:
                    t = moves.get(part.name, root)
                    yield Fixed(
                        (t @ np.r_[part.center, 1])[:3],
                        rotation=t[:3, :3],
                        half_extents=part.half,
                        name=f"{p.name}.{part.name}",
                    )

    def laser_scene(self, name):
        carrier = self.parents[name]
        stationary = [p for p in self.source.stationary if p.name != carrier]
        if len(self.places) == 1:
            return None, []
        if not stationary:
            return StaticScene(
                self._boxes(p for p in self.places.values() if p.name != carrier)
            ), []
        if carrier not in self.static:
            self.static[carrier] = StaticScene(self._boxes(stationary))
        fixed = {p.name for p in stationary}
        moving = [p for p in self.places.values() if p.name != carrier and p.name not in fixed]
        return self.static[carrier], list(self._boxes(moving))
