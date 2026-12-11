"""Incremental native braking and deferred door opening for the laundry viewer."""

import time

from .laundry_latched_runtime import LatchedDynamics, LatchedLaundryRoom


class InteractiveLatchDynamics(LatchedDynamics):
    def mj_step(self, model, data, nstep=1):
        for _ in range(nstep):
            super().mj_step(model, data)
            self.room.after_latch_step()


class InteractiveLatchedLaundryRoom(LatchedLaundryRoom):
    def __init__(self, *args, **kwargs):
        self.braking, self.pending_doors = set(), {}
        super().__init__(*args, **kwargs)
        self.mj = InteractiveLatchDynamics(self, self.mj.module)
        self.hands.mj = self.mj

    def reset(self, seed):
        self.braking, self.pending_doors = set(), {}
        super().reset(seed)

    def request_stop(self, name):
        latch = self.latches[name]
        self.running[name] = False
        if name not in self.braking:
            self.drum_hold[name] = float(
                self.data.qpos[int(self.model.joint(name + "_drum").qposadr[0])]
            )
            latch.request_drive(False)
            self.braking.add(name)
        self.message = name.title() + " drum braking; door remains latched until stable rest."

    def after_latch_step(self):
        for name in list(self.braking):
            latch = self.latches[name]
            if latch.stopped_steps < 20 or latch.drive_enabled:
                continue
            latch.release()
            self.braking.remove(name)
            if self.pending_doors.pop(name, False):
                self._fixture(name, True)
            else:
                self.message = name.title() + " drum stopped; door unlocked."

    def set_drum(self, name, enabled):
        if enabled:
            super().set_drum(name, True)
            self.braking.discard(name)
            self.pending_doors.pop(name, None)
        else:
            self.request_stop(name)

    def request_door(self, name, opened):
        if opened:
            latch = self.latches[name]
            dof, _ = self.drums[name]
            if latch.engaged or self.running[name] or abs(self.data.qvel[dof]) >= 0.01:
                self.pending_doors[name] = True
                self.request_stop(name)
                self.message = "Stopping the " + name + " before unlocking and opening its door."
                return
        else:
            self.pending_doors.pop(name, None)
        self._fixture(name, opened)

    def go_door(self, opened):
        self.request_door("washer", opened)

    def move_fixture(self, name, opened):
        if name in self.drums:
            self.request_door(name, opened)
        else:
            super().move_fixture(name, opened)

    def frame(self):
        if self.braking and not (any(self.running.values()) or self.motions or self.hands.held):
            start = time.monotonic()
            self.mj.mj_step(self.model, self.data, nstep=50)
            self.step_seconds = time.monotonic() - start
        return super().frame()

    def state(self):
        value = super().state()
        value["drum_braking"] = sorted(self.braking)
        value["pending_appliance_doors"] = sorted(self.pending_doors)
        value["simulation_running"] = value["simulation_running"] or bool(self.braking)
        return value
