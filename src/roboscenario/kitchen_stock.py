"""Inspect an authored, stocked kitchen in the native simulator."""

import argparse
import json
import math
import traceback
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .generate import write_json
from .kitchen import (
    SLUG,
    NativeCatalog,
    Room,
    digest,
    fields,
    file_hash,
    integer,
    sequence,
    vector,
)
from .kitchen_storage import inspect_door_paths, parse_open_view, parse_storage, storage_pose

SCHEMA = "roboscenario-stocked-kitchen-v1"
REGISTRIES = {"objaverse": "objaverse", "lightwheel": "lightwheel", "aigen_objs": "aigen"}


def landing_shelf_group(spec, room):
    """A static sidewall shelf, separate from the room's floor-standing stations."""
    fields(spec, ("center_from_back_m", "projection_m", "length_m", "height_m"))
    width, depth, _ = room.envelope.size_m
    center = vector([spec["center_from_back_m"]], 1, (0.3, depth - 0.3))[0]
    projection = vector([spec["projection_m"]], 1, (0.14, min(0.75, width / 3)))[0]
    length = vector([spec["length_m"]], 1, (0.28, 0.90))[0]
    height = vector([spec["height_m"]], 1, (0.55, 1.40))[0]
    if center - length / 2 < 0.05 or center + length / 2 > depth - 0.05:
        raise ValueError("The landing shelf must fit along the left wall")
    if any(row.name == "stock_landing" for row in (*room.stations, *room.cold_storage)):
        raise ValueError("stock_landing is reserved for the sidewall landing shelf")
    thickness = 0.035
    return {
        "group_origin": [0.0, 0.0],
        "group_pos": [0.02, -center],
        "group_z_rot": 0.0,
        "fixtures": [
            {
                "name": "receiving_shelf",
                "type": "box",
                "size": [projection, length, thickness],
                "pos": [projection / 2, 0.0, height - thickness / 2],
            }
        ],
    }


@dataclass(frozen=True)
class StockItem:
    name: str
    asset: str
    station: str
    offset_m: tuple
    yaw_deg: float
    size_scale: float
    density_multiplier: float

    @classmethod
    def from_dict(cls, raw, stations, bays):
        fields(
            raw,
            ("name", "asset", "station", "offset_m", "yaw_deg"),
            ("size_scale", "density_multiplier"),
        )
        name, asset, station = (raw[k] for k in ("name", "asset", "station"))
        if not isinstance(name, str) or not SLUG.fullmatch(name):
            raise ValueError("Expected a unique room-local object name")
        if not isinstance(station, str) or (station not in stations and station not in bays):
            raise ValueError(f"{name} needs a declared worktop or storage bay")
        if not isinstance(asset, str):
            raise ValueError(f"{name} needs a pinned installed asset")
        parts = asset.split("/")
        if (
            len(parts) != 3
            or parts[0] not in REGISTRIES
            or any(
                not part.isascii() or not part.replace("_", "").replace("-", "").isalnum()
                for part in parts
            )
        ):
            raise ValueError(f"{name} needs a registry/category/instance asset")
        offset = tuple(vector(raw["offset_m"], 2, (-1.5, 1.5)))
        yaw = vector([raw["yaw_deg"]], 1, (-180.0, 180.0))[0]
        if station in stations:
            width, depth, _ = stations[station].size_m
            if (
                abs(offset[0]) + 0.055 > (width - stations[station].drawer_width_m) / 2
                or abs(offset[1]) + 0.055 > depth / 2
            ):
                raise ValueError(f"{name} is outside the usable worktop")
        size_scale = vector([raw.get("size_scale", 1.0)], 1, (0.7, 1.5))[0]
        density = vector([raw.get("density_multiplier", 1.0)], 1, (0.5, 32.0))[0]
        return cls(name, asset, station, offset, yaw, size_scale, density)


