"""Private cross-room textile candidate; never selected by the current-room router.

Reuses the native laundry shell and bounded hem forces in the current CAD
wardrobe. This changes the material/backend profile and needs independent
qualification before replacing the live bedroom or any robot environment.
"""

import copy
import hashlib
from pathlib import Path
from xml.etree import ElementTree as ET

from . import furniture_room
from .deformable_asset_components import complete_deformable_assets
from .domestic import DomesticRoom, RoomHands
from .laundry_cloth import Textiles, install
from .laundry_textile_hands import MixedLaundryHands
from .material_appearance import TERRY_ROOT
from .native_fixture_drive import FixtureDrives
from .phone_cord_native import migrate_phone_cord
from .scene_bundle import compile_native_scene


def resolve_candidate(*, timestep=0.001):
    if timestep not in (0.001, 0.002):
        raise ValueError("Choose a declared material diagnostic timestep")
    base = furniture_room.resolve_room("bedroom", layout=furniture_room.LAYOUT)
    root = ET.fromstring(base.xml)
    cable = migrate_phone_cord(root)
    old = root.find("./worldbody/body[@name='wardrobe-linen']")
    quat = list(map(float, old.get("quat", "1 0 0 0").split()))
    if (
        abs(abs(quat[0]) - 1) > 1e-12
        or any(abs(v) > 1e-12 for v in quat[1:])
        or any(abs(float(v)) > 1e-12 for v in old.get("euler", "0 0 0").split())
        or abs(float(old.get("axisangle", "0 0 1 0").split()[-1])) > 1e-12
    ):
        raise ValueError("The first textile profile requires the checked unrotated linen placement")
    position = list(map(float, old.get("pos").split()))
    position[2] += 0.004
    config = dict(
        cloth=[
            dict(
                id="wardrobe-linen",
                grid=25,
                size_m=[0.32, 0.34],
                position_m=position,
                mass_kg=0.32 * 0.34 * 0.4,
            )
        ]
    )
    install(root, config)
    # Preserve the source surface's physical weave scale on this smaller cloth.
    import json

    dimensions = json.loads((TERRY_ROOT / "manifest.json").read_text())["dimensions_mm"]
    root.find("./asset/material[@name='laundry_terry']").set(
        "texrepeat",
        " ".join(str(size * 1000 / length) for size, length in zip([0.32, 0.34], dimensions)),
    )
    option = root.find("option")
    option.set("timestep", str(timestep))
    option.set("integrator", "discrete")
    option.set("jacobian", "sparse")
    option.set("iterations", "150")
    provenance = copy.deepcopy(base.provenance)
    provenance.update(
        parent_scene_sha256=base.lock()["scene_sha256"],
        textile_config=config,
        cable_migration=cable,
        native_solver=dict(timestep_s=timestep, integrator="discrete", iterations=150),
        recording=False,
        scope="Private native linen/storage candidate. No inherited robot, furniture/backend or material calibration qualification.",
        candidate_implementation_sha256={
            name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in (
                "bedroom_textiles.py",
                "laundry_cloth.py",
                "laundry_textile_hands.py",
                "deformable_asset_components.py",
                "phone_cord_native.py",
                "native_fixture_drive.py",
            )
        },
    )
    info = {
        row["id"].split("/assets/")[-1]: dict(
            name=row["name"],
            kind=row["data"]["kind"],
            source=row["data"]["visual"].get("source"),
            license=row["data"].get("license"),
        )
        for row in base.definitions[1:]
    }
    info["wardrobe-linen"].update(name="Blue wardrobe cotton linen", kind="deformable-textile")
    scene = compile_native_scene(
        ET.tostring(root, encoding="unicode"),
        identity="roboscenario/candidates/bedroom/native-linen",
        name="Bedroom native linen candidate",
        profile={
            **base.profile,
            "native_backend": "mujoco-4.1.0",
            "timestep_s": timestep,
            "textiles": ["wardrobe-linen"],
        },
        provenance=provenance,
        asset_info=info,
        extra_resources=base.paths.values(),
    )
    complete_deformable_assets(scene)
    # A phone with an attached rod remains a phone assembly. Its native
    # connector closures are part of the independently consumable component.
    from robogogogo_sdk.scenarios import component_reference

    for definition in scene.definitions[1:]:
        if definition["id"].endswith("/assets/bedroom-phone"):
            definition["data"]["kind"] = info["bedroom-phone"]["kind"]
            definition["data"]["physics"]["native_equalities_xml"] = [
                ET.tostring(element, encoding="unicode")
                for element in root.findall("./equality/*")
                if element.get("name", "").startswith("phone_cord_usb_attachment_")
            ]
            definition["data"]["physics"]["native_contacts_xml"] = [
                ET.tostring(element, encoding="unicode")
                for element in root.findall("./contact/*")
                if element.get("body1") == "phone_cord_usb"
            ]
    scene.definitions[0]["data"]["native"]["assets"] = [
        component_reference(definition) for definition in scene.definitions[1:]
    ]
    return scene


