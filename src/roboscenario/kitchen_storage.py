"""Native shelf addresses, contact evidence and reversible observer door poses."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass

from .kitchen import SLUG, fields, integer, vector


@dataclass(frozen=True)
class StorageBay:
    name: str
    kind: str
    group: str
    index: int
    level: int = 0

    @property
    def fixture(self):
        if self.kind == "refrigerator":
            return f"fridge_{self.group}"
        return f"upper_cabinet_{self.index}_{self.group}"

    def native_region(self, native):
        fixture = native.get_fixture(self.fixture)
        if self.kind == "refrigerator":
            regions = fixture.get_reset_regions(native, rack_index=self.index)
        else:
            regions = fixture.get_reset_regions(
                native, reset_region_names=(f"level{self.level}",), z_range=None
            )
        if len(regions) != 1:
            raise ValueError(f"{self.name} must select one native storage shelf")
        name, region = next(iter(regions.items()))
        return fixture, {"name": name, **region}


def parse_storage(raw, room):
    stations = {station.name: station for station in room.stations}
    fridges = {fixture.name for fixture in room.cold_storage}
    bays = {}
    if not isinstance(raw, dict) or len(raw) > 12:
        raise ValueError("Provide up to twelve named storage bays")
    for name, spec in raw.items():
        if not isinstance(name, str) or not SLUG.fullmatch(name) or name in stations:
            raise ValueError("Storage bay names must be distinct local names")
        fields(spec, ("kind", "group", "index"), ("level",))
        group, kind = spec["group"], spec["kind"]
        if not isinstance(group, str):
            raise ValueError("Choose a declared fixture group for storage")
        level = 0
        if kind == "refrigerator" and group in fridges and "level" not in spec:
            index = integer(spec["index"], 0, 8, "shelf index")
        elif kind == "wall_cabinet" and group in stations and stations[group].wall_cabinets:
            index = integer(spec["index"], 1, stations[group].wall_cabinets, "cabinet index")
            level = integer(spec.get("level", 0), 0, 1, "cabinet shelf")
        else:
            raise ValueError("Choose a declared refrigerator or upper cabinet")
        bays[name] = StorageBay(name, kind, group, index, level)
    if len({(bay.kind, bay.group, bay.index, bay.level) for bay in bays.values()}) != len(bays):
        raise ValueError("Each bay needs its own native shelf address")
    return bays


def parse_open_view(spec, bays):
    fields(spec, ("bay", "fraction"))
    name = spec["bay"]
    if not isinstance(name, str) or name not in bays:
        raise ValueError("Choose a declared storage bay to show open")
    return bays[name], vector([spec["fraction"]], 1, (0.30, 0.95))[0]


def set_open(native, bay, fraction):
    fixture = native.get_fixture(bay.fixture)
    if bay.kind == "refrigerator":
        fixture.open_door(native, min=fraction, max=fraction, compartment="fridge")
    else:
        fixture.set_door_state(min=fraction, max=fraction, env=native)
    native.sim.forward()


@contextmanager
def storage_pose(native, bay=None, fraction=None):
    """Preview an actual articulation without stepping or altering the checked reset."""
    if bay is None:
        yield
        return
    qpos = native.sim.data.qpos.copy()
    rng = deepcopy(native.rng.bit_generator.state)
    try:
        set_open(native, bay, fraction)
        yield
    finally:
        native.sim.data.qpos[:] = qpos
        native.rng.bit_generator.state = rng
        native.sim.forward()


def inspect_door_paths(native, views, bays):
    """Sample the native hinge sweep for new deep external contacts."""
    from numpy import linspace

    model, data = native.sim.model._model, native.sim.data._data
    receipts = {}
    for name, view in views.items():
        if "open_storage" not in view:
            continue
        bay, fraction = parse_open_view(view["open_storage"], bays)
        initial_qpos = data.qpos.copy()
        with storage_pose(native, bay, fraction):
            # Bodies downstream of joints whose position actually changed.
            moving = {
                int(model.jnt_bodyid[i])
                for i in range(model.njnt)
                if abs(initial_qpos[model.jnt_qposadr[i]] - data.qpos[model.jnt_qposadr[i]]) > 1e-5
            }
            for body in range(1, model.nbody):
                if int(model.body_parentid[body]) in moving:
                    moving.add(body)

        def obstruction_pairs():
            pairs = set()
            for contact in data.contact[: data.ncon]:
                if contact.dist >= -0.003:
                    continue
                a, b = contact.geom1, contact.geom2
                if int(model.geom_bodyid[a]) in moving and not model.geom(b).name.startswith(
                    bay.fixture + "_"
                ):
                    pairs.add((model.geom(a).name, model.geom(b).name))
                if int(model.geom_bodyid[b]) in moving and not model.geom(a).name.startswith(
                    bay.fixture + "_"
                ):
                    pairs.add((model.geom(b).name, model.geom(a).name))
            return pairs

        initial = obstruction_pairs()
        samples = []
        for angle in linspace(0.0, fraction, 13)[1:]:
            with storage_pose(native, bay, float(angle)):
                blocked = sorted(obstruction_pairs() - initial)
                samples.append({"fraction": float(angle), "obstructions": blocked})
        receipts[name] = {
            "fixture": bay.fixture,
            "moved_bodies": len(moving),
            "samples": samples,
            "passed": bool(moving) and not any(row["obstructions"] for row in samples),
        }
    return receipts
