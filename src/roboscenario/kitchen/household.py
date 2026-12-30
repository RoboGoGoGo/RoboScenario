"""Multi-station household routines with persistent objects and appliance state."""

import numpy as np

from .. import tasks
from .appliance_jobs import ROUTES
from .clear_sink import ClearSink
from .controls import filled_cup
from .rinse import Rinse, StagePlate
from .route import Route
from .station import build_station


def _approach_rack(wash):
    """Finish the wrist turn away from the rim, then approach the rack straight on."""
    # In the parked plan the IK path goes through the grasp point, backs
    # out and returns to grasp. With steering enabled that rapid initial
    # motion saturates both wheel motors. Start with the retracted pose.
    i = len(wash.opening_moves)
    near, ticks, _ = wash.moves[i]
    grasp = wash.moves[i + 1][0]
    approach = wash.path[near:grasp:-1]
    wash.path = np.vstack((wash.path[:grasp], approach, wash.path[grasp:]))
    wash.moves[i:] = [
        (grasp, ticks, False),
        *((k + len(approach), n, held) for k, n, held in wash.moves[i + 1 :]),
    ]


class Household(Route):
    def __init__(self, seed, room, design, action):
        self.seed, self.room, self.design = seed, room, design
        self.action = action
        self.instruction = ROUTES[action].label + "."

        def plan(name):
            key = tasks.shuffle(seed, name)["object"]
            request = tasks.resolve(name, key, seed)
            # Each station uses the same furnished room, including its finishes
            # and dimensions, regardless of the single-task recipe defaults.
            request.update(room=room, design=design)
            if name == "clear_two_mugs":
                return ClearSink(seed, room, request["target"], design, rolling=True)
            return build_station(seed, **request)

        if action == "prepare_breakfast":
            stock, fill, heat = (
                plan(name) for name in ("retrieve_bottle", "fill_cup", "heat_breakfast")
            )
            self.sequence = ("retrieve_bottle", "fill_cup", "heat_breakfast")
            fill.bodies = (fill.load.name,)
            self._build(
                (stock, fill, heat),
                (stock.receiver.name, heat.pickup_support),
                (stock.bottle.name, fill.load.name, heat.bowl.name),
            )
        else:
            wash = plan("wash_dinner_plate")
            _approach_rack(wash)
            rinse = Rinse(seed, room, design, wash.plate)
            carry = StagePlate(rinse, wash)
            clear = plan("clear_two_mugs")
            self.sequence = ("rinse_plate", "stage_plate", "clear_two_mugs", "wash_dinner_plate")
            self._build(
                (rinse, carry, clear, wash),
                (wash.pickup_support,),
                (rinse.plate.name, *clear.bodies),
            )

    def _layout(self):
        layout = super()._layout()
        if self.action == "clean_after_dinner":
            rinse = self.stops[0]
            # The stand is empty at reset. The original faucet stays articulated
            # until the robot swings it aside, including during dish transfers.
            layout["sink"] = rinse.component[0]
            layout.pop("sink_spout")
            layout[rinse.plate.name] = rinse.plate
        return layout

    def score(self, data):
        from .route_checks import evaluate

        return evaluate(self, data)

    def targets(self, stop, result):
        """Which observed object or joint is relevant to each manipulation?"""
        if "step_targets" in result:
            return result["step_targets"]
        name = self.sequence[self.stops.index(stop)]
        if name == "retrieve_bottle":
            return [stop.item, *([stop.bottle.name] * 3), stop.item]
        if name == "fill_cup":
            return [stop.item, stop.load.name, stop.item]
        if name == "rinse_plate":
            return [stop.item, stop.plate.name, stop.item, "sink.spout"]
        if name == "stage_plate":
            return [stop.item, stop.item]
        if name == "clear_two_mugs":
            return [m for m in stop.bodies for _ in range(2)]
        raise ValueError("Missing physical step targets")

    def render_bodies(self, data):
        """Water stays in the measured cup as the chassis moves on to the microwave."""
        for start, plan, _ in self.segments:
            if getattr(plan, "action", None) != "fill_cup" or getattr(plan, "volume", None) is None:
                continue
            volume = np.pad(plan.volume, (start, self.steps - start - plan.steps), mode="edge")
            yield filled_cup(
                data,
                self.bodies.index(plan.load.name),
                plan.load.asset,
                volume,
                name="water",
                radius=0.026,
                color=(96, 196, 239),
            )

    def route_channels(self, data):
        """Replay measured joints and derived water and spray on independent fixtures."""
        places = {p.name: p for p in self.places}
        channels = {}
        for k, key in enumerate(self.fixtures):
            if key in self.items:
                name, link = key.split(".")
                channels[name, link] = data["fixture_q"][:, k]
        for segment in self.segments:
            tick, plan, _ = segment
            if not hasattr(plan, "render_channels"):
                continue
            _, component, extra = plan.render_channels(self.local_data(data, segment))
            unit = component[0]
            places[unit.name] = unit
            for joint, values in extra:
                channels[unit.name, joint.name] = np.pad(
                    values, (tick, self.steps - tick - plan.steps), mode="edge"
                )
        return tuple(places.values()), [
            (places[name], next(j for j in places[name].asset.joints if j.name == link), values)
            for (name, link), values in channels.items()
        ]
