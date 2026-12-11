"""Private current-room latch integration, preserving the qualified base controls."""

import hashlib

from . import laundry_current
from .appliance_latch import DoorLatch
from .laundry_latched_scene import resolve_latched_room
from .laundry_runtime import LaundryRoom, MotorDynamics


class LatchedDynamics(MotorDynamics):
    def mj_step(self, model, data, nstep=1):
        for _ in range(nstep):
            super().mj_step(model, data)
            for latch in self.room.latches.values():
                latch.observe_step()


class LatchedLaundryRoom(LaundryRoom):
    def __init__(self, seed, *, release=None):
        import mujoco
        import numpy as np

        if mujoco.__version__ != "4.1.0":
            raise ValueError("Use the checked native MuJoCo 4.1 laundry runtime")
        self.np = np
        self.config = laundry_current.read_release(release)
        scene = resolve_latched_room(release=release)
        self.layout = "rover"
        self.native_model_sha256 = hashlib.sha256(scene.xml.encode()).hexdigest()
        self.scene_identity = dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile)
        self.model = mujoco.MjModel.from_xml_string(scene.xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        from .laundry_cloth import Textiles

        self.textiles = Textiles(self.model, self.data, self.config)
        self.motions = {}
        self.hands = None
        self.drums = {
            name: (
                int(self.model.joint(name + "_drum").dofadr[0]),
                self.model.actuator(name + "_drum_motor").id,
            )
            for name in ("washer", "dryer")
        }
        self.running = {name: False for name in self.drums}
        self.drum_hold = {name: 0.0 for name in self.drums}
        self.mj = LatchedDynamics(self, mujoco)
        self.hinge = self.model.joint("washer_hinge")
        self.item = self.model.body("practice_block").id
        self.collision = self.model.geom("practice_block_collision").id
        self.drive = int(self.hinge.dofadr[0])
        self.q = int(self.hinge.qposadr[0])
        self.q_item = int(self.model.joint("practice_block_free").qposadr[0])
        self.renderer, self.orbit, self.view = None, None, "overview"
        self.step_seconds = 0.0
        self.reset(seed)

    def reset(self, seed):
        self.latches = {
            name: DoorLatch(
                self.model,
                self.data,
                name=name + "_door_lock",
                door_joint=name + "_hinge",
                drum_joint=name + "_drum",
            )
            for name in ("washer", "dryer")
        }
        super().reset(seed)

    def unqualified_contents(self, appliance):
        body = self.model.body(appliance).id
        rotation = self.data.xmat[body].reshape(3, 3)
        origin = self.data.xpos[body]

        def inside(points):
            local = (points - origin) @ rotation
            return bool(
                (
                    (local[:, 1] > -0.43)
                    & (local[:, 1] < 0.30)
                    & (local[:, 0] ** 2 + (local[:, 2] - 0.65) ** 2 < 0.263**2)
                ).any()
            )

        found = []
        for name, record in self.textiles.records.items():
            if inside(self.textiles.points(name)):
                found.append(name)
        for name in self.hands.bodies:
            if name == "practice_block" or name in self.textiles.records:
                continue
            points = [
                self.data.geom_xpos[g]
                for g in range(self.model.ngeom)
                if self.hands.owner(int(self.model.geom_bodyid[g])) == name
                and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])
            ]
            if points and inside(self.np.asarray(points)):
                found.append(name)
        return sorted(set(found))

    def set_drum(self, name, enabled):
        latch = self.latches[name]
        if enabled:
            if self.unqualified_contents(name):
                raise ValueError(
                    "Remove the unqualified contents before spinning. This drum is qualified for the rigid practice block."
                )
            previous = latch.engaged, latch.drive_enabled, latch.stopped_steps
            latch.request_drive(True)
            try:
                super().set_drum(name, True)
            except ValueError:
                self.data.eq_active[latch.equality], latch.drive_enabled, latch.stopped_steps = (
                    previous
                )
                raise
            self.message = name.title() + " drum spinning; door physically latched."
        else:
            super().set_drum(name, False)
            self.message = name.title() + " drum stopped; door unlocked."

    def stop_drum(self, name):
        latch = self.latches[name]
        latch.request_drive(False)
        super().stop_drum(name)
        for _ in range(20):
            if latch.stopped_steps >= 20:
                break
            self.mj.mj_step(self.model, self.data)
        latch.release()

    def state(self):
        value = super().state()
        value["door_latches"] = {
            name: dict(
                engaged=latch.engaged,
                drive_enabled=latch.drive_enabled,
                stable_stop_steps=latch.stopped_steps,
            )
            for name, latch in self.latches.items()
        }
        return value
