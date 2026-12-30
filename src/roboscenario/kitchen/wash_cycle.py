"""Complete RoboAssets' accelerated Quick program with a measured rack load."""

from dataclasses import replace

import numpy as np
from roboassets.devices import Device

from . import DT
from .appliance_jobs import HANDLING
from .cycles import QuickWash

QUICK_TICKS = round(30 / DT)


def wash_plate():
    """Replay accepted Quick and Start edges and meter the loaded article.

    The station scorer establishes a real plate between the lower tines.
    Bind its condition to the controller's rack-average exposure model.
    The guided placement helper would create a second, different plate.
    """
    device = Device("dishwasher", dt=DT)
    wash = device.wash
    wash.dishes["plate"] = replace(wash.dishes["plate"], loaded=True)
    device.press("key_0")
    if device.program != "Quick":
        return None
    # Align tick zero with the measured Start edge. Account for the
    # controller's key travel instead of adding a second press duration.
    angles = [0.0]
    stages = {}
    current = 0.0
    for i in range(QUICK_TICKS + 25):
        state = device.step({"press_key_3": 2.0 if i < 10 else 0.0})
        if state["load.current"] <= 0:
            if len(angles) > 1:
                break
            continue
        angles.append(state["spray_arm.q"])
        current = max(current, state["load.current"])
        stages.setdefault(device.screen, len(angles) - 1)
    plate = wash.dishes["plate"]
    if (
        list(stages) != ["Wash", "Rinse", "Dry", "Clean"]
        or stages["Clean"] != QUICK_TICKS
        or device.running
        or device.remaining
        or state["load.current"] != 0
        or not plate.loaded
        or not plate.clean
        or plate.wet > 1e-8
    ):
        return None
    angles = np.asarray(angles)
    rinse, dry = stages["Rinse"], stages["Dry"]
    sweeps = [float(np.ptp(segment)) for segment in (angles[1:rinse], angles[rinse:dry])]
    if min(sweeps) < 0.1:
        return None
    return (
        angles,
        (rinse, dry, stages["Clean"]),
        dict(
            washed=plate.washed,
            rinsed=plate.rinsed,
            wet=plate.wet,
            cycle_s=QUICK_TICKS * DT,
            wash_sweep_rad=sweeps[0],
            rinse_sweep_rad=sweeps[1],
            peak_current_a=current,
            final_current_a=state["load.current"],
        ),
    )


class DinnerWash(QuickWash):
    instruction = HANDLING["wash_dinner_plate"].label + "."
    spray = None

    def _plan(self, unit, door, rack, side):
        super()._plan(unit, door, rack, side)
        self.moves.append((len(self.path) - 1, QUICK_TICKS, False))
        self.steps += QUICK_TICKS

    def score(self, data):
        self.spray = None
        presses = self._presses(data)
        if not presses:
            return dict(passed=False, failure="missing_or_unexpected_press")
        start = presses[1]
        stop = start + QUICK_TICKS
        if (
            stop >= len(data["travel"])
            or np.any(abs(data["travel"][start : stop + 1]) > np.deg2rad(1))
            or np.any(abs(data["other_drawers"][start : stop + 1, 0]) > 0.001)
        ):
            return dict(passed=False, failure="interrupted_cycle")
        # Reuse every load, door, key, support and clearance check through
        # the final frame, including the hold after releasing Start.
        result = super().score(data)
        if not result["passed"]:
            return result
        cycle = wash_plate()
        if cycle is None:
            return dict(passed=False, failure="incomplete_cycle")
        angles, stages, effects = cycle
        self.spray = np.zeros(len(data["travel"]))
        self.spray[start : stop + 1] = angles
        self.spray[stop + 1 :] = angles[-1]
        result["effects"].update(effects)
        result["step_ticks"].extend(start + t for t in stages)
        result["step_targets"].extend([self.item] * len(stages))
        return result

    def render_channels(self, data):
        channels = []
        if self.spray is not None:
            arm = next(j for j in self.component[0].asset.joints if j.name == "spray_arm")
            channels.append((arm, self.spray))
        return self.places, self.component, channels
