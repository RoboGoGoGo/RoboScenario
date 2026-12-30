"""Actions in which the robot returns to a previously released object."""

from dataclasses import dataclass

from .jobs import BAKES, CITRUS, EGGS
from .meal_jobs import BISCUITS, RICE
from .service_jobs import MEDALLIONS, PEPPERS, ROLLS, TOMATOES, Activity


@dataclass(frozen=True)
class Sequence(Activity):
    # Numbers refer to physical bodies, in initial grasp order, not their
    # model identifiers. Two identical rolls remain separate bodies.
    order: tuple[int, ...] = ()

    def __post_init__(self):
        if len(self.order) != len(self.moves) or self.between:
            raise ValueError("Every handoff needs a pair of steps")
        keys = []
        for i, (options, _, _) in zip(self.order, self.moves, strict=True):
            if i == len(keys):
                keys.append(options)
            elif not 0 <= i < len(keys) or options != keys[i]:
                raise ValueError("Return to the original workpiece")


def sequence(name, label, goal, order, *moves, site="sequence"):
    return Sequence(name, label, site, goal, moves, order=order)


SEQUENCES = (
    sequence(
        "weigh_then_pack",
        "Weigh the citrus fruit on the scale and pack it in the produce basket",
        "weighed_citrus",
        (0, 0),
        (CITRUS, "Lift the fruit", "Release it on the scale for a reading"),
        (CITRUS, "Pick the fruit up again", "Place it in the wire basket"),
    ),
    sequence(
        "weigh_roll_pair",
        "Weigh two rolls separately and fill the lunch tray in order",
        "weighed_rolls",
        (0, 0, 1, 1),
        (ROLLS, "Pick up the far roll", "Weigh it on the empty scale"),
        (ROLLS, "Lift it from the scale", "Fill the far end of the lunch tray"),
        (ROLLS, "Collect the near roll", "Weigh it separately"),
        (ROLLS, "Lift the second roll again", "Fill the near end of the tray"),
    ),
    sequence(
        "rack_then_box",
        "Move a muffin onto the cooling rack, pack a cookie, then box the muffin",
        "bakery_box",
        (0, 1, 0),
        (BAKES, "Pick up the muffin", "Set it down on the rack"),
        (BISCUITS, "Take the cookie", "Pack it at the back of the box"),
        (BAKES, "Lift the muffin from the rack", "Place it in front of the cookie"),
    ),
    sequence(
        "rest_and_plate",
        "Rest a patty on the board while plating the tomato, then serve them together",
        "resting_board",
        (0, 1, 0),
        (MEDALLIONS, "Lift the patty from the pan", "Let it rest on the board"),
        (TOMATOES, "Pick up the tomato", "Set it on the far half of the plate"),
        (MEDALLIONS, "Pick the patty back up", "Set it beside the tomato"),
    ),
    sequence(
        "swap_breakfast_plates",
        "Swap the egg and the roll between the two plates using the spare saucer",
        "breakfast_swap",
        (0, 1, 0),
        (EGGS, "Lift the egg", "Park it on the spare saucer"),
        (ROLLS, "Take the roll", "Move it to the egg's plate"),
        (EGGS, "Retrieve the egg", "Put it on the vacated plate"),
        site="table",
    ),
    sequence(
        "reorder_bento",
        "Reorder the bento with the egg first, pepper in the middle and rice last",
        "bento_order",
        (0, 1, 2, 0),
        (RICE, "Lift the rice from the far compartment", "Set it on the side dish"),
        (EGGS, "Lift the egg from the center", "Fill the far compartment"),
        (PEPPERS, "Lift the pepper from the front", "Move it to the center"),
        (RICE, "Collect the rice again", "Put it in the front compartment"),
    ),
)