def parse_scene(raw):
    fields(
        raw,
        ("schema", "room", "entry_station", "seeds", "objects", "views"),
        ("floor_pattern", "storage", "landing_shelf"),
    )
    if raw["schema"] != SCHEMA:
        raise ValueError("Unknown stocked-kitchen schema")
    room = Room.from_dict(raw["room"])
    if not room.envelope:
        raise ValueError("Stocked room needs a dimensioned kitchen envelope")
    if "floor_pattern" in raw and (raw["floor_pattern"] != "plank" or not room.appearance_preset):
        raise ValueError("A plank floor needs an authored appearance preset")
    if "landing_shelf" in raw:
        landing_shelf_group(raw["landing_shelf"], room)
    stations = {station.name: station for station in room.stations}
    bays = parse_storage(raw.get("storage", {}), room)
    if not isinstance(raw["entry_station"], str) or raw["entry_station"] not in stations:
        raise ValueError("Choose the worktop that anchors the initial robot stance")
    seeds = tuple(
        integer(seed, 0, 2**32 - 1, "seed") for seed in sequence(raw["seeds"], "seeds", maximum=16)
    )
    items = tuple(
        StockItem.from_dict(row, stations, bays)
        for row in sequence(raw["objects"], "objects", maximum=64)
    )
    if len(set(seeds)) != len(seeds) or len({item.name for item in items}) != len(items):
        raise ValueError("Seeds and object names must be unique")
    if len({(item.station, item.offset_m) for item in items}) != len(items):
        raise ValueError("Stock objects cannot share a placement center")
    densities = {}
    for item in items:
        if densities.setdefault(item.asset, item.density_multiplier) != item.density_multiplier:
            raise ValueError(
                "Repeated instances of a stock asset must share its density calibration"
            )
    if not isinstance(raw["views"], dict) or not 1 <= len(raw["views"]) <= 8:
        raise ValueError("Provide one to eight observer cameras")
    for name, view in raw["views"].items():
        if not isinstance(name, str) or not SLUG.fullmatch(name):
            raise ValueError("Use a safe local camera name")
        fields(
            view,
            ("target_m", "distance_m", "azimuth_deg", "elevation_deg", "cutaway"),
            ("open_storage", "stations"),
        )
        vector(view["target_m"], 3, (-12.0, 12.0))
        vector([view["distance_m"]], 1, (0.25, 40.0))
        vector([view["azimuth_deg"]], 1, (-180.0, 180.0))
        vector([view["elevation_deg"]], 1, (-90.0, 90.0))
        if not isinstance(view["cutaway"], list) or any(
            side not in ("back", "front", "left", "right") for side in view["cutaway"]
        ):
            raise ValueError("Cutaway must name room sides")
        if "open_storage" in view:
            parse_open_view(view["open_storage"], bays)
        if "stations" in view and any(
            not isinstance(station, str) or (station not in stations and station not in bays)
            for station in sequence(view["stations"], "visible stations", maximum=20)
        ):
            raise ValueError("Observer view stations must refer to a declared worktop or bay")
    return room, items, seeds


def resolve_assets(items):
    import robocasa
    from robocasa.models.objects.kitchen_object_utils import OBJ_CATEGORIES

    base = Path(robocasa.models.assets_root) / "objects"
    resolved = {}
    for item in items:
        source, category, instance = item.asset.split("/")
        path = str(base / source / category / instance / "model.xml")
        # A few upstream directories use an umbrella name (e.g. kettle)
        # instead of the registry's category name (kettle_non_electric).
        if not any(
            path in registries[REGISTRIES[source]].mjcf_paths
            for registries in OBJ_CATEGORIES.values()
            if REGISTRIES[source] in registries
        ):
            raise ValueError(
                f"Installed asset is missing or excluded by the native registry: {item.asset}"
            )
        resolved[item.name] = path
    return resolved


