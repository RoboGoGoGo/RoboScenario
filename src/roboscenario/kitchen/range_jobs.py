"""Use a second tool, place food or cover the same vessel after cooking."""

from dataclasses import dataclass

from .procedure_jobs import Procedure
from .service_jobs import BASTERS, HASH, MASHERS, MUSHROOMS, PADDLES, SPATULAS, SPOON_STICKS, WHISKS

POT_COVERS = ("enamel_lid", "soup_pot_lid", "steel_pot_lid")


@dataclass(frozen=True)
class Cook(Procedure):
    second: str = ""
    finish: tuple[str, ...] = ()

    def __post_init__(self):
        super().__post_init__()
        if self.second:
            if self.processed != (0, 1) or len(self.finish) != len(self.between):
                raise ValueError("Missing second cooking technique")
        elif self.finish or self.processed != (0,):
            raise ValueError("Expected a single cooking technique")

    @property
    def steps(self):
        if not self.second:
            return super().steps
        first, second = self.moves
        return (first[1], *self.between, first[2], second[1], *self.finish, second[2])


STOVETOP = (
    Cook(
        "oil_and_load_griddle",
        "Brush the griddle with oil, then add the potato cake and mushrooms",
        "range",
        "oiled_breakfast",
        (
            (BASTERS, "Collect the oil brush", "Set the brush down away from the food"),
            (HASH, "Take the potato cake", "Set it on the back of the griddle"),
            (MUSHROOMS, "Pick up the mushrooms", "Add them at the front"),
        ),
        ("Lower the brush to the oil", "Brush three parallel runs", "Lift clear of the griddle"),
        (0,),
        "oil_griddle",
    ),
    Cook(
        "stir_and_cover_soup",
        "Stir the soup twice, park the spoon and fit the lid on the pot",
        "range",
        "soup_cover",
        (
            (SPOON_STICKS, "Pick up the stirring spoon", "Return it to the spoon rest"),
            (POT_COVERS, "Take the lid by its knob", "Seat it on the soup pot"),
        ),
        ("Lower the spoon into the soup", "Make two complete circles", "Withdraw above the pot"),
        (0,),
        "stir_soup",
    ),
    Cook(
        "finish_custard",
        "Whisk the custard, switch to the spatula and scrape around the inside of the pan",
        "range",
        "custard_finish",
        (
            (WHISKS, "Pick up the whisk", "Set the whisk on the first rest"),
            (SPATULAS, "Collect the spatula", "Put it on the other rest"),
        ),
        ("Dip the whisk into the custard", "Whisk two figure eights", "Lift the whisk clear"),
        (0, 1),
        "whisk_custard",
        "scrape_sauce",
        ("Lower the spatula", "Sweep the perimeter once", "Lift clear of the custard"),
    ),
    Cook(
        "mash_and_fold",
        "Mash the potatoes in three places, switch to a paddle and fold them in from both sides",
        "range",
        "potato_finish",
        (
            (MASHERS, "Grasp the masher", "Put it on the first rest"),
            (PADDLES, "Lift the paddle", "Put the paddle on the second rest"),
        ),
        ("Lower the masher", "Press at three separate points", "Lift it clear"),
        (0, 1),
        "mash_potatoes",
        "fold_polenta",
        ("Dip the paddle", "Fold in from each side", "Lift the paddle clear"),
    ),
)
