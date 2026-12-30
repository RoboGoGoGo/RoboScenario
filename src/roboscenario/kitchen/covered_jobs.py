"""Lids travel out and back on one physical body, with work in between."""

from .jobs import SWEET
from .meal_jobs import BISCUITS, COVERS, RICE
from .sequence_jobs import sequence
from .service_jobs import DUMPLINGS, MUSHROOMS, PEPPERS, ROLLS

OPEN = (COVERS, "Take the lid by its knob", "Rest the lid on the cork pad")
CLOSE = (COVERS, "Pick the lid back up", "Seat it on the rim")

COVERED = (
    sequence(
        "refill_cookie_tin",
        "Open the cookie tin, add two cookies side by side and put the lid back",
        "cookie_tin",
        (0, 1, 2, 0),
        OPEN,
        (BISCUITS, "Lift the far cookie", "Fill the back of the tin"),
        (BISCUITS, "Lift the near cookie", "Fill the front of the tin"),
        CLOSE,
    ),
    sequence(
        "exchange_lunch_side",
        "Open the lunch box, replace the rice ball with a dumpling and close the box",
        "lunch_exchange",
        (0, 1, 2, 0),
        OPEN,
        (RICE, "Retrieve the rice ball", "Leave it on the empty saucer"),
        (DUMPLINGS, "Take the dumpling from the other saucer", "Put it in the lunch box"),
        CLOSE,
    ),
    sequence(
        "serve_roll_and_jam",
        "Serve a roll from the bread keeper, replace the lid and bring the breakfast spread alongside",
        "bread_keeper",
        (0, 1, 0, 2),
        OPEN,
        (ROLLS, "Take the bread roll", "Set it on the bread plate"),
        CLOSE,
        (SWEET, "Pick up the jar of spread", "Set the jar beside the bread plate"),
        site="table",
    ),
    sequence(
        "cover_steamer",
        "Uncover the steamer, add the mushrooms and pepper and replace the lid",
        "covered_steamer",
        (0, 1, 2, 0),
        OPEN,
        (MUSHROOMS, "Lift the mushroom portion", "Fill the far side of the basket"),
        (PEPPERS, "Lift the pepper piece", "Fill the near side of the basket"),
        CLOSE,
        site="range",
    ),
)

# The contents of these vessels are hidden at the beginning of the recording.
CONCEALED = {"unpacked_lunch", "lunch_exchange", "bread_keeper"}