@cache
def register_stock_scene():
    from robocasa.environments.kitchen.kitchen import Kitchen

    class RoboScenarioStockedKitchen(Kitchen):
        def __init__(
            self,
            *,
            stock_manifest,
            interaction_drawer=None,
            interaction_offset=None,
            interaction_torso_height=None,
            **kwargs,
        ):
            room, self.stock_items, _ = parse_scene(stock_manifest)
            self.stock_bays = parse_storage(stock_manifest.get("storage", {}), room)
            self.stock_paths = resolve_assets(self.stock_items)
            self.stock_density = {
                self.stock_paths[item.name]: item.density_multiplier for item in self.stock_items
            }
            self.stock_entry = interaction_drawer or "worktop_" + stock_manifest["entry_station"]
            self.stock_drawer = interaction_drawer
            self.stock_offset = interaction_offset
            self.stock_torso_height = interaction_torso_height
            super().__init__(**kwargs)

        def _load_model(self, *args, **kwargs):
            super()._load_model(*args, **kwargs)
            if self.stock_drawer and self.stock_offset:
                from robocasa.utils.env_utils import compute_robot_base_placement_pose

                self.init_robot_base_pos_anchor, self.init_robot_base_ori_anchor = (
                    compute_robot_base_placement_pose(
                        self, self.get_fixture(self.stock_drawer), offset=self.stock_offset
                    )
                )
            if self.stock_torso_height is not None:
                self.robots[0].init_torso_qpos = [self.stock_torso_height]

        def _setup_kitchen_references(self):
            super()._setup_kitchen_references()
            self.init_robot_base_ref = self.register_fixture_ref(
                "stock_entry", {"id": self.stock_entry}
            )

        def _get_obj_cfgs(self):
            configs = []
            self.stock_regions = {}
            for item in self.stock_items:
                if item.station in self.stock_bays:
                    fixture, region = self.stock_bays[item.station].native_region(self)
                    offset = item.offset_m
                    if any(
                        abs(p) + 0.04 >= w / 2 for p, w in zip(offset, region["size"], strict=True)
                    ):
                        raise ValueError(f"{item.name} is outside the native storage shelf")
                else:
                    fixture = self.get_fixture("worktop_" + item.station)
                    # Select the actual countertop piece to keep stock out of cutouts.
                    regions = fixture.get_reset_regions(self, top_size=(0.2, 0.19))
                    compatible = [
                        region
                        for region in regions.values()
                        if all(
                            abs(p - c) + 0.035 < w / 2
                            for p, c, w in zip(
                                item.offset_m, region["offset"][:2], region["size"], strict=True
                            )
                        )
                    ]
                    if len(compatible) != 1:
                        raise ValueError(
                            f"{item.name} must lie on one unambiguous native worktop piece"
                        )
                    region = compatible[0]
                    offset = tuple(
                        p - c for p, c in zip(item.offset_m, region["offset"][:2], strict=True)
                    )
                self.stock_regions[item.name] = (fixture, region)
                configs.append(
                    {
                        "name": item.name,
                        "obj_groups": self.stock_paths[item.name],
                        "object_scale": item.size_scale,
                        "reset_region": region,
                        "placement": {
                            "fixture": fixture,
                            "offset": offset,
                            "size": (0.018, 0.018),
                            "rotation": tuple(
                                math.radians(item.yaw_deg + delta) for delta in (-3.0, 3.0)
                            ),
                            "ensure_object_boundary_in_range": False,
                        },
                    }
                )
            return configs

        def sample_object(self, groups, *args, **kwargs):
            properties, info = super().sample_object(groups, *args, **kwargs)
            if isinstance(groups, str) and groups in self.stock_density:
                properties["density"] *= self.stock_density[groups]
            return properties, info

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": "Inspect the stocked kitchen."}

    return RoboScenarioStockedKitchen


def make_stock_scene(
    raw,
    room,
    *,
    interaction_drawer=None,
    interaction_offset=None,
    interaction_torso_height=None,
    max_steps=400,
):
    from robogogogo.workbench.backends import make_environment
    from robogogogo.workbench.contracts import TaskConfig

    record = NativeCatalog().resolve_room(room)
    blueprint = record["room_blueprint"]
    if "landing_shelf" in raw:
        layout = blueprint["layout"]
        layout["stock_landing"] = landing_shelf_group(raw["landing_shelf"], room)
        blueprint["sha256"] = digest(layout)
    if "floor_pattern" in raw:
        blueprint["appearance"]["floor"]["pattern"] = raw["floor_pattern"]
        blueprint["appearance_sha256"] = digest(blueprint["appearance"])
    task = register_stock_scene()
    return make_environment(
        TaskConfig(
            "robocasa",
            task.__name__,
            "Inspect the stocked kitchen.",
            ("PandaOmron",),
            max_steps=max_steps,
            kwargs={
                "layout_and_style_ids": [[room.layout, room.style]],
                "update_fxtr_cfg_dict": record["overrides"],
                "room_blueprint": blueprint,
                "stock_manifest": raw,
                **(
                    {
                        "interaction_drawer": interaction_drawer,
                        "interaction_offset": interaction_offset,
                        "interaction_torso_height": interaction_torso_height,
                    }
                    if interaction_drawer
                    else {}
                ),
                "state_mode": "proprio",
            },
        )
    ), blueprint


