"""Incremental, actuator-only cloth handling shared by native checks and UI.

Feedback is privileged native state. No cloth vertices are repositioned, pinned
or welded. A task failure stops its references and remains visible for reset.
"""

import numpy as np

from .household_ik import rotation_error


class ClothTaskFailure(ValueError):
    pass


class PandaClothTask:
    release_target = (0.55, -0.9, 0.35)

    def __init__(self, scene):
        self.scene = scene
        self.on_stage = self.on_tick = None
        self.reset()

    def reset(self):
        self.phase, self.iterator, self.message = "idle", None, ""
        self.baseline, self.vertex = None, None
        self.retaining, self.missing = False, 0
        self.holding, self.hold_ticks, self.minimum_hold_pads, self.hold_clear = False, 0, 2, True

    def emit(self, name):
        if self.on_stage is not None:
            self.on_stage(name)

    def observe(self):
        s = self.scene
        metrics = s.metrics()
        if not metrics["finite"]:
            raise RuntimeError("Native material physics became invalid. Reset the material view.")
        if metrics["native_step_peak_edge_strain"] > 0.1:
            raise ClothTaskFailure("The towel exceeded the transient strain limit. Reset the view.")
        if np.any(s.data.xfrc_applied) or np.any(s.data.qfrc_applied):
            raise RuntimeError("Cloth handling must use native joint actuator forces only.")
        if self.retaining:
            contact = s.contact_state()
            self.missing = 0 if contact["opposing_pad_contacts"] == 2 else self.missing + 1
            gap = np.linalg.norm(s.data.flexvert_xpos[self.vertex] - s.data.site_xpos[s.site])
            if self.missing >= 10 and gap > 0.03:
                raise ClothTaskFailure(
                    "The towel left the opposing finger pads. Reset to try again."
                )
            if self.holding:
                self.hold_ticks += 1
                self.minimum_hold_pads = min(
                    self.minimum_hold_pads, contact["opposing_pad_contacts"]
                )
                self.hold_clear = self.hold_clear and not (
                    contact["external_supports"] or contact["near_static_surfaces"]
                )
        if self.on_tick is not None:
            self.on_tick()

    def tick(self):
        self.scene.tick()
        self.observe()

    def servo(self, target):
        self.scene.servo(target)
        self.observe()

    def wait(self, ticks):
        self.scene.vdes[:] = 0
        for _ in range(ticks):
            self.tick()
            yield

    def move(self, target, ticks):
        start = self.scene.data.site_xpos[self.scene.site].copy()
        for i in range(ticks):
            self.servo(start + (np.asarray(target) - start) * (i + 1) / ticks)
            yield
        yield from self.finish_move(target)

    def finish_move(self, target):
        s = self.scene
        for _ in range(200):
            position_error = np.linalg.norm(s.data.site_xpos[s.site] - target)
            angle_error = np.linalg.norm(
                rotation_error(s.orientation, s.data.site_xmat[s.site].reshape(3, 3))
            )
            if position_error < 0.003 and angle_error < 0.03:
                return
            self.servo(target)
            yield
        raise ClothTaskFailure("The arm could not reach the requested pose. Reset to try again.")

    def point_target(self, offset=0.0036):
        s = self.scene
        target = s.data.flexvert_xpos[self.vertex].copy() + s.orientation[:, 2] * offset
        target[1] = min(-0.45, target[1])
        return target

    def start_grip(self):
        if self.phase != "idle":
            raise ValueError("Reset the Panda scene before another grasp.")
        self.iterator = self.grip()
        self.scene.closure_force = self.scene.finger_force_limit
        self.phase = "settling"

    def start_release(self):
        if self.phase != "held":
            raise ValueError("Finish the cloth hold before lowering and releasing it.")
        self.iterator = self.release()
        self.phase = "lowering"

    def step(self):
        if self.phase == "failed":
            return False
        try:
            if self.iterator is None:
                self.tick()
            else:
                next(self.iterator)
            return True
        except StopIteration:
            self.iterator = None
            return False
        except ClothTaskFailure as exc:
            self.phase, self.message, self.iterator = "failed", str(exc), None
            self.scene.qdes = self.scene.data.qpos[self.scene.qi].copy()
            self.scene.vdes[:] = 0
            self.emit("failed")
            return False

    def grip(self):
        s = self.scene
        yield from self.wait(600)
        self.baseline = float(s.data.flexvert_xpos[:, 2].mean())
        self.emit("settled")
        near = np.flatnonzero(abs(s.initial[:, 1] - (s.initial[:, 1].min() + 0.4 / 24)) < 0.001)
        self.vertex = int(near[np.argmin(abs(s.initial[near, 0] + 0.1833))])
        self.phase = "approaching"
        for i in range(150):
            self.servo(self.point_target(0.0036 - 0.12 * (1 - (i + 1) / 150)))
            yield
        self.phase = "aligning"
        for _ in range(400):
            self.servo(self.point_target())
            yield
            local = s.data.site_xmat[s.site].reshape(3, 3).T @ (
                s.data.flexvert_xpos[self.vertex] - s.data.site_xpos[s.site]
            )
            if abs(local[0]) < 0.03 and abs(local[1]) < 0.008 and abs(local[2] + 0.0036) < 0.008:
                break
        else:
            raise ClothTaskFailure(
                "The free hem stayed outside the open finger aperture. Reset to try again."
            )
        self.emit("approached")
        self.phase, frozen = "closing", False
        for i in range(60):
            s.finger_targets[:] = np.array([0.04, -0.04]) * (1 - (i + 1) / 60)
            if frozen:
                yield from self.wait(1)
            else:
                self.servo(self.point_target())
                yield
            frozen = frozen or (s.contact_state()["opposing_pad_contacts"] == 2 and i > 20)
        self.emit("closed")
        yield from self.wait(50)
        self.emit("closed-hold")
        if s.contact_state()["opposing_pad_contacts"] != 2:
            raise ClothTaskFailure(
                "Opposing finger-pad contact did not hold after closing. Reset to try again."
            )
        self.retaining = True
        self.phase = "withdrawing"
        target = s.data.site_xpos[s.site].copy()
        target[1] = -0.58
        yield from self.move(target, 250)
        yield from self.wait(30)
        self.emit("withdrawn-front")
        self.phase = "rotating"
        start = s.data.site_xpos[s.site].copy()
        for i in range(300):
            s.set_tilt(-30 + 75 * (i + 1) / 300)
            self.servo(start)
            yield
        yield from self.wait(30)
        self.emit("rotated")
        for phase, event, target, ticks, wait in (
            ("raising", "raised", [-0.15, -0.58, 1.1], 450, 30),
            ("transporting", "clear-base", [0.1, -0.58, 1.1], 500, 30),
            ("lifting", "lifted", [0.1, -0.75, 1.25], 300, 150),
        ):
            self.phase = phase
            yield from self.move(target, ticks)
            self.holding = event == "lifted"
            if self.holding:
                self.phase = "holding"
            yield from self.wait(wait)
            self.emit(event)
            self.holding = False
        if self.hold_ticks < 150 or self.minimum_hold_pads != 2 or not self.hold_clear:
            raise ClothTaskFailure(
                "The towel did not stay clear through the hold check. Reset to try again."
            )
        self.phase = "held"

    def release(self):
        s = self.scene
        self.phase = "lowering"
        start = s.data.site_xpos[s.site].copy()
        target = np.array(self.release_target)
        for i in range(900):
            weight = (i + 1) / 900
            s.set_tilt(45 + 45 * weight)
            self.servo(start + (target - start) * weight)
            yield
        yield from self.finish_move(target)
        yield from self.wait(50)
        self.emit("lowered")
        if float(s.data.flexvert_xpos[:, 2].min()) > 0.004:
            raise ClothTaskFailure(
                "The towel did not reach the floor before release. Reset to try again."
            )
        self.phase, self.retaining = "releasing", False
        for i in range(50):
            s.closure_force = s.finger_force_limit * (1 - (i + 1) / 50)
            yield from self.wait(1)
        self.emit("unloaded")
        self.phase = "opening"
        opening_start = s.data.qpos[s.finger_qpos].copy()
        for i in range(80):
            s.finger_targets[:] = (
                opening_start + (np.array([0.04, -0.04]) - opening_start) * (i + 1) / 80
            )
            yield from self.wait(1)
        self.phase = "releasing"
        yield from self.wait(200)
        self.phase = "released"
        self.emit("released")

    def status(self):
        state = self.scene.contact_state()
        lift = state["mean_height_m"] - self.baseline if self.baseline is not None else 0
        clear = not (state["external_supports"] or state["near_static_surfaces"])
        return dict(
            phase=self.phase,
            message=self.message,
            opposing_pad_contacts=state["opposing_pad_contacts"],
            external_supports=state["external_supports"],
            near_static_surfaces=state["near_static_surfaces"],
            unsupported=bool(clear),
            lift_m=lift,
            mean_height_m=state["mean_height_m"],
            held=bool(state["opposing_pad_contacts"] == 2 and clear and lift > 0.1),
            checked_hold_ticks=self.hold_ticks,
            minimum_hold_pad_contacts=self.minimum_hold_pads,
            hold_clear=bool(self.hold_clear),
            finger_forces_n=state["finger_actuator_forces_n"],
        )
