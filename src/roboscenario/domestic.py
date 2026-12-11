"""Native household interaction, task feedback and seeded room qualification."""

import argparse
import base64
import hashlib
import io
import json
import math
import os
import sys
import time
from pathlib import Path

from .domestic_model import ROOMS, build
from .laundry_hands import LaundryHands
from .room_detail import (
    detailed_fixture_names,
    detailed_room_xml,
    keep_camera_below_ceiling,
    native_camera_orbit,
)

WIDTH, HEIGHT = 960, 600


class RoomHands(LaundryHands):
    def __init__(self, scene):
        self.scene = scene
        self.data, self.model = scene.data, scene.model
        self.mj, self.np = scene.mj, scene.np
        self.items = {s["id"]: s for s in scene.spec["props"]}
        self.bodies = {name: self.model.body(name).id for name in self.items}
        self.roots = {body: name for name, body in self.bodies.items()}
        self.geoms = {
            name: [
                i
                for i in range(self.model.ngeom)
                if self.owner(int(self.model.geom_bodyid[i])) == name
                and (self.model.geom_contype[i] or self.model.geom_conaffinity[i])
            ]
            for name in self.items
        }
        self.selected = self.held = None
        self.staged = set()
        self.message = ""
        self.rotation_target = None

    def _supported(self, body):
        if self.roots[body] != "bedroom-phone":
            return super()._supported(body)
        # A charging lead touching the nightstand does not support the phone.
        # Placement must lower the handset itself onto a load-bearing surface.
        force = self.np.empty(6)
        for i, contact in enumerate(self.data.contact):
            a, b = (int(self.model.geom_bodyid[g]) for g in contact.geom)
            if (a == body) == (b == body):
                continue
            if self.owner(a) == self.owner(b):
                continue
            self.mj.mj_contactForce(self.model, self.data, i, force)
            if force[0] * contact.frame[2] * (-1 if a == body else 1) > 0.007:
                return True
        return False

    def container(self, name):
        if not name:
            return None
        if self.scene.kind == "living-room":
            floor = self.model.geom("toy_chest_floor").id
            center = self.data.geom_xpos[floor]
            point = self.data.xipos[self.bodies[name]]
            if (
                self.np.all(abs(point[:2] - center[:2]) < self.model.geom_size[floor, :2])
                and point[2] < 0.60
            ):
                lo, hi = self.scene.bounds(name)
                half = self.model.geom_size[floor, :2] - 0.02
                if (
                    self.np.all(lo[:2] > center[:2] - half)
                    and self.np.all(hi[:2] < center[:2] + half)
                    and lo[2] > 0.08
                    and hi[2] < 0.60
                ):
                    return "toy-chest"
        return self.items[name].get("gate") if name not in self.staged else None

    def gate(self, name):
        key = self.container(name)
        return key if key and self.scene.fraction(key) < 0.85 else None

    def select(self, name):
        if not isinstance(name, str) or name not in self.bodies:
            raise ValueError("Choose a listed room asset.")
        if self.held and self.held != name:
            raise ValueError("Place or drop the held item first.")
        self.selected = name
        gate = self.gate(name)
        self.message = (
            f"Open {self.scene.fixtures[gate]['name']} first." if gate else "Item selected."
        )

    def pick(self):
        if not self.selected or self.held:
            raise ValueError("Select a loose item to pick up.")
        gate = self.gate(self.selected)
        if gate:
            raise ValueError(f"Open {self.scene.fixtures[gate]['name']} first.")
        name = self.selected
        body = self.bodies[name]
        start = self.data.xipos[body].copy()
        storage = self.container(name)
        self.held = name
        self.rotation_target = self.data.xmat[body].reshape(3, 3).copy()
        lift = 0.18
        if storage:
            joint = self.model.joint(self.scene.fixtures[storage]["joint"])
            lift = (
                0.55
                if storage == "toy-chest"
                else 0.28
                if joint.type[0] == self.mj.mjtJoint.mjJNT_SLIDE
                else 0.035
            )
        self._move(start + [0, 0, lift], steps=550)
        if storage:
            gatebody = self.model.body(self.scene.fixtures[storage]["body"]).id
            parent = int(self.model.body_parentid[gatebody])
            front = -self.data.xmat[parent].reshape(3, 3)[:, 1]
            self._move(self.data.xipos[body] + front * 0.64, steps=650)
            if (self.data.xipos[body] - start) @ front > 0.35:
                self.staged.add(name)
            else:
                raise ValueError("The item is blocked by storage. Move it clear of the opening.")
        if self.data.xipos[body, 2] - start[2] < 0.025:
            self.held = None
            raise ValueError(f"{name} could not lift clear of its support.")
        if self.scene.orbit is not None:
            self.scene.orbit.lookat[:] = self.data.xipos[body]
            self.scene.orbit.distance = max(1.15, self.scene.orbit.distance)
        self.message = "Holding item. Click in the room or use the arrows to move it."

    def nudge(self, dx, dy):
        if not self.held:
            raise ValueError("Pick up the selected item first.")
        cam = self.scene.renderer.scene.camera[0]
        right = self.np.cross(cam.forward, cam.up)
        right[2] = 0
        forward = self.np.array(cam.forward)
        forward[2] = 0
        right /= max(0.001, self.np.linalg.norm(right))
        forward /= max(0.001, self.np.linalg.norm(forward))
        self._move(self.data.xipos[self.bodies[self.held]] + 0.10 * (dx * right + dy * forward))
        self.message = "Item moved."

    def release(self, *, place):
        if not self.held:
            raise ValueError("Pick up an item first.")
        body = self.bodies[self.held]
        if place:
            # Short descent targets keep contact speeds low at thin shelves
            # and at the feet of compound toys. Never drive toward a point
            # metres beneath an unknown support surface.
            for _ in range(105):
                if self._supported(body):
                    break
                self._move(self.data.xipos[body] - [0, 0, 0.035], steps=75, supported=True)
            if not self._supported(body):
                self.message = "No supporting surface reached. Move the item and try again."
                return
        super().release(place=False)
        source_pillow = self.roots[body] in ("sofa-cushion-sage", "sofa-cushion-clay") and any(
            (self.model.geom(g).name or "").startswith("detail_")
            for g in self.geoms[self.roots[body]]
        )
        if source_pillow or any(
            self.model.geom_type[g] == self.mj.mjtGeom.mjGEOM_SDF
            for g in self.geoms[self.roots[body]]
        ):
            # A large source pillow can still rock after the rigid inspection
            # hand's fixed release interval. Wait for actual native support and
            # low velocity over consecutive samples, without applying forces.
            stable = 0
            for _ in range(20):
                velocity = self._velocity(body)
                settled = (
                    self._supported(body)
                    and self.np.linalg.norm(velocity[:3]) < 0.15
                    and self.np.linalg.norm(velocity[3:]) < 0.03
                )
                stable = stable + 1 if settled else 0
                if stable >= 3:
                    break
                self.mj.mj_step(self.model, self.data, nstep=50)
                self.mj.mj_forward(self.model, self.data)
                if (
                    not self.np.isfinite(self.data.qpos).all()
                    or not self.np.isfinite(self.data.qvel).all()
                    or any(w.number for w in self.data.warning)
                ):
                    raise ValueError(
                        "The released source asset did not remain in a valid native state."
                    )
            if stable < 3:
                self.message = "Released. The item is still settling."
                return
        self.message = "Placed on a surface." if place else "Dropped and settled."


