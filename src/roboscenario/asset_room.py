"""Seeded metric rooms assembled from RoboAssets. The scene owns layout and tasks."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import combinations

import numpy as np
import roboassets as ra
from roboassets.catalog import INK, IVORY, OAK, RED, STEEL, STONE, TEAL
from roboassets.solids import body_frame, detailed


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
            box = p.swept_bounds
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

    def interaction_points(self, world=None):
        """Return named world-space positions in metres for annotated assets."""
        return {
            f"{p.name}.{key}": point
            for p in self.places
            if p.asset.sites
            for key, point in p.interaction_points(world).items()
        }

    def visuals(self, **options):
        """Forward print, skin and background options to RoboAssets."""

        import robographics as rg

        if "light" not in options:
            options["light"] = rg.Light((-0.25, -0.45, 1), (0, 0, 0.65), 3.6, 3.1)
        return ra.Visuals(self.places, **options)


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


def generate(
    seed=0,
    *,
    width=5.0,
    depth=4.0,
    count=6,
    table_height=0.76,
    fixtures=None,
    item_kinds=None,
    detail_near=None,
):
    """Build a seeded room. Override named wall slots with RoboAssets objects or catalog IDs.

    The fixed slot spacing and table grid constrain dimensions. Oversized
    objects and blocked joint travel are rejected during layout validation.
    Pass detail_near=(item_name, radius_m) for local radial or compound contact
    detail at creation. Explicit assets retain their selected representation.
    """
    if (
        type(seed) is not int
        or seed < 0
        or type(count) is not int
        or not 1 <= count <= 8
        or not (4.8 <= width <= 12 and 3.8 <= depth <= 12)
    ):
        raise ValueError("Invalid room dimensions, seed or object count")
    kinds = (
        ("carton", "bottle", "cup", "can", "fruit", "plate")
        if item_kinds is None
        else tuple(item_kinds)
    )
    if not kinds or any(
        not (k.movable and k.fidelity in ("L0", "L1"))
        if isinstance(k, ra.Asset)
        else k not in ra.ITEM_KINDS
        for k in kinds
    ):
        raise ValueError("Choose one or more known RoboAssets item kinds")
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
    if fixtures is not None:
        if not isinstance(fixtures, Mapping):
            raise ValueError("Expected a mapping from wall slots to fixtures")
        try:
            fixtures = {
                slot: ra.load(value) if isinstance(value, str) else value
                for slot, value in fixtures.items()
            }
        except KeyError as exc:
            raise ValueError(f"Unknown fixture in catalog: {exc}") from exc
        unknown = set(fixtures) - {name for name, _ in modules}
        if unknown or any(
            not isinstance(asset, ra.Asset) or asset.movable for asset in fixtures.values()
        ):
            raise ValueError("Each fixture must be a stationary asset in a named wall slot")
        modules = [(name, fixtures.get(name, asset)) for name, asset in modules]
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
    eligible = set()
    for n, slot in enumerate(rng.permutation(8)[:count]):
        x = (slot % 4 - 1.5) * 0.33 + rng.uniform(-0.025, 0.025)
        y = (slot // 4 - 0.5) * 0.33 + rng.uniform(-0.02, 0.02)
        kind = kinds[int(rng.integers(len(kinds)))]
        if isinstance(kind, ra.Asset):
            asset = kind
        else:
            asset = (
                ra.item(kind, finish=(RED, IVORY, TEAL)[n % 3])
                if item_kinds is None
                else ra.load(kind)
            )
            if detail_near is not None and asset.supports_detail:
                eligible.add(n)
        items.append(
            table.on("top", f"item_{n}", asset, offset=(x, y), yaw=float(rng.uniform(-0.15, 0.15)))
        )
    if detail_near is not None:
        if not isinstance(detail_near, tuple) or len(detail_near) != 2:
            raise ValueError("Expected detail_near=(item name, radius in metres)")
        name, radius = detail_near
        target = next((p for p in items if p.name == name), None)
        if target is None or not isinstance(radius, (int, float)) or not 0 <= radius < np.inf:
            raise ValueError("Invalid detail_near target or radius")
        for i in sorted(eligible):
            obj = items[i]
            if np.linalg.norm(np.subtract(obj.center, target.center)) <= radius:
                items[i] = replace(obj, asset=detailed(obj.asset))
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
        local, _ = body_frame(obj.asset)
        tasks.append(
            Task(
                f"lift_{obj.name}",
                f"{obj.name}.body",
                "position",
                float((obj.root @ local)[2, 3]) + 0.10,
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