def inspect_items(native, items, settle, env):
    import mujoco
    import numpy as np

    model, data = native.sim.model._model, native.sim.data._data
    roots = {item.name: model.body(native.objects[item.name].root_body).id for item in items}
    body_names = {index: name for name, index in roots.items()}
    ownership = {}
    for i in range(1, model.nbody):
        ownership[i] = body_names.get(i) or ownership.get(int(model.body_parentid[i]))

    def contacts():
        support = {item.name: {} for item in items}
        deep = set()
        force = np.zeros(6)
        for i in range(data.ncon):
            contact = data.contact[i]
            ids = (contact.geom1, contact.geom2)
            owners = tuple(ownership.get(int(model.geom_bodyid[g])) for g in ids)
            if owners[0] == owners[1]:
                continue
            for k in (0, 1):
                if not owners[k]:
                    continue
                counterpart = model.geom(ids[1 - k]).name
                mujoco.mj_contactForce(model, data, i, force)
                vertical = force[0] * contact.frame[2] * (-1 if k == 0 else 1)
                if vertical > 0.001:
                    row = support[owners[k]]
                    row.setdefault(counterpart, []).append((float(vertical), float(contact.pos[2])))
                if contact.dist < -0.003:
                    deep.add((owners[k], counterpart))
        return support, sorted(deep)

    start = {name: data.xpos[index].copy() for name, index in roots.items()}
    _, initial_deep = contacts()
    body_indices = list(roots.values())
    tail = []
    for step in range(settle):
        env.step(np.zeros(len(env.spec.action_names)))
        if step >= settle - 10:
            tail.append(data.xpos[body_indices].copy())
    # Native contact solvers can report a large instantaneous velocity at a
    # contact refresh without appreciable movement. Measure the actual position
    # envelope over the last half second instead of taking one velocity sample.
    settle_span = dict(zip(roots, np.linalg.norm(np.ptp(tail, axis=0), axis=1), strict=True))
    support, final_deep = contacts()
    rows = []
    for item in items:
        name, body = item.name, roots[item.name]
        joints = model.jnt_type[model.jnt_bodyid == body]
        free = bool(mujoco.mjtJoint.mjJNT_FREE in joints)
        displacement = float(np.linalg.norm(data.xpos[body] - start[name]))
        body_speed = float(np.linalg.norm(data.cvel[body, 3:]))
        fixture, region = native.stock_regions[name]
        storage = item.station in native.stock_bays
        z = float(fixture.pos[2] + region["offset"][2])
        prefix = f"{fixture.name}_" if storage else f"{fixture.name}_top"
        floor = {}
        for geom, contacts_at in support[name].items():
            if geom.startswith(prefix):
                on_shelf = sum(f for f, contact_z in contacts_at if abs(contact_z - z) < 0.021)
                if on_shelf:
                    floor[geom] = on_shelf
        rows.append(
            {
                "name": name,
                "asset": item.asset,
                "source": item.asset.split("/")[0],
                "station": item.station,
                "support_fixture": fixture.name,
                "support_surface_z_m": z,
                "storage_shelf": region["name"] if storage else None,
                "size_scale": item.size_scale,
                "density_multiplier": item.density_multiplier,
                "native_mass_kg": float(model.body_subtreemass[body]),
                "free_joint": free,
                "xyz_m": data.xpos[body].tolist(),
                "displacement_m": displacement,
                "speed_m_s": body_speed,
                "last_half_second_position_span_m": float(settle_span[name]),
                "native_support_forces_N": floor,
                "passed": bool(
                    free
                    and model.body_subtreemass[body] > 0
                    and floor
                    and displacement < 0.055
                    and settle_span[name] < 0.005
                    and not any(name == who for who, _ in initial_deep + final_deep)
                ),
            }
        )
    return {
        "items": rows,
        "initial_deep_contacts": initial_deep,
        "settled_deep_contacts": final_deep,
    }