class DomesticRoom:
    def __init__(
        self,
        kind,
        seed,
        *,
        detail_processor=None,
        source_pillows=False,
        toys="authored",
        layout=None,
    ):
        import mujoco
        import numpy as np

        if kind not in ROOMS:
            raise ValueError("Choose a supported household room.")
        self.kind = kind
        self.spec = {
            **ROOMS[kind],
            "props": detailed_fixture_names(
                ROOMS[kind]["props"], kind, source_pillows=source_pillows
            ),
        }
        xml, fixtures = build(kind)
        self.scene_identity = None
        if detail_processor is None:
            from .storage_scene import resolve_room

            scene = resolve_room(kind, toys=toys, source_pillows=source_pillows, layout=layout)
            xml = scene.xml
            fixtures += scene.provenance.get("storage_fixtures", [])
            self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
            if layout:
                views = dict(self.spec["views"])
                for name, camera in scene.provenance["layout_definition"]["cameras"].items():
                    views[name] = (views[name][0], camera["target_m"], *views[name][2:])
                self.spec["views"] = views
        else:
            if toys != "authored":
                raise ValueError(
                    "Custom detail processors require their own explicit asset profile"
                )
            xml = detailed_room_xml(xml, kind, source_pillows=source_pillows)
            xml = detail_processor(xml)
        fixtures = detailed_fixture_names(fixtures, kind)
        self.identity = hashlib.sha256(xml.encode()).hexdigest()
        self.mj, self.np = mujoco, np
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        self.fixtures = {s["id"]: s for s in fixtures}
        self.renderer = None
        self.orbit = None
        self.view = "overview"
        self.reset(seed)

    def reset(self, seed):
        if type(seed) is not int or seed not in self.spec["seeds"]:
            raise ValueError("Choose a listed room seed.")
        self.seed = seed
        self.mj.mj_resetData(self.model, self.data)
        from .room_clock import start_clock

        start_clock(self.model, self.data)
        rng = self.np.random.default_rng(seed)
        for s in self.spec["props"]:
            if s.get("toy"):
                q = int(self.model.joint(s["id"] + "_free").qposadr[0])
                self.data.qpos[q : q + 2] += rng.uniform(-0.012, 0.012, 2)
        self.mj.mj_step(self.model, self.data, nstep=450)
        self.mj.mj_forward(self.model, self.data)
        self.hands = RoomHands(self)
        self.selected_fixture = None
        self.message = "Room reset. Choose an asset to interact."
        self.switches = {
            p["id"]: False
            for p in (*self.spec["props"], *self.fixtures.values())
            if p.get("switch")
        }
        for name in self.switches:
            self.switch(name, False)

    def fraction(self, key):
        if key in self.switches:
            return float(self.switches[key])
        spec = self.fixtures[key]
        if not spec.get("joint"):
            return 0.0
        j = self.model.joint(spec["joint"])
        return float(self.np.clip(self.data.qpos[int(j.qposadr[0])] / j.range[1], 0, 1))

    def switch(self, key, on):
        if key == "television":
            self.model.light_active[self.model.light("tv_light").id] = on
            for i in range(7):
                material = self.model.material(f"tv_bar_material_{i}").id
                self.model.mat_rgba[material, 3] = float(on)
                self.model.mat_emission[material] = 0.35 if on else 0
            led = self.model.material("tv_power_led_material").id
            self.model.mat_rgba[led] = (0.08, 0.65, 0.18, 1) if on else (0.6, 0.035, 0.02, 1)
            self.model.mat_emission[led] = 0.7 if on else 0.18
        else:
            self.model.light_active[self.model.light(key + "_light").id] = on
            self.model.mat_emission[self.model.material(key + "_bulb_material").id] = (
                0.8 if on else 0
            )
        self.switches[key] = on

    def move_fixture(self, key, opened):
        if key in self.switches:
            self.switch(key, opened)
            label = self.fixtures[key]["name"] if key in self.fixtures else "Lamp"
            self.message = label + " turned " + ("on." if opened else "off.")
            return
        if self.hands.held and key != "toy-chest":
            raise ValueError("Place or drop the held item before moving a fixture.")
        if key not in self.fixtures or not self.fixtures[key].get("joint"):
            raise ValueError("Choose an articulated fixture.")
        j = self.model.joint(self.fixtures[key]["joint"])
        q, dof = int(j.qposadr[0]), int(j.dofadr[0])
        slide = j.type[0] == self.mj.mjtJoint.mjJNT_SLIDE
        target = float(j.range[1]) * 0.97 if opened else 0
        drive = self.fixtures[key].get("manual_drive")
        if drive:
            setpoint = float(self.data.qpos[q])
            step = drive["speed"] * self.model.opt.timestep
            ticks = math.ceil(
                (abs(target - setpoint) / drive["speed"] + 3) / self.model.opt.timestep
            )
            try:
                for _ in range(ticks):
                    setpoint += float(self.np.clip(target - setpoint, -step, step))
                    error, speed = target - self.data.qpos[q], self.data.qvel[dof]
                    if abs(error) < (0.0025 if slide else 0.012) and abs(speed) < 0.01:
                        break
                    self.data.qfrc_applied[dof] = self.np.clip(
                        drive["kp"] * (setpoint - self.data.qpos[q]) - drive["kd"] * speed,
                        -drive["force"],
                        drive["force"],
                    )
                    self.mj.mj_step(self.model, self.data)
            finally:
                self.data.qfrc_applied[dof] = 0
                self.mj.mj_forward(self.model, self.data)
            self.message = self.fixtures[key]["name"] + (" opened." if opened else " closed.")
            return
        held = self.hands.bodies[self.hands.held] if self.hands.held else None
        hold = self.data.xipos[held].copy() if held is not None else None
        try:
            for _ in range(1800):
                error = target - self.data.qpos[q]
                speed = self.data.qvel[dof]
                if abs(error) < (0.004 if slide else 0.015) and abs(speed) < 0.035:
                    break
                self.data.qfrc_applied[dof] = self.np.clip(
                    (200 if slide else 60) * error - (25 if slide else 9) * speed,
                    -60 if slide else -24,
                    60 if slide else 24,
                )
                if held is not None:
                    speed6 = self.hands._velocity(held)
                    acceleration = (
                        150 * (hold - self.data.xipos[held])
                        - 24 * speed6[3:]
                        - self.model.opt.gravity
                    )
                    self.data.xfrc_applied[held, :3] = (
                        float(self.model.body_subtreemass[held]) * acceleration
                    )
                    self.data.xfrc_applied[held, 3:] = self.hands._torque(held, speed6)
                self.mj.mj_step(self.model, self.data)
        finally:
            self.data.qfrc_applied[dof] = 0
            if held is not None:
                self.data.xfrc_applied[held] = 0
            self.mj.mj_forward(self.model, self.data)
        self.message = self.fixtures[key]["name"] + (" opened." if opened else " closed.")

    def put_away(self):
        name = self.hands.held
        toys = [s["id"] for s in self.spec["props"] if s.get("toy")]
        if name not in toys:
            raise ValueError("Pick up a toy first.")
        # Apply forces along a clearance path; never replace the object's pose.
        body = self.hands.bodies[name]
        p = self.data.xipos[body].copy()
        self.hands._move(self.np.array([p[0], p[1], 1.35]), steps=700)
        if self.fraction("toy-chest") < 0.85:
            self.move_fixture("toy-chest", True)
        slots = ((-0.23, -0.25), (0.23, -0.25), (-0.23, 0.12), (0.23, 0), (0.23, 0.25), (0, -0.25))
        slot = slots[toys.index(name)]
        center = self.data.geom_xpos[self.model.geom("toy_chest_floor").id]
        x, y = center[:2] + slot
        self.hands._move(self.np.array([x, y, 1.35]), steps=850)
        self.hands.release(place=True)
        self.mj.mj_step(self.model, self.data, nstep=650)
        self.mj.mj_forward(self.model, self.data)
        self.view = "storage"
        self.orbit = None
        self.message = (
            "Toy placed in the chest."
            if self.stored(name)
            else "Toy released. Check its position in the chest."
        )

    def bounds(self, name):
        geoms = self.hands.geoms[name]
        low = []
        high = []
        for i in geoms:
            aabb = self.model.geom_aabb[i]
            rot = self.data.geom_xmat[i].reshape(3, 3)
            center = self.data.geom_xpos[i] + rot @ aabb[:3]
            half = abs(rot) @ aabb[3:]
            kind = self.model.geom_type[i]
            size = self.model.geom_size[i]
            if kind == self.mj.mjtGeom.mjGEOM_SPHERE:
                half = self.np.full(3, size[0])
            elif kind == self.mj.mjtGeom.mjGEOM_ELLIPSOID:
                half = self.np.sqrt(((rot * size) ** 2).sum(axis=1))
            elif kind == self.mj.mjtGeom.mjGEOM_CAPSULE:
                half = size[0] + size[1] * abs(rot[:, 2])
            elif kind == self.mj.mjtGeom.mjGEOM_CYLINDER:
                half = size[0] * self.np.sqrt(self.np.maximum(0, 1 - rot[:, 2] ** 2)) + size[
                    1
                ] * abs(rot[:, 2])
            low.append(center - half)
            high.append(center + half)
        return self.np.min(low, axis=0), self.np.max(high, axis=0)

    def stored(self, name):
        if (
            self.kind != "living-room"
            or not self.hands.items[name].get("toy")
            or self.hands.held == name
        ):
            return False
        lo, hi = self.bounds(name)
        v = self.hands._velocity(self.hands.bodies[name])
        floor = self.model.geom("toy_chest_floor").id
        center = self.data.geom_xpos[floor]
        half = self.model.geom_size[floor, :2] - 0.02
        return bool(
            self.np.all(lo[:2] > center[:2] - half)
            and self.np.all(hi[:2] < center[:2] + half)
            and lo[2] > 0.08
            and hi[2] < 0.54
            and self.np.linalg.norm(v[3:]) < 0.05
            and self.np.linalg.norm(v[:3]) < 0.5
            and self.hands._supported(self.hands.bodies[name])
        )

    def state(self):
        self.mj.mj_forward(self.model, self.data)
        assets = []
        for s in self.spec["props"]:
            name = s["id"]
            body = self.hands.bodies[name]
            assets.append(
                dict(
                    id=name,
                    mass_kg=float(self.model.body_subtreemass[body]),
                    position=self.data.xipos[body].tolist(),
                    supported=self.hands._supported(body),
                    blocked_by=self.hands.gate(name),
                    stored=self.stored(name),
                )
            )
            if name == "alarm-clock":
                from .room_clock import clock_state

                assets[-1]["mechanism"] = clock_state(self.model, self.data)
        placed = [s["id"] for s in self.spec["props"] if s.get("toy") and self.stored(s["id"])]
        return dict(
            seed=self.seed,
            scene_identity=self.scene_identity,
            native_model_sha256=self.identity,
            view=self.view,
            selected=self.hands.selected,
            selected_fixture=self.selected_fixture,
            held=self.hands.held,
            message=self.message,
            assets=assets,
            fixture_states={key: self.fraction(key) for key in (*self.fixtures, *self.switches)},
            fixture_readings=self.readings(),
            blocked_by=self.hands.gate(self.hands.selected),
            task=dict(
                description=self.spec["task"],
                stored=placed,
                total=sum(bool(s.get("toy")) for s in self.spec["props"]),
            ),
        )

    def readings(self):
        result = {}
        for key, spec in self.fixtures.items():
            if not spec.get("joint"):
                continue
            joint = self.model.joint(spec["joint"])
            slide = joint.type[0] == self.mj.mjtJoint.mjJNT_SLIDE
            position = float(self.data.qpos[int(joint.qposadr[0])])
            result[key] = {
                "value": position * 1000 if slide else math.degrees(position),
                "unit": "mm" if slide else "°",
            }
        return result

    def image(self):
        if self.renderer is None:
            self.renderer = self.mj.Renderer(self.model, height=HEIGHT, width=WIDTH)
        opts = self.mj.MjvOption()
        opts.geomgroup[3] = 0
        if self.orbit is not None:
            keep_camera_below_ceiling(self.orbit)
        self.renderer.update_scene(self.data, camera=self.orbit or self.view, scene_option=opts)
        return self.renderer.render()

    def frame(self):
        from PIL import Image

        rgb = self.image()
        pin = None
        if self.hands.selected:
            self.renderer.enable_segmentation_rendering()
            try:
                seg = self.renderer.render()
            finally:
                self.renderer.disable_segmentation_rendering()
            indices = [
                i
                for i in range(self.model.ngeom)
                if self.hands.owner(int(self.model.geom_bodyid[i])) == self.hands.selected
            ]
            pixels = self.np.argwhere(
                self.np.isin(seg[:, :, 0], indices)
                & (seg[:, :, 1] == int(self.mj.mjtObj.mjOBJ_GEOM))
            )
            if len(pixels):
                y, x = pixels[self.np.argmin(((pixels - pixels.mean(0)) ** 2).sum(1))]
                pin = dict(x=(int(x) + 0.5) / WIDTH, y=(int(y) + 0.5) / HEIGHT)
        out = io.BytesIO()
        Image.fromarray(rgb).save(out, format="JPEG", quality=86)
        return dict(**self.state(), pin=pin, image=base64.b64encode(out.getvalue()).decode())

    def ray(self, point):
        c = self.renderer.scene.camera[0]
        origin = (c.pos + self.renderer.scene.camera[1].pos) / 2
        right = self.np.cross(c.forward, c.up)
        span = c.frustum_top - c.frustum_bottom
        direction = (
            c.forward * c.frustum_near
            + c.up * (c.frustum_top - point[1] * span)
            + right * ((point[0] - 0.5) * span * WIDTH / HEIGHT)
        )
        direction /= self.np.linalg.norm(direction)
        return origin, direction

    def detailed_snapshot(self):
        """Render the current native state and displayed camera, in memory."""
        folder = Path(
            os.environ.get(
                "ROBOSCENARIO_DETAIL_LIB",
                str(Path(__file__).resolve().parents[2] / "runs/detail-renderer/lib"),
            )
        )
        if folder.is_dir() and str(folder) not in sys.path:
            sys.path.append(str(folder))
        try:
            import mitsuba  # noqa: F401

            from .room_pbr import RoomPathTracer
        except ImportError as exc:
            raise ValueError(
                "Install the optional detailed renderer with scripts/prepare-detail-renderer.sh."
            ) from exc
        from PIL import Image

        result = self.frame()
        camera = self.renderer.scene.camera[0]
        position = (camera.pos + self.renderer.scene.camera[1].pos) / 2
        fovy = math.degrees(
            2 * math.atan((camera.frustum_top - camera.frustum_bottom) / (2 * camera.frustum_near))
        )
        pose = (position, position + camera.forward, camera.up, fovy)
        started = time.monotonic()
        try:
            tracer = RoomPathTracer(self.model, self.data, width=WIDTH, height=HEIGHT)
            rgb = tracer.render(spp=32, denoise=True, camera_pose=pose)
        except Exception as exc:
            raise ValueError("Detailed rendering failed: " + str(exc)) from exc
        stream = io.BytesIO()
        Image.fromarray(rgb).save(stream, format="JPEG", quality=95)
        result["image"] = base64.b64encode(stream.getvalue()).decode()
        result["rendering"] = dict(
            type="path-traced snapshot",
            samples=32,
            denoised=True,
            model_sha256=self.identity,
            simulation_time_s=float(self.data.time),
            wall_seconds=time.monotonic() - started,
        )
        result["message"] = (
            "Detailed snapshot of the current room. Interact or move the camera to return to live rendering."
        )
        return result

    def point(self, point):
        if (
            not isinstance(point, list)
            or len(point) != 2
            or not all(type(x) in (int, float) and 0 <= x <= 1 for x in point)
        ):
            raise ValueError("Choose a point inside the image.")
        self.image()
        origin, direction = self.ray(point)
        if self.hands.held:
            body = self.hands.bodies[self.hands.held]
            p = self.data.xipos[body].copy()
            if abs(direction[2]) < 0.08:
                raise ValueError("Choose a surface in the camera view.")
            distance = (p[2] - origin[2]) / direction[2]
            if distance < 0:
                raise ValueError("Choose a point in front of the camera.")
            delta = origin + distance * direction - p
            delta *= min(1, 0.55 / max(0.001, self.np.linalg.norm(delta)))
            self.hands._move(p + delta)
            self.message = "Item moved."
            return
        self.renderer.enable_segmentation_rendering()
        try:
            seg = self.renderer.render()
        finally:
            self.renderer.disable_segmentation_rendering()
        x, y = min(WIDTH - 1, int(point[0] * WIDTH)), min(HEIGHT - 1, int(point[1] * HEIGHT))
        geom, kind = seg[y, x]
        if geom < 0 or kind != self.mj.mjtObj.mjOBJ_GEOM:
            self.message = "No interactive asset at that point."
            return
        body = int(self.model.geom_bodyid[geom])
        name = self.hands.owner(body)
        if name:
            self.hands.select(name)
            self.selected_fixture = None
            self.message = self.hands.message
            return
        roots = {self.model.body(s["body"]).id: k for k, s in self.fixtures.items()}
        while body:
            if body in roots:
                self.selected_fixture = roots[body]
                self.hands.selected = None
                self.message = "Fixture selected."
                return
            body = int(self.model.body_parentid[body])
        self.message = "Room surface selected."

    def focus(self, key):
        if self.hands.held and key != self.hands.held:
            raise ValueError("Place or drop the held asset first.")
        if key in self.hands.bodies:
            self.hands.select(key)
            self.selected_fixture = None
            target = self.data.xipos[self.hands.bodies[key]]
            self.orbit = self.mj.MjvCamera()
            self.orbit.lookat[:] = target
            half = self.hands.items[key]["half"]
            self.orbit.distance = max(1.0, max(half) * 6)
            self.orbit.azimuth = 0 if self.hands.items[key]["station"] == "media" else 90
            self.orbit.elevation = -28
        elif key in self.fixtures:
            self.selected_fixture = key
            self.hands.selected = None
            self.view = self.fixtures[key]["view"]
            self.orbit = None
        else:
            raise ValueError("Choose a listed room asset.")
        self.message = self.hands.message if self.hands.selected else "Fixture selected."

    def command(self, value):
        if not isinstance(value, dict):
            raise ValueError("Choose a valid room command.")
        if set(value) == {"view"}:
            if value["view"] not in self.spec["views"]:
                raise ValueError("Choose a listed camera.")
            self.view = value["view"]
            self.orbit = None
        elif set(value) in ({"object"}, {"focus"}):
            self.focus(next(iter(value.values())))
        elif set(value) == {"fixture", "open"}:
            if type(value["open"]) is not bool:
                raise ValueError("Choose open or close.")
            self.move_fixture(value["fixture"], value["open"])
        elif set(value) == {"point"}:
            self.point(value["point"])
        elif set(value) == {"nudge"}:
            p = value["nudge"]
            if (
                not isinstance(p, list)
                or len(p) != 2
                or not all(type(x) in (int, float) and -1 <= x <= 1 for x in p)
            ):
                raise ValueError("Choose a bounded movement.")
            self.image()
            self.hands.nudge(*p)
            self.message = self.hands.message
        elif set(value) == {"camera"}:
            steps = {
                "left": (-12, 0, 1),
                "right": (12, 0, 1),
                "up": (0, -8, 1),
                "down": (0, 8, 1),
                "near": (0, 0, 0.84),
                "far": (0, 0, 1.18),
            }
            if value["camera"] not in steps:
                raise ValueError("Choose a camera movement.")
            if self.orbit is None:
                _, p, _, _, _ = self.spec["views"][self.view]
                self.orbit = self.mj.MjvCamera()
                self.orbit.lookat[:] = p
                self.orbit.distance, self.orbit.azimuth, self.orbit.elevation = native_camera_orbit(
                    self.model, self.data, self.view, p
                )
            a, e, z = steps[value["camera"]]
            self.orbit.azimuth += a
            self.orbit.elevation = self.np.clip(self.orbit.elevation + e, -85, -5)
            self.orbit.distance = self.np.clip(self.orbit.distance * z, 0.5, 10)
        elif set(value) == {"action"}:
            action = value["action"]
            if action == "reset":
                self.reset(self.seed)
            elif action == "pick":
                self.hands.pick()
                self.message = self.hands.message
            elif action in ("place", "drop"):
                self.hands.release(place=action == "place")
                self.message = self.hands.message
            elif action == "put-away":
                self.put_away()
            elif action == "detail":
                return self.detailed_snapshot()
            else:
                raise ValueError("Choose a listed room action.")
        else:
            raise ValueError("Choose a listed room command.")
        return self.frame()

    def close(self):
        if self.renderer is not None:
            self.renderer.close()


