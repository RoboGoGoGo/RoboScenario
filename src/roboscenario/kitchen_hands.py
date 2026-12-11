"""Mouse-driven handling of native rigid objects. Never edits their poses."""

import math

from .kitchen_parts import PARTS


class ObjectHands:
    def __init__(self, scene):
        self.scene = scene
        self.data = scene.data
        self.model = scene.model
        self.mj, self.np = scene.mj, scene.np
        self.items = {item.name: item for item in scene.native.stock_items}
        self.bodies = {
            name: self.model.body(obj.root_body).id for name, obj in scene.native.objects.items()
        }
        self.roots = {body: name for name, body in self.bodies.items()}
        self.selected = self.held = None
        self.message = ""
        self.staged = set()

    def owner(self, body):
        while body:
            if body in self.roots:
                return self.roots[body]
            body = int(self.model.body_parentid[body])
        return None

    def gate(self, name):
        if name is None or name in self.staged:
            return None
        bay = self.scene.native.stock_bays.get(self.items[name].station)
        if bay is None:
            return None
        keys = ("fridge",) if bay.kind == "refrigerator" else ("cupboard-left", "cupboard-right")
        return next((key for key in keys if self.scene.part_fraction(key) < 0.68), None)

    def select(self, name, *, view=None, keep_camera=False):
        if not isinstance(name, str) or name not in self.bodies:
            raise ValueError("Choose a stocked item.")
        if self.held is not None and name != self.held:
            raise ValueError("Place or drop the held item first.")
        if view is not None and view not in self.scene.views:
            raise ValueError("Choose a kitchen camera view.")
        self.selected = name
        self.message = ""
        if keep_camera:
            return
        if view is not None:
            self.scene.set_camera(self.scene.views[view])
        else:
            item = self.items[name]
            view = next(
                (
                    row
                    for row in self.scene.views.values()
                    if item.station in row.get("stations", []) and row.get("open_storage")
                ),
                None,
            )
            if view is None:
                view = next(
                    (
                        row
                        for key, row in self.scene.views.items()
                        if key != "room-overview" and row.get("stations", []) == [item.station]
                    ),
                    self.scene.views["room-overview"],
                )
            self.scene.set_camera(view)

    def _velocity(self, body):
        speed = self.np.empty(6)
        self.mj.mj_objectVelocity(self.model, self.data, self.mj.mjtObj.mjOBJ_BODY, body, speed, 0)
        return speed

    def _move(self, target, *, steps=290, supported=False):
        body = self.bodies[self.held]
        mass = float(self.model.body_subtreemass[body])
        wrench = self.data.xfrc_applied[body]
        start = self.data.xipos[body].copy()
        reached = False
        support = False
        try:
            for i in range(steps):
                error = target - self.data.xipos[body]
                speed = self._velocity(body)
                if self.np.linalg.norm(error) < 0.009 and self.np.linalg.norm(speed[3:]) < 0.09:
                    reached = True
                    if not supported:
                        break
                if supported and i % 8 == 0 and self._supported(body):
                    support = True
                    break
                accel = 150 * error - 24 * speed[3:] - self.model.opt.gravity
                magnitude = self.np.linalg.norm(accel)
                if magnitude > 63:
                    accel *= 63 / magnitude
                wrench[:3] = mass * accel
                wrench[3:] = self._torque(body, speed)
                self.mj.mj_step(self.model, self.data)
        finally:
            wrench[:] = 0
            self.mj.mj_forward(self.model, self.data)
        return reached, support, float(self.np.linalg.norm(self.data.xipos[body] - start))

    def _torque(self, body, speed):
        mass = float(self.model.body_subtreemass[body])
        return self.np.clip(-0.035 * mass * speed[:3], -0.18, 0.18)

    def _supported(self, body):
        force = self.np.empty(6)
        name = self.roots[body]
        for i, c in enumerate(self.data.contact[: self.data.ncon]):
            a, b = (self.owner(int(self.model.geom_bodyid[k])) for k in (c.geom1, c.geom2))
            if (a == name) == (b == name):
                continue
            self.mj.mj_contactForce(self.model, self.data, i, force)
            if force[0] * c.frame[2] * (-1 if a == name else 1) > 0.007:
                return True
        return False

    def pick(self):
        if self.selected is None or self.held is not None:
            raise ValueError("Select one loose item to pick up.")
        blocked = self.gate(self.selected)
        if blocked:
            raise ValueError(f"Open {PARTS[blocked].title.lower()} first.")
        body = self.bodies[self.selected]
        start = self.data.xipos[body].copy()
        self.held = self.selected
        item = self.items[self.selected]
        bay = self.scene.native.stock_bays.get(item.station)
        inside = bay is not None and self.selected not in self.staged
        lift = 0.045 if inside else 0.15
        self._move(start + [0, 0, lift], steps=365)
        rise = float(self.data.xipos[body, 2] - start[2])
        if rise < (0.012 if inside else 0.045):
            self.held = None
            self.message = "Could not lift the item. Something is in the way."
            return
        if inside:
            fixture, _ = self.scene.native.stock_regions[self.selected]
            frame = self.data.xmat[self.model.body(fixture.root_body).id].reshape(3, 3)
            front = -frame[:, 1]
            target = self.data.xipos[body].copy() + front * 0.55
            self._move(target, steps=500)
            if (self.data.xipos[body] - start) @ front > 0.28:
                self.staged.add(self.selected)
            else:
                self.message = "Item lifted, but the shelf or door is blocking the way out."
                return
        self.message = "Holding item. Click in the scene to move it, or choose Place or Drop."

    def point(self, pixel):
        origin, direction = self.scene.camera_ray(pixel)
        if self.held is None:
            self.scene.select_pixel(pixel)
            return
        body = self.bodies[self.held]
        position = self.data.xipos[body].copy()
        if abs(direction[2]) < 0.08:
            self.message = "Choose a position on a nearby worktop."
            return
        distance = (position[2] - origin[2]) / direction[2]
        if distance <= 0:
            return
        target = origin + direction * distance
        change = target - position
        length = self.np.linalg.norm(change)
        if length > 0.52:
            target = position + change * (0.52 / length)
        self._move(target)
        self.message = "Item moved. Place it on a surface or release it with Drop."

    def nudge(self, dx, dy):
        if self.held is None:
            raise ValueError("Pick up an item before moving it.")
        _, _, right, forward = self.scene.camera_basis()
        flat_forward = forward.copy()
        flat_forward[2] = 0
        flat_forward /= max(0.01, self.np.linalg.norm(flat_forward))
        pos = self.data.xipos[self.bodies[self.held]].copy()
        self._move(pos + 0.065 * (dx * right - dy * flat_forward))
        self.message = "Item moved. Place it on a surface or release it with Drop."

    def release(self, *, place):
        if self.held is None:
            raise ValueError("No item is being held.")
        body = self.bodies[self.held]
        if place:
            pos = self.data.xipos[body].copy()
            if not self._supported(body):
                _, support, _ = self._move(pos - [0, 0, 0.42], steps=470, supported=True)
                if not support:
                    self.message = "No support reached. Move over a nearby surface or choose Drop."
                    return
        was_held = self.held
        self.held = None
        self.data.xfrc_applied[body] = 0
        self.mj.mj_step(self.model, self.data, nstep=530)
        self.mj.mj_forward(self.model, self.data)
        if not self._supported(body):
            self.message = "Released. The item is still settling."
        else:
            self.message = "Placed on a surface." if place else "Dropped and settled."
        if not math.isfinite(float(self.data.xipos[body, 2])):
            raise ValueError(f"The simulator could not settle {was_held}.")
