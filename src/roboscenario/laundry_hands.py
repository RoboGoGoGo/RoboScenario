"""Reuse the kitchen's bounded rigid-object handling in the laundry inventory."""

from .kitchen_hands import ObjectHands
from .laundry_assets import STOCK


class LaundryHands(ObjectHands):
    def __init__(self, scene):
        self.scene = scene
        self.data, self.model = scene.data, scene.model
        self.mj, self.np = scene.mj, scene.np
        self.items = {row[0]: row for row in STOCK}
        self.bodies = {name: self.model.body(name).id for name in self.items}
        self.roots = {body: name for name, body in self.bodies.items()}
        self.selected = self.held = None
        self.staged = set()
        self.message = ""
        self.rotation_target = None

    def _torque(self, body, speed):
        if self.rotation_target is None:
            return super()._torque(body, speed)
        current = self.data.xmat[body].reshape(3, 3)
        error = 0.5 * self.np.cross(current.T, self.rotation_target.T).sum(axis=0)
        inertial_frame = self.data.ximat[body].reshape(3, 3)
        inertia = inertial_frame @ self.np.diag(self.model.body_inertia[body]) @ inertial_frame.T
        return self.np.clip(inertia @ (120 * error - 24 * speed[:3]), -3, 3)

    def gate(self, name):
        if name == "practice_block" and name not in self.staged and self.scene.state()["stored"]:
            if self.scene.opening < 80:
                return "washer"
        if name and name not in self.staged and self.items[name][2] == "storage":
            joint = self.model.joint("storage_hinge")
            if self.data.qpos[int(joint.qposadr[0])] < 1.15:
                return "storage"
        return None

    def select(self, name):
        if name not in self.bodies:
            raise ValueError("Choose a listed laundry item.")
        if self.held and name != self.held:
            raise ValueError("Place or drop the held item first.")
        self.selected = name
        gate = self.gate(name)
        self.message = (
            f"Open the {'washer' if gate == 'washer' else 'cupboard'} first."
            if gate
            else "Item selected."
        )

    def pick(self):
        if not self.selected or self.held:
            raise ValueError("Select a loose item to pick up.")
        if self.gate(self.selected):
            raise ValueError(f"Open the {self.gate(self.selected)} before taking its contents.")
        body = self.bodies[self.selected]
        start = self.data.xipos[body].copy()
        inside = (
            self.items[self.selected][2] in ("storage", "washer")
            and self.selected not in self.staged
        )
        self.held = self.selected
        self.rotation_target = self.data.xmat[body].reshape(3, 3).copy()
        self._move(start + [0, 0, 0.025 if inside else 0.15], steps=420)
        if inside:
            self._move(self.data.xipos[body] + [0, -0.42, 0], steps=600)
            if start[1] - self.data.xipos[body, 1] > 0.25:
                self.staged.add(self.selected)
        if self.np.linalg.norm(self.data.xipos[body] - start) < 0.02:
            self.held = None
            raise ValueError("The item could not clear nearby assets.")
        self.message = "Holding item. Move it, place it on a surface, or drop it."

    def nudge(self, dx, dy):
        if not self.held:
            raise ValueError("Pick up the selected item first.")
        self._move(self.data.xipos[self.bodies[self.held]] + [0.08 * dx, 0.08 * dy, 0])
        self.message = "Item moved."

    def release(self, *, place):
        if not self.held:
            raise ValueError("Pick up an item first.")
        body = self.bodies[self.held]
        if place and not self._supported(body):
            # The cupboards are high. Follow the bounded descent to actual
            # support instead of stopping in midair after the kitchen's .42 m.
            self._move(self.data.xipos[body] - [0, 0, 2.65], steps=2000, supported=True)
            if not self._supported(body):
                self.message = "No supporting surface reached. Move the item and try again."
                return
        super().release(place=False)
        if place:
            self.message = (
                "Placed on a surface."
                if self._supported(body)
                else "Released; the item is still settling."
            )
