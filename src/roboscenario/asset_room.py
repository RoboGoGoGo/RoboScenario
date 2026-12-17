"""Seeded metric rooms assembled from RoboAssets. The scene owns layout and tasks."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import roboassets as ra
from roboassets.catalog import INK, IVORY, OAK, RED, STEEL, STONE, TEAL


@dataclass(frozen=True)
class Task:
    name: str
    component: str
    field: str
    goal: float
    description: str

    def success(self, world):
        state = world.observe()
        value = state[world.key(self.component, self.field)]
        if self.field == "position":
            return bool(value[2] >= self.goal)
        return bool(value >= self.goal)


def _overlap(a, b):
    return bool(np.all(np.minimum(a[1], b[1]) - np.maximum(a[0], b[0]) > 1e-7))


def _clearance(place):
    """Enclose the full travel of each front. Quarter-turn hinges sweep toward -Y."""
    lo, hi = place.bounds
    for j in place.asset.joints:
        if j.pivot is None:
            lo[1] = min(lo[1], place.bounds[0, 1] - j.travel)
        else:
            origin = np.array(place.center) + j.pivot
            radius = max(
                np.linalg.norm((np.abs(np.subtract(p.center, j.pivot)) + p.half)[:2])
                for p in place.asset.parts
                if p.link == j.name
            )
            lo[1] = min(lo[1], origin[1] - radius)
            # The forward-facing pull can project to the left of the hinge.
            lo[0] = min(lo[0], origin[0] - 0.085)
            hi[0] = max(hi[0], origin[0] + radius)
    return np.stack([lo, hi])


@dataclass(frozen=True)
class Room:
    seed: int
    width: float
    depth: float
    shell: ra.Place
    furniture: tuple
    objects: tuple
    tasks: tuple

    @property
    def places(self):
        return (self.shell, *self.furniture, *self.objects)

    def validate(self):
        """Reject overlaps, unsupported starts and blocked front sweeps."""
        if len({p.name for p in self.places}) != len(self.places):
            raise ValueError("Duplicate placement")
        bounds = {}
        for p in self.furniture:
            if p.yaw != 0 or p.asset.movable:
                raise ValueError("The wall layout expects fixed front-facing furniture")
            box = _clearance(p)
            if (
                (np.abs(box[:, :2]) > [self.width / 2, self.depth / 2]).any()
                or abs(box[0, 2]) > 1e-8
                or box[1, 2] > 2.8
            ):
                raise ValueError("Furniture exceeds room bounds")
            bounds[p.name] = box
        for a, b in combinations(bounds, 2):
            if _overlap(bounds[a], bounds[b]):
                raise ValueError(f"Blocked clearance for {a} and {b}")
        supports = [p.bounds for p in self.furniture]
        for obj in self.objects:
            box = obj.bounds
            if box[1, 2] + 0.10 > 2.8:
                raise ValueError("Insufficient room height for the lift goal")
            if not obj.asset.movable or not any(
                abs(box[0, 2] - b[1, 2]) < 1e-7
                and (box[0, :2] >= b[0, :2] + 0.015).all()
                and (box[1, :2] <= b[1, :2] - 0.015).all()
                for b in supports
            ):
                raise ValueError("Object must rest fully on a support")
            if any(_overlap(box, other) for other in bounds.values()):
                raise ValueError("Object overlaps a swept volume")
            bounds[obj.name] = box

    def world(self, **options):
        self.validate()
        return ra.make_world(self.places, **options)

    def visuals(self):
        import robographics as rg

        return ra.Visuals(self.places, light=rg.Light((-0.25, -0.45, 1), (0, 0, 0.65), 3.6, 3.1))


def _architecture(w, d):
    # The doorway is a gap between the two front wall panels. The floor
    # plane belongs to the solver, avoiding duplicate contact surfaces.
    parts = [
        ra.Part("floor", (0, 0, -0.025), (w, d, 0.05), STONE, collision=False),
        ra.Part("rear", (0, d / 2 + 0.05, 1.4), (w + 0.2, 0.1, 2.8), IVORY),
        ra.Part("lintel", (0, -d / 2 - 0.05, 2.5), (1.6, 0.1, 0.6), IVORY),
    ]
    for s, label in ((-1, "left"), (1, "right")):
        parts.extend(
            [
                ra.Part(label, (s * (w / 2 + 0.05), 0, 1.4), (0.1, d, 2.8), IVORY),
                ra.Part(
                    f"front_{label}",
                    (s * (w + 1.6) / 4, -d / 2 - 0.05, 1.4),
                    ((w - 1.6) / 2, 0.1, 2.8),
                    IVORY,
                ),
                ra.Part(f"skirt_{label}", (s * (w / 2 - 0.008), 0, 0.044), (0.016, d, 0.088), INK),
            ]
        )
    return ra.Place("room", ra.Asset("shell", parts))


def generate(seed=0, *, width=5.0, depth=4.0, count=6, table_height=0.76):
    """Build a wall of mixed storage, a table, supported objects and named tasks."""
    if (
        type(seed) is not int
        or seed < 0
        or type(count) is not int
        or not 1 <= count <= 8
        or not (4.8 <= width <= 12 and 3.8 <= depth <= 12)
    ):
        raise ValueError("Invalid room dimensions, seed or object count")
    rng = np.random.default_rng(seed)
    wall = depth / 2 - 0.34
    xs = np.linspace(-2.0, 2.0, 6)
    palette = (TEAL, OAK, IVORY)
    modules = [
        ("cold", ra.storage(appliance=True, height=1.96, width=0.63, finish=STEEL)),
        ("bank", ra.storage(drawers=3, finish=palette[seed % 3])),
        ("store", ra.storage(finish=palette[(seed + 1) % 3])),
        ("trays", ra.storage(drawers=4, finish=OAK)),
        ("linen", ra.storage(finish=TEAL)),
        ("pantry", ra.storage(height=1.82, finish=OAK)),
    ]
    rng.shuffle(modules)
    furniture = [
        ra.Place(name, asset, (float(x), wall, 0))
        for x, (name, asset) in zip(xs, modules, strict=True)
    ]
    table = ra.Place(
        "table",
        ra.table(width=1.5, depth=0.76, height=table_height),
        (float(rng.uniform(-0.42, 0.42)), -0.42, 0),
    )
    furniture.append(table)
    items = []
    kinds = ("carton", "bottle", "cup", "can", "fruit", "plate")
    for n, slot in enumerate(rng.permutation(8)[:count]):
        x = (slot % 4 - 1.5) * 0.33 + rng.uniform(-0.025, 0.025)
        y = (slot // 4 - 0.5) * 0.33 + rng.uniform(-0.02, 0.02)
        kind = kinds[int(rng.integers(len(kinds)))]
        asset = ra.item(kind, finish=(RED, IVORY, TEAL)[n % 3])
        items.append(
            table.on("top", f"item_{n}", asset, offset=(x, y), yaw=float(rng.uniform(-0.15, 0.15)))
        )
    tasks = []
    for p in furniture:
        for j in p.asset.joints:
            tasks.append(
                Task(
                    f"open_{p.name}_{j.name}",
                    f"{p.name}.{j.name}",
                    "q",
                    j.travel * 0.8,
                    f"Open {p.name} {j.name} to at least 80% of its travel",
                )
            )
    for obj in items:
        body = next(p for p in obj.asset.parts if p.collision)
        tasks.append(
            Task(
                f"lift_{obj.name}",
                f"{obj.name}.body",
                "position",
                obj.center[2] + body.center[2] + 0.10,
                f"Raise {obj.name} by at least 10 cm",
            )
        )
    room = Room(
        seed,
        width,
        depth,
        _architecture(width, depth),
        tuple(furniture),
        tuple(items),
        tuple(tasks),
    )
    room.validate()
    return room
