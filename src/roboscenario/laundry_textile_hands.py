"""Bounded manual hem forces for native textiles alongside rigid laundry props.

This is manual assistance, not a robot grasp. No pins, welds or pose edits.
"""

from .laundry_hands import LaundryHands


class MixedLaundryHands(LaundryHands):
    def __init__(self, scene):
        super().__init__(scene)
        self.textiles = scene.textiles
        self.grip = None
        self.rigid_target = None
        self.rigid_moving = False
        self.sample_tick = 0
        self.peak_edge_strain = 0.0
        for entry in scene.config.get("object_placements", []):
            if entry.get("station") and entry["id"] in self.items:
                row = list(self.items[entry["id"]])
                row[2] = entry["station"]
                self.items[entry["id"]] = tuple(row)

    def center(self, name):
        if name in self.textiles.records:
            return self.textiles.points(name).mean(axis=0)
        return self.data.xipos[self.bodies[name]].copy()

    def gate(self, name):
        if name is None:
            return None
        position = self.center(name)
        for appliance in ("washer", "dryer"):
            body = self.model.body(appliance).id
            local = self.data.xmat[body].reshape(3, 3).T @ (position - self.data.xpos[body])
            inside = -0.43 < local[1] < 0.30 and local[0] ** 2 + (local[2] - 0.65) ** 2 < 0.263**2
            joint = self.model.joint(appliance + "_hinge")
            if inside and self.data.qpos[int(joint.qposadr[0])] < 1.3962634016:
                return appliance
        if name not in self.staged and self.items[name][2] == "storage":
            joint = self.model.joint("storage_hinge")
            if self.data.qpos[int(joint.qposadr[0])] < 1.15:
                return "storage"
        return None

    def select(self, name):
        super().select(name)
        gate = self.gate(name)
        if gate:
            self.message = "Open the " + ("cupboard" if gate == "storage" else gate) + " first."

    def _supported(self, body):
        name = self.roots[body]
        if name in self.textiles.records:
            return self.textiles.supported(name, self.mj)
        force = self.np.empty(6)
        for index, contact in enumerate(self.data.contact):
            # Flex contacts have geom id -1, which must not index geom_bodyid.
            owners = []
            for side in (0, 1):
                geom = int(contact.geom[side])
                flex = int(contact.flex[side])
                if geom >= 0:
                    owners.append(self.owner(int(self.model.geom_bodyid[geom])))
                else:
                    owners.append(
                        next(
                            (
                                key
                                for key, row in self.textiles.records.items()
                                if row["fid"] == flex
                            ),
                            None,
                        )
                    )
            if (owners[0] == name) == (owners[1] == name):
                continue
            self.mj.mj_contactForce(self.model, self.data, index, force)
            if force[0] * contact.frame[2] * (-1 if owners[0] == name else 1) > 0.007:
                return True
        return False

    def before_step(self):
        self.sample_tick += 1
        if self.sample_tick % 20 == 0:
            for record in self.textiles.records.values():
                edge = record["edges"]
                lengths = self.np.linalg.norm(
                    self.data.flexvert_xpos[edge[:, 0]] - self.data.flexvert_xpos[edge[:, 1]],
                    axis=1,
                )
                self.peak_edge_strain = max(
                    self.peak_edge_strain, float(self.np.max(abs(lengths / record["rest"] - 1)))
                )
        if (
            self.held
            and self.held not in self.textiles.records
            and not self.rigid_moving
            and self.rigid_target is not None
        ):
            body = self.bodies[self.held]
            speed = self._velocity(body)
            acceleration = (
                150 * (self.rigid_target - self.data.xipos[body])
                - 24 * speed[3:]
                - self.model.opt.gravity
            )
            acceleration *= min(1.0, 63 / max(1e-9, self.np.linalg.norm(acceleration)))
            self.data.xfrc_applied[body, :3] = (
                float(self.model.body_subtreemass[body]) * acceleration
            )
            self.data.xfrc_applied[body, 3:] = self._torque(body, speed)
        if self.grip is None:
            return
        grip = self.grip
        points = self.data.xipos[grip["bodies"]]
        velocity = self.np.mean(self.data.cvel[grip["bodies"], 3:], axis=0)
        mass = self.textiles.records[self.held]["entry"]["mass_kg"]
        force = mass * (
            90 * (grip["target"] - points.mean(axis=0)) - 16 * velocity - self.model.opt.gravity
        )
        magnitude = self.np.linalg.norm(force)
        force *= min(1.0, 1.5 / max(1e-9, magnitude))
        self.data.xfrc_applied[grip["bodies"], :3] = force / len(grip["bodies"])
        grip["peak_force_n"] = max(grip["peak_force_n"], float(self.np.linalg.norm(force)))

    def _move(self, target, *, steps=700, supported=False):
        if self.held not in self.textiles.records:
            self.rigid_moving = True
            try:
                return super()._move(target, steps=steps, supported=supported)
            finally:
                self.rigid_moving = False
                self.rigid_target = self.center(self.held)
        start = self.center(self.held)
        delta = self.np.asarray(target) - start
        initial = self.grip["target"].copy()
        support = reached = False
        for index in range(steps):
            self.grip["target"] = initial + delta * min(1.0, (index + 1) / (steps * 0.7))
            self.mj.mj_step(self.model, self.data)
            if supported and index > 60 and index % 10 == 0:
                support = self._supported(self.bodies[self.held])
                if support:
                    break
        reached = self.np.linalg.norm(self.center(self.held) - target) < 0.04
        return bool(reached), support, float(self.np.linalg.norm(self.center(self.held) - start))

    def pick(self):
        if self.selected not in self.textiles.records:
            return super().pick()
        if self.held:
            raise ValueError("Place or drop the held item first.")
        gate = self.gate(self.selected)
        if gate:
            raise ValueError(f"Open the {gate} before taking its contents.")
        name = self.selected
        record = self.textiles.records[name]
        n = record["entry"].get("grid", 25)
        # A small hem patch, never the fixed inventory container.
        local = self.np.arange(n // 2 - 3, n // 2 + 4)
        bodies = record["body_ids"][local]
        self.held = name
        start = self.center(name)
        self.grip = dict(
            bodies=bodies, target=self.data.xipos[bodies].mean(axis=0).copy(), peak_force_n=0.0
        )
        self._move(start + [0, 0, 0.34], steps=1000)
        if self.center(name)[2] - start[2] < 0.04:
            self.release(place=False)
            raise ValueError("The towel could not clear nearby assets.")
        self.message = "Towel held by its hem. Move it, place it, or drop it."

    def nudge(self, dx, dy):
        if self.held not in self.textiles.records:
            return super().nudge(dx, dy)
        self._move(self.center(self.held) + [0.08 * dx, 0.08 * dy, 0])
        self.message = "Towel moved."

    def release(self, *, place):
        if self.held not in self.textiles.records:
            return super().release(place=place)
        name = self.held
        if place and not self._supported(self.bodies[name]):
            self._move(self.center(name) - [0, 0, 0.7], steps=1400, supported=True)
            if not self._supported(self.bodies[name]):
                self.message = "No surface reached. Move the towel or choose Drop."
                return
        self.data.xfrc_applied[self.grip["bodies"]] = 0
        self.grip = None
        self.held = None
        self.mj.mj_step(self.model, self.data, nstep=600)
        self.message = (
            "Towel released onto a surface."
            if self._supported(self.bodies[name])
            else "Towel released and settling."
        )