class TextileDynamics:
    def __init__(self, room, module):
        self.room, self.module = room, module

    def __getattr__(self, name):
        return getattr(self.module, name)

    def mj_step(self, model, data, nstep=1):
        for _ in range(nstep):
            hands = getattr(self.room, "hands", None)
            if hands is not None and hasattr(hands, "before_step"):
                hands.before_step()
            drives = getattr(self.room, "fixture_drives", None)
            if drives is not None:
                drives.before_step()
            self.module.mj_step(model, data)


class BedroomTextileHands(MixedLaundryHands, RoomHands):
    """Reuse force handling while retaining domestic inventory and gate semantics."""

    def gate(self, name):
        return RoomHands.gate(self, name)

    def select(self, name):
        return RoomHands.select(self, name)

    def _supported(self, body):
        name = self.roots[body]
        if name == "bedroom-phone":
            # A cable resting on a table is not handset support.
            force = self.np.empty(6)
            for index, contact in enumerate(self.data.contact):
                if min(contact.geom) < 0:
                    continue
                a, b = (int(self.model.geom_bodyid[g]) for g in contact.geom)
                if (a == body) == (b == body) or self.owner(a) == self.owner(b):
                    continue
                self.mj.mj_contactForce(self.model, self.data, index, force)
                if force[0] * contact.frame[2] * (-1 if a == body else 1) > 0.007:
                    return True
        elif super()._supported(body):
            return True
        # Passive shell contacts bypass mj_contactForce, including the equal
        # and opposite reaction on a free rigid object resting on the shell.
        if self.model.body_dofnum[body] != 6:
            return False
        for contact in self.data.contact:
            for side in (0, 1):
                geom = int(contact.geom[side])
                fid = int(contact.flex[1 - side])
                if (
                    geom >= 0
                    and fid >= 0
                    and self.owner(int(self.model.geom_bodyid[geom])) == name
                    and (name != "bedroom-phone" or int(self.model.geom_bodyid[geom]) == body)
                    and self.model.flex_passive[fid]
                    and contact.dist <= 0
                    and contact.frame[2] * (-1 if side == 0 else 1) > 0.2
                ):
                    dof = int(self.model.body_dofadr[body])
                    if self.data.qfrc_passive[dof + 2] > 0.007:
                        return True
        return False

    def pick(self):
        if self.selected not in self.textiles.records:
            return super().pick()
        if self.held:
            raise ValueError("Place or drop the held item first.")
        gate = self.gate(self.selected)
        if gate:
            raise ValueError(f"Open {self.scene.fixtures[gate]['name']} first.")
        name = self.selected
        record = self.textiles.records[name]
        n = record["entry"]["grid"]
        local = self.np.arange(n // 2 - 3, n // 2 + 4) * n
        bodies = record["body_ids"][local]
        start = self.center(name)
        self.held = name
        self.grip = dict(
            bodies=bodies, target=self.data.xipos[bodies].mean(axis=0).copy(), peak_force_n=0.0
        )
        storage = self.container(name)
        if storage:
            self._move(start + [0, 0, 0.025], steps=400)
            gatebody = self.model.body(self.scene.fixtures[storage]["body"]).id
            parent = int(self.model.body_parentid[gatebody])
            front = -self.data.xmat[parent].reshape(3, 3)[:, 1]
            self._move(self.center(name) + front * 0.52, steps=1100)
            if (self.center(name) - start) @ front > 0.25:
                self.staged.add(name)
            else:
                self.message = "Linen held, but it has not cleared the shelf."
                return
        self._move(self.center(name) + [0, 0, 0.26], steps=800)
        if self.center(name)[2] - start[2] < 0.035:
            self.message = "The linen remains against nearby support. Move it clear before lifting."
            return
        self.message = "Linen held by its hem outside storage."
        if self.scene.orbit is not None:
            self.scene.orbit.lookat[:] = self.center(name)

    def release(self, *, place):
        if self.held not in self.textiles.records:
            if place and self.held:
                for _ in range(30):
                    if self._supported(self.bodies[self.held]):
                        break
                    # The old rigid handler's 75-step descent was authored
                    # at 4 ms. At 1 ms it barely moves a high-shelf item.
                    # Use bounded native descents with enough physical time
                    # to reach support; never release it in midair as Place.
                    self._move(self.center(self.held) - [0, 0, 0.12], steps=260, supported=True)
                if not self._supported(self.bodies[self.held]):
                    self.message = "No supporting surface reached. Move the item or choose Drop."
                    return
            return super().release(place=False)
        if place:
            for _ in range(20):
                if self._supported(self.bodies[self.held]):
                    break
                self._move(self.center(self.held) - [0, 0, 0.12], steps=260, supported=True)
            if not self._supported(self.bodies[self.held]):
                self.message = "No surface reached. Move the linen or choose Drop."
                return
        return super().release(place=False)


class BedroomTextiles(DomesticRoom):
    def __init__(self, seed=5101, *, timestep=0.001):
        import mujoco

        if mujoco.__version__ != "4.1.0":
            raise ValueError("The textile candidate requires its separate MuJoCo 4.1.0 environment")
        self.candidate_scene = resolve_candidate(timestep=timestep)
        self.config = self.candidate_scene.provenance["textile_config"]
        self.hands = None
        self.fixture_drives = None
        super().__init__("bedroom", seed, detail_processor=lambda xml: self.candidate_scene.xml)
        self.scene_identity = dict(
            sha256=self.candidate_scene.lock()["scene_sha256"], profile=self.candidate_scene.profile
        )
        self.spec["views"] = dict(self.spec["views"])
        for name, view in self.candidate_scene.provenance["layout_definition"]["cameras"].items():
            self.spec["views"][name] = (
                self.spec["views"][name][0],
                view["target_m"],
                *self.spec["views"][name][2:],
            )
        for fixture in self.candidate_scene.provenance["cad_fixtures"]:
            self.fixtures[fixture["id"]] = {**self.fixtures.get(fixture["id"], {}), **fixture}

    def reset(self, seed):
        if self.fixture_drives is not None:
            self.fixture_drives.cancel()
        self.fixture_drives = None
        self.hands = None
        if not isinstance(self.mj, TextileDynamics):
            self.mj = TextileDynamics(self, self.mj)
        self.mj.mj_resetData(self.model, self.data)
        self.mj.mj_forward(self.model, self.data)
        self.textiles = Textiles(self.model, self.data, self.config)
        super().reset(seed)
        self.hands = BedroomTextileHands(self)
        self.fixture_drives = FixtureDrives(self)

    def move_fixture(self, key, opened):
        if key in self.switches:
            return super().move_fixture(key, opened)
        if self.hands.held:
            raise ValueError("Place or drop the held item before moving a fixture.")
        self.fixture_drives.start(key, opened)

    def focus(self, key):
        if key not in self.textiles.records:
            return super().focus(key)
        self.hands.select(key)
        self.selected_fixture = None
        self.orbit = self.mj.MjvCamera()
        self.orbit.lookat[:] = self.hands.center(key)
        self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = 1.15, 90, -30
        self.message = self.hands.message

    def bounds(self, name):
        if name in self.textiles.records:
            points = self.textiles.points(name)
            return points.min(0), points.max(0)
        return super().bounds(name)

    def state(self):
        result = super().state()
        metrics = self.textiles.metrics(self.mj)
        for asset in result["assets"]:
            if asset["id"] in metrics:
                asset.update(metrics[asset["id"]])
                asset["position"] = metrics[asset["id"]]["position_m"]
        result.update(
            textiles=metrics,
            recording=False,
            native_backend="mujoco-4.1.0",
            candidate=True,
            peak_sampled_textile_edge_strain=self.hands.peak_edge_strain,
            manual_textile_force_n=self.hands.grip["peak_force_n"] if self.hands.grip else 0.0,
            cable=self.cable_state(),
            simulation_time_s=float(self.data.time),
            simulation_running=bool(self.hands.held or self.fixture_drives.goals),
            fixture_motions=sorted(self.fixture_drives.goals),
        )
        return result

    def frame(self):
        if self.hands.held or self.fixture_drives.goals:
            self.mj.mj_step(self.model, self.data, nstep=50)
        result = super().frame()
        if self.hands.selected in self.textiles.records:
            fid = self.textiles.records[self.hands.selected]["fid"]
            self.renderer.enable_segmentation_rendering()
            try:
                pixels = self.renderer.render()
                ys, xs = self.np.nonzero(
                    (pixels[:, :, 0] == fid) & (pixels[:, :, 1] == self.mj.mjtObj.mjOBJ_FLEX)
                )
                if len(xs):
                    closest = self.np.argmin((xs - xs.mean()) ** 2 + (ys - ys.mean()) ** 2)
                    result["pin"] = dict(
                        x=float((xs[closest] + 0.5) / 960), y=float((ys[closest] + 0.5) / 600)
                    )
            finally:
                self.renderer.disable_segmentation_rendering()
        return result

    def point(self, point):
        if (
            not isinstance(point, list)
            or len(point) != 2
            or not all(type(value) in (int, float) and 0 <= value <= 1 for value in point)
        ):
            raise ValueError("Choose a point inside the image.")
        self.image()
        if self.hands.held in self.textiles.records:
            origin, direction = self.ray(point)
            position = self.hands.center(self.hands.held)
            if abs(direction[2]) < 0.08:
                raise ValueError("Choose a nearby surface in the camera view.")
            distance = (position[2] - origin[2]) / direction[2]
            if distance <= 0:
                raise ValueError("Choose a point in front of the camera.")
            delta = origin + distance * direction - position
            self.hands._move(
                position + delta * min(1.0, 0.55 / max(0.001, self.np.linalg.norm(delta)))
            )
            self.message = "Linen moved. Place it on a surface or drop it."
            return
        if self.hands.held:
            return super().point(point)
        self.renderer.enable_segmentation_rendering()
        try:
            pixels = self.renderer.render()
        finally:
            self.renderer.disable_segmentation_rendering()
        x, y = min(959, int(point[0] * 960)), min(599, int(point[1] * 600))
        identity, kind = map(int, pixels[y, x])
        if kind == int(self.mj.mjtObj.mjOBJ_FLEX):
            name = next(
                (key for key, row in self.textiles.records.items() if row["fid"] == identity), None
            )
            phone = self.mj.mj_name2id(self.model, self.mj.mjtObj.mjOBJ_FLEX, "phone_cord")
            if identity == phone:
                name = "bedroom-phone"
            if name:
                self.hands.select(name)
                self.selected_fixture = None
                self.message = self.hands.message
                return
        return super().point(point)

    def detailed_snapshot(self):
        from .native_snapshot import render_native_snapshot

        result = self.frame()
        result.update(
            render_native_snapshot(
                self.model, self.data, self.renderer, width=960, height=600, circular_rods=True
            )
        )
        return result

    def command(self, value):
        if value == {"action": "frame"}:
            return self.frame()
        return super().command(value)

    def cable_state(self):
        fid = self.mj.mj_name2id(self.model, self.mj.mjtObj.mjOBJ_FLEX, "phone_cord")
        first, count = int(self.model.flex_vertadr[fid]), int(self.model.flex_vertnum[fid])
        points = self.data.flexvert_xpos[first : first + count]
        recipe = self.candidate_scene.provenance["cable_migration"]
        spacing = recipe["length_m"] / recipe["segments"]
        phone = self.model.body("bedroom-phone").id
        local = self.np.array([[0, -0.09, 0.008], [spacing, -0.09, 0.008]])
        anchors = local @ self.data.xmat[phone].reshape(3, 3).T + self.data.xpos[phone]
        usb = self.model.body("phone_cord_usb").id
        connector = (
            self.np.array([[0, 0, 0], [spacing, 0, 0]]) @ self.data.xmat[usb].reshape(3, 3).T
            + self.data.xpos[usb]
        )
        bodies = self.np.unique(self.model.flex_vertbodyid[first : first + count])
        bodies = bodies[bodies != phone]
        return dict(
            vertices=count,
            finite=bool(self.np.isfinite(points).all()),
            maximum_edge_strain=float(
                self.np.max(
                    abs(self.np.linalg.norm(self.np.diff(points, axis=0), axis=1) / spacing - 1)
                )
            ),
            clamp_error_m=float(self.np.max(self.np.linalg.norm(points[:2] - anchors, axis=1))),
            connector_error_m=float(
                self.np.max(self.np.linalg.norm(points[-2:] - connector, axis=1))
            ),
            vertical_extent_m=float(self.np.ptp(points[:, 2])),
            simulated_vertex_mass_kg=float(self.model.body_mass[bodies].sum()),
            nominal_wire_mass_kg=recipe["wire_mass_kg"],
            pinned_wire_mass_kg=recipe["pinned_wire_mass_kg"],
            connector_geometry_preserved=True,
            constitutive_parameters_calibrated=False,
        )