def inspect_appliance_visibility(native, room):
    """Verify visual line of sight into each installed countertop opening."""
    import mujoco
    import numpy as np

    model, data = native.sim.model._model, native.sim.data._data
    bad_regions = [
        model.geom(i).name
        for i in range(model.ngeom)
        if "_reg_" in model.geom(i).name
        and model.geom_matid[i] >= 0
        and model.material(int(model.geom_matid[i])).name.startswith("rs_surface_")
    ]
    groups = model.geom_group.copy()
    mask = np.array([0, 1, 0, 0, 0, 0], dtype=np.uint8)
    checks = []
    try:
        # MuJoCo's geometric ray also reports invisible volumes. Exclude only
        # transparent untextured geoms, after separately checking opaque proxies.
        model.geom_group[(model.geom_matid < 0) & (model.geom_rgba[:, 3] == 0)] = 5
        for station in room.stations:
            if station.appliance not in ("sink", "stovetop"):
                continue
            name = f"{station.appliance}_{station.name}"
            fixture = native.get_fixture(name)
            top = native.get_fixture(f"worktop_{station.name}")
            z = top.pos[2] + top.height / 2 + 0.14
            angle = math.radians(station.yaw_deg)
            rotation = np.array(
                [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
            )
            surface_hits = []
            for local_x in (-0.23, 0.23):
                xy = fixture.pos[:2] + rotation @ [local_x * fixture.width, -0.17 * fixture.depth]
                geom = np.full(1, -1, dtype=np.int32)
                mujoco.mj_ray(
                    model,
                    data,
                    np.array([*xy, z]),
                    np.array([0.0, 0.0, -1.0]),
                    mask,
                    True,
                    -1,
                    geom,
                )
                surface_hits.append(model.geom(geom[0]).name if geom[0] >= 0 else "")
            checks.append(
                {
                    "appliance": name,
                    "hits": surface_hits,
                    "passed": all(hit.startswith(name + "_") for hit in surface_hits),
                }
            )
    finally:
        model.geom_group[:] = groups
    return {
        "opaque_sampling_proxies": bad_regions,
        "appliances": checks,
        "passed": not bad_regions and all(row["passed"] for row in checks),
    }


def observer_pins(model, segmentation, objects):
    """Use image-space pixels of actual visible object geometry, not guessed projection."""
    import mujoco
    import numpy as np

    body_owner = np.full(model.nbody, -1, dtype=int)
    items = list(objects.items())
    for i, (_, obj) in enumerate(items):
        body_owner[model.body(obj.root_body).id] = i
    for i in range(1, model.nbody):
        if body_owner[i] < 0:
            body_owner[i] = body_owner[model.body_parentid[i]]
    geom_owner = body_owner[model.geom_bodyid]
    geom, kind = segmentation[:, :, 0], segmentation[:, :, 1]
    valid = (kind == mujoco.mjtObj.mjOBJ_GEOM) & (geom >= 0) & (geom < model.ngeom)
    image_owner = np.full(geom.shape, -1, dtype=int)
    image_owner[valid] = geom_owner[geom[valid]]
    pins = {}
    height, width = geom.shape
    for i, (name, _) in enumerate(items):
        y, x = np.nonzero(image_owner == i)
        if len(y) < 10:
            continue
        # Select a real pixel nearest the visible centroid, even for rings and handles.
        at = int(np.argmin((x - x.mean()) ** 2 + (y - y.mean()) ** 2))
        pins[name] = {
            "x": (int(x[at]) + 0.5) / width,
            "y": (int(y[at]) + 0.5) / height,
            "visible_pixels": len(y),
        }
    return pins


def render_views(native, blueprint, views, output, *, show_robot):
    import mujoco
    from PIL import Image

    model, data = native.sim.model._model, native.sim.data._data
    original = model.geom_rgba[:, 3].copy()
    room = blueprint["layout"]["room"]
    model.vis.global_.offwidth, model.vis.global_.offheight = 1400, 940
    opts = mujoco.MjvOption()
    opts.geomgroup[0], opts.geomgroup[1] = 0, 1
    anchors = {}
    try:
        with mujoco.Renderer(model, height=940, width=1400) as renderer:
            for name, view in views.items():
                model.geom_rgba[:, 3] = original
                removed = {
                    wall["name"] for wall in room["walls"] if wall["wall_side"] in view["cutaway"]
                }
                removed |= {
                    win["name"] for win in room.get("windows", []) if win["attach_to"] in removed
                }
                hidden = tuple(item + "_room" for item in sorted(removed))
                for i in range(model.ngeom):
                    geom, body = model.geom(i).name, model.body(model.geom_bodyid[i]).name
                    if (
                        geom.startswith(hidden)
                        or body.startswith(hidden)
                        or (
                            not show_robot
                            and (
                                geom.startswith(("robot0_", "gripper0_", "mobilebase0_"))
                                or body.startswith(("robot0_", "gripper0_", "mobilebase0_"))
                            )
                        )
                    ):
                        model.geom_rgba[i, 3] = 0.0
                camera = mujoco.MjvCamera()
                camera.lookat[:] = view["target_m"]
                camera.distance = view["distance_m"]
                camera.azimuth = view["azimuth_deg"]
                camera.elevation = view["elevation_deg"]
                pose = (
                    parse_open_view(view["open_storage"], native.stock_bays)
                    if "open_storage" in view
                    else (None, None)
                )
                with storage_pose(native, *pose):
                    renderer.update_scene(data, camera, opts)
                    with (output / f"{name}.png").open("xb") as stream:
                        Image.fromarray(renderer.render()).save(stream, format="PNG")
                    renderer.enable_segmentation_rendering()
                    try:
                        anchors[name] = observer_pins(model, renderer.render(), native.objects)
                    finally:
                        renderer.disable_segmentation_rendering()
    finally:
        model.geom_rgba[:, 3] = original
    return anchors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seed", type=int, help="Inspect only this seed")
    parser.add_argument("--view", choices=("render", "desktop", "audit"), default="render")
    parser.add_argument(
        "--show-robot", action="store_true", help="Include the robot in observer images"
    )
    args = parser.parse_args()
    raw = json.loads(args.manifest.read_text())
    room, items, seeds = parse_scene(raw)
    if args.seed is not None:
        seeds = (integer(args.seed, 0, 2**32 - 1, "seed"),)
    if args.view != "desktop" and args.output is None:
        parser.error("--output is required for audit and render")
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    env, blueprint = make_stock_scene(raw, room)
    try:
        reports = []
        rendering = {"status": "pending" if args.view == "render" else "not_requested"}
        if args.view == "render":
            rendering["seed"] = seeds[0]
        summary = {
            "room": room.name,
            "manifest_sha256": digest(raw),
            "room_blueprint_sha256": blueprint["sha256"],
            "room_appearance_sha256": blueprint.get("appearance_sha256"),
            "objects": len(items),
            "categories": sorted({item.asset.split("/")[1] for item in items}),
            "observer_pins": {},
            "asset_xml_sha256": {
                name: file_hash(path) for name, path in resolve_assets(items).items()
            }
            if args.output
            else {},
            "scope": "Native movable objects, shelf contacts and sampled door paths. No manipulation score.",
            "requested_seeds": seeds,
            "physics_passed": None,
            "rendering": rendering,
            "runs": reports,
        }
        if args.output:
            write_json(args.output / "manifest.json", raw)
        for seed in seeds[:1] if args.view == "desktop" else seeds:
            print(
                f"Building {room.name} at seed {seed} with {len(items)} pinned objects", flush=True
            )
            env.reset(seed)
            native = env.env
            receipt = inspect_items(native, items, settle=48, env=env)
            visual = inspect_appliance_visibility(native, room)
            paths = inspect_door_paths(native, raw["views"], native.stock_bays)
            passed = (
                visual["passed"]
                and all(row["passed"] for row in paths.values())
                and all(row["passed"] for row in receipt["items"])
            )
            reports.append(
                {
                    "seed": seed,
                    **receipt,
                    "appliance_visibility": visual,
                    "door_paths": paths,
                    "passed": passed,
                }
            )
            if args.output:
                if len(reports) == len(seeds):
                    summary["physics_passed"] = all(row["passed"] for row in reports)
                # The physics receipt survives even if the graphics driver cannot start.
                write_json(args.output / "summary.json", summary)
            print(
                f"Settled on the intended surface: {sum(row['passed'] for row in receipt['items'])}/{len(items)}",
                flush=True,
            )
            if args.view == "render" and seed == seeds[0]:
                try:
                    summary["observer_pins"] = render_views(
                        native, blueprint, raw["views"], args.output, show_robot=args.show_robot
                    )
                except Exception:
                    rendering["status"] = "failed"
                    print("Camera rendering failed. The physics receipt is preserved.", flush=True)
                    traceback.print_exc()
                else:
                    rendering["status"] = "complete"
                write_json(args.output / "summary.json", summary)
            if args.view == "desktop":
                import mujoco.viewer

                mujoco.viewer.launch(native.sim.model._model, native.sim.data._data)
    finally:
        env.close()
    if not all(row["passed"] for row in reports):
        return 1
    return 2 if rendering["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