def audit(room):
    mj, np = room.mj, room.np
    signature = mj.mjtState.mjSTATE_INTEGRATION
    saved = np.empty(mj.mj_stateSize(room.model, signature))
    mj.mj_getState(room.model, room.data, saved, signature)

    def restore():
        mj.mj_setState(room.model, room.data, saved, signature)
        mj.mj_forward(room.model, room.data)
        room.hands = RoomHands(room)
        room.selected_fixture = None

    items = []
    for spec in room.spec["props"]:
        name = spec["id"]
        trials = []
        for mode in ("place", "move-place", "drop"):
            restore()
            blocked = None
            if spec.get("gate"):
                room.hands.select(name)
                try:
                    room.hands.pick()
                except ValueError:
                    blocked = True
                else:
                    blocked = False
                room.move_fixture(spec["gate"], True)
            room.hands.select(name)
            body = room.hands.bodies[name]
            initial = room.data.xipos[body].copy()
            supported = room.hands._supported(body)
            error = None
            try:
                room.hands.pick()
            except ValueError as exc:
                error = str(exc)
            held = room.hands.held == name
            lifted = room.data.xipos[body].copy()
            if held:
                if mode == "move-place":
                    room.hands._move(lifted + [0.075, 0, 0])
                room.hands.release(place=mode != "drop")
            row = dict(
                action=mode,
                held=held,
                lift_m=float(lifted[2] - initial[2]),
                supported_before=supported,
                supported_after=room.hands._supported(body),
                gate_blocked=blocked,
                error=error,
            )
            row["passed"] = bool(
                held
                and row["lift_m"] > 0.025
                and supported
                and row["supported_after"]
                and room.hands.held is None
                and blocked is not False
            )
            trials.append(row)
        items.append(dict(id=name, trials=trials, passed=all(r["passed"] for r in trials)))
        print(
            json.dumps({"item": name, "passed": items[-1]["passed"], "trials": trials}),
            file=sys.stderr,
            flush=True,
        )
    fixtures = []
    for name, spec in room.fixtures.items():
        if not spec["joint"]:
            continue
        restore()
        room.move_fixture(name, True)
        opened = room.fraction(name)
        room.move_fixture(name, False)
        closed = room.fraction(name)
        fixtures.append(
            dict(id=name, opened=opened, closed=closed, passed=opened > 0.95 and closed < 0.04)
        )
    cleanup = []
    if room.kind == "living-room":
        restore()
        room.move_fixture("toy-chest", True)
        for spec in room.spec["props"]:
            if not spec.get("toy"):
                continue
            try:
                room.hands.select(spec["id"])
                room.hands.pick()
                room.put_away()
                cleanup.append(dict(id=spec["id"], stored=room.stored(spec["id"])))
            except ValueError as exc:
                cleanup.append(dict(id=spec["id"], stored=False, error=str(exc)))
                if room.hands.held:
                    room.hands.release(place=False)
        # Score the entire retained arrangement, not only each immediate placement.
        for row in cleanup:
            row["retained"] = room.stored(row["id"])
    lamps, devices = [], []
    for name in room.switches:
        room.move_fixture(name, True)
        on = room.switches[name]
        room.move_fixture(name, False)
        (devices if name in room.fixtures else lamps).append(
            dict(id=name, passed=on and not room.switches[name])
        )
    return dict(
        seed=room.seed,
        items=items,
        fixtures=fixtures,
        lamps=lamps,
        devices=devices,
        toy_cleanup=cleanup,
        passed=all(r["passed"] for r in items + fixtures + lamps + devices)
        and all(r["stored"] and r["retained"] for r in cleanup),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--room", choices=ROOMS, required=True)
    parser.add_argument("--mode", choices=("interact", "render", "audit"), required=True)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--assets", choices=("authored", "scanned"), default="authored")
    parser.add_argument("--layout", choices=("rover", "rover-source-storage"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    spec = ROOMS[args.room]
    seeds = (args.seed,) if args.seed is not None else spec["seeds"]
    from .source_pillow_detail import source_pillow_profile_available

    room = DomesticRoom(
        args.room,
        seeds[0],
        source_pillows=(
            args.room == "living-room"
            and args.mode in ("interact", "render")
            and source_pillow_profile_available()
        ),
        toys=args.assets,
        layout=args.layout,
    )
    try:
        if args.mode == "interact":
            for line in sys.stdin:
                try:
                    reply = room.command(json.loads(line))
                except (ValueError, KeyError, TypeError) as error:
                    reply = {"error": str(error)}
                print(json.dumps(reply, allow_nan=False), flush=True)
            return 0
        if args.output is None:
            parser.error("--output is required")
        args.output.mkdir(parents=True, exist_ok=False)
        if args.mode == "render":
            from PIL import Image

            for view in spec["views"]:
                room.view = view
                room.orbit = None
                if view == "wardrobe":
                    room.move_fixture("wardrobe-left", True)
                    room.move_fixture("wardrobe-right", True)
                if view == "storage":
                    room.move_fixture("toy-chest", True)
                    for key, fixture in room.fixtures.items():
                        if fixture.get("manual_drive"):
                            room.move_fixture(key, True)
                Image.fromarray(room.image()).save(args.output / f"{view}.png")
                room.reset(seeds[0])
            receipt = dict(
                room=args.room, model_sha256=room.identity, views=list(spec["views"]), passed=True
            )
        else:
            rows = []
            for seed in seeds:
                room.reset(seed)
                result = audit(room)
                rows.append(result)
                print(
                    json.dumps({"room": args.room, "seed": seed, "passed": result["passed"]}),
                    flush=True,
                )
                (args.output / "summary.json").write_text(
                    json.dumps(
                        dict(
                            room=args.room,
                            model_sha256=room.identity,
                            runs=rows,
                            passed=all(r["passed"] for r in rows),
                        ),
                        indent=2,
                    )
                    + "\n"
                )
            receipt = dict(
                room=args.room,
                model_sha256=room.identity,
                runs=rows,
                passed=all(r["passed"] for r in rows),
            )
        receipt["renderer_runtime"] = dict(
            mujoco_version=room.mj.__version__,
            renderer=os.environ.get("MUJOCO_GL", "default"),
            mesa_extension_override=os.environ.get("MESA_EXTENSION_OVERRIDE"),
        )
        (args.output / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
        return 0 if receipt["passed"] else 1
    finally:
        room.close()


if __name__ == "__main__":
    raise SystemExit(main())
