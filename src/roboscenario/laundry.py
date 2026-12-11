"""Native laundry fixture interaction and independent seeded qualification."""

import argparse
import base64
import hashlib
import io
import json
import math
import sys
from pathlib import Path

from .generate import write_json
from .laundry_model import (
    ACTIONS,
    BASKET_HALF_X,
    BASKET_HALF_Y,
    DOOR_LIMIT_DEG,
    DRUM_Z,
    FRONT_Y,
    ITEM_HALF,
    NAME,
    SEEDS,
    VIEWS,
    WASHER_X,
)
from .room_layout import laundry_scene_xml

WIDTH, HEIGHT = 960, 600
ACCESS_DEG = 80.0


class LaundryRoom:
    def __init__(self, seed, *, layout=None):
        import mujoco
        import numpy as np

        self.mj, self.np = mujoco, np
        xml = laundry_scene_xml(layout)
        self.layout = layout or "original"
        self.native_model_sha256 = hashlib.sha256(xml.encode()).hexdigest()
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        self.hinge = self.model.joint("washer_hinge")
        self.item = self.model.body("practice_block").id
        self.collision = self.model.geom("practice_block_collision").id
        self.drive = int(self.hinge.dofadr[0])
        self.q = int(self.hinge.qposadr[0])
        self.q_item = int(self.model.joint("practice_block_free").qposadr[0])
        self.renderer = None
        self.orbit = None
        self.view = "overview"
        self.reset(seed)

    def reset(self, seed):
        if type(seed) is not int or seed not in SEEDS:
            raise ValueError("Choose a listed laundry-room seed.")
        self.seed = seed
        rng = self.np.random.default_rng(seed)
        self.mj.mj_resetData(self.model, self.data)
        start = self.q_item
        yaw = float(rng.uniform(-0.20, 0.20))
        self.data.qpos[start : start + 3] = (
            WASHER_X + rng.uniform(-0.054, 0.054),
            rng.uniform(0.88, 0.99),
            0.51,
        )
        self.data.qpos[start + 3 : start + 7] = (
            math.cos(yaw / 2),
            0,
            0,
            math.sin(yaw / 2),
        )
        self.mj.mj_step(self.model, self.data, nstep=320)
        self.mj.mj_forward(self.model, self.data)
        from .laundry_hands import LaundryHands

        self.hands = LaundryHands(self)
        self.selected_fixture = None
        self.message = "Washer loaded with a rigid practice block."

    @property
    def opening(self):
        return math.degrees(float(self.data.qpos[self.q]))

    def go_door(self, opened):
        target = math.radians(DOOR_LIMIT_DEG - 1.0 if opened else 0.0)
        try:
            for _ in range(1550):
                error = target - self.data.qpos[self.q]
                velocity = self.data.qvel[self.drive]
                if abs(error) < 0.012 and abs(velocity) < 0.024:
                    break
                self.data.qfrc_applied[self.drive] = self.np.clip(
                    error * 28 - 5.5 * velocity, -14, 14
                )
                self.mj.mj_step(self.model, self.data)
        finally:
            self.data.qfrc_applied[self.drive] = 0
            self.mj.mj_forward(self.model, self.data)
        self.message = (
            "Washer open."
            if opened and self.opening >= ACCESS_DEG
            else "Washer closed."
            if not opened and self.opening < 3.0
            else "Washer did not reach the requested position."
        )

    def move_fixture(self, fixture, opened):
        joint = self.model.joint(f"{fixture}_hinge")
        q, dof = int(joint.qposadr[0]), int(joint.dofadr[0])
        slide = int(joint.type[0]) == int(self.mj.mjtJoint.mjJNT_SLIDE)
        target = (
            (0.40 if opened else 0)
            if slide
            else math.radians(78 if fixture == "tap" and opened else 100 if opened else 0)
        )
        try:
            for _ in range(1800):
                delta, speed = target - self.data.qpos[q], self.data.qvel[dof]
                if abs(delta) < (0.003 if slide else 0.015) and abs(speed) < 0.03:
                    break
                self.data.qfrc_applied[dof] = self.np.clip(
                    (180 if slide else 19) * delta - (30 if slide else 3.6) * speed,
                    -55 if slide else -9,
                    55 if slide else 9,
                )
                self.mj.mj_step(self.model, self.data)
        finally:
            self.data.qfrc_applied[dof] = 0
        self.message = f"{'Dryer' if fixture == 'dryer' else 'Wall storage'} {'opened' if opened else 'closed'}."

    def state(self):
        data, np = self.data, self.np
        self.mj.mj_forward(self.model, data)
        position = data.geom_xpos[self.collision]
        frame = data.geom_xmat[self.collision].reshape(3, 3)
        extent = abs(frame) @ np.asarray(ITEM_HALF)
        speed = np.linalg.norm(data.cvel[self.item, 3:])
        contacts = set()
        force = np.zeros(6)
        for index in range(data.ncon):
            contact = data.contact[index]
            if contact.geom1 == self.collision:
                other, sign = contact.geom2, -1
            elif contact.geom2 == self.collision:
                other, sign = contact.geom1, 1
            else:
                continue
            self.mj.mj_contactForce(self.model, data, index, force)
            if sign * contact.frame[2] * force[0] > 0.012:
                contacts.add(self.model.geom(other).name)
        basket_geom = self.model.geom("basket_floor").id
        basket_frame = data.geom_xmat[basket_geom].reshape(3, 3)
        relative = basket_frame.T @ (position - data.geom_xpos[basket_geom])
        basket_extent = abs(basket_frame.T @ frame) @ np.asarray(ITEM_HALF)
        placed = (
            "basket_floor" in contacts
            and speed < 0.06
            and abs(relative[0]) + basket_extent[0] < BASKET_HALF_X
            and abs(relative[1]) + basket_extent[1] < BASKET_HALF_Y
        )
        return {
            "seed": self.seed,
            "layout": self.layout,
            "native_model_sha256": self.native_model_sha256,
            "door_deg": round(self.opening, 2),
            "door_open": bool(self.opening >= ACCESS_DEG),
            "door_closed": bool(self.opening < 3),
            "item_m": position.tolist(),
            "support": sorted(contacts),
            "stored": bool("drum_load_surface" in contacts and speed < 0.06),
            "placed": bool(placed),
            "clear_of_washer": bool(position[1] + extent[1] < FRONT_Y - 0.025),
            "message": self.message,
            "selected": self.hands.selected,
            "selected_fixture": self.selected_fixture,
            "held": self.hands.held,
            "assets": [
                {
                    "id": name,
                    "supported": self.hands._supported(body),
                    "position_m": self.data.xipos[body].tolist(),
                    "mass_kg": float(self.model.body_subtreemass[body]),
                }
                for name, body in self.hands.bodies.items()
            ],
            "fixtures": {
                name: round(
                    math.degrees(
                        float(self.data.qpos[int(self.model.joint(f"{name}_hinge").qposadr[0])])
                    ),
                    2,
                )
                for name in (
                    "dryer",
                    "storage",
                    "sink",
                    "tap",
                    "drawer_top",
                    "drawer_middle",
                    "drawer_bottom",
                )
            },
            "drawer_travel_m": {
                name: float(data.qpos[int(self.model.joint(f"drawer_{name}_hinge").qposadr[0])])
                for name in ("top", "middle", "bottom")
            },
        }

    def _move_block(self, point, limit=610):
        """Apply bounded manual-assist forces to the native free body."""
        np, data = self.np, self.data
        mass = self.model.body_subtreemass[self.item]
        point = np.asarray(point)
        wrench = data.xfrc_applied[self.item]
        velocity = np.empty(6)
        try:
            for _ in range(limit):
                self.mj.mj_objectVelocity(
                    self.model, data, self.mj.mjtObj.mjOBJ_BODY, self.item, velocity, 0
                )
                error = point - data.xipos[self.item]
                if np.linalg.norm(error) < 0.014 and np.linalg.norm(velocity[3:]) < 0.11:
                    return True
                accel = 135 * error - 19 * velocity[3:] - self.model.opt.gravity
                wrench[:3] = mass * accel * min(1.0, 48 / max(1e-6, np.linalg.norm(accel)))
                wrench[3:] = np.clip(-0.012 * velocity[:3], -0.075, 0.075)
                self.mj.mj_step(self.model, data)
        finally:
            wrench[:] = 0
        return False

    def transfer(self):
        if self.opening < ACCESS_DEG:
            raise ValueError("Open the washer at least 80° before transferring the block.")
        if not self.state()["stored"]:
            raise ValueError("Reset the room to return the practice block to the washer.")
        x = float(self.data.xipos[self.item, 0])
        y = float(self.data.xipos[self.item, 1])
        basket = self.data.geom_xpos[self.model.geom("basket_floor").id].copy()
        points = (
            (x, y, DRUM_Z - 0.034),
            (x, 0.325, DRUM_Z - 0.034),
            (x, 0.26, 0.86),
            (basket[0], basket[1], max(0.86, basket[2] + 0.45)),
            (basket[0], basket[1], basket[2] + 0.10),
        )
        completed = all(self._move_block(point) for point in points)
        self.mj.mj_step(self.model, self.data, nstep=475)
        self.message = (
            "Practice block settled in the basket."
            if completed and self.state()["placed"]
            else "Transfer did not settle in the basket. Reset the room to try again."
        )
        return completed

    def image(self, view):
        if view not in VIEWS:
            raise ValueError("Choose a listed laundry camera.")
        if self.renderer is None:
            self.renderer = self.mj.Renderer(self.model, height=HEIGHT, width=WIDTH)
        option = self.mj.MjvOption()
        option.geomgroup[3] = 0
        if self.orbit is not None:
            from .room_detail import keep_camera_below_ceiling

            keep_camera_below_ceiling(self.orbit, height=2.56)
        self.renderer.update_scene(self.data, camera=self.orbit or view, scene_option=option)
        return self.renderer.render()

    def frame(self):
        from PIL import Image

        pixels = self.image(self.view)
        pin = None
        if self.hands.selected:
            body = self.hands.bodies[self.hands.selected]
            ids = self.np.flatnonzero(self.model.geom_bodyid == body)
            self.renderer.enable_segmentation_rendering()
            try:
                segmentation = self.renderer.render()
                mask = self.np.isin(segmentation[:, :, 0], ids) & (
                    segmentation[:, :, 1] == self.mj.mjtObj.mjOBJ_GEOM
                )
                ys, xs = self.np.nonzero(mask)
                if len(xs):
                    closest = self.np.argmin((xs - xs.mean()) ** 2 + (ys - ys.mean()) ** 2)
                    pin = {
                        "x": float((xs[closest] + 0.5) / WIDTH),
                        "y": float((ys[closest] + 0.5) / HEIGHT),
                    }
            finally:
                self.renderer.disable_segmentation_rendering()
        encoded = io.BytesIO()
        Image.fromarray(pixels).save(encoded, "JPEG", quality=85)
        return {
            **self.state(),
            "view": self.view,
            "image": base64.b64encode(encoded.getvalue()).decode("ascii"),
            "pin": pin,
        }

    def point(self, pixel):
        if self.renderer is None:
            self.image(self.view)
        cam = self.renderer.scene.camera[0]
        eye = (cam.pos + self.renderer.scene.camera[1].pos) / 2
        span = cam.frustum_top - cam.frustum_bottom
        right = self.np.cross(cam.forward, cam.up)
        ray = (
            cam.forward * cam.frustum_near
            + right * ((pixel[0] - 0.5) * span * WIDTH / HEIGHT)
            + cam.up * ((cam.frustum_top + cam.frustum_bottom) / 2 + (0.5 - pixel[1]) * span)
        )
        ray /= self.np.linalg.norm(ray)
        if self.hands.held:
            pos = self.data.xipos[self.hands.bodies[self.hands.held]].copy()
            if abs(ray[2]) < 0.08:
                raise ValueError("Choose a nearby surface in the camera view.")
            distance = (pos[2] - eye[2]) / ray[2]
            if distance <= 0:
                raise ValueError("Choose a point in front of the camera.")
            delta = eye + distance * ray - pos
            self.hands._move(pos + delta * min(1.0, 0.50 / max(0.001, self.np.linalg.norm(delta))))
            self.message = "Held asset moved. Place it on a surface or drop it."
            return
        found = self.np.full(1, -1, dtype=self.np.int32)
        self.mj.mj_ray(
            self.model,
            self.data,
            eye,
            ray,
            self.np.array([1, 1, 0, 0, 0, 0], dtype=self.np.uint8),
            1,
            -1,
            found,
        )
        if found[0] < 0:
            return
        geom = self.model.geom(int(found[0]))
        native_body = self.model.body(int(geom.bodyid[0])).name
        if native_body and native_body.startswith("drawer_"):
            self.selected_fixture = native_body.replace("_", "-")
            self.hands.selected = None
            self.message = "Drawer selected."
            return
        name = self.hands.owner(int(geom.bodyid[0]))
        if name:
            self.hands.select(name)
            self.selected_fixture = None
            self.message = self.hands.message
            return
        prefix = geom.name or ""
        fixtures = (
            ("dryer", "dryer"),
            ("washer", "washer"),
            ("door_", "washer"),
            ("storage_", "storage"),
            ("wall_storage", "storage"),
            ("tap_", "sink"),
            ("sink_front", "sink-door"),
            ("sink_pull", "sink-door"),
            ("sink_", "sink"),
            ("folding_", "folding"),
            ("cabinet_", "folding"),
            ("appliance_counter", "worktop"),
            ("long_supply", "shelf"),
        )
        for stem, key in fixtures:
            if prefix.startswith(stem):
                self.selected_fixture = key
                self.hands.selected = None
                self.message = "Fixture selected."
                return

    def command(self, value):
        if not isinstance(value, dict):
            raise ValueError("Choose a listed laundry command.")
        if value == {"action": "detail"}:
            from .native_snapshot import render_native_snapshot

            result = self.frame()
            result.update(
                render_native_snapshot(
                    self.model, self.data, self.renderer, width=WIDTH, height=HEIGHT
                )
            )
            return result
        if set(value) == {"object"}:
            self.hands.select(value["object"])
            self.selected_fixture = None
            self.message = self.hands.message
            return self.frame()
        if set(value) == {"point"}:
            self.point(value["point"])
            return self.frame()
        if set(value) == {"fixture", "open"}:
            from .laundry_assets import FIXTURES

            spec = next((row for row in FIXTURES if row[0] == value["fixture"]), None)
            if not spec or spec[3] is None or type(value["open"]) is not bool:
                raise ValueError("Choose an articulated laundry fixture.")
            if self.hands.held:
                raise ValueError("Place or drop the held asset before moving a fixture.")
            if spec[3] == "washer":
                self.go_door(value["open"])
            else:
                self.move_fixture(spec[3], value["open"])
            return self.frame()
        if set(value) == {"focus"}:
            from .laundry_assets import FIXTURES

            name = value["focus"]
            if name in self.hands.bodies:
                self.hands.select(name)
                self.selected_fixture = None
                target = self.data.xipos[self.hands.bodies[name]]
            else:
                spec = next((row for row in FIXTURES if row[0] == name), None)
                if not spec:
                    raise ValueError("Choose an asset to inspect.")
                self.view = spec[2]
                self.orbit = None
                self.selected_fixture = name
                self.hands.selected = None
                return self.frame()
            self.orbit = self.mj.MjvCamera()
            self.orbit.lookat[:] = target
            self.orbit.distance = (
                1.0 if name not in ("drying_rack", "floor_hamper", "loose_basket") else 2.0
            )
            self.orbit.azimuth = 90
            self.orbit.elevation = -20
            return self.frame()
        if set(value) == {"nudge"}:
            self.hands.nudge(*value["nudge"])
            self.message = self.hands.message
            return self.frame()
        if set(value) == {"action"} and value["action"] in ("pick", "place", "drop"):
            if value["action"] == "pick":
                self.hands.pick()
            else:
                self.hands.release(place=value["action"] == "place")
            self.message = self.hands.message
            return self.frame()
        if set(value) == {"view"}:
            if not isinstance(value["view"], str) or value["view"] not in VIEWS:
                raise ValueError("Choose a listed laundry camera.")
            self.view = value["view"]
            self.orbit = None
            return self.frame()
        if set(value) == {"camera"}:
            move = value["camera"]
            if move not in ("left", "right", "up", "down", "near", "far"):
                raise ValueError("Choose a camera movement.")
            if self.orbit is None:
                self.orbit = self.mj.MjvCamera()
                self.orbit.lookat[:] = [-0.1, 0.35, 1.05]
                self.orbit.distance = 5.4
                self.orbit.azimuth = 125
                self.orbit.elevation = -23
            if move in ("left", "right"):
                self.orbit.azimuth += 12 if move == "left" else -12
            elif move in ("up", "down"):
                self.orbit.elevation = self.np.clip(
                    self.orbit.elevation + (8 if move == "down" else -8), -80, -5
                )
            else:
                self.orbit.distance = self.np.clip(
                    self.orbit.distance * (0.87 if move == "near" else 1.15), 1.0, 9.0
                )
            self.message = "Camera moved. Choose a station to restore its view."
            return self.frame()
        if set(value) != {"action"} or value["action"] not in ACTIONS:
            raise ValueError("Choose a listed laundry action.")
        if value["action"] == "open":
            self.go_door(True)
        elif value["action"] == "close":
            self.go_door(False)
        elif value["action"] == "transfer":
            self.transfer()
        elif value["action"].startswith(("dryer-", "storage-")):
            fixture, direction = value["action"].split("-")
            self.move_fixture(fixture, direction == "open")
        else:
            self.reset(self.seed)
        return self.frame()

    def close(self):
        if self.renderer is not None:
            self.renderer.close()


