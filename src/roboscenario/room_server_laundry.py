"""Responsive manual door motion for the server viewer only."""

import math
import os
import time

from .laundry_latched_interactive import InteractiveLatchedLaundryRoom


class ServerLaundryRoom(InteractiveLatchedLaundryRoom):
    def _fixture(self, name, opened):
        super()._fixture(name, opened)
        if name in self.drums:
            # Track a ramp with a braking phase. Keep the native torque clamp,
            # end stops, obstruction timeout and stationary completion checks.
            self.motions[name].update(speed=0.0, kp=700.0, kd=52.0)

    def before_step(self):
        for name in self.drums:
            motion = self.motions.get(name)
            if motion:
                remaining = abs(motion["target"] - motion["setpoint"])
                acceleration = 11.0
                motion["speed"] = min(
                    3.2,
                    motion["speed"] + acceleration * self.model.opt.timestep,
                    math.sqrt(2 * acceleration * remaining),
                )
        super().before_step()

    def frame(self):
        doors = self.motions.keys() & self.drums.keys()
        if not doors or self.hands.held or self.braking or any(self.running.values()):
            return super().frame()
        flags = self.model.opt.enableflags
        self.model.opt.enableflags |= int(self.mj.mjtEnableBit.mjENBL_SLEEP)
        try:
            # CPU images cost more than a block of 50 physics steps. Combine
            # two blocks only for isolated door travel on the software renderer.
            extra = 0.0
            if os.environ.get("MUJOCO_GL") == "osmesa" and len(doors) == len(self.motions):
                start = time.monotonic()
                self.mj.mj_step(self.model, self.data, nstep=50)
                extra = time.monotonic() - start
            stepping = bool(self.motions)
            result = super().frame()
            self.step_seconds = extra + (self.step_seconds if stepping else 0.0)
            result["step_seconds"] = self.step_seconds
            return result
        finally:
            self.model.opt.enableflags = flags
