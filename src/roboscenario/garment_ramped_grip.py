"""Smoothly engage the manual hem force instead of applying a force step."""

from .garment_grip import GarmentHemGrip


class RampedGarmentHemGrip(GarmentHemGrip):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.activation_steps = 0
        self.force_ramp_seconds = 0.2

    def before_step(self):
        if not self.active:
            return
        self.activation_steps += 1
        progress = min(
            1.0, self.activation_steps * self.model.opt.timestep / self.force_ramp_seconds
        )
        blend = progress * progress * (3 - 2 * progress)
        maximum = self.maximum_force_n
        try:
            self.maximum_force_n = maximum * blend
            super().before_step()
        finally:
            self.maximum_force_n = maximum