def audit_seed(seed, *, layout=None):
    room = LaundryRoom(seed, layout=layout)
    try:
        initial = room.state()
        try:
            room.transfer()
        except ValueError:
            blocked = True
        else:
            blocked = False
        room.go_door(True)
        opened = room.state()
        withdrawn = room.transfer() if opened["door_open"] else False
        transfer = room.state()
        room.go_door(False)
        closed = room.state()
        fixture_checks = {}
        for name in ("dryer", "storage"):
            room.move_fixture(name, True)
            open_deg = room.state()["fixtures"][name]
            room.move_fixture(name, False)
            close_deg = room.state()["fixtures"][name]
            fixture_checks[name] = {
                "open_deg": open_deg,
                "closed_deg": close_deg,
                "passed": open_deg > 95 and abs(close_deg) < 3 and room.state()["placed"],
            }
        passed = all(
            (
                initial["door_closed"],
                initial["stored"],
                blocked,
                opened["door_open"],
                opened["stored"],
                withdrawn,
                transfer["clear_of_washer"],
                transfer["placed"],
                closed["door_closed"],
                closed["placed"],
            )
        )
        passed = passed and all(check["passed"] for check in fixture_checks.values())
        return {
            "seed": seed,
            "closed_door_blocks_transfer": blocked,
            "initial": initial,
            "opened": opened,
            "transfer": transfer,
            "closed": closed,
            "other_fixtures": fixture_checks,
            "passed": passed,
        }
    finally:
        room.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("audit", "render", "interact"), required=True)
    parser.add_argument("--seed", type=int, choices=SEEDS)
    parser.add_argument("--layout", choices=("rover",))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    seeds = (args.seed,) if args.seed is not None else SEEDS
    if args.mode == "interact":
        room = LaundryRoom(seeds[0], layout=args.layout)
        try:
            for line in sys.stdin:
                try:
                    reply = room.command(json.loads(line))
                except ValueError as error:
                    reply = {"error": str(error)}
                print(json.dumps(reply, allow_nan=False), flush=True)
        finally:
            room.close()
        return 0
    if args.output is None:
        parser.error("--output is required for rendering and audits")
    args.output.mkdir(parents=True, exist_ok=False)
    receipt = {
        "room": NAME,
        "model_sha256": hashlib.sha256(laundry_scene_xml(args.layout).encode()).hexdigest(),
        "scope": "Native manual fixture actuation and bounded rigid-object forces. No robot or cloth.",
    }
    if args.mode == "audit":
        receipt["trials"] = [audit_seed(seed, layout=args.layout) for seed in seeds]
        write_json(args.output / "summary.json", receipt)
        return int(not all(row["passed"] for row in receipt["trials"]))
    from PIL import Image

    room = LaundryRoom(seeds[0], layout=args.layout)
    try:
        for name in VIEWS:
            if name == "cupboard":
                room.move_fixture("storage", True)
            Image.fromarray(room.image(name)).save(args.output / f"{name}.png")
            if name == "cupboard":
                room.reset(seeds[0])
        receipt["seed"] = seeds[0]
        receipt["views"] = list(VIEWS)
        write_json(args.output / "summary.json", receipt)
    finally:
        room.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
